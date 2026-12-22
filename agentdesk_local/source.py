"""只读提取 Codex 本地元数据。返回的内部记录仍含身份、名称和路径。"""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


_THREAD_FIELDS = (
    "id", "cwd", "thread_source", "agent_role",
    "sandbox_policy", "approval_mode", "updated_at_ms", "updated_at",
)
_TURN_FIELDS = ("turn_id", "status", "started_at", "completed_at")
_STATES = {"inProgress", "completed", "failed", "interrupted"}


@contextmanager
def _open(path: Path):
    # 活跃库可能还有未合并的 WAL，不能用 immutable 忽略最近写入。
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=1.0)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        yield db


def _columns(db, table):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone():
        return set()
    return {r[0] for r in db.execute("SELECT name FROM pragma_table_info(?)", (table,))}


def _projection(fields, columns):
    # SQL 标识符只能来自上方的白名单，不能拼接数据库中出现的任意列名。
    return ", ".join(f if f in columns else f"NULL AS {f}" for f in fields)


def _text(value):
    return value if isinstance(value, str) else ""


def _seconds(value, *, ms=False):
    try:
        stamp = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    if ms or stamp >= 100_000_000_000:
        stamp //= 1000
    return stamp if 0 < stamp < 253_402_300_800 else 0


def _threads(db, warnings, *, names):
    columns = _columns(db, "threads")
    if "id" not in columns:
        raise ValueError("Unsupported state_5.sqlite schema. Expected threads.id.")

    parents = {}
    if {"parent_thread_id", "child_thread_id"} <= _columns(db, "thread_spawn_edges"):
        for parent, child in db.execute(
            "SELECT parent_thread_id, child_thread_id FROM thread_spawn_edges"
        ):
            if not _text(child):
                continue
            # 只接受唯一的上级。歧义一旦出现，后面的重复行也不能恢复这条边。
            parent = _text(parent) or None
            if parents.setdefault(child, parent) != parent:
                parents[child] = None
        if None in parents.values():
            warnings.append("edges_unavailable")
    else:
        warnings.append("edges_unavailable")

    fields = _THREAD_FIELDS + (("name", "agent_nickname") if names else ())
    query = f"SELECT {_projection(fields, columns)} FROM threads"
    if "archived" in columns:
        query += " WHERE archived = 0"
    rows = []
    for row in db.execute(query):
        ident = _text(row["id"])
        if not ident or row["thread_source"] in ("guardian_review", "onboarding_checklist"):
            continue
        parent = parents.get(ident)
        child = ident in parents or row["thread_source"] == "subagent"
        role = _text(row["agent_role"])
        if child and (not role or role == "main"):
            role = "assistant"
        name = (_text(row["name"]) or _text(row["agent_nickname"])) if names else ""
        rows.append({
            "id": ident,
            "parent": parent,
            "cwd": _text(row["cwd"]),
            "role": role if child else "main",
            "name": name,
            "policy": _text(row["sandbox_policy"]),
            "approval": _text(row["approval_mode"]),
            "status": "unknown",
            "updated": _seconds(row["updated_at_ms"], ms=True) or _seconds(row["updated_at"]),
        })
    return rows


def _turns(db, rows):
    columns = _columns(db, "thread_turns")
    if not {"thread_id", "status", "rollout_ordinal"} <= columns:
        raise sqlite3.DatabaseError("Unsupported turn history schema.")
    query = (
        f"SELECT {_projection(_TURN_FIELDS, columns)} FROM thread_turns "
        "WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1"
    )
    item_columns = _columns(db, "thread_items")
    has_times = {"thread_id", "turn_id", "created_at_ms", "completed_at_ms"} <= item_columns
    for row in rows:
        turn = db.execute(query, (row["id"],)).fetchone()
        if turn is None or turn["status"] not in _STATES:
            continue
        started = _seconds(turn["started_at"])
        if turn["status"] == "inProgress":
            last = max(started, row["updated"])
            # 长任务可能只更新时间线，严格按当前轮次取时间，排除其他轮次的活动。
            if has_times and turn["turn_id"]:
                times = db.execute(
                    "SELECT MAX(created_at_ms), MAX(completed_at_ms) FROM thread_items "
                    "WHERE thread_id=? AND turn_id=?",
                    (row["id"], turn["turn_id"]),
                ).fetchone()
                last = max(last, *(_seconds(t, ms=True) for t in times))
        else:
            last = _seconds(turn["completed_at"]) or started or row["updated"]
        yield row, turn["status"], last


def load(home: Path, *, names: bool = False) -> tuple[list[dict], list[str]]:
    """默认不查询名称和昵称。历史库不可用时，线程状态全部保留为未知。"""
    warnings = []
    try:
        with _open(home / "state_5.sqlite") as db:
            rows = _threads(db, warnings, names=names)
    except (OSError, sqlite3.Error) as error:
        raise ValueError("Cannot read state_5.sqlite. Check the Codex home directory.") from error

    try:
        with _open(home / "thread_history_1.sqlite") as db:
            # 整批读取成功后再应用，避免锁冲突等异常产生部分更新的快照。
            changes = list(_turns(db, rows))
    except (OSError, sqlite3.Error):
        warnings.append("history_unavailable")
    else:
        for row, status, updated in changes:
            row.update(status=status, updated=updated)

    rows.sort(key=lambda row: (-row["updated"], row["id"]))
    return rows, warnings

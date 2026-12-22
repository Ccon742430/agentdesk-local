"""把本地记录转换成报告允许公开展示的字段。"""

from __future__ import annotations

import json
import ntpath
import posixpath
import re
from collections import defaultdict


def workspace(path: str) -> str:
    # 扩展长度前缀和盘符大小写不应拆分同一个 Windows 目录。
    if path[:8].lower() == "\\\\?\\unc\\":
        path = "\\\\" + path[8:]
    else:
        path = path.removeprefix("\\\\?\\")
    if ntpath.splitdrive(path)[0] or (not path.startswith("/") and "\\" in path):
        return ntpath.normcase(ntpath.normpath(path))
    return posixpath.normpath(path) if path else ""


def access(raw, approval: str) -> dict:
    try:
        policy = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, RecursionError):
        policy = None
    policy = policy if isinstance(policy, dict) else {}
    kind = policy.get("type")
    fs = net = "unknown"
    if kind in ("disabled", "danger-full-access"):
        fs, net = "full", "open"
    elif kind in ("read-only", "workspace-write"):
        fs = "read" if kind == "read-only" else "limited"
        allowed = policy.get("network_access", policy.get("networkAccess", False))
        if isinstance(allowed, bool):
            net = "open" if allowed else "restricted"
    elif kind == "managed":
        if policy.get("network") in ("restricted", "enabled"):
            net = "restricted" if policy["network"] == "restricted" else "open"
        spec = policy.get("file_system")
        spec = spec if isinstance(spec, dict) else {}
        entries = spec.get("entries")
        if spec.get("type") == "unrestricted":
            fs = "full"
        elif spec.get("type") == "restricted" and isinstance(entries, list) and entries:
            if all(isinstance(e, dict) and e.get("access") in ("read", "none") for e in entries):
                if any(e["access"] == "read" for e in entries):
                    fs = "read"
            for entry in entries:
                if not isinstance(entry, dict) or entry.get("access") != "write":
                    continue
                fs = "limited"
                path = entry.get("path")
                value = path.get("value") if isinstance(path, dict) else None
                if isinstance(value, dict) and value.get("kind") == "root":
                    fs = "full"
                    break
    known = ("never", "on-request", "on-failure", "untrusted", "unless-trusted")
    return {"fs": fs, "net": net, "approval": approval if approval in known else "unknown"}


def classify(status: str, updated: int, now: int) -> str:
    if status == "inProgress":
        if not updated or updated > now + 30:
            return "unknown"
        return "active" if now - updated <= 600 else "stale"
    return {"completed": "ended", "interrupted": "stopped", "failed": "failed"}.get(status, "unknown")


def _groups(rows):
    """每组从根开始。遇到环时只断开一条边，保留全组但标明关系不可靠。"""
    known = {r["id"] for r in rows}
    parents = {}
    broken = set()
    for r in rows:
        p = r["parent"]
        if (p and p not in known) or (not p and r["role"] != "main"):
            broken.add(r["id"])
        parents[r["id"]] = p if p in known else None
    roots = {}
    for item in parents:
        branch = {}
        key = item
        while key not in roots and parents[key] is not None:
            if key in branch:
                parents[key] = None
                broken.add(key)
                break
            branch[key] = True
            key = parents[key]
        root = roots.get(key, key)
        roots[key] = root
        for child in branch:
            roots[child] = root
    return parents, roots, broken


def report(rows: list[dict], warnings: list[str], now: int, *, names=False, demo=False) -> dict:
    """在此边界丢弃原始 ID、路径、策略正文和任意自定义角色。"""
    parents, roots, broken = _groups(rows)
    issues = [w for w in warnings if w in ("history_unavailable", "edges_unavailable")]
    if broken:
        issues.append("broken_tree")
    spaces, agents, writers = {}, [], defaultdict(list)
    ids = {r["id"]: f"A{i:02d}" for i, r in enumerate(rows, 1)}
    if len(ids) != len(rows):
        raise ValueError("Duplicate session IDs in the source.")
    for r in rows:
        key = r["id"]
        raw_path = r["cwd"]
        path = workspace(raw_path)
        if path not in spaces and path:
            spaces[path] = f"W{len(spaces) + 1:02d}"
        role = r["role"]
        if role not in ("main", "assistant", "explorer", "worker", "reviewer", "logic-reviewer"):
            role = "assistant"
        if role == "logic-reviewer":
            role = "reviewer"
        scope = access(r["policy"], r["approval"])
        state = classify(r["status"], r["updated"], now)
        age = now - r["updated"] if 0 < r["updated"] <= now + 30 else None
        label = ""
        if names or demo:
            label = re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", " ", r["name"])[:96].strip()
        agent = {
            "id": ids[key], "parent": ids.get(parents[key]), "root": ids[roots[key]],
            "role": role, "name": label, "workspace": spaces.get(path, ""),
            "state": state, "age": max(0, age) if age is not None else None, **scope,
            "flags": [],
        }
        if state == "active":
            if scope["fs"] == "full" and role in ("explorer", "reviewer"):
                agent["flags"].append("scope")
            if path and scope["fs"] in ("limited", "full"):
                if roots[key] not in broken and "edges_unavailable" not in issues:
                    writers[path].append(agent)
        if state in ("stale", "failed"):
            agent["flags"].append(state)
        agents.append(agent)
    for group in writers.values():
        # 同一主会话的多个助手属于同一组。可写仅说明存在重叠可能。
        if len({a["root"] for a in group}) > 1:
            for agent in group:
                agent["flags"].append("overlap")
    return {"version": 1, "at": now, "demo": demo, "names": names and not demo,
            "warnings": issues, "agents": agents}

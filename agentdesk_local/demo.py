"""虚构数据走与本地查询相同的判断逻辑。"""

def sample(now):
    def row(key, parent, space, role, title, status, age, fs, network=False):
        return dict(id=key, parent=parent, cwd="/demo/" + space, role=role, name=title,
                    status=status, updated=now - age, policy={"type": fs, "network_access": network},
                    approval="never" if fs == "disabled" else "on-request")

    return [
        row("a", None, "core", "main", "Release preparation", "inProgress", 12, "workspace-write"),
        row("b", "a", "core", "worker", "Build packages", "inProgress", 24, "workspace-write"),
        row("c", "a", "core", "reviewer", "Review dependencies", "completed", 240, "read-only"),
        row("d", None, "core", "main", "Search index migration", "inProgress", 38, "workspace-write"),
        row("e", "d", "core", "explorer", "Inspect query plans", "inProgress", 63, "read-only"),
        row("f", None, "docs", "main", "Documentation site", "inProgress", 1320, "workspace-write"),
        row("g", "f", "docs", "worker", "Check examples", "failed", 1680, "read-only"),
        row("h", None, "tools", "main", "CLI compatibility", "completed", 3720, "read-only", True),
    ]

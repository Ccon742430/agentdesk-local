# AgentDesk Local

See which Codex sessions are related, which have stopped updating and which independent groups may be writing in the same directory. Generate one interactive HTML file with Python 3.10+ and open it offline. No server, browser extension or API key is required.

[简体中文](README.zh-CN.md) · [Privacy and reporting](SECURITY.md) · [MIT](LICENSE)

![Synthetic session tree showing two groups in the same workspace](docs/preview.png)

## Try the eight-session example

Run from the extracted project directory. No package installation is required.

```sh
python -m agentdesk_local --demo
```

Open **agentdesk-demo.html** in a browser. Pick **A01** and follow **↗ A04** in the warning. A02 belongs to A01, so the parent and child count as one group. A04 is an independent group using the same directory. Filter by **Review** or search for **W01** to inspect the other sessions. The top counters always cover the whole snapshot.

## Inspect your own machine

Point `--home` at a trusted Codex data directory. Use an output path outside the repository for private reports.

```sh
python -m agentdesk_local --home ~/.codex -o ../sessions.html
python -m agentdesk_local --home ~/.codex -o ../sessions.json
```

In PowerShell, `--home "$HOME/.codex"` also works. If you use a custom data directory, supply that directory explicitly. Use `--names` to include local session labels in a private report. Generated files are never overwritten. Rerun with a fresh filename for a new snapshot. For a packaged command, install with `python -m pip install .` in a separate environment and use `agentdesk-local`.

### How to read the result

- **Active** means the latest recorded turn was in progress with an update in the previous ten minutes. Older in-progress turns are marked **Stale**. An ended turn can still require human review.
- **Possible write overlap** compares normalized working directories across active groups with write-capable policies. Permissions can apply to different paths. Check the actual files before changing assignments. Symlink aliases, nested directories and unrelated sessions using different paths can escape this check.
- **Review** includes individual sessions with a possible overlap, a failed or stale turn, or a review/exploration role with unrestricted file access. The report cannot grant or restrict access.
- **Unknown** means the necessary metadata is missing or unsupported. A missing or ambiguous parent table disables overlap detection. Broken or cyclic trees are marked and affected groups are excluded.

### Compatibility and privacy

The adapter reads `state_5.sqlite` and optionally `thread_history_1.sqlite` using read-only SQLite connections. It uses the local tables `threads`, `thread_spawn_edges`, `thread_turns` and selected time columns of `thread_items`. These are version-sensitive implementation details. The two database reads can reflect slightly different moments. Keep the original databases private.

By default, per-report aliases replace IDs and paths. The report contains timing, permissions and relationships. It never queries message bodies, command arguments or tool outputs. See [SECURITY.md](SECURITY.md) before sharing.

## Develop

```sh
python -m unittest discover -s tests
```

Tests use synthetic databases and temporary files. [Contributions](CONTRIBUTING.md) are welcome. This independent project was extracted from a local multi-agent dashboard. It has no affiliation with OpenAI.

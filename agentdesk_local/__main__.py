"""Command line interface for AgentDesk Local."""

import argparse
import json
import time
from importlib.resources import files
from pathlib import Path

from .demo import sample
from .model import report
from .source import load


def html(data: dict) -> str:
    root = files("agentdesk_local")
    page = root.joinpath("report.html").read_text(encoding="utf-8")
    for key in ("css", "js"):
        page = page.replace("{{" + key + "}}", root.joinpath("report." + key).read_text(encoding="utf-8"))
    # 先填固定资源，再填内容，避免名称被解释为闭合标签或模板占位符。
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e")
    return page.replace("{{payload}}", payload)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build a local Codex session report. Without --home, only synthetic data is used."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--demo", action="store_true", help="Use the built-in example (default).")
    group.add_argument("--home", type=Path, help="Codex data directory containing state_5.sqlite.")
    parser.add_argument("--names", action="store_true", help="Include local labels. Keep the result private.")
    parser.add_argument("-o", "--output", type=Path, help="New .html or .json file. Existing files are protected.")
    args = parser.parse_args(argv)
    demo = args.home is None
    if args.names and demo:
        parser.error("--names requires --home")
    target = args.output or Path("agentdesk-demo.html" if demo else "agentdesk-report.html")
    suffix = target.suffix.lower()
    if suffix not in (".html", ".json"):
        parser.error("Output must end in .html or .json")
    now = int(time.time())
    try:
        rows, warnings = (sample(now), []) if demo else load(args.home.expanduser(), names=args.names)
        data = report(rows, warnings, now, names=args.names, demo=demo)
        result = html(data) if suffix == ".html" else json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        with target.open("x", encoding="utf-8", newline="\n") as output:
            output.write(result)
    except FileExistsError:
        parser.error("Output already exists. Pick a new filename with -o.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"{len(rows)} sessions | {target}")
    for warning in data["warnings"]:
        print(f"Warning: {warning}")
    if args.names:
        print("Private labels included. Review before sharing.")


if __name__ == "__main__":
    main()

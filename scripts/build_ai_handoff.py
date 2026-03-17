from __future__ import annotations

from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AI_DIR = ROOT / "ai"
OUTPUT = AI_DIR / "chatgpt_handoff.md"

SECTIONS = [
    ("Project Context", AI_DIR / "context.md"),
    ("Architecture Decisions", AI_DIR / "decisions.md"),
    ("Current Tasks", AI_DIR / "tasks.md"),
    ("Athlete Profile", AI_DIR / "athlete_profile.md"),
    ("Training Theory", AI_DIR / "training_theory.md"),
    ("Long-Term Memory", AI_DIR / "memory.md"),
    ("Discussion Log", AI_DIR / "log.md"),
]


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def normalize_section(text: str) -> str:
    lines = text.strip().splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
        while lines and not lines[0].strip():
            lines = lines[1:]
    return "\n".join(lines).strip()


def build() -> str:
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    parts = [
        "# ChatGPT Handoff",
        "",
        "> This file is generated from `ai/*.md`. Edit the source files and rerun `python3 scripts/build_ai_handoff.py`.",
        "",
        "## How To Use",
        "",
        "Paste this file to a new model and say:",
        "",
        "```text",
        "Read this handoff first, then continue the discussion for the health-agent project.",
        "```",
        "",
        f"Generated at: {generated_at}",
        "",
    ]

    for title, path in SECTIONS:
        if not path.exists():
            continue
        parts.append(f"## {title}")
        parts.append("")
        parts.append(normalize_section(read_text(path)))
        parts.append("")

    return "\n".join(parts).rstrip() + "\n"


def main() -> None:
    OUTPUT.write_text(build(), encoding="utf-8")
    print(f"generated: {OUTPUT}")


if __name__ == "__main__":
    main()

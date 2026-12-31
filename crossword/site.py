"""Build the playable page, docs/index.html, from the saved puzzles and log.

    python -m crossword.site
"""

from __future__ import annotations

import json
from pathlib import Path

from crossword.run import ROOT


def read(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def build(root: Path = ROOT, template: Path = ROOT / "web" / "template.html") -> Path:
    files = [*sorted((root / "puzzles").glob("final-*.json")), *sorted((root / "runs" / "train").glob("round-*.json"))]
    puzzles = [read(f, None) for f in files]
    finals = sum(p["puzzle_id"].startswith("final") for p in puzzles)
    data = {"puzzles": puzzles, "first": 0 if finals else len(puzzles) - 1,
            "log": read(root / "runs" / "improvement-log.json", []),
            "comparison": read(root / "runs" / "comparison.json", None)}
    # "</" would end the script early if a headline contained it.
    text = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out = root / "docs" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(template.read_text(encoding="utf-8").replace("/*DATA*/", text), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(f"wrote {build()}")

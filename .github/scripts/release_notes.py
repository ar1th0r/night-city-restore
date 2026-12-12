"""Validate a stable release tag and extract its CHANGELOG section."""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from night_city_restore.version import __version__


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    version = r"(?:0|[1-9][0-9]*)"
    if not re.fullmatch(rf"{version}\.{version}\.{version}", __version__) or args.tag != f"v{__version__}":
        parser.error(f"Expected stable SemVer tag v{__version__}; received {args.tag}.")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    headings = list(re.finditer(r"^## (.+)$", changelog, re.M))
    matches = [i for i, heading in enumerate(headings) if heading[1] == __version__]
    if len(matches) != 1:
        parser.error(f"Expected one '## {__version__}' section in CHANGELOG.md.")
    index = matches[0]
    end = headings[index + 1].start() if index + 1 < len(headings) else len(changelog)
    notes = changelog[headings[index].end():end].strip()
    if not notes:
        parser.error(f"Add release notes for {__version__} in CHANGELOG.md.")
    args.output.write_text(f"{notes}\n", encoding="utf-8")


if __name__ == "__main__":
    main()

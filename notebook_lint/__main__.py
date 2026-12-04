import argparse
import sys
from pathlib import Path

from .core import lint_text, to_json, to_markdown


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="notebook-lint", description=__doc__)
    p.add_argument("files", nargs="+", help="exported notebook files (.py or .sql source format)")
    p.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    p.add_argument("--fail-on", choices=["error", "warning", "never"], default="error")
    a = p.parse_args(argv)
    worst = 0
    levels = {"info": 0, "warning": 1, "error": 2}
    limit = {"error": 2, "warning": 1, "never": 99}[a.fail_on]
    for f in a.files:
        findings = lint_text(Path(f).read_text(encoding="utf-8"))
        print(to_json(f, findings) if a.json else to_markdown(f, findings))
        for x in findings:
            worst = max(worst, levels[x.severity])
    return 1 if worst >= limit else 0


if __name__ == "__main__":
    sys.exit(main())

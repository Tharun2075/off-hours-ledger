"""T8: endpoints called in src/ must equal the README's "API endpoints used" list, and each needs a
section in docs/ENDPOINTS.md. Exit 0 when all three agree."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = re.compile(r"/v\d+(?:\.\d+)?/[a-z0-9\-/]+[a-z0-9]")


def in_code() -> set[str]:
    found = set()
    for f in (ROOT / "src").rglob("*.py"):
        found |= {m for m in re.findall(r"[\"'](/v\d[^\"']*)[\"']", f.read_text())}
    return found


def in_readme() -> set[str]:
    text = (ROOT / "README.md").read_text()
    m = re.search(r"^## API endpoints used\n(.*?)(?=^## )", text, re.S | re.M)
    if not m:
        sys.exit("README has no '## API endpoints used' section")
    return set(PATH.findall(m.group(1)))


def in_endpoints_doc() -> set[str]:
    text = (ROOT / "docs" / "ENDPOINTS.md").read_text()
    return set(re.findall(r"^## `GET (/v[^`]+)`", text, re.M))


def main() -> int:
    code, readme, doc = in_code(), in_readme(), in_endpoints_doc()
    for p in sorted(code - doc):
        print(f"+ in code, missing from docs/ENDPOINTS.md: {p}")
    for p in sorted(code - readme):
        print(f"+ in code, missing from README: {p}")
    for p in sorted(readme - code):
        print(f"- in README, not called by code: {p}")
    if code == readme and code <= doc:
        print(f"ok: {len(code)} endpoints, README and code agree: {', '.join(sorted(code))}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())

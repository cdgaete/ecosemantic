"""What a release carries: each of the seven wheels and seven sdists holds the licence and the
notice, and the view's wheel holds the built page and its third-party notices. Prints one JSON
report and exits 1 when a file lacks one or the build holds other than seven of each.

    python scripts/release_contents.py DIST
"""

from __future__ import annotations

import json
import sys
import tarfile
import zipfile
from pathlib import Path

LICENCE_FILES = ("LICENSE", "NOTICE")
VIEW_FILES = (
    "ecosemantic/view/static/index.html",
    "ecosemantic/view/static/THIRD_PARTY_NOTICES.txt",
)
CORE_LOOK_FILES = (
    "ecosemantic/tables/typesetting/draw.typ",
    "ecosemantic/tables/typesetting/looks/briefing/fonts/Lato-Bold.ttf",
    "ecosemantic/tables/typesetting/looks/briefing/fonts/Lato-Italic.ttf",
    "ecosemantic/tables/typesetting/looks/briefing/fonts/Lato-Regular.ttf",
    "ecosemantic/tables/typesetting/looks/briefing/fonts/Lato-copyright.txt",
    "ecosemantic/tables/typesetting/looks/briefing/look.typ",
    "ecosemantic/tables/typesetting/looks/declaration/fonts/Liberation-copyright.txt",
    "ecosemantic/tables/typesetting/looks/declaration/fonts/LiberationSans-Regular.ttf",
    "ecosemantic/tables/typesetting/looks/declaration/fonts/LiberationSerif-Bold.ttf",
    "ecosemantic/tables/typesetting/looks/declaration/fonts/LiberationSerif-Italic.ttf",
    "ecosemantic/tables/typesetting/looks/declaration/fonts/LiberationSerif-Regular.ttf",
    "ecosemantic/tables/typesetting/looks/declaration/look.typ",
    "ecosemantic/tables/typesetting/looks/editorial/fonts/Liberation-copyright.txt",
    "ecosemantic/tables/typesetting/looks/editorial/fonts/LiberationSerif-Bold.ttf",
    "ecosemantic/tables/typesetting/looks/editorial/fonts/LiberationSerif-Italic.ttf",
    "ecosemantic/tables/typesetting/looks/editorial/fonts/LiberationSerif-Regular.ttf",
    "ecosemantic/tables/typesetting/looks/editorial/fonts/Lato-Bold.ttf",
    "ecosemantic/tables/typesetting/looks/editorial/fonts/Lato-Italic.ttf",
    "ecosemantic/tables/typesetting/looks/editorial/fonts/Lato-Regular.ttf",
    "ecosemantic/tables/typesetting/looks/editorial/fonts/Lato-copyright.txt",
    "ecosemantic/tables/typesetting/looks/editorial/look.typ",
    "ecosemantic/tables/typesetting/looks/plain/fonts/Lato-Bold.ttf",
    "ecosemantic/tables/typesetting/looks/plain/fonts/Lato-Italic.ttf",
    "ecosemantic/tables/typesetting/looks/plain/fonts/Lato-Regular.ttf",
    "ecosemantic/tables/typesetting/looks/plain/fonts/Lato-copyright.txt",
    "ecosemantic/tables/typesetting/looks/plain/look.typ",
    "ecosemantic/tables/typesetting/looks/sheet/fonts/Lato-Bold.ttf",
    "ecosemantic/tables/typesetting/looks/sheet/fonts/Lato-Italic.ttf",
    "ecosemantic/tables/typesetting/looks/sheet/fonts/Lato-Regular.ttf",
    "ecosemantic/tables/typesetting/looks/sheet/fonts/Lato-copyright.txt",
    "ecosemantic/tables/typesetting/looks/sheet/fonts/Liberation-copyright.txt",
    "ecosemantic/tables/typesetting/looks/sheet/fonts/LiberationMono-Regular.ttf",
    "ecosemantic/tables/typesetting/looks/sheet/look.typ",
    "ecosemantic/tables/typesetting/looks/technical/fonts/Liberation-copyright.txt",
    "ecosemantic/tables/typesetting/looks/technical/fonts/LiberationMono-Regular.ttf",
    "ecosemantic/tables/typesetting/looks/technical/fonts/LiberationSans-Bold.ttf",
    "ecosemantic/tables/typesetting/looks/technical/fonts/LiberationSans-Italic.ttf",
    "ecosemantic/tables/typesetting/looks/technical/fonts/LiberationSans-Regular.ttf",
    "ecosemantic/tables/typesetting/looks/technical/look.typ",
)

REPOSITORY = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(REPOSITORY))


def _wheel(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
    held = {name.split(".dist-info/", 1)[1] for name in names if ".dist-info/" in name}
    lacking = [f"licenses/{name}" for name in LICENCE_FILES if f"licenses/{name}" not in held]
    if path.name.startswith("ecosemantic_view-"):
        lacking += [name for name in VIEW_FILES if name not in names]
    if path.name.startswith("ecosemantic_core-"):
        lacking += [name for name in CORE_LOOK_FILES if name not in names]
    return lacking


def _sdist(path: Path) -> list[str]:
    with tarfile.open(path) as archive:
        held = {name.split("/", 1)[1] for name in archive.getnames() if "/" in name}
    return [name for name in LICENCE_FILES if name not in held]


def missing(path: Path) -> list[str]:
    """The files a built distribution should hold and does not."""
    return _wheel(path) if path.suffix == ".whl" else _sdist(path)


def main() -> int:
    from scripts.members import distributions

    dist = Path(sys.argv[1])
    wheels = sorted(dist.glob("*.whl"))
    sdists = sorted(dist.glob("*.tar.gz"))
    report = {path.name: missing(path) for path in wheels + sdists}
    held = len(distributions())
    passed = len(wheels) == held and len(sdists) == held and not any(report.values())
    print(json.dumps({"passed": passed, "missing": report}, indent=1))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

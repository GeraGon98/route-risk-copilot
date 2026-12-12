"""CI check: Lambda handler imports and fixture path (Linux layout)."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def main() -> int:
    importlib.import_module("app.api.router")
    fixture = _ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson"
    if not fixture.is_file():
        print(f"missing fixture: {fixture}", file=sys.stderr)
        return 1
    print("lambda bundle imports ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
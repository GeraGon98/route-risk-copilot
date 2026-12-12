"""CI check: Lambda handler imports and optional ARM64 bundle layout."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_BUNDLE = _ROOT / "dist" / "lambda_bundle"
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def main() -> int:
    importlib.import_module("app.api.router")
    importlib.import_module("app.workers.ingest")
    importlib.import_module("app.workers.match")
    importlib.import_module("app.summarization.contract")
    fixture = _ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson"
    if not fixture.is_file():
        print(f"missing fixture: {fixture}", file=sys.stderr)
        return 1
    if _BUNDLE.is_dir():
        sys.path.insert(0, str(_BUNDLE))
        importlib.import_module("pydantic")
        importlib.import_module("app.api.router")
        cores = list((_BUNDLE / "pydantic_core").glob("_pydantic_core*.so"))
        if not cores:
            print("missing pydantic_core native wheel in bundle", file=sys.stderr)
            return 1
    print("lambda bundle imports ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# Phase 2 evidence (local, 2026-12-11)

Recorded on developer machine after implementing rule v1, adapter, synthetic data, and tests.

## Commands

```text
uv run --locked ruff check .
uv run --locked pytest
uv run --locked python -m scripts.phase2 generate --seed 42
uv run --locked python -m scripts.phase2 metrics
uv run --locked python -m scripts.phase2 demo
```

## Results

| Check | Outcome |
| --- | --- |
| Ruff | All checks passed |
| Pytest | 14 passed |
| Regenerate `shipments.json` (`seed=42`) | Byte-identical to committed file |
| Labeled metrics | TP=12 FP=0 FN=0 TN=6; precision=1.0000 recall=1.0000 (synthetic set only) |
| Minto fixture demo | 9 links at `rule_version` v1.0, medium severity, 75 km radius |

## CI

`.github/workflows/ci.yml` already runs `uv sync --locked`, `ruff check .`, and `pytest` on `main` PR/push.

## User L2 check

1. Run `demo` and pick one link: read `match_reason` and `distance_km` against `app/matching/rule.py` and `app/matching/config.py`.
2. Run `metrics` and confirm pytest `test_labeled_cases.py` uses the same expectations.
3. Edit only `order` / `customer_name` in `shipments.json` locally and re-run `demo`; link set should be unchanged.
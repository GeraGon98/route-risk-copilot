# Synthetic data (demo only)

All shipments, orders, customers, and delivery addresses in this folder are **fictional**. Coordinates are representative of corridors or regions, not real street addresses.

- `shipments.json` — versioned dataset (`seed: 42`). Regenerate with `uv run --locked python -m scripts.phase2 generate --seed 42`.
- `labeled_cases.json` — hand-authored expected outcomes for rule v1 tests (independent of model predictions).
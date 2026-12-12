# Synthetic data (demo only)

All shipments, orders, customers, and delivery addresses in this folder are **fictional**. Coordinates are representative of corridors or regions, not real street addresses.

- `shipments.json` — versioned dataset (`seed: 42`). Origins/destinations sit on land (ports/hubs); `route_points` may cross sea near each demo event. Regenerate: `uv run python -c "from app.synthetic.generate import write_shipments_json; write_shipments_json()"`.
- `demo_event_anchors.json` — snapshot of ingested USGS events (lat/lon/`observed_at`) used to place ~1 demo shipment near each event for varied impact in the UI.
- `labeled_cases.json` — hand-authored expected outcomes for rule v1 tests (independent of model predictions).
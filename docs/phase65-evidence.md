# Fase 6.5 — Evidencia (2026-12-12)

## Demo en vivo

- **UI:** https://demo.d1imdkeaxdmk0q.amplifyapp.com
- **API:** `RouteRiskCopilot` stack, `us-east-2`

## Comandos ejecutados

```powershell
uv run pytest
node --check web/js/*.js
uv run python scripts/build_lambda_bundle.py
uv run python scripts/verify_lambda_bundle.py
cd infrastructure; npx cdk deploy RouteRiskCopilot --require-approval never
$env:TABLE_NAME = (aws cloudformation describe-stacks --stack-name RouteRiskCopilot --query "Stacks[0].Outputs[?OutputKey=='TableName'].OutputValue" --output text --profile hackathon-cf --region us-east-2)
uv run python scripts/seed_shipments.py --update-display
uv run python scripts/backfill_event_labels.py
uv run python scripts/publish_web.py --profile hackathon-cf --region us-east-2
```

## Comprobaciones API (post-deploy)

- `/shipments`: 22 activos; `order.order_id` + `delivery_address.city` presentes.
- `/events`: 18 eventos; Minto `place` + `magnitude` 5.2, `link_count` 9.
- Backfill: 18 META actualizados.

## Recorrido UI (agente, <3 min)

1. KPIs cargan con chip **API en línea · Regla v1.0**.
2. Pestaña **Eventos** → filtro **Con impacto** → Minto 9 órdenes, Adak 4.
3. Tabla **Órdenes afectadas** con destino y motivo.
4. Pestaña **Órdenes** → columna **Afectada por** con chips legibles (cruce inverso).
5. **Ver resumen** → modal `<dialog>` con limitaciones y traza Bedrock (caché).

## Capturas

- `docs/img/docs-img-events-tab.png`
- `docs/img/docs-img-orders-tab.png`
- `docs/img/docs-img-summary-modal.png`

## Decisión URL Amplify

Se mantiene `https://demo.d1imdkeaxdmk0q.amplifyapp.com` (rama `demo`). Dominio custom fuera de alcance; título/favicon/OG en `web/index.html`.
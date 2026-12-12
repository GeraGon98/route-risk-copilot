# Phase 4 evidence (UI + Amplify, 2026-12-12)

## CI / local (este turno)

| Check | Resultado |
| --- | --- |
| `uv run ruff check .` | pass |
| `uv run pytest` | **31** passed (+3 regresión listado Minto) |
| `uv run python scripts/verify_lambda_bundle.py` | pass |
| `node --check web/app.js` | pass |
| `npm run build` / `npm run synth` | pass (añade `AWS::Amplify::App`, rama `demo`, outputs `WebUrl`; **no** reemplaza tabla ni Lambda en plantilla) |

## API en vivo (sin redeploy Fase 4 aún)

- `GET …/health` → `rule_version v1.0` (2026-12-12 UTC).
- `GET …/events` con evento Minto ya en tabla → **500** en Lambda desplegada (bug `__dict__` en slots); corregido en repo con `asdict` — requiere `npm run deploy` del asset Lambda.
- `POST …/demo/ingest` fixture ×2 → `events_duplicate=1`, `links_created=0` (OK).
- CORS en API desplegada hoy: **sin** `OPTIONS` útil hasta `cdk deploy` con origen Amplify.
- Sesión CLI `hackathon-cf` expirada en agente → **no** se ejecutó `cdk deploy` ni `publish_web.py` en este turno.

## Qué falta para L4 (validación usuario)

1. `aws login` con perfil `hackathon-cf`.
2. `cd infrastructure` → `npx cdk diff RouteRiskCopilot` (confirmar solo Amplify + CORS + asset Lambda).
3. `npm run deploy`.
4. `uv run python scripts/publish_web.py` → anotar **WebUrl** real.
5. Navegador: demo **dos veces** (<3 min c/u): ingesta → 9 enlaces → USGS → revisada → recarga persiste → 2.ª ingesta = duplicado.
6. Opcional local: `CORS_ALLOW_ORIGIN=http://127.0.0.1:8080` al deploy + servidor estático.

## Decisión P0 → P1

**Propuesta:** cerrar **P0 funcional** tras L4; iniciar **P1 Bedrock** solo si la demo en Amplify es estable dos corridas seguidas.

## Tiempos demo (rellenar tras ensayo)

| Corrida | Inicio | Fin | Notas |
| --- | --- | --- | --- |
| 1 | | | |
| 2 | | | |
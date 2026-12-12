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

## L4 navegador (validación usuario, 2026-12-12)

- Deploy + `publish_web.py`; demo en **WebUrl** Amplify.
- Guion §4: embarques → ingesta fixture → 9 enlaces Minto → fuente USGS → revisada → recarga; 2.ª ingesta duplicado.

## Decisión P0 → P1

**Decisión:** P0 funcional cerrado; seguir a **P1 Bedrock** (ver `PLAN.md`).

## Tiempos demo (§4, &lt;3 min)

| Corrida | Duración | Notas |
| --- | --- | --- |
| 1 | **1:13** | Manual, flujo completo |
| 2 | **0:36** | Segunda corrida con pasos ya automatizados / más rápida |
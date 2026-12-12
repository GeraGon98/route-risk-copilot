# Fase 7.5 — Evidencia (2026-12-12)

## Alcance

- DynamoDB: `RESOLUTION_SUGGEST#v1.0` (+ reserva), `DECISION#<shipment_id>`, fingerprint en caché, `get_event_detail` con `resolutions` / `decisions`, `reconcile` borra decisiones huérfanas.
- Bedrock: módulo `app/resolution/` (lista blanca, validación cobertura exacta, cuota compartida, tope 10 órdenes).
- API: `POST .../resolutions/suggest`, `POST .../decisions`, `POST .../review` con `409 pending_decisions` y `acknowledge_pending_as_no_action`.
- UI: modal resolución, columnas Sugerencia/Decisión, `review.js` compartido.
- Bundle: purge `__pycache__` / `*.pyc`, `PYTHONDONTWRITEBYTECODE=1`.

## Comandos / resultados locales

| Comprobación | Resultado |
|---|---|
| `uv run ruff check` | OK |
| `uv run pytest` | 57 passed |
| `build_lambda_bundle` + `verify_lambda_bundle` | OK |

## Deploy

| Recurso | Valor |
|---|---|
| API | https://3anz6qm6x9.execute-api.us-east-2.amazonaws.com |
| Web | https://demo.d1imdkeaxdmk0q.amplifyapp.com |
| CDK deploy | 2026-12-12 (rutas suggest/decisions, `BEDROCK_RESOLUTION_MAX_TOKENS=1800`) |
| `publish_web.py` | Job Amplify #10 SUCCEED |

## Prueba en vivo (Minto `usgs#aka2026yltogv`)

- `GET /events/{id}`: 2 enlaces, `resolutions: null`, `decisions: []`.
- Primer deploy: `POST /events/{id}/resolutions/suggest` devolvía **502 `resolution_failed`**. Causa (logs + `scripts/probe_resolution.py`): el prompt no fijaba el esquema y Nova Micro omitía `confidence` / `limitations` o devolvía JSON mal formado.
- Corrección (prompt `v2`): salida forzada con tool use de Converse (`toolChoice` → `submit_resolutions` con JSON Schema), normalización tolerante y se retiró `expedite_monitoring` del enum. Prueba local: 5/5 respuestas válidas.

### Reykjanes `usgs#us7000u5uz` (tras la corrección, Amplify job #11)

| Paso | Resultado |
|---|---|
| suggest #1 | `cache_hit=false`, 3 sugerencias, 1407/488 tokens, 2154 ms |
| suggest #2 | `cache_hit=true` |
| Acciones | SHP-1038 `alternate_route` (alta), SHP-1039 `no_action` (media), SHP-1040 `alternate_route` (alta) |
| decisión con `expedite_monitoring` | 400 |

## Métricas (objetivo §5)

Tras un suggest exitoso, logs JSON `event=resolution_suggest` incluyen `input_tokens`, `output_tokens`, `latency_ms`, `cache_hit`, `truncated`.
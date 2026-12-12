# Fase 6 — evidencia L6 (ingesta automática)

## Automatizado (local/CI)

| Comando | Resultado |
|---|---|
| `uv run pytest tests/test_phase6_workers.py` | 6 passed |
| `uv run pytest` | 43 passed |
| `uv run python scripts/build_lambda_bundle.py` + `verify_lambda_bundle.py` | handlers `ingest` + `match` OK |

## AWS (2026-12-12, `us-east-2`, perfil `hackathon-cf`)

| Pieza | Valor |
|---|---|
| API | `https://3anz6qm6x9.execute-api.us-east-2.amazonaws.com` |
| Cola match | output `MatchQueueUrl` del stack |
| DLQ | output `MatchDlqUrl` |
| Schedule | grupo `route-risk-ingest`, nombre `route-risk-ingest-poll`, `rate(30 minutes)` |
| Log productor | `RouteRiskCopilot-IngestProducerLogs3BC54EE7-WVZExV0WZCwY` |
| Log consumidor | `RouteRiskCopilot-MatchConsumerLogsE4B298C0-naDC9pSsRI3J` |
| Alarma | `RouteRisk-MatchDlq-Visible` (≥1 mensaje en DLQ) |

### Tick real (productor)

```powershell
aws lambda invoke --function-name RouteRiskCopilot-IngestProducer4D420D67-1zHgvo9RETYh `
  --payload '{}' --cli-binary-format raw-in-base64-out out.json --profile hackathon-cf --region us-east-2
```

Respuesta observada: `published=10`, `skipped_existing_meta=3`, `send_failures=0` (feed USGS 4.5+ / 24 h).

### Aislamiento DLQ

1. Mensaje inválido a la **cola de origen** (no a la DLQ):

```powershell
$q = "<MatchQueueUrl>"
aws sqs send-message --queue-url $q --message-body "phase6-invalid-payload" `
  --message-attributes "testId={StringValue=phase6-isolation,DataType=String}" `
  --profile hackathon-cf --region us-east-2
```

2. Consumidor registra `match_record_failed` / `message body is not JSON`.
3. Tras 5 recepciones → mensaje en DLQ (`Body`: `phase6-invalid-payload`). Métrica DLQ visible = 1.
4. Mensaje DLQ **borrado** tras validación (limpieza); alarma/metrica volvieron a 0. Evidencia = logs + pasos anteriores.

### P0 / P1 tras despliegue

- `GET /health` → `ok`
- `POST /demo/ingest` fixture → `events_duplicate=1` (Minto ya persistido)
- `POST /demo/ingest` con `ingest-bogus.json` → `400` `invalid_mode` (en PowerShell usar `--data-binary`, no `-d '{"…"}'`)
- `POST /events/usgs%23aka2026yltogv/summary` → `cache_hit=true`

## Límite operativo

- Hasta `MAX_SCHEDULED_EVENTS=20` publicaciones por tick; feed solapado 24 h (no histórico completo).
- Visibilidad cola 180 s (≥6× timeout consumidor 30 s).

## L6 validado (usuario 2026-12-12)

- Tick productor + aislamiento DLQ (mensaje veneno purgado después).
- P0/P1 en API tras deploy (tabla arriba).
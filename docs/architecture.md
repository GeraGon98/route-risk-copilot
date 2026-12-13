# Arquitectura — RouteRisk Copilot

Estado: **Fase 8** (P0–P3, Bedrock resumen + resolución 7.5, dashboard operaciones). Evidencia por fase en `docs/phase*-evidence.md`; entrega en `phase8-delivery.md`.

## Diagrama

```mermaid
flowchart LR
  user[Operador / demo] --> amplify[Amplify Hosting]
  amplify --> apigw[API Gateway HTTP API]
  apigw --> apiLambda[Lambda API]
  sched[EventBridge Scheduler<br/>rate 30m] --> prodLambda[Lambda productor]
  prodLambda --> usgsFeed[USGS feed 4.5+ / 24h]
  prodLambda --> sqs[SQS MatchQueue]
  sqs --> matchLambda[Lambda consumidor<br/>match + persist]
  sqs --> dlq[DLQ + alarma CW]
  apiLambda --> ddb[(DynamoDB)]
  matchLambda --> ddb
  apiLambda --> bedrock[Amazon Bedrock<br/>Nova Micro]
  bedrock --> apiLambda
  apiLambda --> usgsLive[USGS query<br/>modo live API]
  logs[CloudWatch Logs<br/>+ dashboard RouteRisk-Operations] --> apiLambda
  logs --> prodLambda
  logs --> matchLambda
```

## Componentes

| Pieza | Rol |
| --- | --- |
| **Amplify Hosting** | Sirve `web/` (HTML/CSS/JS) con HTTPS. Despliegue manual vía ZIP (`scripts/publish_web.py`), sin autobuild. |
| **API Gateway** | Salud, embarques, eventos, ingesta demo, resumen IA, sugerencias/decisiones de resolución, revisión. CORS al origen Amplify (+ `CORS_ALLOW_ORIGIN` local). Throttle 5 rps / burst 10. |
| **Lambda API** | Ingesta síncrona (fixture/live), matching v1, lecturas, Bedrock (resumen + sugerencias), persistencia de decisiones humanas. |
| **Lambda productor / consumidor** | Poll USGS programado → SQS → rematch asíncrono y persistencia de enlaces. |
| **DynamoDB** | Embarques sintéticos, eventos, enlaces `LINK#`, caché `SUMMARY#` / `RESOLUTION_SUGGEST#`, `DECISION#`, cuota diaria Bedrock, TTL ~30 días. GSI1 eventos por `observed_at`. |
| **CloudWatch** | Logs JSON; consulta guardada `RouteRiskIngestMetrics`; dashboard `RouteRisk-Operations`. |

## Flujo demo (Minto)

1. UI lista embarques activos cargados con `seed_shipments.py` (~150 sintéticos).
2. **Ingerir alerta** → `POST /demo/ingest` con `{"mode":"fixture"}` (GeoJSON grabado de Minto, AK).
3. Matching v1 crea enlaces según radio + ventana ETA (con semilla actual ~**4** enlaces; antes ~9 con dataset anterior).
4. Detalle: distancia, `match_reason`, `rule_version`, enlace USGS; **Resumen IA** y **Resolver** (sugerencias Bedrock; operador guarda decisión).
5. **Marcar revisada** → `POST /events/{id}/review` (puede exigir decisiones según estado).

## Decisiones

| ID | Decisión |
| --- | --- |
| D3 | Frontend en **Amplify Hosting**, no S3/CloudFront sueltos. |
| D1 | Fuente USGS pública; fixture grabado para demo repetible. |
| P1 | Bedrock solo para resumen y sugerencias; matching siempre regla v1. |
| 7.5 | Decisiones humanas en DynamoDB; la IA no ejecuta acciones de carrier. |

## Costo estimado (demo hackathon, us-east-2)

Orden de magnitud mensual con uso ligero. Bedrock es pay-per-use con tope **40 invocaciones/día** en app (`BEDROCK_DAILY_INVOCATION_LIMIT`). Revisa facturación en AWS Settings.

| Servicio | Supuesto | Estimación |
| --- | --- | --- |
| Amplify Hosting | ~1 GB + pocas visitas | ~$0–2 |
| API Gateway HTTP | ~500 solicitudes/mes | ~$0.01 |
| Lambda | 256 MB, <1 s, ~500 invocaciones | ~$0.01 |
| DynamoDB on-demand | KB de datos | ~$0–1 |
| CloudWatch Logs | <100 MB, retención 7 días | ~$0–1 |
| Bedrock Nova Micro | dentro del cap diario | variable, bajo en demo |
| **Total demo** | | **~$1–5/mes** (+ Bedrock según uso) |

URLs y métricas del despliegue vigente: [`README.md`](../README.md) y [`phase8-delivery.md`](phase8-delivery.md). Los `phase*-evidence.md` anteriores conservan snapshots de despliegues previos (p. ej. URLs Amplify/API distintas tras destroy/redeploy).
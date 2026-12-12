# Arquitectura P0 — RouteRisk Copilot

Estado: **Fase 6** (ingesta programada + SQS). P0/P1 HTTP y Bedrock sin cambios de contrato.

## Diagrama

```mermaid
flowchart LR
  user[Operador / demo] --> amplify[Amplify Hosting]
  amplify --> apigw[API Gateway HTTP API]
  apigw --> apiLambda[Lambda API<br/>ingesta síncrona]
  sched[EventBridge Scheduler<br/>rate 30m] --> prodLambda[Lambda productor]
  prodLambda --> usgsFeed[USGS feed 4.5+ / 24h]
  prodLambda --> sqs[SQS MatchQueue]
  sqs --> matchLambda[Lambda consumidor<br/>match + persist]
  sqs --> dlq[DLQ + alarma CW]
  apiLambda --> ddb[(DynamoDB)]
  matchLambda --> ddb
  apiLambda --> usgsLive[USGS query<br/>modo live API]
```

## Componentes

| Pieza | Rol |
| --- | --- |
| **Amplify Hosting** | Sirve `web/` (HTML/CSS/JS) con HTTPS. Despliegue manual vía ZIP (`scripts/publish_web.py`), sin autobuild. |
| **API Gateway** | Rutas REST-like: salud, embarques, eventos, ingesta demo, revisión. CORS limitado al origen Amplify (+ origen local opcional `CORS_ALLOW_ORIGIN`). Throttle 5 rps / burst 10. |
| **Lambda** | Orquesta ingesta (fixture o live), matching v1 determinista, lecturas y `mark_reviewed`. |
| **DynamoDB** | Embarques sintéticos, metadatos de evento, enlaces `LINK#`, TTL 30 días. GSI1 lista eventos por `observed_at`. |
| **CloudWatch Logs** | JSON estructurado; consulta guardada `RouteRiskIngestMetrics`. |

## Flujo demo (Minto)

1. UI lista embarques activos (`in_transit` / `scheduled`) cargados con `seed_shipments.py` (demo sintética ~150).
2. **Ingerir alerta** → `POST /demo/ingest` con `fixture` (GeoJSON grabado de Minto, AK).
3. Matching v1 crea **9 enlaces** a embarques dentro del radio según severidad y ventana ETA.
4. Detalle muestra distancia, motivo (`ORIGIN_IN_RADIUS`, etc.), `rule_version` y enlace USGS.
5. **Marcar revisada** → `POST /events/{id}/review` (idempotente visualmente si ya estaba revisada).

## Decisiones

| ID | Decisión |
| --- | --- |
| D3 | Frontend en **Amplify Hosting**, no S3/CloudFront sueltos. |
| D1 | Fuente USGS pública; fixture grabado para demo repetible. |
| P0/P1 | **P1 (Bedrock)** se difiere hasta que L4 esté validado en navegador con esta UI. |

## Costo estimado (demo hackathon, us-east-2)

Orden de magnitud mensual con uso ligero (decenas de demos/día, sin tráfico masivo). **No es costo cero** en plan de pago; revisa facturación en AWS Settings.

| Servicio | Supuesto | Estimación |
| --- | --- | --- |
| Amplify Hosting | ~1 GB almacenado + pocas visitas | ~$0–2 |
| API Gateway HTTP | ~500 solicitudes/mes | ~$0.01 |
| Lambda | 256 MB, <1 s, ~500 invocaciones | ~$0.01 |
| DynamoDB on-demand | KB de datos, pocas RCU/WCU | ~$0–1 |
| CloudWatch Logs | <100 MB, retención 7 días | ~$0–1 |
| **Total demo** | | **~$1–5/mes** |

Escala lineal con ingesta `live` frecuente y logs verbosos.
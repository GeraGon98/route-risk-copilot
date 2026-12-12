# Fase 5 — evidencia P1 (Bedrock)

## D4 cerrado (2026-12-12)

| Campo | Valor |
|---|---|
| Región runtime | `us-east-2` (perfil `hackathon-cf`) |
| Modelo | Perfil de inferencia `us.amazon.nova-micro-v1:0` (Nova Micro) |
| Invocación mínima | `scripts/bedrock-d4-probe.json` + `aws bedrock-runtime converse` — latencia ~512 ms, 162 tokens |
| Nota | On-demand directo `amazon.nova-micro-v1:0` no aplica; usar el perfil US. El perfil puede enrutar a foundation models en `us-east-1`/`us-west-2`; IAM Lambda incluye esos ARNs. |

## Coste estimado (una invocación Minto)

Invocación real (2026-12-12): `input_tokens=784`, `output_tokens=423`, latencia ~1.7 s.

Tarifas públicas Nova Micro (on-demand, referencia [Bedrock pricing](https://aws.amazon.com/bedrock/pricing/)): orden de **$0.035 / 1M tokens entrada** y **$0.14 / 1M tokens salida**.

Estimación: ≈ **$0.00009 USD** por resumen (sin contar caché). Tope diario Lambda: `BEDROCK_DAILY_INVOCATION_LIMIT=40` (cuota en DynamoDB `CONFIG` / `BEDROCK#<fecha>`).

## Pruebas automatizadas

| Comando | Resultado |
|---|---|
| `uv run pytest tests/test_phase5_summary.py` | 6 passed |
| `uv run python scripts/build_lambda_bundle.py` + `verify_lambda_bundle.py` | pydantic ARM64 en bundle |

## Prueba en vivo (L5)

API: `https://3anz6qm6x9.execute-api.us-east-2.amazonaws.com`

```text
POST /events/usgs%23aka2026yltogv/summary  → cache_hit=false, resumen válido
POST (repetido)                            → cache_hit=true, mismos tokens/latencia
```

CloudWatch (`event=summary` / `summary_failed`): log group `RouteRiskCopilot-ApiLogs3D05D88B-1u6spBbyC89W`.

UI: `https://demo.d1imdkeaxdmk0q.amplifyapp.com` — botón **Generar resumen**, badge **Generado por IA**, limitaciones visibles.

## Guion demo (P0 + P1)

1. Embarques activos (sintéticos).
2. **Ingerir alerta (grabada)** → Minto, 9 enlaces, enlace USGS.
3. **Generar resumen** → primera vez invoca Bedrock; segunda vez / recarga usa caché.
4. **Marcar revisada** — P0 sigue operativo si P1 falla.
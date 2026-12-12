# Fase 7 — Evidencia (2026-12-12)

## Alcance entregado

- **CloudWatch:** dashboard privado `RouteRisk-Operations` (constructo `OperationsDashboard`) — ventana inicial 8 h.
- **CI:** `npm run build` + `cdk synth --strict` (cuenta ficticia, `us-east-2`) tras el bundle; `node --check` en cada `web/js/*.js`; job **gitleaks** aparte (v8.24.2 + SHA-256 fijado, historial completo, `--redact`).
- **UI (opcional):** panel **Mapa del evento** (`<details>`, cerrado por defecto) en detalle de Eventos; `event-map.js` + `event-map.css`.

## Comandos locales (agente)

```powershell
uv run pytest
uv run python scripts/build_lambda_bundle.py
cd infrastructure
$env:CDK_DEFAULT_ACCOUNT = "123456789012"
$env:CDK_DEFAULT_REGION = "us-east-2"
npm ci; npm run build; npm run synth -- --strict
cd ..
Get-ChildItem web/js/*.js | ForEach-Object { node --check $_.FullName }
```

**Gitleaks antes de push** (mismo pin que CI):

```bash
GITLEAKS_VERSION=8.24.2
GITLEAKS_SHA256=fa0500f6b7e41d28791ebc680f5dd9899cd42b58629218a5f041efa899151a8e
curl -fsSL "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" -o gitleaks.tar.gz
echo "${GITLEAKS_SHA256}  gitleaks.tar.gz" | sha256sum -c -
tar -xzf gitleaks.tar.gz gitleaks && chmod +x gitleaks
./gitleaks detect --source . --redact --verbose
```

## Resultados locales

| Comprobación | Resultado |
|---|---|
| Pytest | 50 passed |
| CDK synth `--strict` | OK; único recurso nuevo esperado: `AWS::CloudWatch::Dashboard` + output `OperationsDashboardName` |
| JS `node --check` | 9 módulos (incl. `event-map.js`) |

## Pendiente en AWS (tú)

1. Confirmar Región **us-east-2** en AWS Settings.
2. `cd infrastructure && npm run deploy` → `cdk diff` debe mostrar solo dashboard/output.
3. Consola **CloudWatch → Dashboards → RouteRisk-Operations** tras un tick del Scheduler o una ingesta demo.
4. Si publicas el mapa: `uv run python scripts/publish_web.py --profile … --region us-east-2`.
5. **CI en GitHub:** enlace al run verde tras push a `main` (jobs `test` + `gitleaks`).

## Recorrido demo (sin credenciales)

Misma base que Fase 6.5 más: Eventos → Minto → desplegar **Mapa del evento** → orden con menor distancia y motivo → **Resumen IA**. Captura sugerida para vídeo: mapa con etiqueta «Ruta ilustrativa · datos sintéticos».

## Widgets (referencia)

| Fila | Contenido |
|---|---|
| Estado | Alarma DLQ, profundidad/antigüedad MatchQueue, DLQ visible, errores Lambda, HTTP 5xx |
| Ingesta API | Totales por `mode`; p50 `ingest_ms` / `matching_ms` |
| Scheduler | `ingest_poll`; `match_record` / `match_record_failed` |
| Bedrock | Resúmenes por `cache_hit`; p50 latencia/tokens sin caché |
import { api } from "./api.js";
import { escapeHtml, eventTitle, reasonLong } from "./format.js";
import { state, notify } from "./store.js";
import { markOpener } from "./ui.js";

/** @type {HTMLDialogElement | null} */
let dialog = null;
let bodyEl = /** @type {HTMLElement | null} */ (null);
let traceEl = /** @type {HTMLElement | null} */ (null);
/** @type {string | null} */
let openEventId = null;

export function initSummaryModal() {
  dialog = /** @type {HTMLDialogElement} */ (document.getElementById("summary-dialog"));
  bodyEl = document.getElementById("summary-dialog-body");
  traceEl = document.getElementById("summary-dialog-trace");
  const closeBtn = document.getElementById("summary-close");
  closeBtn?.addEventListener("click", () => dialog?.close());
}

/**
 * @param {object} ev
 * @param {object} detail
 * @param {HTMLElement} openerBtn
 */
export async function openSummaryModal(ev, detail, openerBtn) {
  if (!dialog || !bodyEl) return;
  openEventId = ev.event_id;
  dialog.dataset.opener = markOpener(openerBtn);
  bodyEl.innerHTML =
    '<div class="skeleton skeleton-tall"></div><p class="muted">Generando con Amazon Bedrock…</p>';
  traceEl && (traceEl.textContent = "");
  dialog.showModal();

  const cached = detail.summary;
  if (cached?.status === "complete" && !cached.stale && cached.event_context) {
    renderSummary(cached, true);
    return;
  }
  if (!(detail.links || []).length) {
    bodyEl.innerHTML = "<p>No hay evidencia que resumir.</p>";
    return;
  }
  try {
    const result = await api(`/events/${encodeURIComponent(ev.event_id)}/summary`, {
      method: "POST",
      body: "{}",
    });
    if (openEventId !== ev.event_id) return;
    const merged = { ...detail, summary: result.summary };
    state.eventDetails.set(ev.event_id, merged);
    renderSummary(result.summary, result.cache_hit);
    notify();
  } catch (err) {
    if (openEventId !== ev.event_id) return;
    // @ts-expect-error loose
    const status = err?.status;
    // @ts-expect-error loose
    const body = err?.body || {};
    let msg =
      "No se pudo generar un resumen válido. La evidencia por regla sigue disponible.";
    if (status === 429) msg = "Límite diario de resúmenes alcanzado.";
    else if (status === 409)
      msg = "Otro proceso genera el resumen; reintenta en unos segundos.";
    else if (status === 502)
      msg = "Salida del modelo no válida; usa la tabla de órdenes afectadas.";
    bodyEl.innerHTML = `<p class="summary-error">${escapeHtml(msg)}</p>
    <div class="limitations-box"><strong>Limitaciones</strong>
    <ul><li>Datos sintéticos; sin verificación en campo.</li>
    <li>El resumen no sustituye la evidencia calculada por regla.</li></ul></div>`;
  }
}

/** @param {object} row */
function evidenceLabel(row) {
  const orderId = row.order_id;
  const sid = row.shipment_id;
  if (orderId && orderId !== sid) {
    return `${orderId} · ${sid}`;
  }
  return orderId || sid || "—";
}

/** @param {object} summary @param {boolean} cacheHit */
function renderSummary(summary, cacheHit) {
  if (!bodyEl || !traceEl) return;
  const ev = state.events.find((e) => e.event_id === openEventId);
  const title = ev ? eventTitle(ev) : "";
  const evidence = (summary.evidence || [])
    .map((row) => {
      const dist =
        row.distance_km != null ? ` · ${Number(row.distance_km).toFixed(1)} km` : "";
      const motive = row.match_reason ? ` · ${reasonLong(row.match_reason)}` : "";
      const label = evidenceLabel(row);
      return `<li><button type="button" class="linkish" data-shipment="${escapeHtml(row.shipment_id)}">${escapeHtml(label)}</button>${escapeHtml(dist + motive)}: ${escapeHtml(row.reason)}</li>`;
    })
    .join("");
  const steps = (summary.recommended_review || [])
    .map((step) => {
      const text = String(step).replace(/^\s*\d+[\).\]]\s*/, "");
      return `<li>${escapeHtml(text)}</li>`;
    })
    .join("");
  const limits = (summary.limitations || [])
    .map((l) => `<li>${escapeHtml(l)}</li>`)
    .join("");
  const contextHtml = summary.event_context
    ? `<section class="event-context-box" aria-label="Contexto del evento">
    <h3 class="subhead">Sobre el evento</h3>
    <p>${escapeHtml(summary.event_context)}</p></section>`
    : "";
  bodyEl.innerHTML = `
    <header class="modal-head"><h2>${escapeHtml(title)}</h2>
    <span class="badge badge-ai">Generado por IA</span></header>
    ${contextHtml}
    <h3 class="subhead">Impacto en órdenes</h3>
    <p class="summary-text">${escapeHtml(summary.summary || "")}</p>
    <h3 class="subhead">Órdenes afectadas citadas (${(summary.evidence || []).length})</h3>
    <ul class="plain-list evidence-list">${evidence}</ul>
    <h3 class="subhead">Pasos de revisión</h3><ol class="plain-list">${steps}</ol>
    <div class="limitations-box" role="note"><strong>Limitaciones</strong>
    <ul>${limits || "<li>Revisar siempre con la tabla de impacto por regla.</li>"}</ul></div>`;
  bodyEl.querySelectorAll("[data-shipment]").forEach((btn) => {
    btn.addEventListener("click", () => {
      dialog?.close();
      const sid = btn.getAttribute("data-shipment");
      if (sid) document.dispatchEvent(new CustomEvent("rr:open-order", { detail: { shipmentId: sid } }));
    });
  });
  traceEl.textContent = `Modelo: ${summary.model_id || "—"} · Latencia: ${summary.latency_ms ?? "—"} ms · Tokens in/out: ${summary.input_tokens ?? "—"}/${summary.output_tokens ?? "—"} · ${cacheHit ? "desde caché" : "nueva invocación"}`;
}

export function summaryButtonLabel(detail) {
  const s = detail?.summary;
  if (s?.status === "complete" && s.stale) return "Regenerar resumen";
  return s?.status === "complete" ? "Ver resumen" : "Resumen IA";
}
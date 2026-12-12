import { api } from "./api.js";
import {
  actionLabel,
  destLine as shipDest,
  escapeHtml,
  eventTitle,
  formatEtaUtc,
  reasonLong,
  statusLabel as stLabel,
} from "./format.js";
import { state, notify } from "./store.js";
import { markOpener, toast } from "./ui.js";

/** @type {HTMLDialogElement | null} */
let dialog = null;
let bodyEl = /** @type {HTMLElement | null} */ (null);
let traceEl = /** @type {HTMLElement | null} */ (null);
/** @type {{ eventId: string, shipmentId: string } | null} */
let current = null;

const ACTIONS = ["delay_shipment", "alternate_route", "safe_stop", "contact_customer", "no_action"];

const CONFIDENCE_LABELS = { low: "Baja", medium: "Media", high: "Alta" };

export function initResolutionModal() {
  dialog = /** @type {HTMLDialogElement} */ (document.getElementById("resolution-dialog"));
  bodyEl = document.getElementById("resolution-dialog-body");
  traceEl = document.getElementById("resolution-dialog-trace");
  document.getElementById("resolution-close")?.addEventListener("click", () => dialog?.close());
  dialog?.addEventListener("close", () => {
    current = null;
  });
}

async function ensureDetail(eventId) {
  const cached = state.eventDetails.get(eventId);
  if (cached) return cached;
  const data = await api(`/events/${encodeURIComponent(eventId)}`);
  state.eventDetails.set(eventId, data);
  return data;
}

/**
 * Open the resolution modal for one order affected by one event.
 * @param {{ eventId: string, shipmentId: string, opener?: HTMLElement }} args
 */
export async function openResolutionModal({ eventId, shipmentId, opener }) {
  if (!dialog || !bodyEl) return;
  current = { eventId, shipmentId };
  if (opener) dialog.dataset.opener = markOpener(opener);
  bodyEl.innerHTML =
    '<div class="skeleton skeleton-tall"></div><p class="muted">Generando sugerencia con Amazon Bedrock…</p>';
  if (traceEl) traceEl.textContent = "";
  dialog.showModal();

  let detail;
  try {
    detail = await ensureDetail(eventId);
  } catch {
    bodyEl.innerHTML = '<p class="summary-error">No se pudo cargar el evento.</p>';
    return;
  }
  const link = (detail.links || []).find((l) => l.shipment_id === shipmentId);
  if (!link) {
    bodyEl.innerHTML = '<p class="summary-error">Esta orden ya no está enlazada al evento.</p>';
    return;
  }

  const cached = detail.resolutions;
  if (cached?.suggestions?.length && !cached.stale) {
    render(detail, link, findSuggestion(cached, shipmentId), cached, true, null);
    return;
  }

  try {
    const result = await api(`/events/${encodeURIComponent(eventId)}/resolutions/suggest`, {
      method: "POST",
      body: "{}",
    });
    if (!isCurrent(eventId, shipmentId)) return;
    const resolutions = { ...result.resolutions, status: "complete", stale: false };
    const merged = { ...detail, resolutions };
    state.eventDetails.set(eventId, merged);
    notify();
    const suggestion = findSuggestion(resolutions, shipmentId);
    const note = suggestion ? null : "La sugerencia cubre solo las 10 órdenes más cercanas al evento.";
    render(merged, link, suggestion, resolutions, result.cache_hit, note);
  } catch (err) {
    if (!isCurrent(eventId, shipmentId)) return;
    // @ts-expect-error loose
    const status = err?.status;
    let note = "No se pudo generar una sugerencia válida. Puedes decidir manualmente.";
    if (status === 429) note = "Límite diario de Bedrock alcanzado. Puedes decidir manualmente.";
    else if (status === 409) note = "Otra solicitud está generando la sugerencia; reintenta en unos segundos.";
    render(detail, link, undefined, null, false, note);
  }
}

function isCurrent(eventId, shipmentId) {
  return current?.eventId === eventId && current?.shipmentId === shipmentId;
}

function findSuggestion(resolutions, shipmentId) {
  return (resolutions?.suggestions || []).find((s) => s.shipment_id === shipmentId);
}

/**
 * @param {object} detail
 * @param {object} link
 * @param {object | undefined} suggestion
 * @param {object | null} resolutions
 * @param {boolean} cacheHit
 * @param {string | null} note
 */
function render(detail, link, suggestion, resolutions, cacheHit, note) {
  if (!bodyEl || !traceEl) return;
  const ev = state.events.find((e) => e.event_id === detail.event?.event_id) || detail.event;
  const ship = state.shipments.find((s) => s.shipment_id === link.shipment_id);
  const orderId = ship?.order?.order_id || link.shipment_id;
  const decision = (detail.decisions || []).find((d) => d.shipment_id === link.shipment_id);
  const selected = decision?.chosen_action || suggestion?.recommended_action || "no_action";
  const opts = ACTIONS.map((a) => {
    const tag = suggestion?.recommended_action === a ? " (sugerida)" : "";
    return `<option value="${a}" ${a === selected ? "selected" : ""}>${escapeHtml(actionLabel(a) + tag)}</option>`;
  }).join("");
  const alts = (suggestion?.alternatives_brief || []).map((a) => `<li>${escapeHtml(a)}</li>`).join("");

  const suggestionHtml = suggestion
    ? `<div class="suggestion-box">
        <div class="suggestion-head">
          <span class="muted tiny">Acción sugerida</span>
          <span class="chip chip-ai">${escapeHtml(actionLabel(suggestion.recommended_action))}</span>
          <span class="muted tiny">Confianza: ${escapeHtml(CONFIDENCE_LABELS[suggestion.confidence] || suggestion.confidence || "—")}</span>
        </div>
        <h4>Situación</h4><p>${escapeHtml(suggestion.situation || "")}</p>
        <h4>Por qué esta acción</h4><p>${escapeHtml(suggestion.rationale || "")}</p>
        ${alts ? `<h4>Alternativas descartadas</h4><ul class="plain-list">${alts}</ul>` : ""}
      </div>`
    : "";

  const decisionHtml = decision
    ? `<p class="alert alert-neutral">Decisión actual: <strong>${escapeHtml(
        decision.status === "auto_no_action" ? "Sin acción (auto)" : actionLabel(decision.chosen_action),
      )}</strong>${decision.operator_note ? ` · ${escapeHtml(decision.operator_note)}` : ""}</p>`
    : "";

  bodyEl.innerHTML = `
    <header class="modal-head"><h2>Resolver ${escapeHtml(orderId)}</h2>
    <span class="badge badge-ai">Sugerencia IA · no ejecuta cambios reales</span></header>
    <p class="muted">${escapeHtml(ship?.customer_name || "—")} · ${escapeHtml(ev ? eventTitle(ev) : "")}</p>
    <div class="chip-row">
      <span class="chip chip-muted">${Number(link.distance_km).toFixed(1)} km</span>
      <span class="chip chip-muted">${escapeHtml(reasonLong(link.match_reason))}</span>
    </div>
    <p class="muted tiny">ETA ${ship ? escapeHtml(formatEtaUtc(ship.eta)) : "—"} · ${ship ? escapeHtml(stLabel(ship.status)) : "—"} · ${escapeHtml(ship ? shipDest(ship) : "—")}</p>
    <p class="muted tiny">Calculado por regla v1.0 · Datos sintéticos</p>
    ${note ? `<p class="summary-error">${escapeHtml(note)}</p>` : ""}
    ${suggestionHtml}
    ${decisionHtml}
    <form class="resolution-form" onsubmit="return false">
      <label class="field">
        <span class="field-label">Acción</span>
        <select class="field-control" id="resolution-action">${opts}</select>
      </label>
      <label class="field">
        <span class="field-label">Nota (opcional)</span>
        <textarea class="field-control" id="resolution-note" rows="2" maxlength="500" placeholder="Contexto para el equipo…">${escapeHtml(decision?.operator_note || "")}</textarea>
      </label>
      <div class="card-actions">
        ${suggestion ? '<button type="button" class="btn secondary" id="resolution-accept">Aceptar sugerencia</button>' : ""}
        <button type="button" class="btn primary" id="resolution-save">Guardar decisión</button>
      </div>
    </form>`;

  const noteValue = () => {
    const el = document.getElementById("resolution-note");
    return el instanceof HTMLTextAreaElement ? el.value.trim() : "";
  };
  document.getElementById("resolution-accept")?.addEventListener("click", () => {
    if (suggestion) saveDecision(link.shipment_id, suggestion.recommended_action, noteValue());
  });
  document.getElementById("resolution-save")?.addEventListener("click", () => {
    const sel = document.getElementById("resolution-action");
    if (sel instanceof HTMLSelectElement) saveDecision(link.shipment_id, sel.value, noteValue());
  });

  traceEl.textContent = resolutions
    ? `Modelo: ${resolutions.model_id || "—"} · Latencia: ${resolutions.latency_ms ?? "—"} ms · Tokens in/out: ${resolutions.input_tokens ?? "—"}/${resolutions.output_tokens ?? "—"} · ${cacheHit ? "desde caché" : "nueva invocación"}`
    : "";
}

async function saveDecision(shipmentId, action, note) {
  if (!current) return;
  const { eventId } = current;
  try {
    await api(`/events/${encodeURIComponent(eventId)}/decisions`, {
      method: "POST",
      body: JSON.stringify({ shipment_id: shipmentId, chosen_action: action, note: note || undefined }),
    });
    const refreshed = await api(`/events/${encodeURIComponent(eventId)}`);
    state.eventDetails.set(eventId, refreshed);
    toast(`Decisión guardada: ${actionLabel(action)}.`);
    dialog?.close();
    notify();
  } catch {
    toast("No se pudo guardar la decisión.");
  }
}

/** @param {object | undefined} detail @param {string} shipmentId */
export function hasDecision(detail, shipmentId) {
  return (detail?.decisions || []).some((d) => d.shipment_id === shipmentId);
}

/** @param {object} detail @param {string} shipmentId */
export function suggestionChip(detail, shipmentId) {
  const res = detail?.resolutions;
  if (!res?.suggestions || res.stale) return '<span class="chip chip-muted">—</span>';
  const row = res.suggestions.find((s) => s.shipment_id === shipmentId);
  if (!row) return '<span class="chip chip-muted">—</span>';
  return `<span class="chip chip-ai">${escapeHtml(actionLabel(row.recommended_action))}</span>`;
}

/** @param {object} detail @param {string} shipmentId */
export function decisionChip(detail, shipmentId) {
  const dec = (detail?.decisions || []).find((d) => d.shipment_id === shipmentId);
  if (!dec) return '<span class="chip chip-warn">Pendiente</span>';
  const label = dec.status === "auto_no_action" ? "Sin acción (auto)" : actionLabel(dec.chosen_action);
  return `<span class="chip chip-ok">${escapeHtml(label)}</span>`;
}

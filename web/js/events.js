import { api, fixtureEventId } from "./api.js";
import {
  escapeHtml,
  eventTitle,
  formatEtaUtc,
  formatRelative,
  reasonLong,
  reviewLabel,
  severityRank,
} from "./format.js";
import { decisionChip, hasDecision, openResolutionModal, suggestionChip } from "./resolution.js";
import { markEventReviewed } from "./review.js";
import { openSummaryModal, summaryButtonLabel } from "./summary.js";
import { state, subscribe, notify, syncHash } from "./store.js";
import { destLine as shipDest, statusLabel as stLabel } from "./format.js";
import { openEventMap } from "./event-map.js";

function filteredEvents() {
  let rows = [...state.events];
  if (state.eventFilter === "impact") rows = rows.filter((e) => e.link_count > 0);
  else if (state.eventFilter === "pending")
    rows = rows.filter((e) => e.review_status !== "reviewed");
  const sort = state.eventSort;
  rows.sort((a, b) => {
    if (sort === "links") return b.link_count - a.link_count || b.observed_at.localeCompare(a.observed_at);
    if (sort === "severity")
      return severityRank(b.severity) - severityRank(a.severity) || b.observed_at.localeCompare(a.observed_at);
    return b.observed_at.localeCompare(a.observed_at);
  });
  return rows;
}

function renderList() {
  const list = document.getElementById("events-cards");
  const empty = document.getElementById("events-empty");
  if (!list) return;
  const rows = filteredEvents();
  empty?.classList.toggle("hidden", rows.length > 0);
  list.replaceChildren();
  for (const ev of rows) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "event-card";
    if (ev.event_id === state.selectedEventId) card.classList.add("selected");
    card.dataset.severity = ev.severity;
    const impact =
      ev.link_count > 0
        ? `${ev.link_count} órdenes afectadas`
        : "Sin órdenes afectadas";
    card.innerHTML = `
      <span class="event-card-title">${escapeHtml(eventTitle(ev))}</span>
      ${ev.place ? `<span class="event-card-sub">${escapeHtml(ev.place)}</span>` : ""}
      <span class="event-card-meta">${formatEtaUtc(ev.observed_at)} · ${formatRelative(ev.observed_at)}</span>
      <span class="chip-row">
        <span class="chip">${escapeHtml(impact)}</span>
        <span class="chip chip-${ev.review_status === "reviewed" ? "ok" : "warn"}">${reviewLabel(ev.review_status)}</span>
        ${fixtureEventId() && ev.event_id === fixtureEventId() ? '<span class="chip">Grabado</span>' : ""}
      </span>`;
    card.addEventListener("click", () => selectEvent(ev.event_id));
    list.appendChild(card);
  }
}

function selectEvent(eventId) {
  state.selectedEventId = eventId;
  syncHash();
  renderList();
  renderDetail();
  notify();
}

async function ensureDetail(eventId) {
  if (state.eventDetails.has(eventId)) return state.eventDetails.get(eventId);
  const data = await api(`/events/${encodeURIComponent(eventId)}`);
  state.eventDetails.set(eventId, data);
  return data;
}

function renderDetail() {
  const host = document.getElementById("event-detail");
  if (!host) return;
  const id = state.selectedEventId;
  if (!id) {
    host.innerHTML = '<p class="empty-state">Elige un evento para ver órdenes afectadas.</p>';
    return;
  }
  const ev = state.events.find((e) => e.event_id === id);
  const detail = state.eventDetails.get(id);
  if (!ev) {
    host.innerHTML = "<p class=\"empty-state\">Evento no encontrado.</p>";
    return;
  }
  const links = detail?.links || [];
  const maxDist = links.length
    ? Math.max(...links.map((l) => Number(l.distance_km)))
    : 1;

  const rowsHtml = links
    .map((link) => {
      const ship = state.shipments.find((s) => s.shipment_id === link.shipment_id);
      const dist = Number(link.distance_km);
      const pct = Math.round((dist / maxDist) * 100);
      const orderId = ship?.order?.order_id || link.shipment_id;
      return `<tr tabindex="0" data-shipment="${escapeHtml(link.shipment_id)}" class="click-row">
        <td>${escapeHtml(orderId)}</td>
        <td>${escapeHtml(ship?.customer_name || "—")}</td>
        <td>${escapeHtml(ship ? shipDest(ship) : "sin datos de orden")}</td>
        <td>${ship ? escapeHtml(stLabel(ship.status)) : "—"}</td>
        <td>${ship ? escapeHtml(formatEtaUtc(ship.eta)) : "—"}</td>
        <td><span class="dist-bar" style="--w:${pct}%"></span>${dist.toFixed(1)} km</td>
        <td><span class="chip chip-muted">${escapeHtml(reasonLong(link.match_reason))}</span></td>
        <td>${detail ? suggestionChip(detail, link.shipment_id) : "—"}</td>
        <td>${detail ? decisionChip(detail, link.shipment_id) : "—"}</td>
        <td><button type="button" class="btn ${hasDecision(detail, link.shipment_id) ? "secondary" : "primary"} tiny" data-resolve="${escapeHtml(link.shipment_id)}">${hasDecision(detail, link.shipment_id) ? "Cambiar" : "Resolver"}</button></td>
      </tr>`;
    })
    .join("");

  const canSummary = links.length > 0;
  const summaryLabel = detail ? summaryButtonLabel(detail) : "Resumen IA";

  host.innerHTML = `
    <header class="detail-header">
      <div><h2>${escapeHtml(eventTitle(ev))}</h2>
      ${ev.place ? `<p class="muted">${escapeHtml(ev.place)}</p>` : ""}
      <span class="pill pill-${ev.severity}">${escapeHtml(ev.severity)}</span></div>
      <div class="detail-actions">
        <button type="button" id="ev-map-btn" class="btn secondary">Ver mapa</button>
        <button type="button" id="ev-summary-btn" class="btn secondary" ${canSummary ? "" : "disabled"}>${summaryLabel}</button>        <button type="button" id="ev-review-btn" class="btn primary" ${ev.review_status === "reviewed" ? "disabled" : ""}>Marcar revisada</button>
      </div>
    </header>
    <dl class="meta-grid">
      <div><dt>Magnitud</dt><dd>${ev.magnitude != null ? ev.magnitude.toFixed(1) : "—"}</dd></div>
      <div><dt>Observado</dt><dd>${escapeHtml(formatEtaUtc(ev.observed_at))}</dd></div>
      <div><dt>Coordenadas</dt><dd>${ev.latitude.toFixed(3)}, ${ev.longitude.toFixed(3)}</dd></div>
      <div><dt>USGS</dt><dd><a href="${escapeHtml(ev.source_url || "#")}" target="_blank" rel="noopener noreferrer">Abrir</a></dd></div>
      <div><dt>ID de fuente</dt><dd><code>${escapeHtml(ev.event_id)}</code></dd></div>
    </dl>
    <h3>Órdenes afectadas (${links.length})</h3>
    <p class="muted tiny">Calculado por regla v1.0</p>
    ${
      links.length
        ? `<div class="table-wrap table-tall"><table>
      <thead><tr><th>Orden</th><th>Cliente</th><th>Destino</th><th>Estado</th><th>ETA</th><th>Distancia</th><th>Motivo</th><th>Sugerencia IA</th><th>Decisión</th><th><span class="sr-only">Resolver</span></th></tr></thead>
      <tbody>${rowsHtml}</tbody></table></div>`
        : '<p class="empty-state">Ninguna orden afectada: nada dentro del radio de la regla.</p>'
    }
    ${!canSummary ? '<p class="muted tiny">Resumen IA deshabilitado: sin enlaces.</p>' : ""}`;

  host.querySelectorAll("[data-shipment]").forEach((tr) => {
    tr.addEventListener("click", (event) => {
      if (event.target instanceof HTMLElement && event.target.closest("[data-resolve]")) return;
      const sid = tr.getAttribute("data-shipment");
      if (sid) document.dispatchEvent(new CustomEvent("rr:open-order", { detail: { shipmentId: sid } }));
    });
  });
  host.querySelectorAll("[data-resolve]").forEach((btn) => {
    btn.addEventListener("click", (event) => {
      event.stopPropagation();
      const sid = btn.getAttribute("data-resolve");
      if (sid && btn instanceof HTMLElement) openResolutionModal({ eventId: id, shipmentId: sid, opener: btn });
    });
  });

  const sumBtn = document.getElementById("ev-summary-btn");
  sumBtn?.addEventListener("click", async () => {
    const det = state.eventDetails.get(id) || (await ensureDetail(id));
    if (sumBtn instanceof HTMLElement) openSummaryModal(ev, det, sumBtn);
  });
  document.getElementById("ev-review-btn")?.addEventListener("click", () => markReviewed(id));

  const mapBtn = document.getElementById("ev-map-btn");
  mapBtn?.addEventListener("click", async () => {
    const det = state.eventDetails.get(id) || (await ensureDetail(id));
    if (mapBtn instanceof HTMLElement) {
      openEventMap({ event: ev, links: det?.links || [], shipments: state.shipments, opener: mapBtn });
    }
  });
}

async function markReviewed(eventId) {
  try {
    await markEventReviewed(eventId);
    renderList();
    renderDetail();
  } catch {
    /* toast in review.js */
  }
}

function wireFilters() {
  document.querySelectorAll("[data-event-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.eventFilter = btn.getAttribute("data-event-filter") || "impact";
      document.querySelectorAll("[data-event-filter]").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
      renderList();
    });
  });
  const sortSel = document.getElementById("event-sort");
  sortSel?.addEventListener("change", () => {
    state.eventSort = sortSel.value;
    renderList();
  });
}

export function mountEvents() {
  wireFilters();
  subscribe(() => {
    renderList();
    renderDetail();
  });
  document.addEventListener("rr:select-event", (ev) => {
    const id = /** @type {CustomEvent} */ (ev).detail?.eventId;
    if (id) selectEvent(id);
  });
}

export function selectEventPublic(id) {
  selectEvent(id);
}

export async function refreshEventDetail(id) {
  const data = await api(`/events/${encodeURIComponent(id)}`);
  state.eventDetails.set(id, data);
  renderDetail();
}
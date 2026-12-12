import { api } from "./api.js";
import {
  destLine,
  escapeHtml,
  eventTitle,
  formatEtaUtc,
  reasonLong,
  reviewLabel,
  statusLabel,
} from "./format.js";
import { decisionChip, hasDecision, openResolutionModal } from "./resolution.js";
import { state, subscribe, shipmentImpactMap, syncHash, notify } from "./store.js";

/** @type {HTMLDialogElement | null} */
let orderDialog = null;

function sortedFilteredShipments() {
  const map = shipmentImpactMap();
  let rows = [...state.shipments];
  const q = state.orderQuery.trim().toLowerCase();
  if (q) {
    rows = rows.filter((s) => {
      const hay = [
        s.order?.order_id,
        s.shipment_id,
        s.customer_name,
        destLine(s),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });
  }
  if (state.orderFilter === "affected" && !state.linksLoading) {
    rows = rows.filter((s) => (map.get(s.shipment_id) || []).length > 0);
  } else if (state.orderFilter === "in_transit") {
    rows = rows.filter((s) => s.status === "in_transit");
  } else if (state.orderFilter === "scheduled") {
    rows = rows.filter((s) => s.status === "scheduled");
  }

  const key = state.orderSort.key;
  const dir = state.orderSort.dir === "desc" ? -1 : 1;
  rows.sort((a, b) => {
    const affA = (map.get(a.shipment_id) || []).length > 0 ? 0 : 1;
    const affB = (map.get(b.shipment_id) || []).length > 0 ? 0 : 1;
    if (affA !== affB) return affA - affB;
    if (key === "eta") return dir * a.eta.localeCompare(b.eta);
    if (key === "order")
      return dir * (a.order?.order_id || "").localeCompare(b.order?.order_id || "");
    if (key === "customer")
      return dir * (a.customer_name || "").localeCompare(b.customer_name || "");
    return a.eta.localeCompare(b.eta);
  });
  return rows;
}

function affectedCell(shipmentId) {
  if (state.linksLoading) return '<span class="muted">Calculando…</span>';
  if (state.linksFailed) return '<span class="muted">Error al calcular</span>';
  const impacts = shipmentImpactMap().get(shipmentId) || [];
  if (!impacts.length) return '<span class="muted">Sin eventos</span>';
  const primary = impacts[0];
  const extra = impacts.length > 1 ? ` +${impacts.length - 1}` : "";
  const label = eventTitle(primary.event);
  return `<button type="button" class="chip chip-link" data-goto-event="${escapeHtml(primary.event.event_id)}">${escapeHtml(label)}${extra}</button>`;
}

function renderTable() {
  const body = document.getElementById("orders-body");
  const status = document.getElementById("orders-status");
  if (!body) return;
  const rows = sortedFilteredShipments();
  status &&
    (status.textContent = `${rows.length} de ${state.shipments.length} órdenes activas`);
  body.replaceChildren();
  const map = shipmentImpactMap();
  for (const s of rows) {
    const tr = document.createElement("tr");
    const affected = (map.get(s.shipment_id) || []).length > 0;
    if (affected) tr.classList.add("row-affected");
    tr.innerHTML = `
      <td>${escapeHtml(s.order?.order_id || "—")}</td>
      <td>${escapeHtml(s.shipment_id)}</td>
      <td>${escapeHtml(s.customer_name || "—")}</td>
      <td>${escapeHtml(destLine(s))}</td>
      <td><span class="pill pill-status">${escapeHtml(statusLabel(s.status))}</span></td>
      <td class="tabular">${escapeHtml(formatEtaUtc(s.eta))}</td>
      <td>${affectedCell(s.shipment_id)}</td>`;
    tr.addEventListener("click", (ev) => {
      if (ev.target instanceof HTMLElement && ev.target.closest("[data-goto-event]")) return;
      openOrderModal(s);
    });
    body.appendChild(tr);
  }
  body.querySelectorAll("[data-goto-event]").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const eid = btn.getAttribute("data-goto-event");
      if (!eid) return;
      state.tab = "eventos";
      syncHash();
      document.dispatchEvent(new CustomEvent("rr:select-event", { detail: { eventId: eid } }));
      notify();
    });
  });
}

/** @param {import("./store.js").state.shipments[0]} shipment */
function openOrderModal(shipment) {
  if (!orderDialog) orderDialog = /** @type {HTMLDialogElement} */ (document.getElementById("order-dialog"));
  const body = document.getElementById("order-dialog-body");
  if (!orderDialog || !body) return;
  const impacts = shipmentImpactMap().get(shipment.shipment_id) || [];
  const loading = state.linksLoading;
  let alertHtml;
  if (loading) alertHtml = '<p class="alert alert-neutral">Calculando afectación…</p>';
  else if (impacts.length)
    alertHtml = `<p class="alert alert-warn">Afectada por ${impacts.length} evento${impacts.length > 1 ? "s" : ""}</p>`;
  else alertHtml = '<p class="alert alert-neutral">Sin eventos que la afecten</p>';

  const eventsList = impacts
    .map(({ event, link }) => {
      const detail = state.eventDetails.get(event.event_id);
      const decided = hasDecision(detail, shipment.shipment_id);
      return `<li class="impact-row">
        <div><strong>${escapeHtml(eventTitle(event))}</strong>
        <span class="pill pill-${event.severity}">${escapeHtml(event.severity)}</span>
        <span class="muted">${escapeHtml(formatEtaUtc(event.observed_at))}</span></div>
        <div>${Number(link.distance_km).toFixed(1)} km · ${escapeHtml(reasonLong(link.match_reason))}</div>
        <div class="row-actions">
        <span class="${event.review_status === "reviewed" ? "status-reviewed" : "status-pending"}">${reviewLabel(event.review_status)}</span>
        ${detail ? decisionChip(detail, shipment.shipment_id) : ""}
        <button type="button" class="btn ${decided ? "secondary" : "primary"} tiny" data-resolve-event="${escapeHtml(event.event_id)}">${decided ? "Cambiar decisión" : "Resolver"}</button>
        <button type="button" class="btn secondary tiny" data-event-jump="${escapeHtml(event.event_id)}">Ver evento</button>
        </div></li>`;
    })
    .join("");

  const lines = (shipment.order?.lines || [])
    .map((l) => `<li>${escapeHtml(l.quantity)}× ${escapeHtml(l.product_name)} (${escapeHtml(l.sku)})</li>`)
    .join("");

  body.innerHTML = `
    ${alertHtml}
    <p class="muted tiny">Calculado por regla v1.0 · Rutas marítimas de demo (puertos en tierra; tránsito por mar solo donde aplica la regla)</p>
    <h3>Eventos que afectan esta orden</h3>
    <ul class="plain-list">${eventsList || "<li class=\"muted\">Ninguno</li>"}</ul>
    <h3>Datos de la orden</h3>
    <dl class="meta-grid">
      <div><dt>Orden</dt><dd>${escapeHtml(shipment.order?.order_id || "—")}</dd></div>
      <div><dt>Embarque</dt><dd>${escapeHtml(shipment.shipment_id)}</dd></div>
      <div><dt>Cliente</dt><dd>${escapeHtml(shipment.customer_name || "—")}</dd></div>
      <div><dt>Destino</dt><dd>${escapeHtml(shipment.delivery_address?.label || destLine(shipment))}</dd></div>
      <div><dt>Estado</dt><dd>${escapeHtml(statusLabel(shipment.status))}</dd></div>
      <div><dt>ETA</dt><dd>${escapeHtml(formatEtaUtc(shipment.eta))}</dd></div>
    </dl>
    <h4>Líneas</h4><ul class="plain-list">${lines || "<li>—</li>"}</ul>`;

  body.querySelectorAll("[data-resolve-event]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const eid = btn.getAttribute("data-resolve-event");
      orderDialog?.close();
      if (eid) openResolutionModal({ eventId: eid, shipmentId: shipment.shipment_id });
    });
  });
  body.querySelectorAll("[data-event-jump]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const eid = btn.getAttribute("data-event-jump");
      orderDialog?.close();
      if (eid) {
        state.tab = "eventos";
        state.selectedEventId = eid;
        syncHash();
        document.dispatchEvent(new CustomEvent("rr:select-event", { detail: { eventId: eid } }));
        notify();
      }
    });
  });
  orderDialog.showModal();
}

function wireOrdersUi() {
  document.querySelectorAll("[data-order-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.orderFilter = btn.getAttribute("data-order-filter") || "all";
      document.querySelectorAll("[data-order-filter]").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
      renderTable();
    });
  });
  const search = document.getElementById("order-search");
  search?.addEventListener("input", () => {
    state.orderQuery = search.value;
    renderTable();
  });
  document.querySelectorAll("#orders-table th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.getAttribute("data-sort") || "eta";
      if (state.orderSort.key === key) {
        state.orderSort.dir = state.orderSort.dir === "asc" ? "desc" : "asc";
      } else {
        state.orderSort.key = key;
        state.orderSort.dir = "asc";
      }
      th.closest("table")?.querySelectorAll("th").forEach((h) => h.removeAttribute("aria-sort"));
      th.setAttribute("aria-sort", state.orderSort.dir === "asc" ? "ascending" : "descending");
      renderTable();
    });
  });
  document.getElementById("order-dialog-close")?.addEventListener("click", () => orderDialog?.close());
}

export function mountOrders() {
  wireOrdersUi();
  subscribe(renderTable);
  document.addEventListener("rr:open-order", (ev) => {
    const sid = /** @type {CustomEvent} */ (ev).detail?.shipmentId;
    const ship = state.shipments.find((s) => s.shipment_id === sid);
    if (ship) {
      state.tab = "ordenes";
      openOrderModal(ship);
    }
  });
}
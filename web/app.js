"use strict";

const REASON_LABELS = {
  ORIGIN_IN_RADIUS: "Origen dentro del radio de la alerta",
  DESTINATION_IN_RADIUS: "Destino dentro del radio de la alerta",
  ROUTE_POINT_IN_RADIUS: "Punto de ruta dentro del radio de la alerta",
};

/** @type {{ apiBase: string, fixtureEventId: string } | undefined} */
const cfg = globalThis.ROUTE_RISK_CONFIG;

const els = {
  banner: /** @type {HTMLElement} */ (document.getElementById("banner")),
  shipmentsStatus: /** @type {HTMLElement} */ (
    document.getElementById("shipments-status")
  ),
  shipmentsBody: /** @type {HTMLElement} */ (
    document.getElementById("shipments-body")
  ),
  refreshShipments: /** @type {HTMLButtonElement} */ (
    document.getElementById("refresh-shipments")
  ),
  eventsList: /** @type {HTMLElement} */ (document.getElementById("events-list")),
  eventsEmpty: /** @type {HTMLElement} */ (document.getElementById("events-empty")),
  ingestBtn: /** @type {HTMLButtonElement} */ (document.getElementById("ingest-btn")),
  ingestStatus: /** @type {HTMLElement} */ (document.getElementById("ingest-status")),
  detailPanel: /** @type {HTMLElement} */ (document.getElementById("detail-panel")),
  detailMeta: /** @type {HTMLElement} */ (document.getElementById("detail-meta")),
  linksList: /** @type {HTMLElement} */ (document.getElementById("links-list")),
  reviewBtn: /** @type {HTMLButtonElement} */ (document.getElementById("review-btn")),
  summaryBtn: /** @type {HTMLButtonElement} */ (
    document.getElementById("summary-btn")
  ),
  summaryStatus: /** @type {HTMLElement} */ (
    document.getElementById("summary-status")
  ),
  summaryPanel: /** @type {HTMLElement} */ (
    document.getElementById("summary-panel")
  ),
  summaryText: /** @type {HTMLElement} */ (document.getElementById("summary-text")),
  summaryEvidence: /** @type {HTMLElement} */ (
    document.getElementById("summary-evidence")
  ),
  summaryReview: /** @type {HTMLElement} */ (
    document.getElementById("summary-review")
  ),
  summaryLimits: /** @type {HTMLElement} */ (
    document.getElementById("summary-limits")
  ),
};

/** @type {string | null} */
let selectedEventId = null;
/** @type {object | null} */
let currentDetail = null;
/** @type {string | null} */
let summaryRequestEventId = null;
let busy = false;

function configError() {
  showBanner(
    "Falta config.js con apiBase. Publica la web con scripts/publish_web.py o crea web/config.js para pruebas locales.",
    true,
  );
  disableActions();
}

function disableActions() {
  els.ingestBtn.disabled = true;
  els.refreshShipments.disabled = true;
  els.reviewBtn.disabled = true;
  els.summaryBtn.disabled = true;
}

function showBanner(message, isError) {
  els.banner.textContent = message;
  els.banner.classList.toggle("hidden", !message);
  els.banner.style.borderColor = isError ? "var(--danger)" : "var(--accent)";
}

function apiBase() {
  if (!cfg?.apiBase) {
    throw new Error("config_missing");
  }
  return cfg.apiBase.replace(/\/$/, "");
}

function fixtureEventId() {
  return cfg?.fixtureEventId || "usgs#aka2026yltogv";
}

/**
 * @param {string} path
 * @param {RequestInit} [init]
 */
async function api(path, init) {
  const url = `${apiBase()}${path}`;
  let response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        "content-type": "application/json",
        ...(init?.headers || {}),
      },
    });
  } catch {
    throw new Error("network");
  }
  const text = await response.text();
  let body = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = { raw: text };
    }
  }
  if (!response.ok) {
    const err = new Error("api_error");
    // @ts-expect-error attach
    err.status = response.status;
    // @ts-expect-error attach
    err.body = body;
    throw err;
  }
  return body;
}

function formatEta(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("es-MX", { timeZone: "UTC" }) + " UTC";
  } catch {
    return iso;
  }
}

function reasonLabel(code) {
  return REASON_LABELS[code] || code;
}

function reviewLabel(status) {
  return status === "reviewed" ? "Revisada" : "Pendiente";
}

function setBusy(on) {
  busy = on;
  els.ingestBtn.disabled = on;
  els.refreshShipments.disabled = on;
  if (currentDetail?.event?.review_status === "reviewed") {
    els.reviewBtn.disabled = true;
  } else {
    els.reviewBtn.disabled = on;
  }
  const links = currentDetail?.links?.length || 0;
  els.summaryBtn.disabled = on || links === 0;
}

async function loadShipments() {
  els.shipmentsStatus.textContent = "Cargando embarques…";
  const data = await api("/shipments");
  const rows = data.shipments || [];
  els.shipmentsStatus.textContent = `${data.count ?? rows.length} embarques activos (sintéticos)`;
  els.shipmentsBody.replaceChildren();
  for (const row of rows) {
    const tr = document.createElement("tr");
    const dest =
      row.delivery_address?.city || row.delivery_address?.label || "—";
    tr.innerHTML = `<td>${escapeHtml(row.shipment_id)}</td>
      <td>${escapeHtml(row.status)}</td>
      <td>${escapeHtml(formatEta(row.eta))}</td>
      <td>${escapeHtml(dest)}</td>`;
    els.shipmentsBody.appendChild(tr);
  }
}

function renderEventsList(events) {
  els.eventsList.replaceChildren();
  const list = events || [];
  els.eventsEmpty.classList.toggle("hidden", list.length > 0);
  for (const ev of list) {
    const li = document.createElement("li");
    if (ev.event_id === selectedEventId) {
      li.classList.add("selected");
    }
    const btn = document.createElement("button");
    btn.type = "button";
    btn.innerHTML = `<strong>${escapeHtml(ev.event_id)}</strong>
      <span class="meta">${escapeHtml(ev.severity)} · ${ev.link_count} enlaces ·
      <span class="${ev.review_status === "reviewed" ? "status-reviewed" : "status-pending"}">${reviewLabel(ev.review_status)}</span></span>`;
    btn.addEventListener("click", () => openEvent(ev.event_id));
    li.appendChild(btn);
    els.eventsList.appendChild(li);
  }
}

async function loadEvents() {
  const data = await api("/events");
  renderEventsList(data.events);
}

function isFixtureEvent(eventId) {
  return eventId === fixtureEventId();
}

function renderDetail(payload) {
  currentDetail = payload;
  const ev = payload.event;
  selectedEventId = ev.event_id;
  els.detailPanel.classList.remove("hidden");

  const badges = [];
  if (isFixtureEvent(ev.event_id)) {
    badges.push('<span class="badge badge-warn">Evento grabado</span>');
  }

  els.detailMeta.innerHTML = `
    <div>${badges.join(" ")}</div>
    <div><strong>Estado de revisión:</strong>
      <span class="${ev.review_status === "reviewed" ? "status-reviewed" : "status-pending"}">${reviewLabel(ev.review_status)}</span>
    </div>
    <div><strong>Severidad:</strong> ${escapeHtml(ev.severity)}</div>
    <div><strong>Observado:</strong> ${escapeHtml(formatEta(ev.observed_at))}</div>
    <div><strong>Coordenadas:</strong> ${Number(ev.latitude).toFixed(3)}, ${Number(ev.longitude).toFixed(3)}</div>
    <div><strong>Fuente USGS:</strong> <a href="${escapeAttr(ev.source_url)}" target="_blank" rel="noopener noreferrer">Abrir evento original</a></div>
  `;

  els.linksList.replaceChildren();
  const links = payload.links || [];
  for (const link of links) {
    const li = document.createElement("li");
    li.innerHTML = `<strong>${escapeHtml(link.shipment_id)}</strong>
      Distancia: ${Number(link.distance_km).toFixed(1)} km<br>
      Motivo: ${escapeHtml(reasonLabel(link.match_reason))}<br>
      Regla: ${escapeHtml(link.rule_version)}`;
    els.linksList.appendChild(li);
  }

  if (ev.review_status === "reviewed") {
    els.reviewBtn.disabled = true;
    els.reviewBtn.textContent = "Ya revisada";
  } else {
    els.reviewBtn.disabled = busy;
    els.reviewBtn.textContent = "Marcar revisada";
  }

  els.summaryBtn.disabled = busy || links.length === 0;
  if (links.length === 0) {
    els.summaryStatus.textContent =
      "No hay enlaces calculados: no hay evidencia que resumir.";
    clearSummaryPanel();
  } else {
    els.summaryStatus.textContent = "";
  }

  if (payload.summary && summaryRequestEventId === null) {
    renderSummaryBlock(payload.summary, false);
  } else if (summaryRequestEventId !== ev.event_id) {
    clearSummaryPanel();
  }
}

function clearSummaryPanel() {
  els.summaryPanel.classList.add("hidden");
  els.summaryText.textContent = "";
  els.summaryEvidence.replaceChildren();
  els.summaryReview.replaceChildren();
  els.summaryLimits.replaceChildren();
}

/**
 * @param {object} summary
 * @param {boolean} fromPost
 */
function renderSummaryBlock(summary, fromPost) {
  els.summaryPanel.classList.remove("hidden");
  els.summaryText.textContent = summary.summary || "";
  els.summaryEvidence.replaceChildren();
  for (const row of summary.evidence || []) {
    const li = document.createElement("li");
    li.textContent = `${row.shipment_id}: ${row.reason}`;
    els.summaryEvidence.appendChild(li);
  }
  els.summaryReview.replaceChildren();
  for (const step of summary.recommended_review || []) {
    const li = document.createElement("li");
    li.textContent = step;
    els.summaryReview.appendChild(li);
  }
  els.summaryLimits.replaceChildren();
  for (const limit of summary.limitations || []) {
    const li = document.createElement("li");
    li.textContent = limit;
    els.summaryLimits.appendChild(li);
  }
  if (fromPost) {
    els.summaryStatus.textContent = "Resumen generado (revisa las limitaciones arriba).";
  }
}

async function generateSummary() {
  if (!currentDetail?.event?.event_id) return;
  const eventId = currentDetail.event.event_id;
  const links = currentDetail.links || [];
  if (links.length === 0) {
    els.summaryStatus.textContent =
      "No hay evidencia que resumir para este evento.";
    return;
  }
  summaryRequestEventId = eventId;
  setBusy(true);
  els.summaryStatus.textContent = "Generando resumen con Bedrock…";
  try {
    const result = await api(
      `/events/${encodeURIComponent(eventId)}/summary`,
      { method: "POST", body: "{}" },
    );
    if (summaryRequestEventId !== eventId) return;
    renderSummaryBlock(result.summary, true);
    currentDetail = { ...currentDetail, summary: result.summary };
    if (result.cache_hit) {
      els.summaryStatus.textContent = "Resumen desde caché (sin nueva invocación).";
    }
  } catch (err) {
    if (summaryRequestEventId !== eventId) return;
  // @ts-expect-error loose
    const status = err?.status;
  // @ts-expect-error loose
    const body = err?.body || {};
    if (status === 429) {
      els.summaryStatus.textContent = "Límite diario de resúmenes alcanzado.";
    } else if (status === 409) {
      els.summaryStatus.textContent = "Otro proceso genera el resumen; reintenta en unos segundos.";
    } else if (status === 400 && body.error === "no_links") {
      els.summaryStatus.textContent = "No hay evidencia que resumir.";
    } else {
      els.summaryStatus.textContent =
        "No se pudo generar un resumen válido. La evidencia por regla sigue disponible.";
    }
    clearSummaryPanel();
  } finally {
    if (summaryRequestEventId === eventId) {
      summaryRequestEventId = null;
    }
    setBusy(false);
  }
}

async function openEvent(eventId) {
  const enc = encodeURIComponent(eventId);
  const payload = await api(`/events/${enc}`);
  renderDetail(payload);
  await loadEvents();
  for (const li of els.eventsList.querySelectorAll("li")) {
    li.classList.toggle(
      "selected",
      li.querySelector("strong")?.textContent === eventId,
    );
  }
}

async function runIngest() {
  els.ingestStatus.textContent = "Ingiriendo alerta grabada…";
  setBusy(true);
  try {
    const stats = await api("/demo/ingest", {
      method: "POST",
      body: JSON.stringify({ mode: "fixture" }),
    });
    const dup = stats.events_duplicate > 0;
    const created = stats.links_created;
    if (dup) {
      els.ingestStatus.textContent =
        "Duplicado: el evento ya existía (0 enlaces nuevos). Mostrando evidencia existente.";
    } else {
      els.ingestStatus.textContent = `Ingesta OK: ${created} enlaces creados.`;
    }
    await loadEvents();
    await openEvent(fixtureEventId());
    showBanner("", false);
  } catch (err) {
    const message =
      // @ts-expect-error loose
      err?.message === "network"
        ? "No se pudo contactar la API. Revisa red o CORS."
        : "La ingesta falló. Intenta de nuevo.";
    els.ingestStatus.textContent = message;
    showBanner(message, true);
  } finally {
    setBusy(false);
  }
}

async function markReviewed() {
  if (!currentDetail?.event?.event_id) return;
  if (currentDetail.event.review_status === "reviewed") return;
  const eventId = currentDetail.event.event_id;
  setBusy(true);
  try {
    const result = await api(
      `/events/${encodeURIComponent(eventId)}/review`,
      { method: "POST", body: "{}" },
    );
    currentDetail.event = result.event;
    renderDetail({ ...currentDetail, event: result.event });
    await loadEvents();
    showBanner("Evento marcado como revisado.", false);
  } catch {
    showBanner("No se pudo marcar como revisada.", true);
  } finally {
    setBusy(false);
  }
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function escapeAttr(value) {
  return escapeHtml(value).replaceAll("'", "&#39;");
}

async function init() {
  if (!cfg?.apiBase) {
    configError();
    return;
  }
  els.ingestBtn.addEventListener("click", () => runIngest());
  els.refreshShipments.addEventListener("click", async () => {
    setBusy(true);
    try {
      await loadShipments();
    } catch {
      showBanner("No se pudieron cargar los embarques.", true);
    } finally {
      setBusy(false);
    }
  });
  els.reviewBtn.addEventListener("click", () => markReviewed());
  els.summaryBtn.addEventListener("click", () => generateSummary());

  setBusy(true);
  try {
    await Promise.all([loadShipments(), loadEvents()]);
  } catch {
    showBanner(
      "Error al cargar datos iniciales. Verifica la API y config.js.",
      true,
    );
  } finally {
    setBusy(false);
  }
}

document.addEventListener("DOMContentLoaded", init);
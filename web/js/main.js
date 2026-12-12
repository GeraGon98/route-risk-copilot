import { api, cfg, fetchEventDetailsBatched } from "./api.js";
import { mountEvents, selectEventPublic } from "./events.js";
import { mountOrders } from "./orders.js";
import { initResolutionModal } from "./resolution.js";
import { initSummaryModal } from "./summary.js";
import {
  applyKpiFilter,
  kpis,
  notify,
  parseHash,
  state,
  subscribe,
  syncHash,
} from "./store.js";
import { setBanner, toast } from "./ui.js";

function renderKpis() {
  const k = kpis();
  const map = {
    "kpi-active": String(k.active),
    "kpi-affected": state.linksLoading ? "…" : String(k.affected),
    "kpi-events": `${k.eventsImpact} / ${k.eventsTotal}`,
    "kpi-pending": String(k.pending),
  };
  for (const [id, val] of Object.entries(map)) {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  }
}

function renderHealth() {
  const chip = document.getElementById("health-chip");
  if (!chip) return;
  if (!state.health) {
    chip.textContent = "Comprobando API…";
    return;
  }
  chip.textContent = `API en línea · Regla ${state.health.rule_version || "v1.0"}`;
}

function renderTabs() {
  const ordersPanel = document.getElementById("panel-ordenes");
  const eventsPanel = document.getElementById("panel-eventos");
  ordersPanel?.classList.toggle("hidden", state.tab !== "ordenes");
  eventsPanel?.classList.toggle("hidden", state.tab !== "eventos");
  document.querySelectorAll('[role="tab"]').forEach((tab) => {
    const name = tab.getAttribute("data-tab");
    const selected = name === state.tab;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
  });
}

function setBusy(on) {
  state.busy = on;
  const ingest = document.getElementById("ingest-btn");
  if (ingest instanceof HTMLButtonElement) ingest.disabled = on;
}

async function loadImpactDetails() {
  state.linksLoading = true;
  state.linksFailed = false;
  notify();
  const ids = state.events.filter((e) => e.link_count > 0).map((e) => e.event_id);
  try {
    const map = await fetchEventDetailsBatched(ids, (id) =>
      api(`/events/${encodeURIComponent(id)}`),
    );
    for (const [id, data] of map) state.eventDetails.set(id, data);
    if (map.size < ids.length && ids.length > 0) state.linksFailed = true;
  } catch {
    state.linksFailed = true;
  } finally {
    state.linksLoading = false;
    notify();
  }
}

async function reloadCore() {
  const [health, ships, evs] = await Promise.all([
    api("/health"),
    api("/shipments"),
    api("/events"),
  ]);
  state.health = health;
  state.shipments = ships.shipments || [];
  state.events = evs.events || [];
  if (!state.selectedEventId && state.events.some((e) => e.link_count > 0)) {
    const top = [...state.events].sort((a, b) => b.link_count - a.link_count || b.observed_at.localeCompare(a.observed_at))[0];
    state.selectedEventId = top?.event_id || null;
  }
  renderHealth();
  await loadImpactDetails();
  renderKpis();
  notify();
}

async function runIngest() {
  setBusy(true);
  try {
    const stats = await api("/demo/ingest", {
      method: "POST",
      body: JSON.stringify({ mode: "live" }),
    });
    if (stats.events_duplicate > 0) toast("Duplicado: se muestra evidencia existente.");
    else toast(`Ingesta OK: ${stats.links_created} enlaces.`);
    await reloadCore();
    const top = [...state.events]
      .filter((e) => e.link_count > 0)
      .sort((a, b) => b.link_count - a.link_count || b.observed_at.localeCompare(a.observed_at))[0];
    if (top) selectEventPublic(top.event_id);
    setBanner("", false);
  } catch (err) {
    const message =
      // @ts-expect-error loose
      err?.message === "network"
        ? "No se pudo contactar la API. Revisa red o CORS."
        : "La ingesta falló.";
    setBanner(message, true);
  } finally {
    setBusy(false);
  }
}

function wireTabs() {
  const tablist = document.getElementById("main-tabs");
  tablist?.querySelectorAll('[role="tab"]').forEach((tab) => {
    tab.addEventListener("click", () => {
      state.tab = tab.getAttribute("data-tab") === "ordenes" ? "ordenes" : "eventos";
      syncHash();
      renderTabs();
      notify();
    });
    tab.addEventListener("keydown", (ev) => {
      if (!(ev instanceof KeyboardEvent)) return;
      const tabs = [...tablist.querySelectorAll('[role="tab"]')];
      const idx = tabs.indexOf(tab);
      if (ev.key === "ArrowRight") tabs[(idx + 1) % tabs.length]?.focus();
      if (ev.key === "ArrowLeft") tabs[(idx - 1 + tabs.length) % tabs.length]?.focus();
    });
  });
  window.addEventListener("hashchange", () => {
    parseHash();
    renderTabs();
    notify();
  });
}

function wireKpis() {
  document.querySelectorAll("[data-kpi]").forEach((card) => {
    card.addEventListener("click", () => {
      applyKpiFilter(card.getAttribute("data-kpi") || "active");
      renderTabs();
    });
  });
}

async function init() {
  if (!cfg?.apiBase) {
    setBanner(
      "Falta config.js con apiBase. Usa scripts/publish_web.py o web/config.example.js.",
      true,
    );
    return;
  }
  initSummaryModal();
  initResolutionModal();
  mountOrders();
  mountEvents();
  subscribe(() => {
    renderKpis();
    renderTabs();
  });
  wireTabs();
  wireKpis();
  document.getElementById("ingest-btn")?.addEventListener("click", () => runIngest());
  parseHash();
  renderTabs();
  setBusy(true);
  try {
    await reloadCore();
    if (state.selectedEventId) selectEventPublic(state.selectedEventId);
    syncHash();
  } catch {
    setBanner("Error al cargar datos. Verifica API y config.js.", true);
  } finally {
    setBusy(false);
  }
}

document.addEventListener("DOMContentLoaded", init);
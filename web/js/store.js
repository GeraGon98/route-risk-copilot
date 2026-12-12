/** @typedef {{ shipment_id: string, status: string, eta: string, order?: { order_id: string, lines?: unknown[] }, customer_name?: string, delivery_address?: object }} Shipment */
/** @typedef {{ event_id: string, link_count: number, review_status: string, severity: string, observed_at: string, magnitude?: number, place?: string, latitude: number, longitude: number, source_url?: string, ingested_at?: string }} EvRow */

export const state = {
  health: /** @type {null | { rule_version?: string }} */ (null),
  shipments: /** @type {Shipment[]} */ ([]),
  events: /** @type {EvRow[]} */ ([]),
  /** @type {Map<string, object>} */
  eventDetails: new Map(),
  linksLoading: true,
  linksFailed: false,
  busy: false,
  tab: /** @type {"ordenes" | "eventos"} */ ("eventos"),
  selectedEventId: /** @type {string | null} */ (null),
  orderSort: { key: "affected", dir: "asc" },
  orderFilter: /** @type {"all" | "affected" | "in_transit" | "scheduled"} */ ("all"),
  orderQuery: "",
  eventFilter: /** @type {"impact" | "all" | "pending"} */ ("impact"),
  eventSort: /** @type {"recent" | "links" | "severity"} */ ("recent"),
};

const listeners = new Set();

/** @param {() => void} fn */
export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function notify() {
  for (const fn of listeners) fn();
}

/** @type {Map<string, { event: EvRow, link: object }[]>} */
export function shipmentImpactMap() {
  const map = new Map();
  for (const [eventId, detail] of state.eventDetails) {
    const ev = detail?.event || state.events.find((e) => e.event_id === eventId);
    if (!ev) continue;
    for (const link of detail.links || []) {
      const sid = link.shipment_id;
      if (!map.has(sid)) map.set(sid, []);
      map.get(sid).push({ event: ev, link });
    }
  }
  for (const [, rows] of map) {
    rows.sort((a, b) => Number(a.link.distance_km) - Number(b.link.distance_km));
  }
  return map;
}

export function kpis() {
  const impact = state.shipments.filter((s) => {
    if (state.linksLoading) return false;
    return (shipmentImpactMap().get(s.shipment_id) || []).length > 0;
  }).length;
  const eventsWithLinks = state.events.filter((e) => e.link_count > 0).length;
  const pending = state.events.filter(
    (e) => e.link_count > 0 && e.review_status !== "reviewed",
  ).length;
  return {
    active: state.shipments.length,
    affected: impact,
    eventsImpact: eventsWithLinks,
    eventsTotal: state.events.length,
    pending,
  };
}

export function applyKpiFilter(kind) {
  if (kind === "affected") {
    state.tab = "ordenes";
    state.orderFilter = "affected";
  } else if (kind === "events") {
    state.tab = "eventos";
    state.eventFilter = "impact";
  } else if (kind === "pending") {
    state.tab = "eventos";
    state.eventFilter = "pending";
  } else {
    state.tab = "ordenes";
    state.orderFilter = "all";
  }
  syncHash();
  notify();
}

export function syncHash() {
  if (state.tab === "ordenes") {
    location.hash = "ordenes";
    return;
  }
  if (state.selectedEventId) {
    location.hash = `eventos/${encodeURIComponent(state.selectedEventId)}`;
  } else {
    location.hash = "eventos";
  }
}

export function parseHash() {
  const raw = (location.hash || "").replace(/^#/, "");
  if (!raw || raw === "ordenes") {
    state.tab = raw ? "ordenes" : state.tab;
    if (raw === "ordenes") state.tab = "ordenes";
    return;
  }
  if (raw.startsWith("eventos")) {
    state.tab = "eventos";
    const parts = raw.split("/");
    if (parts[1]) state.selectedEventId = decodeURIComponent(parts.slice(1).join("/"));
  }
}
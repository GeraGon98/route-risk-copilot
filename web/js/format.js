export const REASON_LABELS = {
  ORIGIN_IN_RADIUS: "Origen",
  DESTINATION_IN_RADIUS: "Destino",
  ROUTE_POINT_IN_RADIUS: "Punto de ruta",
};

const SEVERITY_ORDER = { low: 0, medium: 1, high: 2, critical: 3 };

export function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function escapeAttr(value) {
  return escapeHtml(value).replaceAll("'", "&#39;");
}

export function reasonLabel(code) {
  return REASON_LABELS[code] || code;
}

export function reasonLong(code) {
  const map = {
    ORIGIN_IN_RADIUS: "Origen dentro del radio de la alerta",
    DESTINATION_IN_RADIUS: "Destino dentro del radio de la alerta",
    ROUTE_POINT_IN_RADIUS: "Punto de ruta dentro del radio de la alerta",
  };
  return map[code] || code;
}

export function formatEtaUtc(iso) {
  if (!iso) return "—";
  try {
    return (
      new Date(iso).toLocaleString("es-MX", {
        timeZone: "UTC",
        dateStyle: "short",
        timeStyle: "short",
      }) + " UTC"
    );
  } catch {
    return iso;
  }
}

export function formatRelative(iso) {
  try {
    const ms = Date.now() - new Date(iso).getTime();
    const h = Math.round(ms / 3600000);
    if (h < 1) return "hace <1 h";
    if (h < 48) return `hace ${h} h`;
    const d = Math.round(h / 24);
    return `hace ${d} d`;
  } catch {
    return "";
  }
}

export function coordLabel(lat, lon) {
  const ns = lat >= 0 ? "N" : "S";
  const ew = lon >= 0 ? "E" : "W";
  return `${Math.abs(lat).toFixed(2)}° ${ns}, ${Math.abs(lon).toFixed(2)}° ${ew}`;
}

/** @param {{ magnitude?: number | null, place?: string | null, severity?: string, latitude: number, longitude: number }} ev */
export function eventTitle(ev) {
  const mag = ev.magnitude != null ? `M ${Number(ev.magnitude).toFixed(1)}` : null;
  if (ev.place) {
    const short = ev.place.includes(",") ? ev.place.split(",").slice(-2).join(",").trim() : ev.place;
    return mag ? `Sismo ${mag} — ${short}` : `Sismo — ${short}`;
  }
  return `Sismo · ${coordLabel(ev.latitude, ev.longitude)}`;
}

export function statusLabel(status) {
  const map = {
    in_transit: "En tránsito",
    scheduled: "Programada",
    delivered: "Entregada",
    cancelled: "Cancelada",
  };
  return map[status] || status;
}

export function reviewLabel(status) {
  return status === "reviewed" ? "Revisada" : "Pendiente";
}

export function severityRank(sev) {
  return SEVERITY_ORDER[sev] ?? 0;
}

const ACTION_LABELS = {
  delay_shipment: "Retrasar envío",
  alternate_route: "Ruta alterna",
  safe_stop: "Parada segura",
  contact_customer: "Contactar cliente",
  no_action: "Sin acción",
};

export function actionLabel(code) {
  return ACTION_LABELS[code] || code;
}

export function destLine(shipment) {
  const addr = shipment?.delivery_address;
  if (!addr) return "—";
  const city = addr.city || "";
  const region = addr.region || "";
  if (city && region) return `${city}, ${region}`;
  return addr.label || city || "—";
}
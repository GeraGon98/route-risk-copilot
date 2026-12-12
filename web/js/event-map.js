/** Mapa ilustrativo (SVG local). Contorno Alaska simplificado — dominio público, elaboración propia. */
import { escapeHtml, reasonLong } from "./format.js";

const LAND_PATH =
  "M12 88 L28 62 L52 48 L78 40 L108 36 L142 38 L168 46 L192 58 L210 72 L218 92 " +
  "L212 112 L188 128 L158 138 L122 142 L86 136 L54 124 L30 108 Z";

/** @typedef {{ latitude: number, longitude: number }} GeoPoint */
/** @typedef {{ shipment_id: string, origin?: GeoPoint, destination?: GeoPoint, route_points?: GeoPoint[], order?: { order_id?: string } }} Shipment */
/** @typedef {{ shipment_id: string, distance_km: number, match_reason: string }} Link */

function hasCoords(ship) {
  return (
    ship?.origin &&
    Number.isFinite(ship.origin.latitude) &&
    Number.isFinite(ship.origin.longitude) &&
    ship?.destination &&
    Number.isFinite(ship.destination.latitude) &&
    Number.isFinite(ship.destination.longitude)
  );
}

/** @param {number[]} longitudes */
function normalizeLongitudes(longitudes) {
  if (longitudes.length === 0) return (/** @type {(lng: number) => number} */ ((lng) => lng));
  const min = Math.min(...longitudes);
  const max = Math.max(...longitudes);
  if (max - min <= 180) return (/** @type {(lng: number) => number} */ ((lng) => lng));
  return (/** @param {number} lng */ (lng) => (lng < 0 ? lng + 360 : lng));
}

/** @param {GeoPoint[]} points */
function boundsFromPoints(points) {
  const normLng = normalizeLongitudes(points.map((p) => p.longitude));
  const lats = points.map((p) => p.latitude);
  const lngs = points.map((p, i) => normLng(p.longitude));
  const pad = 1.2;
  const minLat = Math.min(...lats);
  const maxLat = Math.max(...lats);
  const minLng = Math.min(...lngs);
  const maxLng = Math.max(...lngs);
  const latSpan = Math.max(maxLat - minLat, 0.8) * pad;
  const lngSpan = Math.max(maxLng - minLng, 0.8) * pad;
  const centerLat = (minLat + maxLat) / 2;
  const centerLng = (minLng + maxLng) / 2;
  return {
    minLat: centerLat - latSpan / 2,
    maxLat: centerLat + latSpan / 2,
    minLng: centerLng - lngSpan / 2,
    maxLng: centerLng + lngSpan / 2,
    normLng,
  };
}

/** @param {GeoPoint} point @param {ReturnType<typeof boundsFromPoints>} bounds @param {number} w @param {number} h */
function project(point, bounds, w, h) {
  const lng = bounds.normLng(point.longitude);
  const x = ((lng - bounds.minLng) / (bounds.maxLng - bounds.minLng)) * w;
  const y = ((bounds.maxLat - point.latitude) / (bounds.maxLat - bounds.minLat)) * h;
  return { x, y };
}

/** @param {Link[]} links @param {Shipment[]} shipments */
export function defaultLinkSelection(links, shipments) {
  const ranked = links
    .map((link) => ({
      link,
      ship: shipments.find((s) => s.shipment_id === link.shipment_id),
    }))
    .filter((row) => row.ship && hasCoords(row.ship))
    .sort((a, b) => Number(a.link.distance_km) - Number(b.link.distance_km));
  return ranked[0] ?? null;
}

/**
 * @param {HTMLElement} host
 * @param {{ event: { latitude: number, longitude: number, event_id?: string }, links: Link[], shipments: Shipment[], selectedShipmentId?: string }} ctx
 */
/**
 * @param {(shipmentId: string) => void} [onSelect]
 */
export function renderEventMap(host, ctx, onSelect) {
  const { event, links, shipments } = ctx;
  const W = 520;
  const H = 300;
  const epicenter = { latitude: event.latitude, longitude: event.longitude };

  const drawable = links
    .map((link) => ({
      link,
      ship: shipments.find((s) => s.shipment_id === link.shipment_id),
    }))
    .filter((row) => row.ship);

  const selectedId =
    ctx.selectedShipmentId ||
    defaultLinkSelection(links, shipments)?.link.shipment_id ||
    "";

  const selectedRow = drawable.find((row) => row.link.shipment_id === selectedId);
  const selectedShip = selectedRow?.ship;
  const selectedLink = selectedRow?.link;

  const routePoints = [];
  if (selectedShip && hasCoords(selectedShip)) {
    routePoints.push(selectedShip.origin);
    for (const pt of selectedShip.route_points || []) {
      if (Number.isFinite(pt.latitude) && Number.isFinite(pt.longitude)) routePoints.push(pt);
    }
    routePoints.push(selectedShip.destination);
  }

  const allPoints = [epicenter, ...routePoints];
  const bounds = boundsFromPoints(allPoints.length ? allPoints : [epicenter]);

  const epic = project(epicenter, bounds, W, H);

  const lines = [];
  if (routePoints.length >= 2) {
    const pts = routePoints.map((p) => project(p, bounds, W, H));
    lines.push(
      `<polyline class="event-map-route" points="${pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ")}" />`,
    );
    const origin = pts[0];
    const dest = pts[pts.length - 1];
    lines.push(
      `<circle class="event-map-origin" cx="${origin.x}" cy="${origin.y}" r="5" />`,
      `<circle class="event-map-destination" cx="${dest.x}" cy="${dest.y}" r="5" />`,
    );
  }

  const selectorOptions = drawable
    .map(({ link, ship }) => {
      const orderId = ship?.order?.order_id || link.shipment_id;
      const disabled = hasCoords(ship) ? "" : "disabled";
      const note = hasCoords(ship) ? "" : " (sin coordenadas)";
      return `<option value="${escapeHtml(link.shipment_id)}" ${link.shipment_id === selectedId ? "selected" : ""} ${disabled}>${escapeHtml(orderId)} · ${Number(link.distance_km).toFixed(1)} km${note}</option>`;
    })
    .join("");

  const meta =
    selectedLink && selectedShip
      ? hasCoords(selectedShip)
        ? `<p class="event-map-meta"><strong>${escapeHtml(selectedShip.order?.order_id || selectedShip.shipment_id)}</strong> — ${Number(selectedLink.distance_km).toFixed(1)} km · ${escapeHtml(reasonLong(selectedLink.match_reason))}</p>`
        : `<p class="event-map-meta event-map-warn">La orden seleccionada no tiene coordenadas de origen/destino; no se puede dibujar la ruta ilustrativa.</p>`
      : links.length
        ? `<p class="event-map-meta event-map-warn">Ninguna orden enlazada tiene coordenadas completas.</p>`
        : "";

  host.innerHTML = `
    <p class="event-map-tag">Ruta ilustrativa · datos sintéticos</p>
  <p class="muted tiny">Los trazos unen puntos de referencia; no son un itinerario real ni un área de daño.</p>
  ${
    links.length
      ? `<label class="event-map-select-label">Orden en el mapa
      <select class="event-map-select" aria-label="Orden en el mapa">${selectorOptions}</select></label>`
      : ""
  }
  ${meta}
  <div class="event-map-canvas-wrap">
    <svg class="event-map-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Mapa ilustrativo del evento y la orden seleccionada">
      <rect class="event-map-ocean" width="${W}" height="${H}" />
      <path class="event-map-land" d="${LAND_PATH}" />
      ${lines.join("")}
      <circle class="event-map-epicenter" cx="${epic.x}" cy="${epic.y}" r="7" />
      <text class="event-map-legend" x="8" y="18">● Epicentro</text>
      ${routePoints.length ? '<text class="event-map-legend" x="8" y="34">○ Origen / destino</text>' : ""}
    </svg>
  </div>`;

  const select = host.querySelector(".event-map-select");
  select?.addEventListener("change", () => {
    const id = select.value;
    onSelect?.(id);
    renderEventMap(host, { ...ctx, selectedShipmentId: id }, onSelect);
  });
}
/** Modal «Mapa del evento»: SVG local, mapa base Natural Earth (basemap-data.js, carga diferida). */
import {
  destLine,
  escapeHtml,
  eventTitle,
  formatEtaUtc,
  reasonLabel,
  reasonLong,
  statusLabel,
} from "./format.js";
import { markOpener, trapDialogFocus } from "./ui.js";

const W = 760;
const H = 500;
const KM_PER_DEG = 111.32;
const ROUTE_MIN_HALF_DEG = 0.9;
const LONE_MIN_HALF_DEG = 8;
const INSET = { w: 156, h: 104 };
const ALASKA_INSET = { minLat: 51, maxLat: 72, minLng: -172, maxLng: -129 };

/** @typedef {{ latitude: number, longitude: number }} GeoPoint */
/** @typedef {{ lat: number, lng: number, kind: "origin" | "route" | "destination" }} RouteNode */

/** @type {HTMLDialogElement | null} */
let dialog = null;
/** @type {HTMLElement | null} */
let bodyEl = null;
/** @type {Promise<any> | null} */
let basemapPromise = null;
/** @type {any} */
let basemap = null;
/** @type {{ event: any, rows: any[], selectedId: string } | null} */
let current = null;

function loadBasemap() {
  basemapPromise ??= import("./basemap-data.js");
  return basemapPromise;
}

/** @param {GeoPoint | undefined} p */
function isPoint(p) {
  return !!p && Number.isFinite(Number(p.latitude)) && Number.isFinite(Number(p.longitude));
}

function hasRoute(ship) {
  return isPoint(ship?.origin) && isPoint(ship?.destination);
}

/** @returns {RouteNode[]} */
function routeNodes(ship) {
  if (!hasRoute(ship)) return [];
  const node = (p, kind) => ({ lat: Number(p.latitude), lng: Number(p.longitude), kind });
  return [
    node(ship.origin, "origin"),
    ...(ship.route_points || []).filter(isPoint).map((p) => node(p, "route")),
    node(ship.destination, "destination"),
  ];
}

function haversineKm(a, b) {
  const rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad;
  const dLng = (b.lng - a.lng) * rad;
  const h =
    Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLng / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** @param {RouteNode[]} nodes */
function nearestNode(epi, nodes) {
  let best = null;
  let bestKm = Infinity;
  for (const n of nodes) {
    const km = haversineKm(epi, n);
    if (km < bestKm) {
      best = n;
      bestKm = km;
    }
  }
  return best;
}

function wrapNear(lng, ref) {
  return ref + ((((lng - ref) % 360) + 540) % 360) - 180;
}

function circularMeanLng(lngs) {
  const rad = Math.PI / 180;
  let s = 0;
  let c = 0;
  for (const l of lngs) {
    s += Math.sin(l * rad);
    c += Math.cos(l * rad);
  }
  return Math.atan2(s, c) / rad;
}

/** Ranked from most to least affected (smallest distance first). */
function rankRows(links, shipments) {
  return links
    .map((link) => ({
      link,
      ship: shipments.find((s) => s.shipment_id === link.shipment_id),
      distance: Number(link.distance_km),
    }))
    .sort((a, b) => a.distance - b.distance || a.link.shipment_id.localeCompare(b.link.shipment_id));
}

function orderId(row) {
  return row.ship?.order?.order_id || row.link.shipment_id;
}

/**
 * Equirectangular projection scaled by cos(lat0) so shapes keep their proportions.
 * @param {{ lat: number, lng: number }[]} points
 */
function buildView(points, w, h, minHalf, pad = 1.3) {
  const lng0 = circularMeanLng(points.map((p) => p.lng));
  const lats = points.map((p) => p.lat);
  const lat0 = (Math.min(...lats) + Math.max(...lats)) / 2;
  const k = Math.max(Math.cos((lat0 * Math.PI) / 180), 0.2);
  const xs = points.map((p) => (wrapNear(p.lng, lng0) - lng0) * k);
  const ys = points.map((p) => p.lat - lat0);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
  const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  let halfW = Math.max(((Math.max(...xs) - Math.min(...xs)) / 2) * pad, (minHalf * w) / h);
  let halfH = Math.max(((Math.max(...ys) - Math.min(...ys)) / 2) * pad, minHalf);
  if (halfW / halfH > w / h) halfH = (halfW * h) / w;
  else halfW = (halfH * w) / h;
  return { w, h, lng0, lat0, k, cx, cy, halfW, halfH, scale: w / 2 / halfW };
}

function bounds(view) {
  return {
    minLng: view.lng0 + (view.cx - view.halfW) / view.k,
    maxLng: view.lng0 + (view.cx + view.halfW) / view.k,
    minLat: view.lat0 + view.cy - view.halfH,
    maxLat: view.lat0 + view.cy + view.halfH,
  };
}

/** @param {number} lngUnwrapped */
function px(view, lat, lngUnwrapped) {
  return {
    x: view.w / 2 + ((lngUnwrapped - view.lng0) * view.k - view.cx) * view.scale,
    y: view.h / 2 - (lat - view.lat0 - view.cy) * view.scale,
  };
}

function project(view, lat, lng) {
  return px(view, lat, wrapNear(lng, view.lng0));
}

/** Flat [lng, lat, …] ring/line → SVG path; repeats across ±360° so wraps never draw across the map. */
function shapePath(view, flat, closed) {
  const n = flat.length / 2;
  if (n < 2) return "";
  const xs = new Array(n);
  const ys = new Array(n);
  let prevRaw = flat[0];
  let lng = wrapNear(prevRaw, view.lng0);
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (let i = 0; i < n; i += 1) {
    const raw = flat[2 * i];
    if (i > 0) {
      lng += ((raw - prevRaw + 540) % 360) - 180;
      prevRaw = raw;
    }
    const p = px(view, flat[2 * i + 1], lng);
    xs[i] = p.x;
    ys[i] = p.y;
    if (p.x < minX) minX = p.x;
    if (p.x > maxX) maxX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.y > maxY) maxY = p.y;
  }
  if (maxY < -10 || minY > view.h + 10) return "";
  const shift = 360 * view.k * view.scale;
  let d = "";
  for (const off of [-shift, 0, shift]) {
    if (maxX + off < -10 || minX + off > view.w + 10) continue;
    d += `M${(xs[0] + off).toFixed(1)} ${ys[0].toFixed(1)}`;
    for (let i = 1; i < n; i += 1) d += `L${(xs[i] + off).toFixed(1)} ${ys[i].toFixed(1)}`;
    if (closed) d += "Z";
  }
  return d;
}

function layer(view, shapes, closed, cls) {
  const d = shapes.map((s) => shapePath(view, s, closed)).join("");
  return d ? `<path class="${cls}" d="${d}" />` : "";
}

function inRegion(view) {
  const rb = basemap.REGION_BOUNDS;
  const b = bounds(view);
  if (b.minLat < rb.minLat || b.maxLat > rb.maxLat) return false;
  const west = ((rb.west % 360) + 360) % 360;
  const east = ((rb.east % 360) + 360) % 360;
  const start = ((b.minLng % 360) + 360) % 360;
  const end = start + (b.maxLng - b.minLng);
  return start >= west && end <= (east < west ? east + 360 : east);
}

function basemapLayers(view) {
  if (inRegion(view)) {
    return [
      layer(view, basemap.REGION_LAND, true, "em-land"),
      layer(view, basemap.REGION_LAKES, true, "em-water"),
      layer(view, basemap.REGION_RIVERS, false, "em-river"),
      layer(view, basemap.REGION_STATES, false, "em-state"),
      layer(view, basemap.REGION_BORDERS, false, "em-border"),
      layer(view, basemap.REGION_ROADS, false, "em-road"),
    ].join("");
  }
  return layer(view, basemap.WORLD_LAND, true, "em-land");
}

function niceStep(spanDeg) {
  const steps = [0.25, 0.5, 1, 2, 5, 10, 15, 30, 60];
  return steps.find((s) => spanDeg / s <= 5) ?? 60;
}

function fmtDeg(v, pos, neg) {
  const n = Number(Math.abs(v).toFixed(2));
  return `${n}°${v >= 0 ? pos : neg}`;
}

function graticule(view) {
  const b = bounds(view);
  const latStep = niceStep(b.maxLat - b.minLat);
  const lngStep = niceStep(b.maxLng - b.minLng);
  let lines = "";
  let labels = "";
  for (let lat = Math.ceil(b.minLat / latStep) * latStep; lat <= b.maxLat; lat += latStep) {
    const y = px(view, lat, view.lng0).y;
    lines += `M0 ${y.toFixed(1)}H${view.w}`;
    labels += `<text class="em-grid-label" x="6" y="${(y - 3).toFixed(1)}">${fmtDeg(lat, "N", "S")}</text>`;
  }
  for (let lng = Math.ceil(b.minLng / lngStep) * lngStep; lng <= b.maxLng; lng += lngStep) {
    const x = px(view, view.lat0, lng).x;
    const norm = ((lng + 540) % 360) - 180;
    lines += `M${x.toFixed(1)} 0V${view.h}`;
    labels += `<text class="em-grid-label" x="${(x + 3).toFixed(1)}" y="${view.h - 6}">${fmtDeg(norm, "E", "W")}</text>`;
  }
  return `<path class="em-grid" d="${lines}" />${labels}`;
}

function scaleBar(view) {
  const kmPerPx = KM_PER_DEG / view.scale;
  const raw = 110 * kmPerPx;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const nice = [5, 2, 1].map((m) => m * pow).find((v) => v <= raw) ?? pow;
  const len = nice / kmPerPx;
  const x = 14;
  const y = view.h - 28;
  return `<g class="em-scale" aria-hidden="true">
    <path d="M${x} ${y - 5}V${y}H${(x + len).toFixed(1)}V${y - 5}" />
    <text x="${x}" y="${y - 9}">${nice >= 1 ? nice : nice.toFixed(1)} km</text></g>`;
}

class LabelPlacer {
  constructor(w, h) {
    this.w = w;
    this.h = h;
    /** @type {{ x: number, y: number, w: number, h: number }[]} */
    this.boxes = [];
  }

  reserve(x, y, r) {
    this.boxes.push({ x: x - r, y: y - r, w: 2 * r, h: 2 * r });
  }

  /** @returns {{ x: number, y: number, anchor: string } | null} */
  place(x, y, text, force = false) {
    const w = text.length * 6.4 + 4;
    const h = 14;
    const options = [
      { bx: x + 9, by: y - h / 2, tx: x + 9, anchor: "start" },
      { bx: x - 9 - w, by: y - h / 2, tx: x - 9, anchor: "end" },
      { bx: x - w / 2, by: y - 10 - h, tx: x, anchor: "middle" },
      { bx: x - w / 2, by: y + 10, tx: x, anchor: "middle" },
    ];
    const inside = (box) =>
      box.x >= 2 && box.y >= 2 && box.x + w <= this.w - 2 && box.y + h <= this.h - 2;
    const passes = force
      ? [(box) => inside(box) && !this.boxes.some((b) => overlaps(b, box)), inside]
      : [(box) => inside(box) && !this.boxes.some((b) => overlaps(b, box))];
    for (const ok of passes) {
      for (const o of options) {
        const box = { x: o.bx, y: o.by, w, h };
        if (!ok(box)) continue;
        this.boxes.push(box);
        return { x: o.tx, y: o.by + h - 3, anchor: o.anchor };
      }
    }
    return null;
  }
}

function overlaps(a, b) {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

function label(pos, text, cls) {
  if (!pos) return "";
  return `<text class="${cls}" x="${pos.x.toFixed(1)}" y="${pos.y.toFixed(1)}" text-anchor="${pos.anchor}">${escapeHtml(text)}</text>`;
}

function polyline(view, nodes, cls) {
  const pts = nodes.map((n) => project(view, n.lat, n.lng));
  return `<polyline class="${cls}" points="${pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ")}" />`;
}

/** Corner (excluding bottom-left, used by the scale bar) that hides the fewest map points. */
function pickInsetCorner(points) {
  const corners = [
    { x: W - INSET.w - 12, y: 10 },
    { x: 12, y: 10 },
    { x: W - INSET.w - 12, y: H - INSET.h - 22 },
  ];
  const hidden = (c) =>
    points.filter(
      (p) => p.x > c.x - 14 && p.x < c.x + INSET.w + 14 && p.y > c.y - 14 && p.y < c.y + INSET.h + 14,
    ).length;
  return corners.reduce((best, c) => (hidden(c) < hidden(best) ? c : best), corners[0]);
}

function insetSvg(mainView, pos) {
  const b = bounds(mainView);
  const centerLng = wrapNear(mainView.lng0 + mainView.cx / mainView.k, -150);
  const a = ALASKA_INSET;
  const inAlaska =
    b.minLat >= a.minLat && b.maxLat <= a.maxLat && centerLng >= a.minLng && centerLng <= a.maxLng;
  const view = inAlaska
    ? buildView(
        [
          { lat: a.minLat, lng: a.minLng },
          { lat: a.maxLat, lng: a.maxLng },
        ],
        INSET.w,
        INSET.h,
        0,
        1,
      )
    : { w: INSET.w, h: INSET.h, lng0: mainView.lng0, lat0: 15, k: 1, cx: 0, cy: 0, halfW: 180, halfH: 120, scale: INSET.w / 360 };
  const lngA = wrapNear(b.minLng, view.lng0);
  const p1 = px(view, b.maxLat, lngA);
  const p2 = px(view, b.minLat, lngA + (b.maxLng - b.minLng));
  const midX = (p1.x + p2.x) / 2;
  const midY = (p1.y + p2.y) / 2;
  const rw = Math.max(p2.x - p1.x, 6);
  const rh = Math.max(p2.y - p1.y, 6);
  return `<g transform="translate(${pos.x} ${pos.y})" aria-hidden="true">
    <svg width="${INSET.w}" height="${INSET.h}" viewBox="0 0 ${INSET.w} ${INSET.h}" class="em-inset">
      <rect class="em-ocean" width="${INSET.w}" height="${INSET.h}" />
      ${layer(view, basemap.WORLD_LAND, true, "em-land")}
      <rect class="em-inset-view" x="${(midX - rw / 2).toFixed(1)}" y="${(midY - rh / 2).toFixed(1)}" width="${rw.toFixed(1)}" height="${rh.toFixed(1)}" />
    </svg>
    <rect class="em-inset-frame" width="${INSET.w}" height="${INSET.h}" />
    <path class="em-north-arrow" d="M${INSET.w - 11} 6l-4 9h8z" />
    <text class="em-north" x="${INSET.w - 11}" y="27" text-anchor="middle">N</text>
  </g>`;
}

function renderSvg() {
  if (!current) return "";
  const { event, rows, selectedId } = current;
  const epi = { lat: Number(event.latitude), lng: Number(event.longitude) };
  const selected = rows.find((r) => r.link.shipment_id === selectedId);
  const nodes = selected ? routeNodes(selected.ship) : [];
  const others = rows
    .filter((r) => r !== selected)
    .map((r) => nearestNode(epi, routeNodes(r.ship)))
    .filter(Boolean);

  const view = buildView([epi, ...nodes], W, H, nodes.length ? ROUTE_MIN_HALF_DEG : LONE_MIN_HALF_DEG);
  const ep = project(view, epi.lat, epi.lng);
  const pts = nodes.map((n) => project(view, n.lat, n.lng));
  const otherPts = others.map((n) => project(view, n.lat, n.lng));
  const routeSamples = pts.slice(1).flatMap((p, i) =>
    Array.from({ length: 8 }, (_, s) => ({
      x: pts[i].x + ((p.x - pts[i].x) * s) / 8,
      y: pts[i].y + ((p.y - pts[i].y) * s) / 8,
    })),
  );
  const insetPos = pickInsetCorner([ep, ...pts, ...otherPts, ...routeSamples]);

  const placer = new LabelPlacer(W, H);
  placer.boxes.push({ x: insetPos.x - 4, y: insetPos.y - 4, w: INSET.w + 8, h: INSET.h + 8 });
  placer.boxes.push({ x: 0, y: H - 50, w: 140, h: 50 });
  placer.reserve(ep.x, ep.y, 14);

  let route = "";
  let routeLabels = "";
  let connector = "";
  if (nodes.length) {
    pts.forEach((p) => placer.reserve(p.x, p.y, 8));
    const hitIdx = nodes.indexOf(nearestNode(epi, nodes));
    const hp = pts[hitIdx];
    const lastIdx = nodes.length - 1;
    const kind = hitIdx === 0 ? "origen" : hitIdx === lastIdx ? "destino" : "punto de ruta";
    const distKm = `${selected.distance.toFixed(1)} km`;
    const merged = Math.hypot(hp.x - ep.x, hp.y - ep.y) < 22;
    const epiLabel = merged ? `${epiText(event)} · ${kind} a ${distKm}` : epiText(event);
    const nodeText = (i, base) => (i === hitIdx && !merged ? `${base} · ${distKm}` : base);
    connector = `<line class="em-connector" x1="${ep.x.toFixed(1)}" y1="${ep.y.toFixed(1)}" x2="${hp.x.toFixed(1)}" y2="${hp.y.toFixed(1)}" />
      <circle class="em-hit" cx="${hp.x.toFixed(1)}" cy="${hp.y.toFixed(1)}" r="12" />`;
    route = `${polyline(view, nodes, "em-route")}
      ${pts
        .slice(1, -1)
        .map((p) => `<circle class="em-waypoint" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4" />`)
        .join("")}
      <circle class="em-origin" cx="${pts[0].x.toFixed(1)}" cy="${pts[0].y.toFixed(1)}" r="7" />
      <circle class="em-destination" cx="${pts.at(-1).x.toFixed(1)}" cy="${pts.at(-1).y.toFixed(1)}" r="7" />`;
    const endLabel = (i, base) =>
      merged && i === hitIdx
        ? ""
        : label(placer.place(pts[i].x, pts[i].y, nodeText(i, base), true), nodeText(i, base), "em-label");
    routeLabels =
      label(placer.place(ep.x, ep.y, epiLabel, true), epiLabel, "em-label em-label-epi") +
      endLabel(0, "Origen") +
      endLabel(lastIdx, "Destino") +
      (hitIdx > 0 && hitIdx < lastIdx && !merged
        ? label(
            placer.place(hp.x, hp.y, nodeText(hitIdx, "Punto de ruta"), true),
            nodeText(hitIdx, "Punto de ruta"),
            "em-label em-label-dist",
          )
        : "");
  } else {
    routeLabels = label(placer.place(ep.x, ep.y, epiText(event), true), epiText(event), "em-label em-label-epi");
  }

  const places = (basemap.PLACES || [])
    .map(([name, lat, lng, rank]) => ({ name, rank, ...project(view, lat, lng) }))
    .filter((p) => p.x > 4 && p.x < W - 4 && p.y > 4 && p.y < H - 4)
    .slice(0, 60);
  let placeSvg = "";
  let shown = 0;
  for (const p of places) {
    if (shown >= 14) break;
    const pos = placer.place(p.x, p.y, p.name);
    if (!pos) continue;
    shown += 1;
    placeSvg += `<circle class="em-place" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="2.5" />${label(pos, p.name, "em-place-label")}`;
  }

  return `<svg class="em-svg" viewBox="0 0 ${W} ${H}" role="img" aria-labelledby="em-svg-title">
    <title id="em-svg-title">${escapeHtml(svgTitle(event, selected))}</title>
    <defs><marker id="em-arrow" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="4.5" markerHeight="4.5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" class="em-arrow-head" /></marker></defs>
    <rect class="em-ocean" width="${W}" height="${H}" />
    ${basemapLayers(view)}
    ${graticule(view)}
    ${otherPts
      .map((p) => `<circle class="em-other" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4" />`)
      .join("")}
    ${connector}
    ${route}
    <circle class="em-epi-halo" cx="${ep.x.toFixed(1)}" cy="${ep.y.toFixed(1)}" r="14" />
    <circle class="em-epi" cx="${ep.x.toFixed(1)}" cy="${ep.y.toFixed(1)}" r="7" />
    ${placeSvg}
    ${routeLabels}
    ${scaleBar(view)}
    ${insetSvg(view, insetPos)}
  </svg>`;
}

function epiText(event) {
  return event.magnitude != null ? `Epicentro M ${Number(event.magnitude).toFixed(1)}` : "Epicentro";
}

function svgTitle(event, selected) {
  const base = `Mapa ilustrativo: ${eventTitle(event)}`;
  if (!selected) return base;
  return `${base}. Orden ${orderId(selected)} a ${selected.distance.toFixed(1)} km.`;
}

function renderDetail() {
  if (!current) return "";
  const row = current.rows.find((r) => r.link.shipment_id === current.selectedId);
  if (!row) {
    return current.rows.length
      ? '<p class="em-warn">Ninguna orden enlazada tiene coordenadas completas.</p>'
      : '<p class="muted">Sin órdenes afectadas: solo se muestra el epicentro.</p>';
  }
  const ship = row.ship;
  const warn = hasRoute(ship)
    ? ""
    : '<p class="em-warn">Esta orden no tiene coordenadas de origen y destino; no se puede dibujar su ruta.</p>';
  return `${warn}
    <dl class="em-facts">
      <div><dt>Orden</dt><dd><strong>${escapeHtml(orderId(row))}</strong></dd></div>
      <div><dt>Cliente</dt><dd>${escapeHtml(ship?.customer_name || "—")}</dd></div>
      <div><dt>Destino</dt><dd>${escapeHtml(ship ? destLine(ship) : "—")}</dd></div>
      <div><dt>Estado · ETA</dt><dd>${ship ? `${escapeHtml(statusLabel(ship.status))} · ${escapeHtml(formatEtaUtc(ship.eta))}` : "—"}</dd></div>
      <div><dt>Distancia</dt><dd>${row.distance.toFixed(1)} km del epicentro</dd></div>
      <div><dt>Motivo</dt><dd>${escapeHtml(reasonLong(row.link.match_reason))}</dd></div>
    </dl>
    ${ship ? `<button type="button" class="btn secondary em-open-order" data-shipment="${escapeHtml(row.link.shipment_id)}">Ver ficha de la orden</button>` : ""}`;
}

function orderList() {
  if (!current?.rows.length) return "";
  const items = current.rows
    .map((row, i) => {
      const drawable = hasRoute(row.ship);
      const sub = [reasonLabel(row.link.match_reason), row.ship ? destLine(row.ship) : null]
        .filter(Boolean)
        .join(" · ");
      return `<li><button type="button" class="em-order" data-shipment="${escapeHtml(row.link.shipment_id)}" aria-pressed="${row.link.shipment_id === current?.selectedId}">
        <span class="em-rank">${i + 1}</span>
        <span class="em-order-text"><span class="em-order-main"><strong>${escapeHtml(orderId(row))}</strong><span class="tabular">${row.distance.toFixed(1)} km</span></span>
        <span class="em-order-sub">${escapeHtml(sub)}${drawable ? "" : " · sin coordenadas"}</span></span>
      </button></li>`;
    })
    .join("");
  return `<h3 class="em-side-title">Órdenes afectadas · de más a menos afectada</h3>
    <p class="muted tiny">Ordenadas por distancia al epicentro.</p>
    <ol class="em-order-list">${items}</ol>`;
}

const LEGEND = `<ul class="em-legend">
  <li><span class="em-sw em-sw-epi"></span>Epicentro (USGS)</li>
  <li><span class="em-sw em-sw-origin"></span>Origen</li>
  <li><span class="em-sw em-sw-dest"></span>Destino</li>
  <li><span class="em-sw em-sw-route"></span>Ruta de la orden seleccionada</li>
  <li><span class="em-sw em-sw-hit"></span>Punto más cercano al epicentro</li>
  <li><span class="em-sw em-sw-other"></span>Otras órdenes afectadas (punto más cercano)</li>
  <li><span class="em-sw em-sw-road"></span>Carreteras principales</li>
</ul>`;

function renderMapArea() {
  const host = bodyEl?.querySelector("#em-map");
  const detail = bodyEl?.querySelector("#em-detail");
  if (host) host.innerHTML = renderSvg();
  if (detail) detail.innerHTML = renderDetail();
  bodyEl?.querySelectorAll(".em-order").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.getAttribute("data-shipment") === current?.selectedId));
  });
}

function renderModal() {
  if (!bodyEl || !current) return;
  bodyEl.innerHTML = `
    <header class="em-head">
      <div><h2 id="map-dialog-title">Mapa del evento</h2>
      <p class="muted">${escapeHtml(eventTitle(current.event))}</p></div>
      <span class="em-tag">Ruta marítima ilustrativa · origen y destino en tierra · datos sintéticos</span>
    </header>
    <div class="em-layout">
      <div class="em-map-col">
        <div id="em-map" class="em-map"></div>
        <p class="muted tiny">Los trazos unen puntos de referencia de la orden; no son un itinerario real ni un área de daño. Mapa base: Natural Earth (dominio público).</p>
      </div>
      <aside class="em-side">
        ${orderList()}
        <div id="em-detail" class="em-detail" aria-live="polite"></div>
        ${LEGEND}
      </aside>
    </div>`;
  bodyEl.querySelectorAll(".em-order").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (!current) return;
      current.selectedId = btn.getAttribute("data-shipment") || "";
      renderMapArea();
    });
  });
  bodyEl.addEventListener("click", (ev) => {
    const target = /** @type {HTMLElement} */ (ev.target).closest(".em-open-order");
    const sid = target?.getAttribute("data-shipment");
    if (!sid) return;
    dialog?.close();
    document.dispatchEvent(new CustomEvent("rr:open-order", { detail: { shipmentId: sid } }));
  });
  renderMapArea();
}

function ensureDialog() {
  if (dialog) return true;
  dialog = /** @type {HTMLDialogElement | null} */ (document.getElementById("map-dialog"));
  if (!dialog) return false;
  trapDialogFocus(dialog);
  document.getElementById("map-dialog-close")?.addEventListener("click", () => dialog?.close());
  return true;
}

/**
 * @param {{ event: any, links: any[], shipments: any[], opener: HTMLElement }} ctx
 */
export async function openEventMap(ctx) {
  if (!ensureDialog() || !dialog) return;
  const placeholder = document.getElementById("map-dialog-body");
  if (!placeholder) return;
  const fresh = placeholder.cloneNode(false);
  placeholder.replaceWith(fresh);
  bodyEl = /** @type {HTMLElement} */ (fresh);
  dialog.dataset.opener = markOpener(ctx.opener);
  bodyEl.innerHTML = '<div class="skeleton skeleton-tall"></div><p class="muted">Cargando mapa…</p>';
  dialog.showModal();

  const rows = rankRows(ctx.links, ctx.shipments);
  const first = rows.find((r) => hasRoute(r.ship));
  current = { event: ctx.event, rows, selectedId: first?.link.shipment_id || "" };
  try {
    basemap = await loadBasemap();
  } catch {
    bodyEl.innerHTML = '<p class="em-warn">No se pudo cargar el mapa base.</p>';
    return;
  }
  renderModal();
}

import { api } from "./api.js";
import { state, notify } from "./store.js";
import { confirmDialog, toast } from "./ui.js";

function orderLabel(shipmentId) {
  const ship = state.shipments.find((s) => s.shipment_id === shipmentId);
  const orderId = ship?.order?.order_id || shipmentId;
  return ship?.customer_name ? `${orderId} · ${ship.customer_name}` : orderId;
}

/**
 * @param {string} eventId
 * @param {{ acknowledgePending?: boolean }} [opts]
 */
export async function markEventReviewed(eventId, opts = {}) {
  const acknowledge = opts.acknowledgePending === true;
  const body = acknowledge ? JSON.stringify({ acknowledge_pending_as_no_action: true }) : "{}";
  try {
    const result = await api(`/events/${encodeURIComponent(eventId)}/review`, {
      method: "POST",
      body,
    });
    const row = state.events.find((e) => e.event_id === eventId);
    if (row) row.review_status = "reviewed";
    const det = state.eventDetails.get(eventId);
    if (det?.event) det.event.review_status = "reviewed";
    if (acknowledge) await refreshDetail(eventId);
    toast("Evento marcado como revisado.");
    notify();
    return result;
  } catch (err) {
    // @ts-expect-error loose
    const pending = err?.status === 409 && !acknowledge ? err?.body?.pending || [] : [];
    if (pending.length) {
      const n = pending.length;
      const ok = await confirmDialog({
        title: "Órdenes sin decisión",
        message:
          n === 1
            ? "Queda 1 orden sin decisión. Si continúas, se registrará como «Sin acción»."
            : `Quedan ${n} órdenes sin decisión. Si continúas, se registrarán como «Sin acción».`,
        details: pending.map(orderLabel),
        confirmLabel: "Registrar y marcar revisada",
        cancelLabel: "Volver a resolver",
      });
      if (ok) return markEventReviewed(eventId, { acknowledgePending: true });
      return null;
    }
    toast("No se pudo marcar como revisada.");
    throw err;
  }
}

async function refreshDetail(eventId) {
  try {
    const data = await api(`/events/${encodeURIComponent(eventId)}`);
    state.eventDetails.set(eventId, data);
  } catch {
    /* keep local state */
  }
}

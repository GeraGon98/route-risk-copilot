/** @type {{ apiBase?: string, fixtureEventId?: string } | undefined} */
export const cfg = globalThis.ROUTE_RISK_CONFIG;

export function apiBase() {
  if (!cfg?.apiBase) throw new Error("config_missing");
  return cfg.apiBase.replace(/\/$/, "");
}

export function fixtureEventId() {
  return cfg?.fixtureEventId || "usgs#aka2026yltogv";
}

/**
 * @param {string} path
 * @param {RequestInit} [init]
 */
export async function api(path, init) {
  const url = `${apiBase()}${path}`;
  let response;
  try {
    response = await fetch(url, {
      ...init,
      headers: { "content-type": "application/json", ...(init?.headers || {}) },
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

const delay = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * @param {string[]} eventIds
 * @param {(id: string) => Promise<unknown>} fetchOne
 */
export async function fetchEventDetailsBatched(eventIds, fetchOne) {
  const out = new Map();
  for (let i = 0; i < eventIds.length; i += 2) {
    const batch = eventIds.slice(i, i + 2);
    const results = await Promise.all(
      batch.map(async (id) => {
        try {
          return { id, data: await fetchOne(id) };
        } catch {
          return { id, data: null };
        }
      }),
    );
    for (const row of results) {
      if (row.data) out.set(row.id, row.data);
    }
    if (i + 2 < eventIds.length) await delay(220);
  }
  return out;
}
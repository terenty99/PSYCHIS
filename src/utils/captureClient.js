const DB_NAME = "psychis_capture_v1";
const STORE = "events";
export const newCaptureId = () => crypto.randomUUID();

function openQueue() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE, { keyPath: "event_id" }).createIndex("status", "status");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
    request.onblocked = () => reject(new Error("Capture queue upgrade is blocked"));
  });
}

function transact(db, mode, action) {
  return new Promise((resolve, reject) => {
    const transaction = db.transaction(STORE, mode);
    let request;
    try { request = action(transaction.objectStore(STORE)); }
    catch (error) { transaction.abort(); reject(error); return; }
    transaction.oncomplete = () => resolve(request.result);
    transaction.onabort = () => reject(transaction.error || new Error("Capture queue transaction aborted"));
    transaction.onerror = () => reject(transaction.error);
  });
}

function clean(value, secrets) {
  if (Array.isArray(value)) return value.map((item) => clean(item, secrets));
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => {
      const name = key.toLowerCase().replace(/[^a-z0-9]/g, "");
      const secretField = ["apikey", "authorization", "accesstoken", "refreshtoken", "clientsecret", "password", "cookie"].includes(name);
      return [key, secretField ? "[REDACTED]" : clean(item, secrets)];
    }));
  }
  if (typeof value === "string") for (const secret of secrets.filter(Boolean)) value = value.split(secret).join("[REDACTED]");
  return value;
}

export function createCaptureClient({ backendUrl, getSecrets = () => [], onStatus = console.warn }) {
  let queue;
  let running;
  let timer;
  const database = () => queue ||= openQueue().catch((error) => { queue = null; throw error; });
  const report = (status) => { try { onStatus(status); } catch {} };
  async function flush() {
    if (running) return running;
    running = (async () => {
      const db = await database();
      while (true) {
        const records = await transact(db, "readonly", (store) => store.index("status").getAll("pending", 100));
        if (!records.length) break;
        for (const record of records) {
          try {
            const response = await fetch(`${backendUrl().replace(/\/+$/, "")}/api/capture/events`, {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify(record.event), signal: AbortSignal.timeout(15000),
            });
            if ([400, 409, 413, 422].includes(response.status)) {
              await transact(db, "readwrite", (store) => store.put({ ...record, status: "rejected", rejected: response.status }));
              report({ state: "rejected", event_id: record.event_id, status: response.status });
              continue;
            }
            if (!response.ok) throw new Error(`Capture HTTP ${response.status}`);
            const acknowledgement = await response.json();
            if (acknowledgement.persisted !== true || acknowledgement.event_id !== record.event_id) throw new Error("Capture acknowledgement mismatch");
            await transact(db, "readwrite", (store) => store.delete(record.event_id));
            report({ state: "persisted", event_id: record.event_id });
          } catch (error) {
            report({ state: "pending", event_id: record.event_id, error: error.name });
            return;
          }
        }
      }
    })().catch((error) => report({ state: "queue_error", error: error.name })).finally(() => { running = null; });
    return running;
  }
  async function emit(interactionId, kind, payload, requestId = interactionId) {
    try {
      const event = clean({ schema_version: 1, event_id: newCaptureId(), interaction_id: interactionId, request_id: requestId, kind, occurred_at: new Date().toISOString(), payload }, getSecrets());
      const encoded = JSON.stringify(event);
      if (new TextEncoder().encode(encoded).length > 2 * 1024 * 1024) throw new Error("CaptureEventTooLarge");
      await transact(await database(), "readwrite", (store) => store.add({ event_id: event.event_id, status: "pending", event: JSON.parse(encoded) }));
      void flush();
      return event;
    } catch (error) {
      report({ state: "not_queued", kind, error: error.name });
      return null;
    }
  }
  function start() {
    if (timer) return;
    window.addEventListener("online", flush);
    timer = setInterval(flush, 30000);
    void flush();
  }
  function stop() {
    clearInterval(timer); timer = null; window.removeEventListener("online", flush);
  }
  async function pending() {
    return transact(await database(), "readonly", (store) => store.count());
  }
  return { emit, flush, start, stop, pending };
}

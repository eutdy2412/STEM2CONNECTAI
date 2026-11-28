const configuredBaseUrl = import.meta.env?.VITE_API_BASE_URL ?? "";

export function createInactivityTimer(callback, delay, scheduler = globalThis) {
  let timerId;
  const reset = () => {
    if (timerId !== undefined) scheduler.clearTimeout(timerId);
    timerId = scheduler.setTimeout(callback, delay);
  };
  const clear = () => {
    if (timerId === undefined) return;
    scheduler.clearTimeout(timerId);
    timerId = undefined;
  };
  reset();
  return { reset, clear };
}

export function apiUrl(path, baseUrl = configuredBaseUrl) {
  const base = baseUrl.replace(/\/+$/, "");
  const route = path.startsWith("/") ? path : `/${path}`;
  return `${base}${route}`;
}

export function decodeSSEFrame(frame) {
  let event = "message";
  const data = [];
  for (const line of frame.split(/\r?\n/)) {
    if (!line || line.startsWith(":")) continue;
    const separator = line.indexOf(":");
    const field = separator < 0 ? line : line.slice(0, separator);
    const value = separator < 0 ? "" : line.slice(separator + 1).replace(/^ /, "");
    if (field === "event") event = value || "message";
    if (field === "data") data.push(value);
  }
  if (!data.length) return null;
  const raw = data.join("\n");
  let payload = raw;
  try {
    payload = JSON.parse(raw);
  } catch {
    // The SSE contract permits plain-text data as well as JSON.
  }
  return { event, data: payload };
}

export function splitSSEFrames(buffer) {
  const normalized = buffer.replace(/\r\n/g, "\n");
  const frames = normalized.split("\n\n");
  const remainder = frames.pop() ?? "";
  return {
    events: frames.map(decodeSSEFrame).filter(Boolean),
    remainder,
  };
}

export async function consumeSSE(response, onEvent) {
  if (!response.body) throw new Error("The response stream is unavailable.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      pending += decoder.decode(value, { stream: !done });
      const parsed = splitSSEFrames(pending);
      pending = parsed.remainder;
      for (const event of parsed.events) {
        if (onEvent(event) === false) {
          await reader.cancel();
          return;
        }
      }
      if (done) break;
    }
    if (pending.trim()) {
      const finalEvent = decodeSSEFrame(pending);
      if (finalEvent) onEvent(finalEvent);
    }
  } finally {
    reader.releaseLock();
  }
}

export async function loadCatalog({ signal } = {}) {
  return fetch(apiUrl("/api/catalog"), {
    headers: { Accept: "application/json" },
    signal,
  });
}

export async function postChat(payload, { signal } = {}) {
  return fetch(apiUrl("/api/chat"), {
    method: "POST",
    headers: {
      Accept: "text/event-stream, application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
    signal,
  });
}

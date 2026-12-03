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

function waitForRetry(delay, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(signal.reason ?? new DOMException("The operation was aborted.", "AbortError"));
      return;
    }

    const finish = () => {
      signal?.removeEventListener("abort", abort);
      resolve();
    };
    const timerId = globalThis.setTimeout(finish, delay);
    const abort = () => {
      globalThis.clearTimeout(timerId);
      signal.removeEventListener("abort", abort);
      reject(signal.reason ?? new DOMException("The operation was aborted.", "AbortError"));
    };
    signal?.addEventListener("abort", abort, { once: true });
  });
}

export async function waitForApiReady({
  signal,
  fetchImpl = globalThis.fetch,
  wait = waitForRetry,
  pollIntervalMs = 5000,
  requestTimeoutMs = 4500,
  maxAttempts = Number.POSITIVE_INFINITY,
} = {}) {
  let attempts = 0;
  while (attempts < maxAttempts) {
    attempts += 1;
    if (signal?.aborted) {
      throw signal.reason ?? new DOMException("The operation was aborted.", "AbortError");
    }

    let response;
    const checkStartedAt = Date.now();
    const checkController = new AbortController();
    const checkTimeout = globalThis.setTimeout(() => checkController.abort(), requestTimeoutMs);
    const abortCheck = () => checkController.abort(signal.reason);
    signal?.addEventListener("abort", abortCheck, { once: true });
    try {
      response = await fetchImpl(
        apiUrl("/api/health"),
        {
          cache: "no-store",
          headers: { Accept: "application/json" },
          signal: checkController.signal,
        },
      );
    } catch (error) {
      if (signal?.aborted) throw error;
      if (!(error instanceof TypeError) && error?.name !== "AbortError") throw error;
    } finally {
      globalThis.clearTimeout(checkTimeout);
      signal?.removeEventListener("abort", abortCheck);
    }

    if (response?.ok) {
      const payload = await response.json();
      if (payload?.status !== "ok") {
        throw new Error("The health endpoint returned an unexpected response.");
      }
      return;
    }

    if (response && response.status < 500) {
      throw new Error(`The health endpoint returned HTTP ${response.status}.`);
    }
    const nextCheckDelay = Math.max(0, pollIntervalMs - (Date.now() - checkStartedAt));
    if (attempts < maxAttempts) await wait(nextCheckDelay, signal);
  }
  throw new Error(`The health endpoint did not become ready after ${maxAttempts} checks.`);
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

export async function postDocumentChat(payload, { signal, fetchImpl = globalThis.fetch } = {}) {
  const form = new FormData();
  form.append("file", payload.file, payload.file.name);
  form.append("chat_id", payload.chat_id);
  form.append("question", payload.question);
  form.append("history", JSON.stringify(payload.history ?? []));
  form.append("ui_language", payload.ui_language);
  form.append("system_prompt", payload.system_prompt ?? "");
  form.append("answer_instructions", payload.answer_instructions ?? "");
  if (payload.document_use_textbook) {
    form.append("document_use_textbook", "true");
    form.append("grade", String(payload.grade));
    form.append("subject_id", payload.subject_id);
    form.append("source_limit", String(payload.source_limit ?? 5));
  }
  if (Number.isInteger(payload.document_page_start)) {
    form.append("document_page_start", String(payload.document_page_start));
  }
  if (Number.isInteger(payload.document_page_end)) {
    form.append("document_page_end", String(payload.document_page_end));
  }
  return fetchImpl(apiUrl("/api/document-chat"), {
    method: "POST",
    headers: { Accept: "text/event-stream, application/json" },
    body: form,
    signal,
  });
}

export async function postQuestionSplit(payload, { signal, fetchImpl = globalThis.fetch } = {}) {
  return fetchImpl(apiUrl("/api/questions/split"), {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
    signal,
  });
}

export async function postFeedback(payload, { signal, fetchImpl = globalThis.fetch } = {}) {
  const body = {
    request_id: payload.request_id,
    rating: payload.rating,
  };
  if (typeof payload.reason === "string" && payload.reason.trim()) {
    body.reason = payload.reason.trim();
  }
  return fetchImpl(apiUrl("/api/feedback"), {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
    signal,
  });
}

import test from "node:test";
import assert from "node:assert/strict";
import {
  createChat,
  groupChatsByActivity,
  isClarificationResponse,
  isMissingTextbookSelection,
  MAX_ANSWER_INSTRUCTIONS_LENGTH,
  MAX_SYSTEM_PROMPT_LENGTH,
  normalizeChatTitle,
  nonEmptyChats,
  parseExplicitPageRange,
  pageExplainRequest,
  pageExplainRetryTarget,
  persistedChatState,
  readSavedState,
  renameActionForKey,
  safeSourceUrl,
  shortChatTitle,
  sourceCatalogLabel,
  sourcePageLabel,
  sourceQuestion,
  validCitationNumbers,
} from "../src/model.js";
import {
  apiUrl,
  createInactivityTimer,
  decodeSSEFrame,
  postDocumentChat,
  postFeedback,
  postQuestionSplit,
  splitSSEFrames,
  waitForApiReady,
} from "../src/api.js";
import { COPY, imageStatusWarning } from "../src/i18n.js";
import { scrollBehaviorForMotion } from "../src/motion.js";

test("reduced motion makes scroll changes instant", () => {
  assert.equal(scrollBehaviorForMotion(true), "instant");
  assert.equal(scrollBehaviorForMotion(false), "smooth");
});

test("Textbook mode requires both grade and subject while General mode does not", () => {
  assert.equal(isMissingTextbookSelection("textbook", "", ""), true);
  assert.equal(isMissingTextbookSelection("textbook", "7", ""), true);
  assert.equal(isMissingTextbookSelection("textbook", "", "math"), true);
  assert.equal(isMissingTextbookSelection("textbook", "7", "math"), false);
  assert.equal(isMissingTextbookSelection("general", "", ""), false);
});

test("saved prompt preferences are restored and bounded", () => {
  const saved = readSavedState({
    getItem: () => JSON.stringify({
      systemPrompt: "s".repeat(MAX_SYSTEM_PROMPT_LENGTH + 1),
      answerInstructions: "a".repeat(MAX_ANSWER_INSTRUCTIONS_LENGTH + 1),
    }),
  });
  assert.equal(saved.systemPrompt.length, MAX_SYSTEM_PROMPT_LENGTH);
  assert.equal(saved.answerInstructions.length, MAX_ANSWER_INSTRUCTIONS_LENGTH);
  assert.equal(readSavedState({
    getItem: () => JSON.stringify({ systemPrompt: 42, answerInstructions: null }),
  }).systemPrompt, "");
});

test("Medle reader labels distinguish unknown pages and ranges", () => {
  assert.equal(sourcePageLabel({ page_known: false, page: "42" }), "Page unknown");
  assert.equal(sourcePageLabel({ page_known: true, page: "42" }), "Page unknown");
  assert.equal(
    sourcePageLabel({
      page_known: true,
      page: "42",
      page_label: "Medle page 42",
    }),
    "Medle page 42",
  );
  assert.equal(
    sourcePageLabel({
      page_known: true,
      page: "42",
      page_end: "43",
      page_label: "Medle pages 42–43",
    }),
    "Medle pages 42–43",
  );
  assert.equal(
    sourcePageLabel({ page_known: true, page: "42", page_label: "Medle page 43" }),
    "Page unknown",
  );
  assert.equal(
    sourcePageLabel({ page_known: true, page: "0" }, "mn"),
    "Хуудас тодорхойгүй",
  );
});

test("uploaded PDF sources expose verified physical page labels", () => {
  const source = {
    source_type: "uploaded_document",
    document_name: "worksheet.pdf",
    page_known: true,
    page: "19",
    page_end: "19",
  };
  assert.equal(sourcePageLabel(source), "PDF page 19");
  assert.equal(sourcePageLabel(source, "mn"), "PDF-ийн 19-р хуудас");
  assert.equal(sourceCatalogLabel(source, { grades: [] }), "worksheet.pdf");
  assert.equal(
    sourcePageLabel({ ...source, page_end: "20" }),
    "Page unknown",
  );
});

test("PDF chat sends the document as multipart without setting a content type manually", async () => {
  const file = new Blob(["%PDF-test"], { type: "application/pdf" });
  Object.defineProperty(file, "name", { value: "worksheet.pdf" });
  let captured;
  const response = { ok: true };
  const result = await postDocumentChat({
    file,
    chat_id: "chat-1",
    question: "Answer every question from Соёл.",
    history: [{ role: "user", text: "Keep it short." }],
    ui_language: "mn",
    system_prompt: "Be accurate.",
    answer_instructions: "Use concise sentences.",
    document_page_start: 18,
    document_page_end: 33,
  }, {
    fetchImpl: async (...args) => {
      captured = args;
      return response;
    },
  });

  assert.equal(result, response);
  assert.equal(captured[0], "/api/document-chat");
  assert.equal(captured[1].method, "POST");
  assert.equal(captured[1].headers.Accept, "text/event-stream, application/json");
  assert.equal(captured[1].headers["Content-Type"], undefined);
  assert.equal(captured[1].body.get("file").name, "worksheet.pdf");
  assert.equal(captured[1].body.get("question"), "Answer every question from Соёл.");
  assert.equal(captured[1].body.get("document_page_start"), "18");
  assert.equal(captured[1].body.get("document_page_end"), "33");
  assert.equal(captured[1].body.get("document_use_textbook"), null);
  assert.deepEqual(JSON.parse(captured[1].body.get("history")), [
    { role: "user", text: "Keep it short." },
  ]);
});

test("PDF chat sends selected textbook options only when enabled", async () => {
  const file = new Blob(["%PDF-test"], { type: "application/pdf" });
  Object.defineProperty(file, "name", { value: "worksheet.pdf" });
  let captured;
  await postDocumentChat({
    file,
    chat_id: "chat-1",
    question: "Answer every task.",
    history: [],
    ui_language: "en",
    document_use_textbook: true,
    grade: 11,
    subject_id: "grade-11-book-258",
    source_limit: 7,
  }, {
    fetchImpl: async (...args) => {
      captured = args;
      return { ok: true };
    },
  });

  assert.equal(captured[1].body.get("document_use_textbook"), "true");
  assert.equal(captured[1].body.get("grade"), "11");
  assert.equal(captured[1].body.get("subject_id"), "grade-11-book-258");
  assert.equal(captured[1].body.get("source_limit"), "7");
});

test("page-explain request targets only a verified exact Medle page or range", () => {
  assert.equal(COPY.en.explainThisPage, "Explain this page");
  assert.equal(COPY.mn.explainThisPage, "Энэ хуудсыг тайлбарлах");
  assert.equal(COPY.en.explainThesePages, "Explain these pages");
  assert.equal(COPY.mn.explainThesePages, "Эдгээр хуудсыг тайлбарлах");
  assert.deepEqual(
    pageExplainRequest({
      page_known: true,
      page: "42",
      page_label: "Medle page 42",
    }),
    {
      question: "Explain the content on Medle page 42.",
      page_start: 42,
      page_end: 42,
    },
  );
  assert.deepEqual(
    pageExplainRequest({
      page_known: true,
      page: "42",
      page_end: "43",
      page_label: "Medle pages 42–43",
    }, "mn"),
    {
      question: "Medle-ийн 42–43-р хуудсан дахь агуулгыг тайлбарлана уу.",
      page_start: 42,
      page_end: 43,
    },
  );
  assert.equal(pageExplainRequest({ page_known: false, page: "42" }), null);
  assert.equal(
    pageExplainRequest({
      page_known: true,
      page: "42",
      page_end: "bad",
      page_label: "Medle page 42",
    }),
    null,
  );
  assert.equal(
    pageExplainRequest({
      page_known: true,
      page: "42",
      page_end: "62",
      page_label: "Medle pages 42–62",
    }),
    null,
  );
});

test("explicit page-range requests detect romanized Mongolian, Cyrillic, and English", () => {
  assert.deepEqual(
    parseExplicitPageRange("nomnii 54-59r huudsiig tailbarla"),
    { page_start: 54, page_end: 59, valid: true },
  );
  assert.deepEqual(
    parseExplicitPageRange("Номын 54–59-р хуудсыг тайлбарла"),
    { page_start: 54, page_end: 59, valid: true },
  );
  assert.deepEqual(
    parseExplicitPageRange("Explain pages 54 to 59"),
    { page_start: 54, page_end: 59, valid: true },
  );
  assert.deepEqual(
    parseExplicitPageRange("solve everything in the soyl buleg so page 18 to 33"),
    { page_start: 18, page_end: 33, valid: true },
  );
  assert.deepEqual(
    parseExplicitPageRange("Explain page 54"),
    { page_start: 54, page_end: 54, valid: true },
  );
  assert.equal(parseExplicitPageRange("Explain the 54–59 year trend"), null);
});

test("explicit page-range requests reject invalid or oversized ranges", () => {
  assert.deepEqual(
    parseExplicitPageRange("Explain pages 0–59"),
    { page_start: 0, page_end: 59, valid: false },
  );
  assert.deepEqual(
    parseExplicitPageRange("54-75r huudsiig tailbarla"),
    { page_start: 54, page_end: 75, valid: false },
  );
  assert.deepEqual(
    parseExplicitPageRange("Explain pages 59-54"),
    { page_start: 59, page_end: 54, valid: false },
  );
});

test("source links only allow absolute HTTPS URLs", () => {
  assert.equal(safeSourceUrl("https://medle.mn/book/10"), "https://medle.mn/book/10");
  assert.equal(safeSourceUrl("javascript:alert(1)"), "");
  assert.equal(safeSourceUrl("//medle.mn/book/10"), "");
});

test("sources heading safely handles an empty selection and reads its question", () => {
  assert.equal(sourceQuestion(null), "");
  assert.equal(sourceQuestion({ question: "What is force?" }), "What is force?");
});

test("source catalog labels use subject and grade, never an official book title", () => {
  const catalog = {
    grades: [{
      grade: "10",
      subjects: [{
        subject_id: "grade-10-book-258",
        book_id: "258",
        book_label: { en: "Physics · Grade 10", mn: "Физик · 10-р анги" },
        name: { en: "Physics", mn: "Физик" },
      }],
    }],
  };
  assert.equal(
    sourceCatalogLabel({ grade: "10", book_id: "258" }, catalog, "en"),
    "Physics · Grade 10",
  );
  assert.equal(
    sourceCatalogLabel({ grade: "10", book_id: "258" }, catalog, "mn"),
    "Физик · 10-р анги",
  );
});

test("history groups use the localized activity buckets without empty sections", () => {
  const now = new Date(2026, 10, 26, 12).getTime();
  const atDay = (day) => new Date(2026, 10, day, 9).getTime();
  const groups = groupChatsByActivity([
    { id: "today", updatedAt: atDay(26) },
    { id: "yesterday", updatedAt: atDay(25) },
    { id: "week", updatedAt: atDay(20) },
    { id: "month", updatedAt: atDay(1) },
    { id: "older", updatedAt: new Date(2026, 9, 20).getTime() },
  ], now);
  assert.deepEqual(groups.map(({ key, chats }) => [key, chats.map(({ id }) => id)]), [
    ["today", ["today"]],
    ["yesterday", ["yesterday"]],
    ["previous7Days", ["week"]],
    ["previous30Days", ["month"]],
    ["older", ["older"]],
  ]);
});

test("citations only link to sources supplied for that answer", () => {
  assert.deepEqual(
    [...validCitationNumbers("Claim [1], unsupported [8].", [{ n: 1 }])],
    [1],
  );
});

test("citation matching tolerates missing answer and source fields", () => {
  assert.deepEqual([...validCitationNumbers(undefined, null)], []);
  assert.deepEqual([...validCitationNumbers("[1]", [{ n: 1 }, null])], [1]);
});

test("clarification rendering uses the explicit completed-message outcome", () => {
  assert.equal(isClarificationResponse({ status: "done", text: "Which formula do you mean?" }), false);
  assert.equal(isClarificationResponse({
    status: "done",
    outcome: "clarification",
    text: "Please clarify the formula.",
  }), true);
  assert.equal(isClarificationResponse({
    status: "done",
    outcome: "answered",
    text: "Is this the formula?",
  }), false);
  assert.equal(isClarificationResponse({
    status: "done",
    outcome: "not_found",
    text: "Could you clarify?",
  }), false);
  assert.equal(isClarificationResponse({ status: "writing", text: "Which formula do you mean?" }), false);
  assert.equal(isClarificationResponse({ status: "done", text: "Claim [1]?" }), false);
  assert.equal(isClarificationResponse({ status: "done", text: "What do you mean? What topic?" }), false);
});

test("image status warnings distinguish text-only and partial image context", () => {
  assert.match(
    imageStatusWarning({ status: "text_only", warning: "missing" }, "en"),
    /uses textbook text only/,
  );
  assert.match(
    imageStatusWarning({ status: "partial", warning: "limit" }, "mn"),
    /хэмжээний хязгаараас хэтэрсэн/,
  );
  assert.equal(imageStatusWarning({ status: "used" }, "en"), "");
});

test("SSE frame parser handles JSON payloads and incomplete chunks", () => {
  const first = splitSSEFrames('event: status\r\ndata: {"stage":"searching"}\r\n\r\n');
  assert.deepEqual(first.events, [{ event: "status", data: { stage: "searching" } }]);
  const partial = splitSSEFrames('event: sources\ndata: {"sources":[');
  assert.deepEqual(partial.events, []);
  const complete = splitSSEFrames(`${partial.remainder}{"n":1}]}\n\n`);
  assert.deepEqual(complete.events[0], {
    event: "sources",
    data: { sources: [{ n: 1 }] },
  });
  assert.deepEqual(decodeSSEFrame("data: first\ndata: second"), {
    event: "message",
    data: "first\nsecond",
  });
});

test("saved state tolerates unavailable storage and creates an empty chat", () => {
  assert.equal(readSavedState({ getItem: () => { throw new Error("blocked"); } }), null);
  const chat = createChat("10", "grade-10-book-258");
  assert.equal(chat.grade, "10");
  assert.equal(chat.subjectId, "grade-10-book-258");
  assert.deepEqual(chat.messages, []);
  assert.equal(shortChatTitle("This is an example of a question that is too long to fit"), "This is an example of a question that…");
});

test("empty chats are omitted from history and persisted state", () => {
  const empty = createChat("10", "grade-10-book-258");
  empty.updatedAt = 30;
  const older = { id: "older", draft: "", messages: [{ role: "user", text: "Q" }], updatedAt: 10 };
  const recent = { id: "recent", draft: "", messages: [{ role: "user", text: "Q2" }], updatedAt: 20 };
  assert.deepEqual(nonEmptyChats([empty, older, recent]).map((chat) => chat.id), ["older", "recent"]);
  assert.deepEqual(persistedChatState([empty, older, recent], empty.id), {
    chats: [recent, older],
    activeChatId: "recent",
  });
  assert.deepEqual(persistedChatState([empty], empty.id), { chats: [], activeChatId: "" });
  const restored = readSavedState({
    getItem: () => JSON.stringify({
      chats: [empty, older],
      activeChatId: empty.id,
      tutorialCompleted: true,
    }),
  });
  assert.deepEqual(restored.chats.map((chat) => chat.id), ["older"]);
  assert.equal(restored.tutorialCompleted, true);
});

test("renaming trims titles, caps them at 80 characters, and preserves empty names", () => {
  assert.equal(normalizeChatTitle("  A title  "), "A title");
  assert.equal(normalizeChatTitle(" ".repeat(5), "Existing title"), "Existing title");
  assert.equal(normalizeChatTitle("N".repeat(90)).length, 80);
  assert.equal(renameActionForKey("Enter"), "save");
  assert.equal(renameActionForKey("Escape"), "cancel");
  assert.equal(renameActionForKey("Enter", true), "");
});

test("saved in-flight answers become stopped after a reload", () => {
  const saved = readSavedState({
    getItem: () => JSON.stringify({
      chats: [{
        id: "c1",
        draft: "",
        messages: [
          { id: "a1", role: "assistant", status: "writing", text: "Partial" },
          { id: "a2", role: "assistant", status: "splitting", text: "" },
          { id: "a3", role: "assistant", status: "queued", text: "" },
          { id: "a4", role: "assistant", status: "reading", text: "" },
        ],
      }],
    }),
  });
  assert.equal(saved.chats[0].messages[0].status, "stopped");
  assert.equal(saved.chats[0].messages[0].text, "Partial");
  assert.equal(saved.chats[0].messages[1].status, "stopped");
  assert.equal(saved.chats[0].messages[2].status, "stopped");
  assert.equal(saved.chats[0].messages[3].status, "stopped");
});

test("page-explain retry restores its original book after a selection change and reload", () => {
  const pageTarget = {
    question: "Explain the content on Medle pages 42–43.",
    page_start: 42,
    page_end: 43,
  };
  const saved = readSavedState({
    getItem: () => JSON.stringify({
      chats: [{
        id: "c1",
        grade: "11",
        subjectId: "grade-11-book-269",
        draft: "",
        messages: [{
          id: "a1",
          role: "assistant",
          status: "error",
          mode: "page_explain",
          question: pageTarget.question,
          pageTarget,
          targetGrade: "10",
          targetSubjectId: "grade-10-book-258",
        }],
      }],
    }),
  });
  assert.equal(saved.chats[0].messages[0].mode, "page_explain");
  assert.deepEqual(saved.chats[0].messages[0].pageTarget, pageTarget);
  assert.deepEqual(pageExplainRetryTarget(saved.chats[0].messages[0]), {
    pageTarget,
    grade: "10",
    subjectId: "grade-10-book-258",
  });
  assert.equal(pageExplainRetryTarget({
    mode: "page_explain",
    pageTarget,
  }), null);
});

test("SSE inactivity timer restarts after activity and clears on completion", () => {
  let nextId = 0;
  const timers = new Map();
  const scheduler = {
    setTimeout(callback, delay) {
      const id = ++nextId;
      timers.set(id, { callback, delay });
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
  };
  let timedOut = false;
  const timer = createInactivityTimer(() => { timedOut = true; }, 30000, scheduler);
  const initialId = [...timers.keys()][0];
  timer.reset();
  assert.equal(timers.has(initialId), false);
  assert.equal(timers.size, 1);
  const [resetId, resetTimer] = [...timers.entries()][0];
  assert.equal(resetTimer.delay, 30000);
  resetTimer.callback();
  assert.equal(timedOut, true);
  timer.clear();
  assert.equal(timers.has(resetId), false);
});

test("API URLs support an optional base URL without embedding credentials", () => {
  assert.equal(apiUrl("/api/catalog", "https://api.example/"), "https://api.example/api/catalog");
  assert.equal(apiUrl("api/chat", ""), "/api/chat");
});

test("question splitting posts only the input text and UI language", async () => {
  let request;
  const expectedResponse = { ok: true, json: async () => ({ questions: ["What is force?"] }) };

  const response = await postQuestionSplit(
    { question: "What is force?", ui_language: "mn" },
    {
      signal: new AbortController().signal,
      fetchImpl: async (url, options) => {
        request = { url, options };
        return expectedResponse;
      },
    },
  );

  assert.equal(response, expectedResponse);
  assert.equal(request.url, "/api/questions/split");
  assert.equal(request.options.method, "POST");
  assert.equal(request.options.headers.Accept, "application/json");
  assert.deepEqual(JSON.parse(request.options.body), {
    question: "What is force?",
    ui_language: "mn",
  });
  assert.ok(request.options.signal instanceof AbortSignal);
});

test("answer feedback posts the request ID, rating, and optional reason", async () => {
  let request;
  const expectedResponse = { ok: true };
  const response = await postFeedback(
    { request_id: "request-123", rating: "down", reason: " Wrong page " },
    {
      fetchImpl: async (url, options) => {
        request = { url, options };
        return expectedResponse;
      },
    },
  );

  assert.equal(response, expectedResponse);
  assert.equal(request.url, "/api/feedback");
  assert.equal(request.options.method, "POST");
  assert.equal(request.options.headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(request.options.body), {
    request_id: "request-123",
    rating: "down",
    reason: "Wrong page",
  });
});

test("API readiness retries temporary failures every five seconds until ready", async () => {
  const requests = [];
  const waits = [];
  const responses = [
    { ok: false, status: 503 },
    { ok: false, status: 502 },
    { ok: true, status: 200, json: async () => ({ status: "ok" }) },
  ];

  await waitForApiReady({
    fetchImpl: async (url, options) => {
      requests.push({ url, options });
      return responses.shift();
    },
    wait: async (delay) => waits.push(delay),
  });

  assert.deepEqual(requests.map(({ url }) => url), ["/api/health", "/api/health", "/api/health"]);
  assert.deepEqual(waits, [5000, 5000]);
  assert.equal(requests[0].options.headers.Accept, "application/json");
});

test("API readiness stops after the configured number of checks", async () => {
  const waits = [];
  let attempts = 0;

  await assert.rejects(
    waitForApiReady({
      maxAttempts: 2,
      fetchImpl: async () => {
        attempts += 1;
        return { ok: false, status: 503 };
      },
      wait: async (delay) => waits.push(delay),
    }),
    /after 2 checks/,
  );

  assert.equal(attempts, 2);
  assert.deepEqual(waits, [5000]);
});

test("API readiness retries temporary network errors and surfaces permanent responses", async () => {
  const waits = [];
  let attempts = 0;
  await waitForApiReady({
    fetchImpl: async () => {
      attempts += 1;
      if (attempts === 1) throw new TypeError("Network unavailable");
      return { ok: true, status: 200, json: async () => ({ status: "ok" }) };
    },
    wait: async (delay) => waits.push(delay),
  });
  assert.equal(attempts, 2);
  assert.deepEqual(waits, [5000]);

  await assert.rejects(
    waitForApiReady({
      fetchImpl: async () => ({ ok: false, status: 404 }),
      wait: async () => assert.fail("A permanent response must not be retried"),
    }),
    /HTTP 404/,
  );

  await assert.rejects(
    waitForApiReady({
      fetchImpl: async () => { throw new Error("Unexpected health-check failure"); },
      wait: async () => assert.fail("Unexpected errors must not be retried"),
    }),
    /Unexpected health-check failure/,
  );
});

test("API readiness keeps polling until the caller cancels", async () => {
  const controller = new AbortController();
  let attempts = 0;

  await assert.rejects(
    waitForApiReady({
      signal: controller.signal,
      fetchImpl: async () => {
        attempts += 1;
        return { ok: false, status: 503 };
      },
      wait: async (_delay, signal) => {
        if (attempts === 3) controller.abort();
        if (signal.aborted) throw signal.reason;
      },
    }),
    { name: "AbortError" },
  );
  assert.equal(attempts, 3);
});

test("API readiness retries a health check that stalls until its per-check timeout", async () => {
  let attempts = 0;
  const waits = [];
  let firstSignalAborted = false;

  await waitForApiReady({
    pollIntervalMs: 20,
    requestTimeoutMs: 5,
    wait: async (delay) => waits.push(delay),
    fetchImpl: async (_url, { signal }) => {
      attempts += 1;
      if (attempts === 1) {
        return new Promise((_, reject) => {
          signal.addEventListener("abort", () => {
            firstSignalAborted = true;
            reject(Object.assign(new Error("Health check timed out"), { name: "AbortError" }));
          }, { once: true });
        });
      }
      return { ok: true, status: 200, json: async () => ({ status: "ok" }) };
    },
  });

  assert.equal(firstSignalAborted, true);
  assert.equal(attempts, 2);
  assert.ok(waits[0] >= 0 && waits[0] < 20);
});

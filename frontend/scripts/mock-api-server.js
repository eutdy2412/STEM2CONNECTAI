import { createServer } from "node:http";

const port = Number(process.env.MOCK_API_PORT ?? 8001);
const requestCounts = new Map();

const starterQuestions = {
  en: [
    "Explain an important idea from this textbook.",
    "Give me a simple example from this subject.",
    "What should I remember about this topic?",
  ],
  mn: [
    "Энэ сурах бичгийн нэг чухал санааг тайлбарлаач.",
    "Энэ хичээлээс энгийн жишээ хэлж өгөөч.",
    "Энэ сэдвийн талаар юуг санах хэрэгтэй вэ?",
  ],
};

const books = [
  [10, "257", "Биологи", "Biology", "Биологи"],
  [10, "260", "Хими", "Chemistry", "Хими"],
  [10, "259", "Газарзүй", "Geography", "Газарзүй"],
  [10, "262", "Монголын түүх", "History", "Монголын түүх"],
  [10, "258", "Физик", "Physics", "Физик"],
  [10, "461", "Нийгэм судлал", "Social Studies", "Нийгэм судлал"],
  [11, "417", "Биологи", "Biology", "Биологи"],
  [11, "271", "Хими", "Chemistry", "Хими"],
  [11, "270", "Газарзүй", "Geography", "Газарзүй"],
  [11, "485", "Монголын түүх", "History", "Монголын түүх"],
  [11, "269", "Физик", "Physics", "Физик"],
  [11, "7", "Нийгэм судлал", "Social Studies", "Нийгэм судлал"],
];

const catalog = {
  grades: [10, 11].map((grade) => ({
    grade,
    subjects: books
      .filter(([bookGrade]) => bookGrade === grade)
      .map(([, bookId, subject, englishName, mongolianName]) => ({
        id: `grade-${grade}-book-${bookId}`,
        subject_id: `grade-${grade}-book-${bookId}`,
        book_id: bookId,
        subject,
        source_subject: subject,
        name: { en: englishName, mn: mongolianName },
        book_label: {
          en: `${englishName} · Grade ${grade}`,
          mn: `${mongolianName} · ${grade}-р анги`,
        },
        book_label_kind: "catalog",
        book_label_is_official: false,
        starter_questions: starterQuestions,
      })),
  })),
};
const subjectsById = new Map(
  catalog.grades.flatMap(({ subjects }) => subjects.map((subject) => [subject.subject_id, subject])),
);

function sendJson(response, status, value) {
  response.writeHead(status, { "content-type": "application/json; charset=utf-8" });
  response.end(JSON.stringify(value));
}

function sendEvent(response, event, data) {
  if (!response.destroyed) response.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
}

function sendSources(response, page = "45", pageKnown = true, payload = {}) {
  const selectedSubject = subjectsById.get(payload.subject_id) ?? subjectsById.get("grade-10-book-258");
  const grade = String(payload.grade ?? selectedSubject.subject_id.match(/^grade-(\d+)/)?.[1] ?? "10");
  const sourcePage = pageKnown && /^\d+$/.test(String(page)) ? String(page) : null;
  sendEvent(response, "sources", {
    sources: [
      {
        n: 1,
        source_id: "mock-source-1",
        page: sourcePage,
        page_end: null,
        page_known: pageKnown,
        page_kind: "medle_reader_label",
        page_label: sourcePage ? `Medle page ${sourcePage}` : null,
        grade,
        subject: selectedSubject.subject,
        book_id: selectedSubject.book_id,
        excerpt: "A sample textbook excerpt with useful details.",
      },
      {
        n: 2,
        source_id: "mock-source-2",
        page: "46",
        page_end: null,
        page_known: true,
        page_kind: "medle_reader_label",
        page_label: "Medle page 46",
        grade,
        subject: selectedSubject.subject,
        book_id: selectedSubject.book_id,
        excerpt: "A second sample textbook excerpt.",
      },
    ],
  });
}

async function streamAnswer(response, answer = "A sample answer based on the selected textbook [1].", payload = {}) {
  sendEvent(response, "status", { stage: "searching" });
  await new Promise((resolve) => setTimeout(resolve, 80));
  sendSources(response, "45", true, payload);
  sendEvent(response, "status", { stage: "writing" });
  for (const text of answer.match(/.{1,14}/gs) ?? []) {
    sendEvent(response, "delta", { text });
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  sendEvent(response, "done", { status: "done", title: "Textbook question" });
  response.end();
}

const server = createServer(async (request, response) => {
  const url = new URL(request.url ?? "/", `http://127.0.0.1:${port}`);
  if (request.method === "GET" && url.pathname === "/api/health") {
    return sendJson(response, 200, { status: "ok" });
  }
  if (request.method === "GET" && url.pathname === "/api/catalog") {
    return sendJson(response, 200, catalog);
  }
  if (request.method === "GET" && url.pathname === "/__mock/requests") {
    return sendJson(response, 200, { total: [...requestCounts.values()].reduce((sum, count) => sum + count, 0) });
  }
  if (request.method !== "POST" || url.pathname !== "/api/chat") {
    return sendJson(response, 404, { code: "not_found" });
  }

  let body = "";
  for await (const chunk of request) body += chunk;
  let payload;
  try {
    payload = JSON.parse(body);
  } catch {
    return sendJson(response, 400, { code: "invalid" });
  }

  const question = typeof payload.question === "string" ? payload.question : "";
  requestCounts.set(question, (requestCounts.get(question) ?? 0) + 1);
  response.writeHead(200, {
    "content-type": "text/event-stream; charset=utf-8",
    "cache-control": "no-cache, no-transform",
    connection: "keep-alive",
  });

  if (question.includes("mock:not-found")) {
    sendEvent(response, "status", { stage: "searching" });
    sendEvent(response, "done", { status: "not_found" });
    return response.end();
  }
  if (question.includes("mock:retry") && requestCounts.get(question) === 1) {
    sendEvent(response, "error", { code: "server" });
    return response.end();
  }
  if (question.includes("mock:slow")) {
    sendEvent(response, "status", { stage: "searching" });
    sendSources(response, "45", true, payload);
    sendEvent(response, "status", { stage: "writing" });
    sendEvent(response, "delta", { text: "A partial streamed answer" });
    const keepAlive = setInterval(() => {
      if (response.destroyed) clearInterval(keepAlive);
      else response.write(": keep-alive\n\n");
    }, 1000);
    response.on("close", () => clearInterval(keepAlive));
    return;
  }
  if (question.includes("mock:language")) {
    sendEvent(response, "status", { stage: "searching" });
    await new Promise((resolve) => setTimeout(resolve, 350));
    sendSources(response, "45", true, payload);
    sendEvent(response, "status", { stage: "writing" });
    sendEvent(response, "delta", { text: "The original answer " });
    await new Promise((resolve) => setTimeout(resolve, 120));
    sendEvent(response, "delta", { text: "continues in English [1]." });
    sendEvent(response, "done", { status: "done", title: "Language test" });
    return response.end();
  }
  if (question.includes("mock:unknown-page")) {
    sendEvent(response, "status", { stage: "searching" });
    sendSources(response, "", false, payload);
    sendEvent(response, "delta", { text: "The page number is unavailable [1]." });
    sendEvent(response, "done", { status: "done" });
    return response.end();
  }
  if (question.includes("mock:citation")) {
    return streamAnswer(response, "Two textbook facts are shown here [1] and [2].", payload);
  }
  if (question.includes("mock:math")) {
    return streamAnswer(response, "Inline $\\frac{3}{4}$ and display $$x^2 + y^2 = z^2$$; broken math: `$\\frac{broken$`.", payload);
  }
  if (question.includes("mock:unsafe")) {
    sendEvent(response, "status", { stage: "searching" });
    sendSources(response, "45", true, payload);
    sendEvent(response, "delta", { text: "<script>alert(1)</script>" });
    sendEvent(response, "done", { status: "done" });
    return response.end();
  }
  return streamAnswer(response, undefined, payload);
});

server.listen(port, "127.0.0.1", () => {
  process.stdout.write(`Mock tutor API listening on http://127.0.0.1:${port}\n`);
});

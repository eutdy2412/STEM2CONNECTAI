export const STORAGE_KEY = "textbook-tutor:state:v1";
export const MAX_QUESTION_LENGTH = 2000;
export const MAX_DOCUMENT_BYTES = 10 * 1024 * 1024;
export const MAX_SYSTEM_PROMPT_LENGTH = 2000;
export const MAX_ANSWER_INSTRUCTIONS_LENGTH = 1000;

const PAGE_CUE = String.raw`(?:\bpages?\b|\bhuud[a-z]*\b|хууд[^\s.,!?;:]*)`;
const PAGE_RANGE = String.raw`(\d+)(?:\s*(?:[-–—]|to|through)\s*(\d+))?`;
const PAGE_ORDINAL = String.raw`(?:\s*[-–—]?\s*(?:st|nd|rd|th|r|р))?`;
const PAGE_RANGE_PATTERNS = [
  new RegExp(`${PAGE_RANGE}${PAGE_ORDINAL}\\s*${PAGE_CUE}`, "iu"),
  new RegExp(`${PAGE_CUE}\\s*(?:no\\.?\\s*)?${PAGE_RANGE}`, "iu"),
];

export function createId() {
  return globalThis.crypto?.randomUUID?.() ??
    `chat-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export function createChat(grade = "", subjectId = "") {
  const now = Date.now();
  return {
    id: createId(),
    title: "",
    grade,
    subjectId,
    messages: [],
    draft: "",
    createdAt: now,
    updatedAt: now,
  };
}

export function isMissingTextbookSelection(answerMode, grade, subjectId) {
  return answerMode === "textbook" && (!grade || !subjectId);
}

export function nonEmptyChats(chats = []) {
  return chats.filter((chat) => Array.isArray(chat.messages) && chat.messages.length > 0);
}

export function persistedChatState(chats, activeChatId) {
  const savedChats = nonEmptyChats(chats).sort((left, right) => right.updatedAt - left.updatedAt);
  const savedActiveChatId = savedChats.some((chat) => chat.id === activeChatId)
    ? activeChatId
    : savedChats[0]?.id ?? "";
  return { chats: savedChats, activeChatId: savedActiveChatId };
}

export function normalizeChatTitle(value, fallback = "") {
  const title = typeof value === "string" ? value.trim().slice(0, 80) : "";
  return title || fallback;
}

export function renameActionForKey(key, isComposing = false) {
  if (isComposing) return "";
  if (key === "Enter") return "save";
  if (key === "Escape") return "cancel";
  return "";
}

export function shortChatTitle(question) {
  const normalized = question.trim().replace(/\s+/g, " ");
  if (normalized.length <= 40) return normalized;
  const withinLimit = normalized.slice(0, 40);
  const lastSpace = withinLimit.lastIndexOf(" ");
  return `${withinLimit.slice(0, lastSpace > 20 ? lastSpace : 40).trimEnd()}…`;
}

export function sourcePageLabel(source, language = "en") {
  const unknown = language === "mn" ? "Хуудас тодорхойгүй" : "Page unknown";
  if (source?.source_type === "uploaded_document") {
    const page = source?.page_known ? positivePage(source.page) : null;
    if (!page || source.page_end !== String(page)) return unknown;
    return language === "mn" ? `PDF-ийн ${page}-р хуудас` : `PDF page ${page}`;
  }
  if (!source?.page_known || typeof source.page_label !== "string") return unknown;
  const start = positivePage(source.page);
  if (!start) return unknown;
  const end = positivePage(source.page_end);
  const expected = end && end > start
    ? `Medle pages ${start}–${end}`
    : `Medle page ${start}`;
  return source.page_label === expected ? source.page_label : unknown;
}

export function pageExplainRequest(source, language = "en") {
  if (source?.page_known !== true) return null;
  const start = exactPageNumber(source.page);
  if (!start) return null;
  let end = start;
  if (source.page_end !== null && source.page_end !== undefined) {
    end = exactPageNumber(source.page_end);
    if (!end || end < start || end - start > 19) return null;
  }
  const pageLabel = end > start
    ? `Medle pages ${start}–${end}`
    : `Medle page ${start}`;
  if (source.page_label !== pageLabel) return null;
  const pages = end > start ? `${start}–${end}` : `${start}`;
  return {
    question: language === "mn"
      ? `Medle-ийн ${pages}-р хуудсан дахь агуулгыг тайлбарлана уу.`
      : `Explain the content on Medle page${end > start ? "s" : ""} ${pages}.`,
    page_start: start,
    page_end: end,
  };
}

export function parseExplicitPageRange(question) {
  if (typeof question !== "string") return null;
  const normalized = question.toLowerCase();
  const match = PAGE_RANGE_PATTERNS
    .map((pattern) => normalized.match(pattern))
    .find(Boolean);
  if (!match) return null;

  const pageStart = Number(match[1]);
  const pageEnd = Number(match[2] ?? match[1]);
  return {
    page_start: pageStart,
    page_end: pageEnd,
    valid: Number.isSafeInteger(pageStart)
      && Number.isSafeInteger(pageEnd)
      && pageStart > 0
      && pageEnd >= pageStart
      && pageEnd - pageStart <= 19,
  };
}

export function pageExplainRetryTarget(message) {
  if (
    message?.mode !== "page_explain"
    || typeof message.targetGrade !== "string"
    || !message.targetGrade.trim()
    || typeof message.targetSubjectId !== "string"
    || !message.targetSubjectId.trim()
    || !message.pageTarget
  ) return null;
  return {
    pageTarget: message.pageTarget,
    grade: message.targetGrade,
    subjectId: message.targetSubjectId,
  };
}

export function safeSourceUrl(value) {
  if (typeof value !== "string") return "";
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? url.href : "";
  } catch {
    return "";
  }
}

export function sourceQuestion(message) {
  return typeof message?.question === "string" ? message.question : "";
}

function positivePage(value) {
  const number = Number(value);
  return Number.isInteger(number) && number > 0 ? number : null;
}

function exactPageNumber(value) {
  if (typeof value !== "string" || !/^[1-9]\d*$/.test(value)) return null;
  const number = Number(value);
  return Number.isSafeInteger(number) ? number : null;
}

export function sourceCatalogLabel(source, catalog, language = "en") {
  if (source?.source_type === "uploaded_document") {
    return source.document_name || (language === "mn" ? "Оруулсан PDF" : "Uploaded PDF");
  }
  const grade = String(source?.grade ?? "");
  const subjectId = source?.book_id == null ? "" : String(source.book_id);
  for (const gradeEntry of catalog?.grades ?? []) {
    if (String(gradeEntry.grade) !== grade) continue;
    const match = (gradeEntry.subjects ?? []).find(
      (subject) => String(subject.book_id ?? "") === subjectId,
    );
    if (match?.name?.[language]) {
      const gradeName = language === "mn" ? `${grade}-р анги` : `Grade ${grade}`;
      return `${match.name[language]} · ${gradeName}`;
    }
  }
  const subject = source?.subject || (language === "mn" ? "Сурах бичиг" : "Textbook");
  const gradeName = language === "mn" ? `${grade}-р анги` : `Grade ${grade}`;
  return `${subject} · ${gradeName}`;
}

export function validCitationNumbers(answer, sources = []) {
  const available = new Set(
    (Array.isArray(sources) ? sources : [])
      .map((source) => Number(source?.n))
      .filter((number) => Number.isInteger(number) && number > 0),
  );
  const found = new Set();
  if (typeof answer !== "string") return found;
  for (const match of answer.matchAll(/\[(\d+)\]/g)) {
    const number = Number(match[1]);
    if (available.has(number)) found.add(number);
  }
  return found;
}

export function isClarificationResponse(message) {
  return message?.status === "done" && message?.outcome === "clarification";
}

export function groupChatsByActivity(chats = [], now = Date.now()) {
  const currentDate = new Date(now);
  const currentDay = Date.UTC(
    currentDate.getFullYear(),
    currentDate.getMonth(),
    currentDate.getDate(),
  );
  const groups = new Map();
  for (const chat of chats) {
    const updated = new Date(chat.updatedAt ?? chat.createdAt ?? 0);
    const updatedDay = Date.UTC(updated.getFullYear(), updated.getMonth(), updated.getDate());
    const daysAgo = Math.max(0, Math.floor((currentDay - updatedDay) / 86400000));
    const key = daysAgo === 0
      ? "today"
      : daysAgo === 1
        ? "yesterday"
        : daysAgo <= 7
          ? "previous7Days"
          : daysAgo <= 30
            ? "previous30Days"
            : "older";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(chat);
  }
  return [...groups].map(([key, entries]) => ({ key, chats: entries }));
}

export function readSavedState(storage) {
  try {
    const value = JSON.parse((storage ?? globalThis.localStorage).getItem(STORAGE_KEY) ?? "null");
    if (!value || typeof value !== "object") return null;
    const chats = Array.isArray(value.chats)
      ? value.chats.filter((chat) => (
        chat &&
        typeof chat.id === "string" &&
        Array.isArray(chat.messages) &&
        typeof chat.draft === "string" &&
        chat.messages.length > 0
      )).map((chat) => ({
        ...chat,
        messages: chat.messages.map((message) => (
          message?.role === "assistant"
          && ["queued", "searching", "reading", "splitting", "writing"].includes(message.status)
            ? { ...message, status: "stopped" }
            : message
        )),
      }))
      : [];
    return {
      chats,
      activeChatId: typeof value.activeChatId === "string" ? value.activeChatId : "",
      language: value.language === "en" ? "en" : "mn",
      theme: ["light", "dark", "system"].includes(value.theme) ? value.theme : "system",
      historyCollapsed: Boolean(value.historyCollapsed),
      tutorialCompleted: Boolean(value.tutorialCompleted),
      systemPrompt: typeof value.systemPrompt === "string"
        ? value.systemPrompt.slice(0, MAX_SYSTEM_PROMPT_LENGTH)
        : "",
      answerInstructions: typeof value.answerInstructions === "string"
        ? value.answerInstructions.slice(0, MAX_ANSWER_INSTRUCTIONS_LENGTH)
        : "",
      grade: value.grade == null ? "" : String(value.grade),
      subjectId: typeof value.subjectId === "string" ? value.subjectId : "",
    };
  } catch {
    return null;
  }
}

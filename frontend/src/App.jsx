import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import packageJson from "../package.json";
import {
  consumeSSE,
  createInactivityTimer,
  loadCatalog,
  postChat,
  postDocumentChat,
  postFeedback,
  postQuestionSplit,
  waitForApiReady,
} from "./api.js";
import { getCopy, imageStatusWarning } from "./i18n.js";
import { scrollBehaviorForMotion } from "./motion.js";
import {
  createChat,
  createId,
  groupChatsByActivity,
  isClarificationResponse,
  isMissingTextbookSelection,
  MAX_ANSWER_INSTRUCTIONS_LENGTH,
  MAX_DOCUMENT_BYTES,
  MAX_QUESTION_LENGTH,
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
  STORAGE_KEY,
} from "./model.js";

const EMPTY_CATALOG = { grades: [] };
const CATALOG_API_READY_MAX_ATTEMPTS = 12;
const SOURCE_LIMIT_OPTIONS = [3, 5, 8, 10, 13, 15];
const TUTORIAL_STEP_COUNT = 8;
const STREAM_INACTIVITY_TIMEOUT_MS = 30000;
const WARMUP_MESSAGE_DELAY_MS = 8000;
const AnswerRenderer = lazy(() => import("./AnswerRenderer.jsx"));

function higherSourceLimit(currentLimit) {
  const current = Number(currentLimit) || 5;
  return SOURCE_LIMIT_OPTIONS.find((limit) => limit >= Math.max(10, current + 1)) ?? null;
}

function initialState() {
  const saved = readSavedState();
  const chats = saved?.chats?.length ? saved.chats : [createChat(saved?.grade, saved?.subjectId)];
  const activeChatId = chats.some((chat) => chat.id === saved?.activeChatId)
    ? saved.activeChatId
    : chats[0].id;
  return {
    chats,
    activeChatId,
    language: saved?.language ?? "mn",
    theme: saved?.theme ?? "system",
    historyCollapsed: saved?.historyCollapsed ?? false,
    tutorialCompleted: saved?.tutorialCompleted ?? false,
    systemPrompt: saved?.systemPrompt ?? "",
    answerInstructions: saved?.answerInstructions ?? "",
  };
}

function updateMessage(chats, chatId, messageId, change) {
  return chats.map((chat) => {
    if (chat.id !== chatId) return chat;
    return {
      ...chat,
      updatedAt: Date.now(),
      messages: chat.messages.map((message) => (
        message.id === messageId
          ? (typeof change === "function" ? change(message) : { ...message, ...change })
          : message
      )),
    };
  });
}

function latestAssistant(messages = []) {
  return [...messages].reverse().find((message) => message.role === "assistant");
}

function localizedError(code, t, seconds = 0) {
  if (code === "rate_limited") return t.rateLimit(Math.max(0, seconds));
  if (code === "too_many_questions") return t.tooManyQuestions;
  if (code === "document_questions_too_many") return t.documentQuestionsTooMany;
  if (code === "document_questions_error") return t.documentQuestionsError;
  if (code === "invalid") return t.invalidQuestion;
  if (code === "document_invalid") return t.invalidPdf;
  if (code === "document_too_large") return t.pdfTooLarge;
  if (code === "document_too_many_pages") return t.pdfTooManyPages;
  if (code === "document_text_too_large") return t.pdfTooMuchText;
  if (code === "document_encrypted") return t.pdfEncrypted;
  if (code === "document_page_range_invalid") return t.pdfPageRangeInvalid;
  if (code === "timeout") return t.timeout;
  if (code === "interrupted") return t.interrupted;
  return t.serverError;
}

function Icon({ name, size = 20 }) {
  const shared = {
    "aria-hidden": true,
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    focusable: "false",
  };
  const paths = {
    menu: <><path d="M4 6h16M4 12h16M4 18h16" /></>,
    panel: <><rect x="3.5" y="4" width="17" height="16" rx="2" /><path d="M9 4v16" /></>,
    plus: <><path d="M12 5v14M5 12h14" /></>,
    search: <><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 4.5 4.5" /></>,
    send: <><path d="m4 12 16-8-5.5 16-2.7-6.1L4 12Z" /><path d="m11.8 13.9 4.5-4.5" /></>,
    attach: <><path d="m21.4 11.1-9.2 9.2a6 6 0 0 1-8.5-8.5l9.2-9.2a4 4 0 0 1 5.7 5.7l-9.2 9.2a2 2 0 0 1-2.8-2.8l8.5-8.5" /></>,
    stop: <><rect x="6" y="6" width="12" height="12" rx="2" /></>,
    copy: <><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></>,
    check: <><path d="m5 12 4 4L19 6" /></>,
    retry: <><path d="M20 7v5h-5" /><path d="M20 12a8 8 0 1 1-2.3-5.6L20 9" /></>,
    close: <><path d="m6 6 12 12M18 6 6 18" /></>,
    more: <><circle cx="5" cy="12" r="1" /><circle cx="12" cy="12" r="1" /><circle cx="19" cy="12" r="1" /></>,
    book: <><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v17H6.5A2.5 2.5 0 0 0 4 22V5.5Z" /><path d="M4 6v14a2 2 0 0 1 2-2h14M8 7h8" /></>,
    sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42" /></>,
    moon: <><path d="M20.9 13A8.5 8.5 0 0 1 11 3.1 8.5 8.5 0 1 0 20.9 13Z" /></>,
    down: <><path d="m6 9 6 6 6-6" /></>,
  };
  return <svg {...shared}>{paths[name] ?? paths.book}</svg>;
}

function useSystemTheme(theme) {
  const [systemDark, setSystemDark] = useState(
    () => globalThis.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false,
  );
  useEffect(() => {
    const query = globalThis.matchMedia?.("(prefers-color-scheme: dark)");
    if (!query) return undefined;
    const update = (event) => setSystemDark(event.matches);
    query.addEventListener?.("change", update);
    return () => query.removeEventListener?.("change", update);
  }, []);
  return theme === "system" ? (systemDark ? "dark" : "light") : theme;
}

export default function App() {
  const [saved] = useState(initialState);
  const [chats, setChats] = useState(saved.chats);
  const [activeChatId, setActiveChatId] = useState(saved.activeChatId);
  const [language, setLanguage] = useState(saved.language);
  const [theme, setTheme] = useState(saved.theme);
  const [historyCollapsed, setHistoryCollapsed] = useState(saved.historyCollapsed);
  const [tutorialCompleted, setTutorialCompleted] = useState(saved.tutorialCompleted);
  const [systemPrompt, setSystemPrompt] = useState(saved.systemPrompt);
  const [answerInstructions, setAnswerInstructions] = useState(saved.answerInstructions);
  const [tutorialOpen, setTutorialOpen] = useState(!saved.tutorialCompleted);
  const [tutorialStep, setTutorialStep] = useState(0);
  const [catalog, setCatalog] = useState(EMPTY_CATALOG);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogError, setCatalogError] = useState(false);
  const [draft, setDraft] = useState("");
  const [selectedDocument, setSelectedDocument] = useState(null);
  const [documentUseTextbook, setDocumentUseTextbook] = useState(false);
  const [documentError, setDocumentError] = useState("");
  const [answerMode, setAnswerMode] = useState("textbook");
  const [sourceLimit, setSourceLimit] = useState(5);
  const [selectionError, setSelectionError] = useState(false);
  const [search, setSearch] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [mobileMoreOpen, setMobileMoreOpen] = useState(false);
  const [sourcesOpen, setSourcesOpen] = useState(
    () => window.matchMedia?.("(min-width: 768px)").matches ?? true,
  );
  const [selectedMessageId, setSelectedMessageId] = useState("");
  const [toast, setToast] = useState("");
  const [online, setOnline] = useState(globalThis.navigator?.onLine !== false);
  const [aboutOpen, setAboutOpen] = useState(false);
  const [legalOpen, setLegalOpen] = useState(false);
  const [deleteTargetChat, setDeleteTargetChat] = useState(null);
  const [messageMenu, setMessageMenu] = useState("");
  const [renamingChatId, setRenamingChatId] = useState("");
  const [renameDraft, setRenameDraft] = useState("");
  const [expandedSources, setExpandedSources] = useState(() => new Set());
  const [copiedMessageId, setCopiedMessageId] = useState("");
  const [clock, setClock] = useState(Date.now());
  const activeRequest = useRef(null);
  const activeBatch = useRef(null);
  const feedbackRequests = useRef(new Set());
  const toastTimeout = useRef(null);
  const toastDeadline = useRef(0);
  const toastRemaining = useRef(4000);
  const storageWarningShown = useRef(false);
  const drawerRef = useRef(null);
  const drawerTriggerRef = useRef(null);
  const legalTriggerRef = useRef(null);
  const deleteTriggerRef = useRef(null);
  const deleteWasOpen = useRef(false);
  const sourceTriggerRef = useRef(null);
  const sourcePanelRef = useRef(null);
  const messagesRef = useRef(null);
  const composerRef = useRef(null);
  const documentInputRef = useRef(null);
  const selectionErrorTimeout = useRef(null);
  const sourceListRef = useRef(null);
  const flashTimer = useRef(null);
  const [flashingSource, setFlashingSource] = useState("");
  const [atBottom, setAtBottom] = useState(true);
  const [requestPending, setRequestPending] = useState(false);
  const [batchPending, setBatchPending] = useState(false);
  const [srAnnouncement, setSrAnnouncement] = useState("");

  const t = getCopy(language);
  const resolvedTheme = useSystemTheme(theme);
  const activeChat = chats.find((chat) => chat.id === activeChatId) ?? chats[0];
  const currentGrade = activeChat?.grade == null ? "" : String(activeChat.grade);
  const grades = catalog.grades ?? [];
  const gradeEntry = grades.find((entry) => String(entry.grade) === currentGrade);
  const subjects = gradeEntry?.subjects ?? [];
  const activeSubject = subjects.find((subject) => subject.subject_id === activeChat?.subjectId);
  const visibleSubjectId = activeSubject?.subject_id ?? "";
  const lastAssistant = latestAssistant(activeChat?.messages);
  const selectedMessage = activeChat?.messages.find((message) => message.id === selectedMessageId)
    ?? lastAssistant;
  const selectedSources = selectedMessage?.sources ?? [];
  const latestMessage = lastAssistant;
  const isGenerating = batchPending
    || Boolean(latestMessage && ["searching", "reading", "splitting", "writing"].includes(latestMessage.status));
  const currentCooldownSeconds = latestMessage?.error?.code === "rate_limited"
    ? Math.max(0, Math.ceil(((latestMessage.error.retryAt ?? 0) - clock) / 1000))
    : 0;
  const hasCooldown = chats.some((chat) => chat.messages.some(
    (message) => message.error?.retryAt > Date.now(),
  ));
  const draftValue = activeChat?.draft ?? draft;
  const starterQuestions = activeSubject?.starter_questions?.[language] ?? t.starterQuestions;
  const themeLabel = theme === "dark" ? t.dark : theme === "light" ? t.light : t.system;

  const showToast = useCallback((message, duration = 4000) => {
    setToast(message);
    window.clearTimeout(toastTimeout.current);
    toastRemaining.current = duration;
    toastDeadline.current = Date.now() + duration;
    toastTimeout.current = window.setTimeout(() => {
      toastTimeout.current = null;
      setToast("");
    }, duration);
  }, []);

  function chooseDocument(event) {
    const file = event.currentTarget.files?.[0];
    if (!file) return;
    event.currentTarget.value = "";
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setDocumentError(t.invalidPdf);
      setSelectedDocument(null);
      setDocumentUseTextbook(false);
      return;
    }
    if (file.size > MAX_DOCUMENT_BYTES) {
      setDocumentError(t.pdfTooLarge);
      setSelectedDocument(null);
      setDocumentUseTextbook(false);
      return;
    }
    setDocumentError("");
    setSelectionError(false);
    setSelectedDocument(file);
  }

  function removeDocument() {
    setSelectedDocument(null);
    setDocumentUseTextbook(false);
    setDocumentError("");
    if (documentInputRef.current) documentInputRef.current.value = "";
  }

  const pauseToast = () => {
    if (!toastTimeout.current) return;
    window.clearTimeout(toastTimeout.current);
    toastTimeout.current = null;
    toastRemaining.current = Math.max(0, toastDeadline.current - Date.now());
  };

  const resumeToast = () => {
    if (!toast || toastTimeout.current) return;
    toastDeadline.current = Date.now() + toastRemaining.current;
    toastTimeout.current = window.setTimeout(() => {
      toastTimeout.current = null;
      setToast("");
    }, toastRemaining.current);
  };

  const patchChat = useCallback((chatId, updater) => {
    setChats((previous) => previous.map((chat) => {
      if (chat.id !== chatId) return chat;
      const updated = typeof updater === "function" ? updater(chat) : { ...chat, ...updater };
      return { ...updated, updatedAt: Date.now() };
    }));
  }, []);

  const patchMessage = useCallback((chatId, messageId, updater) => {
    setChats((previous) => updateMessage(previous, chatId, messageId, updater));
  }, []);

  const fetchCatalog = useCallback(async (signal) => {
    setCatalogLoading(true);
    setCatalogError(false);
    try {
      await waitForApiReady({ signal, maxAttempts: CATALOG_API_READY_MAX_ATTEMPTS });
      const response = await loadCatalog({ signal });
      if (!response.ok) throw new Error("catalog");
      const data = await response.json();
      if (!Array.isArray(data?.grades) || data.grades.length === 0) throw new Error("catalog");
      setCatalog(data);
    } catch (error) {
      if (error.name !== "AbortError") {
        setCatalogError(true);
        setCatalog(EMPTY_CATALOG);
      }
    } finally {
      if (!signal?.aborted) setCatalogLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchCatalog(controller.signal);
    return () => controller.abort();
  }, [fetchCatalog]);

  useEffect(() => {
    const mobileViewport = window.matchMedia("(max-width: 767px)");
    let focusFrame;
    const updateSourcesVisibility = () => {
      if (focusFrame !== undefined) {
        window.cancelAnimationFrame(focusFrame);
        focusFrame = undefined;
      }
      setSourcesOpen(!mobileViewport.matches);
      if (mobileViewport.matches) {
        focusFrame = window.requestAnimationFrame(() => sourceTriggerRef.current?.focus());
      }
    };
    mobileViewport.addEventListener?.("change", updateSourcesVisibility);
    return () => {
      mobileViewport.removeEventListener?.("change", updateSourcesVisibility);
      if (focusFrame !== undefined) window.cancelAnimationFrame(focusFrame);
    };
  }, []);

  useEffect(() => {
    if (window.matchMedia("(min-width: 768px)").matches) composerRef.current?.focus();
  }, []);

  useEffect(() => {
    try {
      const persistedChats = persistedChatState(chats, activeChatId);
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({
        ...persistedChats,
        language,
        theme,
        historyCollapsed,
        tutorialCompleted,
        systemPrompt,
        answerInstructions,
        grade: currentGrade,
        subjectId: visibleSubjectId,
      }));
    } catch {
      if (!storageWarningShown.current) {
        storageWarningShown.current = true;
        showToast(t.storageUnavailable);
        setSrAnnouncement(t.storageUnavailable);
      }
    }
  }, [chats, activeChatId, language, theme, historyCollapsed, tutorialCompleted, systemPrompt, answerInstructions, currentGrade, visibleSubjectId, showToast, t.storageUnavailable]);

  useEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dataset.theme = resolvedTheme;
    document.title = t.app;
  }, [language, resolvedTheme, t]);

  useEffect(() => {
    const goOffline = () => setOnline(false);
    const goOnline = () => {
      setOnline(true);
      window.setTimeout(() => showToast(t.backOnline, 3000), 2000);
    };
    window.addEventListener("offline", goOffline);
    window.addEventListener("online", goOnline);
    return () => {
      window.removeEventListener("offline", goOffline);
      window.removeEventListener("online", goOnline);
    };
  }, [showToast, t.backOnline]);

  useLayoutEffect(() => {
    const textarea = composerRef.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 200)}px`;
  }, [draftValue]);

  useLayoutEffect(() => {
    if (!activeChat?.id) return;
    if (!draftValue) setDraft("");
    setSelectedMessageId(latestAssistant(activeChat.messages)?.id ?? "");
    setAtBottom(true);
    messagesRef.current?.scrollTo({
      top: messagesRef.current.scrollHeight,
      behavior: "instant",
    });
  }, [activeChatId]);

  useEffect(() => {
    if (!isGenerating && !hasCooldown) return undefined;
    const timer = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [isGenerating, hasCooldown]);

  useEffect(() => {
    const mobileSourcesOpen = sourcesOpen && window.matchMedia("(max-width: 767px)").matches;
    if (!drawerOpen && !aboutOpen && !legalOpen && !deleteTargetChat && !mobileSourcesOpen) return undefined;
    const wasDeleteOpen = deleteWasOpen.current;
    deleteWasOpen.current = Boolean(deleteTargetChat);
    const container = deleteTargetChat
      ? document.querySelector(".confirm-dialog")
      : drawerOpen
        ? drawerRef.current
        : aboutOpen
          ? document.querySelector(".about-dialog")
          : legalOpen
            ? document.querySelector(".legal-dialog")
            : sourcePanelRef.current;
    const trigger = deleteTargetChat
      ? deleteTriggerRef.current
      : drawerOpen
        ? drawerTriggerRef.current
        : aboutOpen
          ? null
          : legalOpen
            ? legalTriggerRef.current
            : sourceTriggerRef.current;
    if (!(drawerOpen && wasDeleteOpen && !deleteTargetChat)) {
      container?.querySelector("button, input")?.focus();
    }
    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        if (deleteTargetChat) setDeleteTargetChat(null);
        else if (aboutOpen) setAboutOpen(false);
        else if (legalOpen) setLegalOpen(false);
        else if (drawerOpen) setDrawerOpen(false);
        else if (mobileSourcesOpen) setSourcesOpen(false);
        return;
      }
      if (event.key !== "Tab" || !container) return;
      const focusable = [...container.querySelectorAll("button:not(:disabled), input:not(:disabled), select:not(:disabled), a[href], textarea:not(:disabled)")];
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      if (deleteTargetChat) {
        if (trigger?.isConnected) trigger.focus();
        else composerRef.current?.focus();
      } else if (legalOpen) {
        if (trigger?.isConnected) trigger.focus();
        else composerRef.current?.focus();
      } else if ((drawerOpen || (sourcesOpen && window.matchMedia("(max-width: 767px)").matches)) && trigger) {
        trigger.focus();
      }
    };
  }, [drawerOpen, aboutOpen, legalOpen, deleteTargetChat, sourcesOpen]);

  useEffect(() => {
    const onGlobalKeyDown = (event) => {
      const target = event.target;
      const isTyping = target instanceof HTMLElement &&
        (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
      if (event.key === "Escape") {
        if (messageMenu) {
          setMessageMenu("");
          return;
        }
        if (mobileMoreOpen) {
          setMobileMoreOpen(false);
          return;
        }
        const mobileSourcesOpen = sourcesOpen && window.matchMedia("(max-width: 767px)").matches;
        if (
          activeRequest.current &&
          target instanceof Element &&
          target.closest(".chat-main") &&
          !drawerOpen &&
          !aboutOpen &&
          !legalOpen &&
          !deleteTargetChat &&
          !mobileSourcesOpen
        ) {
          stopGenerating();
          return;
        }
      }
      if (isTyping || event.altKey) return;
      const command = event.metaKey || event.ctrlKey;
      if (command && event.shiftKey && event.key.toLowerCase() === "l") {
        event.preventDefault();
        setLanguage((current) => current === "en" ? "mn" : "en");
        return;
      }
      if (command && event.shiftKey && event.key.toLowerCase() === "o") {
        event.preventDefault();
        startNewChat();
        return;
      }
      if (command) return;
      if (event.key === "/" && !drawerOpen && !aboutOpen && !legalOpen) {
        event.preventDefault();
        composerRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onGlobalKeyDown);
    return () => window.removeEventListener("keydown", onGlobalKeyDown);
  });

  useEffect(() => {
    if (!messageMenu) return undefined;
    const closeOutsideMenu = (event) => {
      if (!event.target.closest?.(".history-actions")) setMessageMenu("");
    };
    document.addEventListener("pointerdown", closeOutsideMenu);
    return () => document.removeEventListener("pointerdown", closeOutsideMenu);
  }, [messageMenu]);

  useEffect(() => {
    if (!mobileMoreOpen) return undefined;
    const closeOutsideMenu = (event) => {
      if (!event.target.closest?.(".mobile-tools-menu, .mobile-more-button")) {
        setMobileMoreOpen(false);
      }
    };
    document.addEventListener("pointerdown", closeOutsideMenu);
    return () => document.removeEventListener("pointerdown", closeOutsideMenu);
  }, [mobileMoreOpen]);

  useEffect(() => {
    if (isGenerating && atBottom) {
      messagesRef.current?.scrollTo({
        top: messagesRef.current.scrollHeight,
        behavior: scrollBehaviorForMotion(
          window.matchMedia("(prefers-reduced-motion: reduce)").matches,
        ),
      });
    }
  }, [activeChat?.messages, atBottom, isGenerating]);

  const closeDrawer = () => setDrawerOpen(false);

  function openLegal(event) {
    legalTriggerRef.current = event.currentTarget.closest(".history-panel.is-drawer")
      ? drawerTriggerRef.current
      : event.currentTarget;
    setDrawerOpen(false);
    setLegalOpen(true);
  }

  function openTutorial() {
    setTutorialStep(0);
    setTutorialOpen(true);
    setMobileMoreOpen(false);
    messagesRef.current?.scrollTo({
      top: 0,
      behavior: scrollBehaviorForMotion(
        window.matchMedia("(prefers-reduced-motion: reduce)").matches,
      ),
    });
  }

  function dismissTutorial() {
    setTutorialCompleted(true);
    setTutorialOpen(false);
  }

  function startNewChat(grade = currentGrade, subjectId = visibleSubjectId) {
    if (activeRequest.current || activeBatch.current) stopGenerating();
    if (activeChat && activeChat.messages.length === 0) {
      setSelectedMessageId("");
      setSearch("");
      closeDrawer();
      if (window.matchMedia("(min-width: 768px)").matches) {
        requestAnimationFrame(() => composerRef.current?.focus());
      }
      return;
    }
    const next = createChat(grade, subjectId);
    setChats((previous) => [next, ...previous]);
    setActiveChatId(next.id);
    setSelectedMessageId("");
    setSearch("");
    closeDrawer();
    if (window.matchMedia("(min-width: 768px)").matches) {
      requestAnimationFrame(() => composerRef.current?.focus());
    }
  }

  function changeGrade(nextGrade) {
    if (!activeChat || isGenerating) return;
    const nextSubjects = grades.find((entry) => String(entry.grade) === nextGrade)?.subjects ?? [];
    const retainedSubject = nextSubjects.some((subject) => subject.subject_id === activeChat.subjectId)
      ? activeChat.subjectId
      : "";
    if (activeChat.messages.length) {
      startNewChat(nextGrade, retainedSubject);
      const name = t.grade(nextGrade);
      const subjectName = nextSubjects.find((subject) => subject.subject_id === retainedSubject)?.name?.[language] ?? t.selectSubject;
      showToast(t.startedChat(name, subjectName));
      return;
    }
    patchChat(activeChat.id, { grade: nextGrade, subjectId: retainedSubject });
  }

  function changeSubject(nextSubjectId) {
    if (!activeChat || isGenerating) return;
    if (activeChat.messages.length) {
      startNewChat(currentGrade, nextSubjectId);
      const name = activeSubjectName(nextSubjectId, subjects, language, t);
      showToast(t.startedChat(t.grade(currentGrade), name));
      return;
    }
    patchChat(activeChat.id, { subjectId: nextSubjectId });
  }

  function storeDraft(value) {
    if (!activeChat) {
      setDraft(value);
      return;
    }
    patchChat(activeChat.id, { draft: value });
  }

  function openSource(messageId, sourceNumber) {
    setSelectedMessageId(messageId);
    setSourcesOpen(true);
    const identifier = `${messageId}-${sourceNumber}`;
    setFlashingSource(identifier);
    window.clearTimeout(flashTimer.current);
    flashTimer.current = window.setTimeout(() => setFlashingSource(""), 1200);
    requestAnimationFrame(() => {
      document.getElementById(`source-${identifier}`)?.scrollIntoView({
        block: "nearest",
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
      });
    });
  }

  function stopBatchMessages(batch) {
    for (const messageId of batch.messageIds ?? []) {
      patchMessage(batch.chatId, messageId, (message) => (
        ["queued", "searching", "reading", "splitting", "writing"].includes(message.status)
          ? { ...message, status: "stopped", warmingUp: false }
          : message
      ));
    }
  }

  function stopGenerating() {
    const request = activeRequest.current;
    const batch = request?.batchControl ?? activeBatch.current;
    if (batch) {
      batch.cancelled = true;
      batch.controller.abort();
      stopBatchMessages(batch);
      if (activeBatch.current === batch) activeBatch.current = null;
      setBatchPending(false);
    }
    if (!request) {
      if (!batch) return;
      setRequestPending(false);
      setSrAnnouncement(t.stopped);
      return;
    }
    activeRequest.current = null;
    request.timeout?.clear();
    window.clearTimeout(request.warmupTimer);
    request.controller.abort();
    if (request.messageId) {
      patchMessage(request.chatId, request.messageId, { status: "stopped", warmingUp: false });
    }
    setRequestPending(false);
    setSrAnnouncement(t.stopped);
  }

  async function sendQuestion(
    rawQuestion,
    {
      retryMessageId = "",
      mode = answerMode,
      sourceLimit: requestedSourceLimit = sourceLimit,
      customSystemPrompt = systemPrompt,
      requestedAnswerInstructions = answerInstructions,
      pageTarget = null,
      grade: requestedGrade = currentGrade,
      subjectId: requestedSubjectId = visibleSubjectId,
      skipQuestionDetection = false,
      historyMessagesOverride = null,
      batchControl = null,
      documentFile = null,
      documentUseTextbook: requestedDocumentUseTextbook = false,
      documentPageRange = null,
    } = {},
  ) {
    const question = rawQuestion.trim();
    const requestMode = documentFile ? "document" : mode;
    const detectedPageRange = ["textbook", "document"].includes(requestMode)
      ? parseExplicitPageRange(question)
      : null;
    if (
      detectedPageRange
      && !detectedPageRange.valid
      && (requestMode !== "textbook" || skipQuestionDetection)
    ) {
      showToast(t.invalidPageRange);
      setSrAnnouncement(t.invalidPageRange);
      return;
    }
    const parsedPageTarget = detectedPageRange?.valid
      ? {
        page_start: detectedPageRange.page_start,
        page_end: detectedPageRange.page_end,
      }
      : null;
    const resolvedMode = requestMode === "textbook" && parsedPageTarget
      ? "page_explain"
      : requestMode;
    const requestPageTarget = detectedPageRange?.valid
      ? parsedPageTarget
      : pageTarget;
    const requestDocumentPageRange = requestMode === "document"
      ? parsedPageTarget ?? documentPageRange
      : null;
    const requestDocumentUseTextbook = (
      requestMode === "document" && requestedDocumentUseTextbook
    );
    const needsBook = resolvedMode === "textbook"
      || resolvedMode === "page_explain"
      || requestDocumentUseTextbook;
    if (
      !question ||
      question.length > MAX_QUESTION_LENGTH ||
      !activeChat ||
      (resolvedMode === "document" && !documentFile) ||
      (needsBook && (!requestedGrade || !requestedSubjectId)) ||
      (resolvedMode === "page_explain" && !requestPageTarget) ||
      !online ||
      currentCooldownSeconds > 0 ||
      activeRequest.current ||
      (activeBatch.current && activeBatch.current !== batchControl)
    ) return;
    if (!retryMessageId && !batchControl && requestedAnswerInstructions) {
      setAnswerInstructions("");
    }
    const chat = activeChat;
    const messageId = retryMessageId || createId();
    const pageTargetFields = resolvedMode === "page_explain" ? {
      pageTarget: requestPageTarget,
      targetGrade: String(requestedGrade),
      targetSubjectId: requestedSubjectId,
    } : {};
    const userMessage = {
      id: createId(),
      role: "user",
      text: question,
      mode: resolvedMode,
      sourceLimit: requestedSourceLimit,
      answerInstructions: requestedAnswerInstructions,
      documentUseTextbook: requestDocumentUseTextbook,
      ...(documentFile ? { documentName: documentFile.name } : {}),
      ...(requestDocumentPageRange ? { documentPageRange: requestDocumentPageRange } : {}),
      ...pageTargetFields,
      createdAt: Date.now(),
    };
    let historyMessages = historyMessagesOverride ?? chat.messages;
    if (retryMessageId) {
      const aiIndex = chat.messages.findIndex((message) => message.id === retryMessageId);
      const userIndex = [...chat.messages.slice(0, aiIndex)].map((message) => message.role).lastIndexOf("user");
      if (!historyMessagesOverride) {
        historyMessages = chat.messages.slice(0, userIndex < 0 ? aiIndex : userIndex);
      }
      patchMessage(chat.id, retryMessageId, {
        status: "searching",
        outcome: "",
        requestId: "",
        statusDetail: "",
        warmingUp: false,
        statusStartedAt: Date.now(),
        text: "",
        sources: [],
        error: null,
        notFoundReason: "",
        imageStatus: null,
        feedbackState: "",
        feedbackRating: "",
        feedbackReason: "",
        question,
        mode: resolvedMode,
        sourceLimit: requestedSourceLimit,
        systemPrompt: customSystemPrompt,
        answerInstructions: requestedAnswerInstructions,
        documentUseTextbook: requestDocumentUseTextbook,
        ...(documentFile ? { documentName: documentFile.name } : {}),
        ...(requestDocumentPageRange
          ? { documentPageRange: requestDocumentPageRange }
          : {}),
        splitQuestionInput: resolvedMode === "textbook" && !skipQuestionDetection,
        ...pageTargetFields,
      });
    } else {
      const answerMessage = {
        id: messageId,
        role: "assistant",
        status: resolvedMode === "textbook" && !skipQuestionDetection
          ? "splitting"
          : resolvedMode === "general" ? "writing" : "searching",
        warmingUp: false,
        statusStartedAt: Date.now(),
        question,
        mode: resolvedMode,
        sourceLimit: requestedSourceLimit,
        systemPrompt: customSystemPrompt,
        answerInstructions: requestedAnswerInstructions,
        documentUseTextbook: requestDocumentUseTextbook,
        ...(documentFile ? { documentName: documentFile.name } : {}),
        ...(requestDocumentPageRange
          ? { documentPageRange: requestDocumentPageRange }
          : {}),
        splitQuestionInput: resolvedMode === "textbook" && !skipQuestionDetection,
        ...pageTargetFields,
        text: "",
        sources: [],
        imageStatus: null,
        outcome: "",
        requestId: "",
        statusDetail: "",
        feedbackState: "",
        feedbackRating: "",
        feedbackReason: "",
        createdAt: Date.now(),
      };
      patchChat(chat.id, (current) => ({
        ...current,
        title: current.title || shortChatTitle(question),
        draft: "",
        messages: [...current.messages, userMessage, answerMessage],
      }));
      setDraft("");
    }
    setSelectedMessageId(messageId);
    setSrAnnouncement(
      resolvedMode === "textbook" && !skipQuestionDetection
        ? t.splittingQuestions
        : resolvedMode === "general"
          ? t.startedGeneral
          : resolvedMode === "document" ? t.readingDocument : t.started,
    );
    setRequestPending(true);
    setAtBottom(true);
    requestAnimationFrame(() => messagesRef.current?.scrollTo({ top: messagesRef.current.scrollHeight }));

    const controller = new AbortController();
    const request = {
      controller,
      chatId: chat.id,
      messageId,
      timeout: null,
      warmupTimer: null,
      batchControl,
    };
    activeRequest.current = request;
    let receivedEvent = false;
    let terminalEvent = false;
    const handleTimeout = () => {
      if (activeRequest.current !== request) return;
      activeRequest.current = null;
      if (request.batchControl) request.batchControl.cancelled = true;
      controller.abort();
      window.clearTimeout(request.warmupTimer);
      patchMessage(chat.id, messageId, {
        status: "error",
        outcome: "error",
        statusDetail: "",
        error: { code: "timeout", message: t.timeout },
      });
      setRequestPending(false);
      setSrAnnouncement(t.timeout);
    };
    request.warmupTimer = window.setTimeout(() => {
      if (activeRequest.current !== request) return;
      patchMessage(chat.id, messageId, { warmingUp: true });
    }, WARMUP_MESSAGE_DELAY_MS);

    const handleEvent = (event) => {
      if (activeRequest.current !== request) return false;
      receivedEvent = true;
      request.timeout.reset();
      const data = typeof event.data === "object" && event.data !== null ? event.data : {};
      if (event.event === "status") {
        if (["writing", "reading", "searching"].includes(data.stage)) {
          patchMessage(chat.id, messageId, {
            status: resolvedMode === "general" && data.stage === "searching"
              ? "writing"
              : data.stage,
            statusDetail: typeof data.detail === "string" ? data.detail : "",
            statusStartedAt: Date.now(),
          });
        }
      } else if (event.event === "sources") {
        patchMessage(chat.id, messageId, { sources: Array.isArray(data.sources) ? data.sources : [] });
      } else if (event.event === "image_status") {
        const status = ["used", "partial", "text_only"].includes(data.status)
          ? data.status
          : "";
        const warning = ["missing", "invalid", "limit"].includes(data.warning)
          ? data.warning
          : "";
        patchMessage(chat.id, messageId, {
          imageStatus: status ? { status, warning } : null,
        });
      } else if (event.event === "delta") {
        patchMessage(chat.id, messageId, (message) => ({
          ...message,
          status: "writing",
          text: message.text + (typeof data.text === "string" ? data.text : ""),
        }));
      } else if (event.event === "done") {
        terminalEvent = true;
        const outcome = ["answered", "clarification", "not_found", "error"].includes(data.outcome)
          ? data.outcome
          : data.status === "not_found"
            ? "not_found"
            : data.status === "error"
              ? "error"
              : "answered";
        const status = outcome === "not_found"
          ? "not_found"
          : outcome === "error"
            ? "error"
            : "done";
        patchMessage(chat.id, messageId, {
          status,
          outcome,
          requestId: typeof data.request_id === "string" && data.request_id.trim()
            ? data.request_id
            : "",
          statusDetail: "",
          ...(outcome === "error"
            ? { error: { code: "server", message: t.serverError } }
            : {}),
          feedbackState: "",
          feedbackRating: "",
          feedbackReason: "",
          notFoundReason: typeof data.reason === "string" ? data.reason : "",
        });
        patchChat(chat.id, (current) => ({
          ...current,
          title: typeof data.title === "string" && data.title.trim()
            ? shortChatTitle(data.title)
            : current.title,
        }));
        setSrAnnouncement(t.answerReady);
        setRequestPending(false);
        activeRequest.current = null;
        return false;
      } else if (event.event === "error") {
        terminalEvent = true;
        const code = [
          "rate_limited",
          "too_many_questions",
          "document_questions_too_many",
          "document_questions_error",
          "invalid",
        ].includes(data.code)
          ? data.code
          : "server";
        const seconds = Number.isFinite(Number(data.retry_after)) ? Number(data.retry_after) : 0;
        if (request.batchControl) request.batchControl.cancelled = true;
        patchMessage(chat.id, messageId, {
          status: "error",
          outcome: "error",
          statusDetail: "",
          error: {
            code,
            message: localizedError(code, t, seconds),
            retryAt: code === "rate_limited" ? Date.now() + seconds * 1000 : 0,
          },
        });
        if (code === "invalid" || code === "too_many_questions") storeDraft(question);
        setRequestPending(false);
        activeRequest.current = null;
        setSrAnnouncement(localizedError(code, t, seconds));
        return false;
      }
      return true;
    };

    const failRequest = (code, seconds = 0) => {
      if (request.batchControl) request.batchControl.cancelled = true;
      const message = localizedError(code, t, seconds);
      patchMessage(chat.id, messageId, {
        status: "error",
        outcome: "error",
        statusDetail: "",
        error: {
          code,
          message,
          retryAt: code === "rate_limited" ? Date.now() + seconds * 1000 : 0,
        },
      });
      if (code === "invalid" || code === "too_many_questions") storeDraft(question);
      setRequestPending(false);
      activeRequest.current = null;
      setSrAnnouncement(message);
    };

    try {
      const history = historyMessages
        .filter((message) => ["user", "assistant"].includes(message.role) && message.text)
        .map((message) => ({ role: message.role, text: message.text }))
        .slice(-10);
      await waitForApiReady({ signal: controller.signal });
      if (activeRequest.current !== request) return;
      window.clearTimeout(request.warmupTimer);
      request.timeout = createInactivityTimer(handleTimeout, STREAM_INACTIVITY_TIMEOUT_MS, window);
      patchMessage(chat.id, messageId, {
        warmingUp: false,
        statusStartedAt: Date.now(),
      });
      if (resolvedMode === "textbook" && !skipQuestionDetection) {
        const splitResponse = await postQuestionSplit({
          question,
          ui_language: language,
        }, { signal: controller.signal });
        if (activeRequest.current !== request) return;
        if (!splitResponse.ok) {
          const payload = await splitResponse.json().catch(() => ({}));
          receivedEvent = true;
          const code = splitResponse.status === 429 || payload.code === "rate_limited"
            ? "rate_limited"
            : payload.code === "too_many_questions"
              ? "too_many_questions"
              : payload.code === "invalid" ? "invalid" : "server";
          failRequest(code, Number(payload.retry_after) || 0);
          return;
        }
        const splitPayload = await splitResponse.json();
        if (
          !Array.isArray(splitPayload.questions)
          || splitPayload.questions.length < 1
          || splitPayload.questions.some((item) => typeof item !== "string" || !item.trim())
        ) {
          throw new Error("The question splitter returned an invalid response.");
        }
        if (splitPayload.questions.length > 10) {
          failRequest("too_many_questions");
          return;
        }
        if (splitPayload.questions.length > 1) {
          const batchItems = splitPayload.questions.map((item) => {
            const text = item.trim();
            const pageRange = parseExplicitPageRange(text);
            const invalidPageRange = Boolean(pageRange && !pageRange.valid);
            const itemMode = pageRange?.valid ? "page_explain" : "textbook";
            const itemPageTarget = pageRange?.valid
              ? { page_start: pageRange.page_start, page_end: pageRange.page_end }
              : null;
            const pageFields = itemMode === "page_explain" ? {
              pageTarget: itemPageTarget,
              targetGrade: String(requestedGrade),
              targetSubjectId: requestedSubjectId,
            } : {};
            const user = {
              id: createId(),
              role: "user",
              text,
              mode: itemMode,
              sourceLimit: requestedSourceLimit,
              answerInstructions: requestedAnswerInstructions,
              ...pageFields,
              createdAt: Date.now(),
            };
            const answer = {
              id: createId(),
              role: "assistant",
              status: invalidPageRange ? "error" : "queued",
              warmingUp: false,
              statusStartedAt: Date.now(),
              question: text,
              mode: itemMode,
              sourceLimit: requestedSourceLimit,
              systemPrompt: customSystemPrompt,
              answerInstructions: requestedAnswerInstructions,
              splitQuestionInput: false,
              ...pageFields,
              text: "",
              sources: [],
              imageStatus: null,
              error: invalidPageRange ? {
                code: "invalid",
                message: t.invalidPageRange,
              } : null,
              createdAt: Date.now(),
            };
            return { question: text, mode: itemMode, pageTarget: itemPageTarget, user, answer, invalidPageRange };
          });
          patchChat(chat.id, (current) => {
            const userIndex = current.messages.findIndex((message) => message.id === userMessage.id);
            const answerIndex = current.messages.findIndex((message) => message.id === messageId);
            const start = userIndex < 0 || answerIndex < 0
              ? current.messages.length
              : Math.min(userIndex, answerIndex);
            const removedIds = new Set([userMessage.id, messageId]);
            return {
              ...current,
              messages: [
                ...current.messages.slice(0, start),
                ...batchItems.flatMap((item) => [item.user, item.answer]),
                ...current.messages.slice(start).filter((message) => !removedIds.has(message.id)),
              ],
            };
          });
          const questionsToAnswer = batchItems.filter((item) => !item.invalidPageRange);
          setSelectedMessageId(batchItems[0].answer.id);
          request.timeout?.clear();
          window.clearTimeout(request.warmupTimer);
          activeRequest.current = null;
          setRequestPending(false);
          if (questionsToAnswer.length) {
            const nextBatch = {
              cancelled: false,
              controller: new AbortController(),
              chatId: chat.id,
              messageIds: batchItems.map((item) => item.answer.id),
            };
            activeBatch.current = nextBatch;
            setBatchPending(true);
            try {
              for (const item of questionsToAnswer) {
                if (nextBatch.cancelled) break;
                await sendQuestion(item.question, {
                  retryMessageId: item.answer.id,
                  mode: item.mode,
                  sourceLimit: requestedSourceLimit,
                  customSystemPrompt,
                  requestedAnswerInstructions,
                  pageTarget: item.pageTarget,
                  grade: requestedGrade,
                  subjectId: requestedSubjectId,
                  skipQuestionDetection: true,
                  historyMessagesOverride: historyMessages,
                  batchControl: nextBatch,
                });
              }
            } finally {
              if (nextBatch.cancelled) stopBatchMessages(nextBatch);
              if (activeBatch.current === nextBatch) {
                activeBatch.current = null;
                setBatchPending(false);
              }
            }
          }
          return;
        }
      }
      if (resolvedMode === "textbook" && !skipQuestionDetection) {
        patchMessage(chat.id, messageId, { splitQuestionInput: false });
      }
      if (detectedPageRange && !detectedPageRange.valid) {
        patchChat(chat.id, (current) => ({
          ...current,
          draft: question,
          messages: current.messages.filter(
            (message) => message.id !== userMessage.id && message.id !== messageId,
          ),
        }));
        setDraft(question);
        setRequestPending(false);
        activeRequest.current = null;
        showToast(t.invalidPageRange);
        setSrAnnouncement(t.invalidPageRange);
        return;
      }
      request.timeout.reset();
      patchMessage(chat.id, messageId, {
        status: resolvedMode === "general" ? "writing" : "searching",
      });
      const payload = {
        chat_id: chat.id,
        ...(needsBook ? {
          grade: Number.isNaN(Number(requestedGrade)) ? requestedGrade : Number(requestedGrade),
          subject_id: requestedSubjectId,
          source_limit: requestedSourceLimit,
        } : {}),
        ...(resolvedMode === "page_explain" ? {
          page_start: requestPageTarget.page_start,
          page_end: requestPageTarget.page_end,
        } : {}),
        ...(resolvedMode === "document" && requestDocumentPageRange ? {
          document_page_start: requestDocumentPageRange.page_start,
          document_page_end: requestDocumentPageRange.page_end,
        } : {}),
        ...(resolvedMode === "document" ? {
          document_use_textbook: requestDocumentUseTextbook,
        } : {}),
        mode: resolvedMode,
        question,
        history,
        ui_language: language,
        system_prompt: customSystemPrompt,
        answer_instructions: requestedAnswerInstructions,
      };
      const response = resolvedMode === "document"
        ? await postDocumentChat({ ...payload, file: documentFile }, { signal: controller.signal })
        : await postChat(payload, { signal: controller.signal });
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        receivedEvent = true;
        const documentCodes = [
          "document_invalid",
          "document_too_large",
          "document_too_many_pages",
          "document_text_too_large",
          "document_encrypted",
          "document_page_range_invalid",
          "document_questions_too_many",
          "document_questions_error",
        ];
        const code = response.status === 429 || payload.code === "rate_limited"
          ? "rate_limited"
          : ["too_many_questions", "invalid", ...documentCodes].includes(payload.code)
            ? payload.code
            : "server";
        const seconds = Number(payload.retry_after) || 0;
        failRequest(code, seconds);
      } else if (response.headers.get("content-type")?.includes("text/event-stream")) {
        await consumeSSE(response, handleEvent);
        if (!terminalEvent && activeRequest.current === request) {
          patchMessage(chat.id, messageId, {
            status: "error",
            outcome: "error",
            statusDetail: "",
            error: {
              code: receivedEvent ? "interrupted" : "server",
              message: receivedEvent ? t.interrupted : t.serverError,
            },
          });
          setRequestPending(false);
          activeRequest.current = null;
        }
      } else {
        const payload = await response.json();
        receivedEvent = true;
        const outcome = ["answered", "clarification", "not_found", "error"].includes(payload.outcome)
          ? payload.outcome
          : payload.status === "not_found"
            ? "not_found"
            : "answered";
        patchMessage(chat.id, messageId, {
          text: typeof payload.answer === "string" ? payload.answer : "",
          sources: Array.isArray(payload.sources) ? payload.sources : [],
          outcome,
          requestId: typeof payload.request_id === "string" ? payload.request_id : "",
          status: outcome === "not_found" ? "not_found" : outcome === "error" ? "error" : "done",
        });
        setRequestPending(false);
        activeRequest.current = null;
        setSrAnnouncement(t.answerReady);
      }
    } catch (error) {
      if (activeRequest.current !== request) return;
      if (error.name === "AbortError") return;
      if (request.batchControl) request.batchControl.cancelled = true;
      const code = receivedEvent ? "interrupted" : "server";
      patchMessage(chat.id, messageId, {
        status: "error",
        outcome: "error",
        statusDetail: "",
        error: { code, message: localizedError(code, t) },
      });
      setRequestPending(false);
      activeRequest.current = null;
      setSrAnnouncement(localizedError(code, t));
    } finally {
      request.timeout?.clear();
      window.clearTimeout(request.warmupTimer);
      if (activeRequest.current === request) {
        activeRequest.current = null;
        setRequestPending(false);
      }
    }
  }

  function submitDraft(event) {
    event?.preventDefault();
    if (documentError) return;
    if (
      (!selectedDocument && isMissingTextbookSelection(answerMode, currentGrade, visibleSubjectId))
      || (selectedDocument && documentUseTextbook && (!currentGrade || !visibleSubjectId))
    ) {
      setSelectionError(true);
      window.clearTimeout(selectionErrorTimeout.current);
      selectionErrorTimeout.current = window.setTimeout(() => {
        setSelectionError(false);
        selectionErrorTimeout.current = null;
      }, 4500);
      return;
    }
    sendQuestion(draftValue, {
      customSystemPrompt: systemPrompt,
      requestedAnswerInstructions: answerInstructions.trim(),
      documentFile: selectedDocument,
      documentUseTextbook,
    });
  }

  function onComposerKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && window.matchMedia("(min-width: 768px)").matches) {
      event.preventDefault();
      submitDraft(event);
    }
  }

  function onComposerInput(event) {
    const input = event.currentTarget;
    if (input.value.length > MAX_QUESTION_LENGTH) {
      storeDraft(input.value.slice(0, MAX_QUESTION_LENGTH));
      showToast(t.shortened);
    } else {
      storeDraft(input.value);
    }
  }

  async function copyAnswer(message) {
    const sources = message.sources ?? [];
    const byNumber = new Map(sources.map((source) => [String(source.n), source]));
    const answer = message.text.replace(/\[(\d+)\]/g, (marker, number) => {
      const source = byNumber.get(number);
      return source ? `[${sourcePageLabel(source, language)}]` : "";
    });
    const references = [...new Set(sources.map((source) => (
      `${sourceCatalogLabel(source, catalog, language)} — ${sourcePageLabel(source, language)}`
    )))];
    const copyText = references.length
      ? `${answer}\n\n${t.sourceHeading}: ${references.join("; ")}`
      : answer;
    try {
      await navigator.clipboard.writeText(copyText);
      setCopiedMessageId(message.id);
      setTimeout(() => setCopiedMessageId(""), 2000);
    } catch {
      showToast(t.copyFailed);
    }
  }

  async function copyReference(source) {
    const label = `${sourceCatalogLabel(source, catalog, language)} — ${sourcePageLabel(source, language)}`;
    try {
      await navigator.clipboard.writeText(label);
      showToast(t.copied);
    } catch {
      showToast(t.copyFailed);
    }
  }

  function chooseChat(chat) {
    if (activeRequest.current || activeBatch.current) stopGenerating();
    setActiveChatId(chat.id);
    setDraft(chat.draft ?? "");
    setSelectedMessageId(latestAssistant(chat.messages)?.id ?? "");
    setDrawerOpen(false);
    setAtBottom(true);
    requestAnimationFrame(() => {
      if (window.matchMedia("(min-width: 768px)").matches) composerRef.current?.focus();
    });
  }

  function requestDeleteChat(chat) {
    deleteTriggerRef.current = document.activeElement;
    setDeleteTargetChat(chat);
  }

  function deleteChat() {
    const chat = deleteTargetChat;
    if (!chat) return;
    if (
      activeRequest.current?.chatId === chat.id
      || activeBatch.current?.chatId === chat.id
    ) stopGenerating();
    const remaining = chats
      .filter((item) => item.id !== chat.id)
      .sort((a, b) => b.updatedAt - a.updatedAt);
    if (!remaining.length) remaining.push(createChat());
    setChats(remaining);
    if (activeChatId === chat.id) setActiveChatId(remaining[0].id);
    setMessageMenu("");
    setDeleteTargetChat(null);
  }

  function renameChat(chat) {
    setRenameDraft(chat.title || t.newChat);
    setRenamingChatId(chat.id);
    setMessageMenu("");
  }

  function saveRename(chat) {
    const currentTitle = chat.title || t.newChat;
    const title = normalizeChatTitle(renameDraft, currentTitle);
    if (title !== currentTitle) patchChat(chat.id, { title });
    setRenamingChatId("");
  }

  function cancelRename() {
    setRenamingChatId("");
    setRenameDraft("");
  }

  function retryMessage(message, sourceLimitOverride = null) {
    const wait = Math.max(0, Math.ceil(((message.error?.retryAt ?? 0) - clock) / 1000));
    if (wait > 0) return;
    if (message.mode === "document" && !selectedDocument) {
      showToast(t.selectPdfForRetry);
      return;
    }
    const pageTarget = pageExplainRetryTarget(message);
    if (message.mode === "page_explain" && !pageTarget) return;
    sendQuestion(message.question, {
      retryMessageId: message.id,
      mode: message.mode ?? "textbook",
      sourceLimit: sourceLimitOverride ?? message.sourceLimit ?? 5,
      customSystemPrompt: message.systemPrompt ?? systemPrompt,
      requestedAnswerInstructions: message.answerInstructions ?? "",
      skipQuestionDetection: message.splitQuestionInput !== true,
      ...(message.mode === "document" ? { documentFile: selectedDocument } : {}),
      ...(message.mode === "document"
        ? { documentUseTextbook: message.documentUseTextbook === true }
        : {}),
      ...(message.mode === "document" && message.documentPageRange
        ? { documentPageRange: message.documentPageRange }
        : {}),
      ...(pageTarget ?? {}),
    });
  }

  function replyToClarification() {
    composerRef.current?.focus();
  }

  function preparePageExplanation() {
    storeDraft(t.pageExplainDraft);
    setSrAnnouncement(t.pageExplainHint);
    requestAnimationFrame(() => {
      composerRef.current?.focus();
      const position = t.pageExplainDraft.length;
      composerRef.current?.setSelectionRange(position, position);
    });
  }

  function sendStudyPrompt(message, question) {
    const mode = message.mode === "page_explain" ? "textbook" : message.mode ?? "textbook";
    if (mode === "document" && !selectedDocument) return;
    sendQuestion(question, {
      mode,
      sourceLimit: message.sourceLimit ?? 5,
      customSystemPrompt: message.systemPrompt ?? systemPrompt,
      requestedAnswerInstructions: "",
      skipQuestionDetection: true,
      ...(mode === "document" ? {
        documentFile: selectedDocument,
        documentUseTextbook: message.documentUseTextbook === true,
        documentPageRange: message.documentPageRange ?? null,
      } : {}),
    });
  }

  async function submitAnswerFeedback(message, rating, reason = "") {
    const requestId = message.requestId;
    const chatId = activeChatId;
    if (
      !requestId
      || !["up", "down"].includes(rating)
      || feedbackRequests.current.has(requestId)
      || message.feedbackState === "submitted"
    ) return;
    feedbackRequests.current.add(requestId);
    patchMessage(chatId, message.id, {
      feedbackState: "submitting",
      feedbackRating: rating,
      feedbackReason: reason,
    });
    try {
      const response = await postFeedback({
        request_id: requestId,
        rating,
        ...(reason ? { reason } : {}),
      });
      if (!response.ok) throw new Error("feedback");
      const result = await response.json();
      if (result?.status !== "accepted") throw new Error("feedback");
      patchMessage(chatId, message.id, { feedbackState: "submitted" });
      setSrAnnouncement(t.feedbackThanks);
    } catch {
      patchMessage(chatId, message.id, { feedbackState: "error" });
      setSrAnnouncement(t.feedbackFailed);
    } finally {
      feedbackRequests.current.delete(requestId);
    }
  }

  function handleAnswerFeedback(message, action, rating, reason = "") {
    if (action === "choose") {
      patchMessage(activeChatId, message.id, {
        feedbackState: "choosing",
        feedbackRating: "down",
        feedbackReason: "",
      });
    } else if (action === "close") {
      patchMessage(activeChatId, message.id, {
        feedbackState: "",
        feedbackRating: "",
        feedbackReason: "",
      });
    } else if (action === "retry") {
      submitAnswerFeedback(
        message,
        message.feedbackRating,
        message.feedbackReason,
      );
    } else if (action === "submit") {
      submitAnswerFeedback(message, rating, reason);
    }
  }

  function explainSourcePage(source) {
    const pageTarget = pageExplainRequest(source, language);
    if (!pageTarget) return;
    const grade = String(source.grade ?? "");
    const gradeEntry = grades.find((entry) => String(entry.grade) === grade);
    const subject = gradeEntry?.subjects?.find(
      (item) => String(item.book_id ?? "") === String(source.book_id ?? ""),
    );
    if (!subject) return;
    sendQuestion(pageTarget.question, {
      mode: "page_explain",
      pageTarget,
      grade,
      subjectId: subject.subject_id,
    });
  }

  const filteredChats = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    return [...nonEmptyChats(chats)]
      .sort((a, b) => b.updatedAt - a.updatedAt)
      .filter((chat) => !query || `${chat.title} ${chat.grade} ${chat.subjectId}`.toLocaleLowerCase().includes(query));
  }, [chats, search]);

  const onMessageScroll = () => {
    const element = messagesRef.current;
    if (!element) return;
    setAtBottom(element.scrollHeight - element.scrollTop - element.clientHeight < 80);
  };

  const selectedBookLabel = selectedSources[0]
    ? sourceCatalogLabel(selectedSources[0], catalog, language)
    : t.app;
  const canSendWithoutBook = answerMode === "general"
    || Boolean(selectedDocument && !documentUseTextbook);
  const activeQuestionSettingsDisabled = requestPending || !online;
  const questionPlaceholder = selectedDocument
    ? t.documentPlaceholder
    : answerMode === "general" ? t.generalPlaceholder : t.placeholder;
  const questionDisclaimer = selectedDocument
    ? documentUseTextbook ? t.documentRagDisclaimer : t.documentDisclaimer
    : answerMode === "general" ? t.generalDisclaimer : t.disclaimer;

  useEffect(() => {
    if (answerMode === "general" || (currentGrade && visibleSubjectId)) {
      setSelectionError(false);
      window.clearTimeout(selectionErrorTimeout.current);
      selectionErrorTimeout.current = null;
    }
  }, [answerMode, currentGrade, visibleSubjectId]);

  useEffect(() => () => window.clearTimeout(selectionErrorTimeout.current), []);

  return (
    <div className={`app-root ${historyCollapsed ? "history-collapsed" : ""}`} data-theme={resolvedTheme}>
      <a className="skip-link" href="#composer">{t.skipInput}</a>
      <h1 className="visually-hidden">{t.app}</h1>
      {!online && <div className="offline-banner" role="status"><span aria-hidden="true">!</span>{t.offline}</div>}

      <div className="workspace">
        <HistoryPanel
          catalog={catalog}
          chats={filteredChats}
          activeChatId={activeChatId}
          collapsed={historyCollapsed}
          language={language}
          search={search}
          onSearch={setSearch}
          onNewChat={() => startNewChat()}
          onChoose={chooseChat}
          onRename={renameChat}
          renamingChatId={renamingChatId}
          renameDraft={renameDraft}
          setRenameDraft={setRenameDraft}
          onSaveRename={saveRename}
          onCancelRename={cancelRename}
          onDelete={requestDeleteChat}
          onCollapse={() => {
            setHistoryCollapsed((value) => !value);
          }}
          onAbout={() => {
            setDrawerOpen(false);
            setAboutOpen(true);
          }}
          onLegal={openLegal}
          chatToolsHighlighted={tutorialOpen && tutorialStep === 6}
          footerHighlighted={tutorialOpen && tutorialStep === 7}
          menuId={messageMenu}
          setMenuId={setMessageMenu}
          t={t}
          drawer={false}
        />

        <main className="chat-main">
          <header className="topbar">
            <button
              ref={drawerTriggerRef}
              className={`icon-button mobile-history-trigger ${tutorialOpen && (tutorialStep === 6 || tutorialStep === 7) ? "tour-highlight" : ""}`}
              type="button"
              aria-label={t.openHistory}
              onClick={() => setDrawerOpen(true)}
            >
              <Icon name="menu" />
            </button>
            <div className={`selectors ${tutorialOpen && tutorialStep === 0 ? "tour-highlight" : ""}`}>
              <label className="visually-hidden" htmlFor="grade-select">{t.selectGrade}</label>
              <select
                id="grade-select"
                aria-label={t.selectGrade}
                aria-describedby={catalogLoading ? "catalog-warming-status" : undefined}
                className={!currentGrade ? "needs-selection" : ""}
                value={grades.some((entry) => String(entry.grade) === currentGrade) ? currentGrade : ""}
                disabled={catalogLoading || catalogError || isGenerating}
                aria-busy={catalogLoading}
                onChange={(event) => changeGrade(event.target.value)}
              >
                <option value="">{catalogLoading ? "…" : t.selectGrade}</option>
                {grades.map((entry) => (
                  <option key={entry.grade} value={entry.grade}>{t.grade(entry.grade)}</option>
                ))}
              </select>
              <label className="visually-hidden" htmlFor="subject-select">{t.selectSubject}</label>
              <select
                id="subject-select"
                aria-label={currentGrade ? t.selectSubject : t.chooseGradeFirst}
                aria-describedby={catalogLoading ? "catalog-warming-status" : undefined}
                title={!currentGrade ? t.chooseGradeFirst : ""}
                className={currentGrade && !visibleSubjectId ? "needs-selection" : ""}
                value={visibleSubjectId}
                disabled={!currentGrade || catalogLoading || catalogError || isGenerating}
                aria-busy={catalogLoading}
                onChange={(event) => changeSubject(event.target.value)}
              >
                <option value="">{t.selectSubject}</option>
                {subjects.map((subject) => (
                  <option key={subject.subject_id} value={subject.subject_id}>
                    {subject.name?.[language] ?? subject.subject ?? t.selectSubject}
                  </option>
                ))}
              </select>
              {catalogError && (
                <button className="inline-retry" type="button" onClick={() => fetchCatalog()}>
                  {t.loadCatalogError} <span aria-hidden="true">↻</span>
                </button>
              )}
            </div>
            <div className="topbar-actions">
              {!sourcesOpen && (
                <button
                  ref={sourceTriggerRef}
                  className={`text-button source-toggle ${tutorialOpen && tutorialStep === 4 ? "tour-highlight" : ""}`}
                  type="button"
                  onClick={() => setSourcesOpen(true)}
                >
                  <Icon name="book" size={18} />
                  {t.sourcesCount(selectedSources.length)}
                </button>
              )}
              <div
                className={`language-toggle wide-tool ${tutorialOpen && tutorialStep === 5 ? "tour-highlight" : ""}`}
                role="group"
                aria-label={t.language}
              >
                <button type="button" aria-label="English" aria-pressed={language === "en"} onClick={() => setLanguage("en")}>EN</button>
                <button type="button" aria-label="Монгол" aria-pressed={language === "mn"} onClick={() => setLanguage("mn")}>МН</button>
              </div>
              <div className={`theme-control wide-tool ${tutorialOpen && tutorialStep === 5 ? "tour-highlight" : ""}`}>
                <Icon name={resolvedTheme === "dark" ? "moon" : "sun"} size={17} />
                <label className="visually-hidden" htmlFor="theme-select">{t.theme}</label>
                <select id="theme-select" aria-label={`${t.theme}: ${themeLabel}`} value={theme} onChange={(event) => setTheme(event.target.value)}>
                  <option value="system">{t.system}</option>
                  <option value="light">{t.light}</option>
                  <option value="dark">{t.dark}</option>
                </select>
              </div>
              <button
                type="button"
                className="text-button wide-tool guide-button"
                onClick={openTutorial}
              >
                {t.howToUse}
              </button>
              <button
                type="button"
                className={`icon-button mobile-more-button ${tutorialOpen && tutorialStep === 5 && !mobileMoreOpen ? "tour-highlight" : ""}`}
                aria-label={t.more}
                aria-expanded={mobileMoreOpen}
                title={t.more}
                onClick={() => setMobileMoreOpen((open) => !open)}
              >
                <Icon name="more" />
              </button>
              {mobileMoreOpen && (
                <div className={`mobile-tools-menu ${tutorialOpen && tutorialStep === 5 ? "tour-highlight" : ""}`}>
                  <div className="language-toggle" role="group" aria-label={t.language}>
                    <button type="button" aria-label="English" aria-pressed={language === "en"} onClick={() => {
                      setLanguage("en");
                      setMobileMoreOpen(false);
                    }}>EN</button>
                    <button type="button" aria-label="Монгол" aria-pressed={language === "mn"} onClick={() => {
                      setLanguage("mn");
                      setMobileMoreOpen(false);
                    }}>МН</button>
                  </div>
                  <div className="theme-control">
                    <Icon name={resolvedTheme === "dark" ? "moon" : "sun"} size={17} />
                    <label className="visually-hidden" htmlFor="mobile-theme-select">{t.theme}</label>
                    <select id="mobile-theme-select" aria-label={`${t.theme}: ${themeLabel}`} value={theme} onChange={(event) => {
                      setTheme(event.target.value);
                      setMobileMoreOpen(false);
                    }}>
                      <option value="system">{t.system}</option>
                      <option value="light">{t.light}</option>
                      <option value="dark">{t.dark}</option>
                    </select>
                  </div>
                  <button
                    type="button"
                    className="text-button guide-menu-button"
                    onClick={openTutorial}
                  >
                    {t.howToUse}
                  </button>
                </div>
              )}
            </div>
          </header>

          <section
            ref={messagesRef}
            className="messages-area"
            aria-label={t.app}
            onScroll={onMessageScroll}
          >
            {catalogLoading && (
              <div
                id="catalog-warming-status"
                className="catalog-warming-status"
                role="status"
                aria-live="polite"
                aria-atomic="true"
              >
                {t.catalogWarmingUp}
              </div>
            )}
            {catalogError && (
              <div className="catalog-error" role="alert">
                <span aria-hidden="true">!</span>
                <p>{t.loadCatalogError}</p>
                <button type="button" className="text-button" onClick={() => fetchCatalog()}>{t.retry}</button>
              </div>
            )}
            {tutorialOpen && (
              <div className="message-column">
                <TutorialCard
                  t={t}
                  stepIndex={tutorialStep}
                  onBack={() => setTutorialStep((step) => Math.max(0, step - 1))}
                  onNext={() => setTutorialStep((step) => Math.min(TUTORIAL_STEP_COUNT - 1, step + 1))}
                  onDismiss={dismissTutorial}
                />
              </div>
            )}
            {activeChat?.messages.length ? (
              <div className="message-column">
                {activeChat.messages.map((message, index) => (
                  message.role === "user" ? (
                    <article className="message user-message" key={message.id}>
                      <span className="visually-hidden">{t.you}: </span>
                      <div className="user-message-content">
                        <span className="message-mode">
                          {message.mode === "general"
                            ? t.generalMode
                            : message.mode === "document"
                              ? message.documentUseTextbook
                                ? t.documentTextbookMode
                                : t.documentMode
                              : message.mode === "page_explain"
                              ? t.pageExplainMode(
                                message.pageTarget?.page_start,
                                message.pageTarget?.page_end,
                              )
                              : t.textbookModeWithSources(message.sourceLimit ?? 5)}
                        </span>
                        {message.documentName && (
                          <span className="document-message-name">{message.documentName}</span>
                        )}
                        <p>{message.text}</p>
                        {message.answerInstructions && (
                          <div className="user-answer-instructions">
                            <span>{t.answerInstructionsLabel}</span>
                            <p>{message.answerInstructions}</p>
                          </div>
                        )}
                      </div>
                    </article>
                  ) : (
                    <article
                      className={`message assistant-message ${selectedMessage?.id === message.id ? "is-selected" : ""}`}
                      key={message.id}
                      onClick={(event) => {
                        if (!event.target.closest("button,a")) setSelectedMessageId(message.id);
                      }}
                    >
                      <div className="assistant-avatar" aria-hidden="true"><Icon name="book" size={16} /></div>
                      <div className="assistant-content">
                        <span className="visually-hidden">{t.tutor}: </span>
                        {message.warmingUp && ["searching", "reading", "splitting", "writing"].includes(message.status) && (
                          <div className="status-searching" role="status">
                            <span className="loading-dots" aria-hidden="true"><i /><i /><i /></span>
                            <span>{t.wakingUp}</span>
                          </div>
                        )}
                        {!message.warmingUp && ["searching", "reading", "splitting"].includes(message.status) && !message.text && (
                          <div className="status-searching" role="status">
                            <span className="loading-dots" aria-hidden="true"><i /><i /><i /></span>
                            <span>{message.status === "splitting"
                              ? t.splittingQuestions
                              : message.statusDetail
                                || (message.status === "reading"
                                  ? t.reading
                                  : message.mode === "general"
                                    ? t.startedGeneral
                                    : message.mode === "document"
                                      ? t.readingDocument
                                      : Date.now() - (message.statusStartedAt ?? message.createdAt) > 8000
                                        ? t.stillSearching
                                        : t.searching)}</span>
                          </div>
                        )}
                        {message.status === "queued" && (
                          <div className="status-searching" role="status">{t.queuedQuestion}</div>
                        )}
                        {message.text
                          && !isClarificationResponse(message)
                          && message.outcome !== "not_found"
                          && message.outcome !== "error"
                          && message.status !== "not_found" && (
                          <div className="markdown-answer">
                            <Suspense fallback={<p className="markdown-answer">{message.text}</p>}>
                              <AnswerRenderer
                                answer={message.text}
                                sources={message.sources}
                                language={language}
                                onSource={(number) => openSource(message.id, number)}
                                messageId={message.id}
                                requestId={message.requestId}
                                outcome={message.outcome}
                                feedbackState={message.feedbackState}
                                onFeedback={(action, rating, reason) => (
                                  handleAnswerFeedback(message, action, rating, reason)
                                )}
                              />
                            </Suspense>
                            {message.status === "writing" && <span className="typing-cursor" aria-hidden="true">▍</span>}
                          </div>
                        )}
                        {!message.warmingUp && message.status === "writing" && !message.text && (
                          <div className="status-writing" role="status">
                            {message.statusDetail || (message.mode === "general" ? t.startedGeneral : t.writing)}
                          </div>
                        )}
                        {imageStatusWarning(message.imageStatus, language) && (
                          <p className="missing-source-warning" role="note">
                            ⓘ {imageStatusWarning(message.imageStatus, language)}
                          </p>
                        )}
                        {message.status === "stopped" && <span className="status-label">{t.stopped}</span>}
                        {(message.outcome === "not_found" || message.status === "not_found") && (
                          <div className="notice-box answer-state-card" role="status">
                            <span aria-hidden="true"><Icon name="book" size={18} /></span>
                            <div>
                              <strong>{message.mode === "document"
                                ? message.documentUseTextbook
                                  ? message.notFoundReason === "no_questions"
                                    ? t.documentNoQuestions
                                    : t.documentRagNoEvidence
                                  : t.documentNotFound
                                : t.notFound(sourceCatalogLabel({ grade: currentGrade, book_id: activeSubject?.book_id, subject: activeSubject?.subject }, catalog, language))}</strong>
                              <p>{t.notFoundHint}</p>
                              {message.mode === "textbook" && <p>{t.pageExplainHint}</p>}
                              <div className="answer-state-actions">
                                {higherSourceLimit(message.sourceLimit)
                                  && (message.mode === "textbook"
                                    || message.mode === "document"
                                      && message.documentUseTextbook
                                      && selectedDocument)
                                  && message.notFoundReason !== "no_questions" && (
                                  <button
                                    type="button"
                                    className="answer-state-action"
                                    disabled={isGenerating || !online || currentCooldownSeconds > 0}
                                    onClick={() => retryMessage(message, higherSourceLimit(message.sourceLimit))}
                                  >
                                    {t.moreSourcesRetry(higherSourceLimit(message.sourceLimit))}
                                  </button>
                                )}
                                {message.mode === "textbook" && (
                                  <button
                                    type="button"
                                    className="answer-state-action"
                                    disabled={!online}
                                    onClick={preparePageExplanation}
                                  >
                                    {t.pageExplainAction}
                                  </button>
                                )}
                              </div>
                            </div>
                          </div>
                        )}
                        {isClarificationResponse(message) && (
                          <div className="notice-box answer-state-card clarification-card" role="status">
                            <span aria-hidden="true"><Icon name="book" size={18} /></span>
                            <div>
                              <strong>{t.clarificationTitle}</strong>
                              <p className="clarification-text">{message.text}</p>
                              <p>{t.clarificationHint}</p>
                              <div className="answer-state-actions">
                                <button
                                  type="button"
                                  className="answer-state-action"
                                  onClick={replyToClarification}
                                >
                                  {t.clarificationReply}
                                </button>
                              </div>
                            </div>
                          </div>
                        )}
                        {message.status === "error" && (
                          <div className="error-box">
                            <span aria-hidden="true">!</span>
                            <div>
                              <p>{message.error?.code === "rate_limited"
                                ? currentCooldownSeconds > 0 ? t.rateLimit(currentCooldownSeconds) : t.tryAgainNow
                                : message.error?.message ?? t.serverError}</p>
                              {index === activeChat.messages.length - 1 && (
                                <button
                                  type="button"
                                  className="retry-button"
                                  disabled={Boolean(message.error?.retryAt > clock) || isGenerating}
                                  onClick={() => retryMessage(message)}
                                >
                                  <Icon name="retry" size={16} /> {t.retry}
                                </button>
                              )}
                            </div>
                          </div>
                        )}
                        {message.status === "done"
                          && message.outcome !== "not_found"
                          && message.outcome !== "error"
                          && message.mode !== "general"
                          && !message.sources?.length
                          && !isClarificationResponse(message) && (
                          <p className="missing-source-warning" role="note">ⓘ {t.noPageWarning}</p>
                        )}
                        {message.sources?.length > 0 && (
                          <div className="source-chips" aria-label={t.sources}>
                            {[...new Map(message.sources.map((source) => [
                              sourcePageLabel(source, language),
                              source,
                            ])).values()].map((source) => (
                              <button
                                type="button"
                                key={`${message.id}-${source.n}`}
                                className="source-chip"
                                onClick={() => openSource(message.id, source.n)}
                              >
                                <Icon name="book" size={14} /> {sourcePageLabel(source, language)}
                              </button>
                            ))}
                          </div>
                        )}
                        {message.status === "done"
                          && message.outcome === "answered"
                          && message.text
                          && !isClarificationResponse(message)
                          && (message.mode !== "document" || selectedDocument)
                          && (
                            <div className="study-action-bar" role="group" aria-label={t.studyActionsLabel}>
                              <span className="study-action-label">{t.studyActionsLabel}</span>
                              {t.studyPrompts.map((prompt) => (
                                <button
                                  type="button"
                                  className="study-action"
                                  key={prompt.label}
                                  disabled={isGenerating || !online || currentCooldownSeconds > 0}
                                  onClick={() => sendStudyPrompt(message, prompt.question)}
                                >
                                  {prompt.label}
                                </button>
                              ))}
                            </div>
                          )}
                        {!["queued", "searching", "reading", "splitting", "writing"].includes(message.status) && (
                          <div className="message-actions" aria-label={`${t.tutor} actions`}>
                            <button type="button" className="quiet-button" aria-label={copiedMessageId === message.id ? t.copied : t.copy} title={copiedMessageId === message.id ? t.copied : t.copy} onClick={() => copyAnswer(message)}>
                              <Icon name={copiedMessageId === message.id ? "check" : "copy"} size={16} />
                            </button>
                            {index === activeChat.messages.length - 1 && (
                              <button type="button" className="quiet-button" aria-label={t.retry} title={t.retry} disabled={isGenerating} onClick={() => retryMessage(message)}>
                                <Icon name="retry" size={16} />
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    </article>
                  )
                ))}
              </div>
            ) : (
              <EmptyState
                t={t}
                grade={currentGrade}
                subjectName={activeSubject?.name?.[language]}
                answerMode={answerMode}
                starterQuestions={canSendWithoutBook ? t.generalStarterQuestions : starterQuestions}
                disabled={
                  (!canSendWithoutBook && (!currentGrade || !visibleSubjectId || catalogLoading)) ||
                  !online ||
                  currentCooldownSeconds > 0
                }
                onChoose={(question) => sendQuestion(question)}
              />
            )}
          </section>

          {!atBottom && activeChat?.messages.length > 0 && (
            <button
              type="button"
              className="scroll-bottom"
              aria-label={t.scrollBottom}
              title={t.scrollBottom}
              onClick={() => {
                messagesRef.current?.scrollTo({
                  top: messagesRef.current.scrollHeight,
                  behavior: scrollBehaviorForMotion(
                    window.matchMedia("(prefers-reduced-motion: reduce)").matches,
                  ),
                });
                setAtBottom(true);
              }}
            >
              <Icon name="down" />
            </button>
          )}

          <footer className="composer-wrap">
            <div className="answer-controls">
              <div
                className={`answer-mode-field ${tutorialOpen && tutorialStep === 1 ? "tour-highlight" : ""}`}
              >
                <span className="answer-mode-label" id="answer-mode-label">{t.answerMode}</span>
                <div className="answer-mode-control" role="group" aria-labelledby="answer-mode-label">
                  <button
                    type="button"
                    aria-pressed={answerMode === "textbook"}
                    disabled={activeQuestionSettingsDisabled}
                    onClick={() => setAnswerMode("textbook")}
                  >
                    {t.textbookMode}
                  </button>
                  <button
                    type="button"
                    aria-pressed={answerMode === "general"}
                    disabled={activeQuestionSettingsDisabled}
                    onClick={() => setAnswerMode("general")}
                  >
                    {t.generalMode}
                  </button>
                </div>
              </div>
              <label
                className={`source-limit-control ${tutorialOpen && tutorialStep === 2 ? "tour-highlight" : ""}`}
                htmlFor="source-limit"
              >
                <span>{t.sourceCountLabel}</span>
                <select
                  id="source-limit"
                  value={sourceLimit}
                  disabled={
                    activeQuestionSettingsDisabled
                    || answerMode === "general"
                    || Boolean(selectedDocument && !documentUseTextbook)
                  }
                  onChange={(event) => setSourceLimit(Number(event.target.value))}
                >
                  {SOURCE_LIMIT_OPTIONS.map((count) => (
                    <option key={count} value={count}>{t.sourceCount(count)}</option>
                  ))}
                </select>
              </label>
              {answerMode === "general" && <p className="general-mode-note">{t.generalModeNote}</p>}
            </div>
            <details className="ai-instructions">
              <summary>{t.aiInstructions}</summary>
              <div className="ai-instructions-fields">
                <label htmlFor="system-prompt">
                  <span>{t.systemPromptLabel}</span>
                  <textarea
                    id="system-prompt"
                    value={systemPrompt}
                    maxLength={MAX_SYSTEM_PROMPT_LENGTH}
                    disabled={requestPending || batchPending || !online}
                    placeholder={t.systemPromptPlaceholder}
                    onChange={(event) => setSystemPrompt(event.target.value)}
                  />
                  <small>{t.systemPromptHelp}</small>
                </label>
                <label htmlFor="answer-instructions">
                  <span>{t.answerInstructionsLabel}</span>
                  <textarea
                    id="answer-instructions"
                    value={answerInstructions}
                    maxLength={MAX_ANSWER_INSTRUCTIONS_LENGTH}
                    disabled={requestPending || batchPending || !online}
                    placeholder={t.answerInstructionsPlaceholder}
                    onChange={(event) => setAnswerInstructions(event.target.value)}
                  />
                  <small>{t.answerInstructionsHelp}</small>
                </label>
              </div>
            </details>
            {selectionError && (
              <p className="composer-error" role="alert" aria-live="assertive">
                {t.missingTextbookSelection}
              </p>
            )}
            {documentError && (
              <p className="composer-error" role="alert" aria-live="assertive">
                {documentError}
              </p>
            )}
            {selectedDocument && (
              <>
                <div className="document-attachment" aria-label={t.documentMode}>
                  <strong>{documentUseTextbook ? t.documentTextbookMode : t.documentMode}</strong>
                  <span title={selectedDocument.name}>{selectedDocument.name}</span>
                  <button
                    type="button"
                    className="quiet-button"
                    aria-label={t.removePdf}
                    title={t.removePdf}
                    disabled={requestPending || batchPending}
                    onClick={removeDocument}
                  >
                    <Icon name="close" size={16} />
                  </button>
                </div>
                <label className="document-rag-toggle">
                  <input
                    type="checkbox"
                    checked={documentUseTextbook}
                    disabled={requestPending || batchPending}
                    onChange={(event) => setDocumentUseTextbook(event.currentTarget.checked)}
                  />
                  <span>{t.documentUseTextbook}</span>
                </label>
                <p className="document-rag-help">
                  {documentUseTextbook ? t.documentUseTextbookHelp : t.documentUseTextbookOptional}
                </p>
              </>
            )}
            <form
              className={`composer ${tutorialOpen && tutorialStep === 3 ? "tour-highlight" : ""}`}
              onSubmit={submitDraft}
            >
              <input
                ref={documentInputRef}
                className="visually-hidden"
                type="file"
                accept="application/pdf,.pdf"
                aria-label={t.attachPdf}
                disabled={!online || requestPending || batchPending}
                onChange={chooseDocument}
              />
              <button
                className="attach-button"
                type="button"
                aria-label={t.attachPdf}
                title={t.attachPdf}
                disabled={!online || requestPending || batchPending}
                onClick={() => documentInputRef.current?.click()}
              >
                <Icon name="attach" size={18} />
              </button>
              <label className="visually-hidden" htmlFor="composer">{questionPlaceholder}</label>
              <textarea
                id="composer"
                ref={composerRef}
                value={draftValue}
                rows={1}
                placeholder={questionPlaceholder}
                disabled={!online}
                onChange={onComposerInput}
                onKeyDown={onComposerKeyDown}
                aria-describedby="composer-help"
              />
              {draftValue.length >= 1800 && (
                <span className={`character-count ${draftValue.length >= MAX_QUESTION_LENGTH ? "at-limit" : ""}`}>
                  {language === "mn" ? draftValue.length.toLocaleString("mn-MN").replaceAll(",", " ") : draftValue.length.toLocaleString("en-US")} / {language === "mn" ? "2 000" : "2,000"}
                </span>
              )}
              {isGenerating ? (
                <button className="send-button stop-button" type="button" aria-label={t.stop} title={t.stop} onClick={stopGenerating}>
                  <Icon name="stop" />
                </button>
              ) : (
                <button
                  className="send-button"
                  type="submit"
                  aria-label={t.send}
                  title={t.send}
                  disabled={
                    !draftValue.trim() ||
                    !online ||
                    currentCooldownSeconds > 0 ||
                    requestPending
                  }
                >
                  <Icon name="send" />
                </button>
              )}
            </form>
            <p id="composer-help" className="composer-disclaimer">
              {questionDisclaimer} · {t.pdfAttachmentHelp}
            </p>
          </footer>
        </main>

        <SourcesPanel
          highlighted={tutorialOpen && tutorialStep === 4 && sourcesOpen}
          panelRef={sourcePanelRef}
          isOpen={sourcesOpen}
          onClose={() => setSourcesOpen(false)}
          listRef={sourceListRef}
          selectedMessage={selectedMessage}
          sources={selectedSources}
          catalog={catalog}
          language={language}
          flashingSource={flashingSource}
          expandedSources={expandedSources}
          onToggleExpanded={(id) => setExpandedSources((previous) => {
            const next = new Set(previous);
            if (next.has(id)) next.delete(id);
            else next.add(id);
            return next;
          })}
          onCopy={copyReference}
          onExplainPage={explainSourcePage}
          isGenerating={isGenerating}
          t={t}
          selectedBookLabel={selectedBookLabel}
        />
        {sourcesOpen && (
          <button
            type="button"
            className="sources-backdrop"
            aria-label={t.close}
            onClick={() => setSourcesOpen(false)}
          />
        )}
      </div>

      {drawerOpen && (
        <div className="drawer-layer">
          <button type="button" className="drawer-backdrop" aria-label={t.close} onClick={closeDrawer} />
          <HistoryPanel
            ref={drawerRef}
            catalog={catalog}
            chats={filteredChats}
            activeChatId={activeChatId}
            collapsed={false}
            language={language}
            search={search}
            onSearch={setSearch}
            onNewChat={() => startNewChat()}
            onChoose={chooseChat}
            onRename={renameChat}
            renamingChatId={renamingChatId}
            renameDraft={renameDraft}
            setRenameDraft={setRenameDraft}
            onSaveRename={saveRename}
            onCancelRename={cancelRename}
            onDelete={requestDeleteChat}
            onCollapse={closeDrawer}
            onAbout={() => {
              setDrawerOpen(false);
              setAboutOpen(true);
            }}
            onLegal={openLegal}
            chatToolsHighlighted={tutorialOpen && tutorialStep === 6}
            footerHighlighted={tutorialOpen && tutorialStep === 7}
            menuId={messageMenu}
            setMenuId={setMessageMenu}
            t={t}
            drawer
          />
        </div>
      )}

      {deleteTargetChat && (
        <div className="dialog-layer" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setDeleteTargetChat(null);
        }}>
          <section
            className="confirm-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-title"
            aria-describedby="delete-description"
          >
            <h2 id="delete-title">{t.deleteTitle}</h2>
            <p id="delete-description">{t.deleteBody(deleteTargetChat.title || t.newChat)}</p>
            <div className="confirm-actions">
              <button type="button" className="cancel-button" onClick={() => setDeleteTargetChat(null)}>
                {t.cancel}
              </button>
              <button type="button" className="delete-confirm-button" onClick={deleteChat}>
                {t.delete}
              </button>
            </div>
          </section>
        </div>
      )}

      {aboutOpen && (
        <div className="dialog-layer" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setAboutOpen(false);
        }}>
          <section className="about-dialog" role="dialog" aria-modal="true" aria-labelledby="about-title">
            <div className="dialog-heading">
              <h2 id="about-title">{t.aboutTitle}</h2>
              <button type="button" className="icon-button" aria-label={t.close} onClick={() => setAboutOpen(false)}><Icon name="close" /></button>
            </div>
            <p>{t.aboutText}</p>
            <button className="primary-button" type="button" onClick={() => setAboutOpen(false)}>{t.close}</button>
          </section>
        </div>
      )}

      {legalOpen && (
        <div className="dialog-layer" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setLegalOpen(false);
        }}>
          <section
            className="legal-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="legal-title"
            aria-describedby="legal-intro"
          >
            <div className="dialog-heading">
              <h2 id="legal-title">{t.legalTitle}</h2>
              <button type="button" className="icon-button" aria-label={t.close} onClick={() => setLegalOpen(false)}>
                <Icon name="close" />
              </button>
            </div>
            <p id="legal-intro">{t.legalIntro}</p>
            <ul className="legal-list">
              <li>{t.legalCopyright}</li>
              <li>{t.legalRepositoryLicense}</li>
              <li>{t.legalEducationalUse}</li>
              <li>{t.legalImageContext}</li>
              <li>{t.legalPermission}</li>
              <li>{t.legalEndorsement}</li>
              <li>{t.legalAccuracy}</li>
              <li>{t.legalData}</li>
            </ul>
            <button className="primary-button" type="button" onClick={() => setLegalOpen(false)}>{t.close}</button>
          </section>
        </div>
      )}

      {toast && (
        <div
          className="toast"
          role="status"
          onMouseEnter={pauseToast}
          onMouseLeave={resumeToast}
          onFocus={pauseToast}
          onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget)) resumeToast();
          }}
        >
          {toast}
          <button
            type="button"
            aria-label={t.close}
            onClick={() => {
              window.clearTimeout(toastTimeout.current);
              toastTimeout.current = null;
              setToast("");
            }}
          >
            <Icon name="close" size={16} />
          </button>
        </div>
      )}
      <div className="visually-hidden" aria-live="polite" aria-atomic="true">{srAnnouncement}</div>
    </div>
  );
}

function activeSubjectName(subjectId, subjects, language, t) {
  return subjects.find((subject) => subject.subject_id === subjectId)?.name?.[language] ?? t.selectSubject;
}

function TutorialCard({ t, stepIndex, onBack, onNext, onDismiss }) {
  const steps = [
    [t.tutorialGradeTitle, t.tutorialGradeBody],
    [t.tutorialModeTitle, ""],
    [t.tutorialSourcesTitle, ""],
    [t.tutorialQuestionTitle, t.tutorialQuestionBody],
    [t.tutorialCitationsTitle, t.tutorialCitationsBody],
    [t.tutorialSettingsTitle, t.tutorialSettingsBody],
    [t.tutorialHistoryTitle, t.tutorialHistoryBody],
    [t.tutorialAboutTitle, t.tutorialAboutBody],
  ];
  const [stepTitle, stepBody] = steps[stepIndex] ?? steps[0];
  const stepDescription = stepIndex === 1
    ? (
      <>
        <span className="tutorial-mode-name">{t.textbookMode}</span>
        {t.tutorialTextbookModeBody}{" "}
        <span className="tutorial-mode-name">{t.generalMode}</span>
        {t.tutorialGeneralModeBody}
      </>
    )
    : stepIndex === 2
      ? (
        <>
          {t.tutorialSourcesPrefix}
          <span className="tutorial-mode-name">{t.textbookMode}</span>
          {t.tutorialSourcesSuffix}
        </>
      )
      : stepBody;
  return (
    <section className="tutorial-card" aria-labelledby="tutorial-title">
      <div className="tutorial-heading">
        <div>
          <h2 id="tutorial-title">{t.tutorialTitle}</h2>
          <p className="tutorial-progress">{t.tutorialProgress(stepIndex + 1, steps.length)}</p>
        </div>
        <button type="button" className="text-button" onClick={onDismiss}>{t.skipTutorial}</button>
      </div>
      <h3 className="tutorial-step-title">{stepTitle}</h3>
      <p id="tutorial-step-description" aria-live="polite" aria-atomic="true">{stepDescription}</p>
      <div className="tutorial-actions">
        <button type="button" className="cancel-button" disabled={stepIndex === 0} onClick={onBack}>
          {t.tutorialBack}
        </button>
        {stepIndex === steps.length - 1 ? (
          <button type="button" className="primary-button" onClick={onDismiss}>{t.tutorialDone}</button>
        ) : (
          <button type="button" className="primary-button" onClick={onNext}>{t.tutorialNext}</button>
        )}
      </div>
    </section>
  );
}

function EmptyState({ t, grade, subjectName, answerMode, starterQuestions, disabled, onChoose }) {
  return (
    <div className="empty-state">
      <div className="empty-icon" aria-hidden="true"><Icon name="book" size={28} /></div>
      <h2>{t.learnToday}</h2>
      <p className="selection-summary">
        {answerMode === "general"
          ? t.generalChooseHint
          : grade && subjectName ? `${t.grade(grade)} · ${subjectName}` : t.chooseAbove}
      </p>
      <div className="starter-grid">
        {starterQuestions.slice(0, 4).map((question) => (
          <button type="button" className="starter-card" key={question} disabled={disabled} onClick={() => onChoose(question)}>
            <span>{question}</span><span className="starter-arrow" aria-hidden="true">↗</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function HistoryPanel({
  ref,
  catalog,
  language,
  chats,
  activeChatId,
  collapsed,
  search,
  onSearch,
  onNewChat,
  onChoose,
  onRename,
  renamingChatId,
  renameDraft,
  setRenameDraft,
  onSaveRename,
  onCancelRename,
  onDelete,
  onCollapse,
  onAbout,
  onLegal,
  chatToolsHighlighted = false,
  footerHighlighted = false,
  menuId,
  setMenuId,
  t,
  drawer,
}) {
  const renameInputRef = useRef(null);
  const skipRenameBlur = useRef(false);
  const chatGroups = groupChatsByActivity(chats);

  useEffect(() => {
    const input = renameInputRef.current;
    skipRenameBlur.current = false;
    if (renamingChatId && input && input.offsetParent !== null) {
      input.focus();
      input.select();
    }
  }, [renamingChatId]);

  return (
    <nav ref={ref} className={`history-panel ${collapsed && !drawer ? "is-collapsed" : ""} ${drawer ? "is-drawer" : ""}`} aria-label={t.history}>
      <div className="history-brand">
        <img className="brand-mark" src="/logo.png" alt="" />
        {!collapsed || drawer ? <span className="brand-name">{t.app}</span> : null}
        <button
          type="button"
          className="icon-button collapse-button"
          aria-label={drawer ? t.close : collapsed ? t.expandSidebar : t.collapseSidebar}
          title={drawer ? t.close : collapsed ? t.expandSidebar : t.collapseSidebar}
          onClick={onCollapse}
        >
          <Icon name={drawer ? "close" : "panel"} size={18} />
        </button>
      </div>
      <button
        className={`new-chat-button ${chatToolsHighlighted ? "tour-highlight" : ""}`}
        type="button"
        onClick={onNewChat}
      >
        <Icon name="plus" size={18} />
        {!collapsed || drawer ? <span>{t.newChat}</span> : null}
      </button>
      {(!collapsed || drawer) && (
        <div className={`history-search ${chatToolsHighlighted ? "tour-highlight" : ""}`}>
          <Icon name="search" size={16} />
          <label className="visually-hidden" htmlFor={drawer ? "history-search-drawer" : "history-search"}>{t.searchChats}</label>
          <input id={drawer ? "history-search-drawer" : "history-search"} value={search} onChange={(event) => onSearch(event.target.value)} placeholder={t.searchChats} />
        </div>
      )}
      <div className={`history-list ${chatToolsHighlighted ? "tour-highlight" : ""}`}>
        {chats.length ? (
          chatGroups.map((group) => (
            <section className="history-group" key={group.key} aria-label={t[group.key]}>
              <h2 className="history-group-heading">{t[group.key]}</h2>
              {group.chats.map((chat) => (
            <div className={`history-row ${activeChatId === chat.id ? "is-active" : ""}`} key={chat.id}>
              {renamingChatId === chat.id ? (
                <form
                  className="history-rename-form"
                  onSubmit={(event) => event.preventDefault()}
                >
                  <input
                    ref={renameInputRef}
                    className="history-rename-input"
                    aria-label={t.rename}
                    value={renameDraft}
                    maxLength={80}
                    onChange={(event) => setRenameDraft(event.target.value.slice(0, 80))}
                    onBlur={() => {
                      if (skipRenameBlur.current) {
                        skipRenameBlur.current = false;
                        return;
                      }
                      onSaveRename(chat);
                    }}
                    onKeyDown={(event) => {
                      const action = renameActionForKey(
                        event.key,
                        event.nativeEvent.isComposing,
                      );
                      if (action === "save") {
                        event.preventDefault();
                        event.stopPropagation();
                        skipRenameBlur.current = true;
                        onSaveRename(chat);
                      } else if (action === "cancel") {
                        event.preventDefault();
                        event.stopPropagation();
                        skipRenameBlur.current = true;
                        onCancelRename();
                      }
                    }}
                  />
                </form>
              ) : (
                <button type="button" className="history-chat-button" aria-current={activeChatId === chat.id ? "page" : undefined} title={chat.title || t.newChat} onClick={() => onChoose(chat)}>
                  <span className="history-chat-title">
                    <span className="history-chat-title-text">{chat.title || t.newChat}</span>
                    {["queued", "searching", "reading", "splitting", "writing"].includes(chat.messages.at(-1)?.status) && (
                      <span className="history-generating-dot" role="status" aria-label={t.searching} />
                    )}
                  </span>
                  {!collapsed || drawer ? (
                    <span className="history-chat-subtitle">
                      {chat.grade ? t.grade(chat.grade) : t.selectGrade}
                      {chat.subjectId ? ` · ${findSubjectName(catalog, chat.grade, chat.subjectId, language)}` : ""}
                    </span>
                  ) : null}
                </button>
              )}
              {(!collapsed || drawer) && renamingChatId !== chat.id && (
                <div className="history-actions">
                  <button type="button" className="quiet-button history-menu-trigger" aria-label={`${t.more}: ${chat.title || t.newChat}`} aria-expanded={menuId === chat.id} onClick={() => setMenuId(menuId === chat.id ? "" : chat.id)}>
                    <Icon name="more" size={17} />
                  </button>
                  {menuId === chat.id && (
                    <div className="history-menu">
                      <button type="button" onClick={() => onRename(chat)}>{t.rename}</button>
                      <button type="button" className="delete-action" onClick={() => onDelete(chat)}>{t.delete}</button>
                    </div>
                  )}
                </div>
              )}
            </div>
              ))}
            </section>
          ))
        ) : (
          <p className="history-empty">{search ? t.noMatches : t.noChats}</p>
        )}
      </div>
      <div className={`history-footer ${footerHighlighted ? "tour-highlight" : ""}`}>
        <button
          type="button"
          className="about-link"
          aria-label={t.about}
          title={t.about}
          onClick={onAbout}
        >
          {!collapsed || drawer ? t.about : <span className="visually-hidden">{t.about}</span>}
        </button>
        <button
          type="button"
          className="about-link legal-link"
          aria-label={t.legalTitle}
          title={t.legalTitle}
          onClick={onLegal}
        >
          {!collapsed || drawer ? t.legalLink : <span className="visually-hidden">{t.legalLink}</span>}
        </button>
        {(!collapsed || drawer) && (
          <span
            className="project-version"
            title={`${t.projectVersion} ${packageJson.version}`}
          >
            v{packageJson.version}
          </span>
        )}
      </div>
    </nav>
  );
}

function findSubjectName(catalog, grade, subjectId, language) {
  const gradeEntry = (catalog?.grades ?? []).find((entry) => String(entry.grade) === String(grade));
  const subject = (gradeEntry?.subjects ?? []).find((item) => item.subject_id === subjectId);
  return subject?.name?.[language] ?? "";
}

function SourcesPanel({
  highlighted = false,
  panelRef,
  isOpen,
  onClose,
  listRef,
  selectedMessage,
  sources,
  catalog,
  language,
  flashingSource,
  expandedSources,
  onToggleExpanded,
  onCopy,
  onExplainPage,
  isGenerating,
  t,
  selectedBookLabel,
}) {
  const [sheetHeight, setSheetHeight] = useState(62);
  const dragStart = useRef(null);
  const didDrag = useRef(false);
  const selectedQuestion = sourceQuestion(selectedMessage);
  const isMobile = typeof window !== "undefined"
    && window.matchMedia("(max-width: 767px)").matches;
  const finishDrag = (event) => {
    if (!dragStart.current) return;
    const delta = event.clientY - dragStart.current.y;
    didDrag.current = Math.abs(delta) > 10;
    if (delta > 75) onClose();
    else if (delta < -45) {
      setSheetHeight((height) => Math.min(90, height + Math.round((-delta / window.innerHeight) * 100)));
    }
    dragStart.current = null;
  };
  return (
    <aside
      ref={panelRef}
      className={`sources-panel ${isOpen ? "is-open" : ""} ${highlighted ? "tour-highlight" : ""}`}
      aria-label={t.sources}
      role={isMobile ? "dialog" : "complementary"}
      aria-modal={isMobile ? "true" : undefined}
      style={{ "--sheet-height": `${sheetHeight}dvh` }}
    >
      <header className="sources-heading">
        <button
          type="button"
          className="sheet-handle"
          aria-label={sheetHeight >= 85 ? t.collapseSources : t.expandSources}
          title={sheetHeight >= 85 ? t.collapseSources : t.expandSources}
          onPointerDown={(event) => {
            dragStart.current = { y: event.clientY };
            event.currentTarget.setPointerCapture?.(event.pointerId);
          }}
          onPointerUp={finishDrag}
          onClick={() => {
            if (didDrag.current) {
              didDrag.current = false;
              return;
            }
            setSheetHeight((height) => height >= 85 ? 62 : 90);
          }}
        >
          <span />
        </button>
        <div>
          <h2>{t.sources}</h2>
          {selectedQuestion && <p title={selectedQuestion}>{t.forQuestion(selectedQuestion)}</p>}
        </div>
        <button type="button" className="icon-button" aria-label={t.close} title={t.close} onClick={onClose}><Icon name="close" size={18} /></button>
      </header>
      <div className="sources-list" ref={listRef}>
        {!selectedMessage ? (
          <div className="sources-empty">
            <Icon name="book" size={30} />
            <p>{t.emptySources}</p>
          </div>
        ) : ["queued", "searching", "reading", "splitting", "writing"].includes(selectedMessage.status) && !sources.length ? (
          <div className="source-loading" aria-hidden="true">
            <p>{selectedMessage.statusDetail || (selectedMessage.status === "queued"
              ? t.queuedQuestion
              : selectedMessage.status === "splitting"
                ? t.splittingQuestions
                : selectedMessage.status === "reading"
                  ? t.reading
                  : selectedMessage.mode === "general" ? t.startedGeneral : t.searching)}</p>
            <span /><span /><span />
          </div>
        ) : selectedMessage.status === "not_found" ? (
          <div className="source-no-results"><Icon name="book" size={24} /><p>{t.noSources}</p></div>
        ) : sources.length ? (
          sources.map((source) => {
            const label = sourcePageLabel(source, language);
            const sourceUrl = safeSourceUrl(source.source_url);
            const pageTarget = pageExplainRequest(source, language);
            const id = `${selectedMessage.id}-${source.n}`;
            const excerpt = typeof source.excerpt === "string" ? source.excerpt : "";
            const expanded = expandedSources.has(id);
            return (
              <article
                className={`source-card ${flashingSource === id ? "is-flashing" : ""}`}
                id={`source-${id}`}
                key={`${source.source_id ?? source.n}-${source.n}`}
              >
                <div className="source-card-top">
                  <span className="source-number">[{source.n}]</span>
                  <button type="button" className="quiet-button copy-reference" aria-label={t.copyReference} title={t.copyReference} onClick={() => onCopy(source)}><Icon name="copy" size={16} /></button>
                </div>
                <h3>{label}</h3>
                <p className="source-book-label">{sourceCatalogLabel(source, catalog, language) || selectedBookLabel}</p>
                {sourceUrl && (
                  <a className="source-book-link" href={sourceUrl} target="_blank" rel="noopener noreferrer">
                    {t.openBookInMedle}
                  </a>
                )}
                {pageTarget && (
                  <button
                    className="source-book-link explain-page-button"
                    type="button"
                    disabled={isGenerating}
                    onClick={() => onExplainPage(source)}
                  >
                    {pageTarget.page_end > pageTarget.page_start
                      ? t.explainThesePages
                      : t.explainThisPage}
                  </button>
                )}
                {excerpt && (
                  <div className={`source-excerpt ${expanded ? "is-expanded" : ""}`}>
                    <p>{excerpt}</p>
                    {excerpt.length > 360 && (
                      <button className="show-more" type="button" aria-expanded={expanded} onClick={() => onToggleExpanded(id)}>
                        {expanded ? t.showLess : t.showMore}
                      </button>
                    )}
                  </div>
                )}
              </article>
            );
          })
        ) : selectedMessage.mode === "general" && selectedMessage.status === "done" ? (
          <div className="source-no-results"><Icon name="book" size={24} /><p>{t.generalNoSources}</p></div>
        ) : selectedMessage.status === "done" ? (
          <div className="source-no-results"><Icon name="book" size={24} /><p>{t.noPageWarning}</p></div>
        ) : (
          <div className="sources-empty"><Icon name="book" size={30} /><p>{t.emptySources}</p></div>
        )}
      </div>
    </aside>
  );
}

import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { getCopy } from "./i18n.js";
import {
  sourcePageLabel,
  validCitationNumbers,
} from "./model.js";

const rawHtmlAsText = () => (tree) => {
  const visit = (node) => {
    if (!Array.isArray(node.children)) return;
    node.children = node.children.map((child) => {
      if (child.type === "html") return { type: "text", value: child.value };
      visit(child);
      return child;
    });
  };
  visit(tree);
};

export default function AnswerRenderer({
  answer = "",
  sources = [],
  language = "en",
  onSource,
  messageId = "",
  requestId = "",
  outcome = "",
  feedbackState = "",
  onFeedback,
} = {}) {
  const safeAnswer = typeof answer === "string" ? answer : "";
  const safeSources = Array.isArray(sources) ? sources : [];
  const allowed = validCitationNumbers(safeAnswer, safeSources);
  const sourceByNumber = new Map(safeSources.map((source) => [Number(source?.n), source]));
  const t = getCopy(language);
  const citationPlugin = () => (tree) => {
    const visit = (node) => {
      if (!Array.isArray(node.children) || ["code", "inlineCode", "math", "inlineMath"].includes(node.type)) return;
      node.children = node.children.flatMap((child) => {
        if (child.type !== "text" || !/\[\d+\]/.test(child.value)) {
          visit(child);
          return [child];
        }
        const parts = [];
        let last = 0;
        const regex = /\[(\d+)\]/g;
        for (const match of child.value.matchAll(regex)) {
          const index = match.index ?? 0;
          if (index > last) parts.push({ type: "text", value: child.value.slice(last, index) });
          const number = Number(match[1]);
          if (allowed.has(number)) {
            parts.push({
              type: "link",
              url: `#citation-${number}`,
              children: [{ type: "text", value: match[0] }],
            });
          }
          last = index + match[0].length;
        }
        if (last < child.value.length) parts.push({ type: "text", value: child.value.slice(last) });
        return parts;
      });
    };
    visit(tree);
  };

  const feedbackEnabled = outcome === "answered" && Boolean(requestId && messageId);
  const feedbackDisabled = ["submitting", "submitted"].includes(feedbackState);
  const reasonGroupId = `feedback-reasons-${messageId}`;

  return (
    <>
      <ReactMarkdown
        skipHtml
        remarkPlugins={[remarkGfm, remarkMath, rawHtmlAsText, citationPlugin]}
        rehypePlugins={[rehypeKatex]}
        components={{
          a({ href = "", children, ...props }) {
            const match = href.match(/^#citation-(\d+)$/);
            if (match) {
              const number = Number(match[1]);
              const source = sourceByNumber.get(number);
              const page = sourcePageLabel(source, language);
              return (
                <sup className="citation-marker">
                  <button
                    type="button"
                    className="citation"
                    aria-label={t.source(number, page)}
                    title={page}
                    onClick={() => onSource?.(number)}
                  >
                    {children}
                  </button>
                </sup>
              );
            }
            return (
              <a href={href} rel="noreferrer noopener" target="_blank" {...props}>
                {children}
              </a>
            );
          },
        }}
      >
        {safeAnswer}
      </ReactMarkdown>
      {feedbackEnabled && (
        <div className="answer-feedback" role="group" aria-label={t.feedbackPrompt}>
          {feedbackState === "submitted" ? (
            <p className="feedback-confirmation" role="status">{t.feedbackThanks}</p>
          ) : (
            <>
              <span className="feedback-prompt">{t.feedbackPrompt}</span>
              <div className="feedback-rating-actions">
                <button
                  type="button"
                  className="feedback-rating"
                  aria-label={t.feedbackGood}
                  title={t.feedbackGood}
                  disabled={feedbackDisabled}
                  onClick={() => onFeedback?.("submit", "up")}
                >
                  <span aria-hidden="true">👍</span>
                  <span>{t.feedbackGood}</span>
                </button>
                <button
                  type="button"
                  className="feedback-rating"
                  aria-label={t.feedbackBad}
                  title={t.feedbackBad}
                  aria-expanded={feedbackState === "choosing"}
                  aria-controls={feedbackState === "choosing" ? reasonGroupId : undefined}
                  disabled={feedbackDisabled}
                  onClick={() => onFeedback?.(
                    feedbackState === "choosing" ? "close" : "choose",
                  )}
                >
                  <span aria-hidden="true">👎</span>
                  <span>{t.feedbackBad}</span>
                </button>
              </div>
              {feedbackState === "choosing" && (
                <div
                  className="feedback-reasons"
                  id={reasonGroupId}
                  role="group"
                  aria-label={t.feedbackReasonsLabel}
                >
                  {t.feedbackReasons.map((reason) => (
                    <button
                      type="button"
                      className="feedback-reason"
                      key={reason.value}
                      onClick={() => onFeedback?.("submit", "down", reason.value)}
                    >
                      {reason.label}
                    </button>
                  ))}
                </div>
              )}
              {feedbackState === "submitting" && (
                <span className="feedback-confirmation" role="status">{t.feedbackSending}</span>
              )}
              {feedbackState === "error" && (
                <span className="feedback-error" role="alert">
                  {t.feedbackFailed}
                  <button
                    type="button"
                    className="feedback-retry"
                    onClick={() => onFeedback?.("retry")}
                  >
                    {t.retry}
                  </button>
                </span>
              )}
            </>
          )}
        </div>
      )}
    </>
  );
}

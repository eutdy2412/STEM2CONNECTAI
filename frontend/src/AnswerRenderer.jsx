import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { getCopy } from "./i18n.js";
import {
  sourceCatalogLabel,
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

export default function AnswerRenderer({ answer, sources, catalog, language, onSource }) {
  const allowed = validCitationNumbers(answer, sources);
  const sourceByNumber = new Map((sources ?? []).map((source) => [Number(source.n), source]));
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

  return (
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
            const book = sourceCatalogLabel(source, catalog, language);
            const excerpt = typeof source?.excerpt === "string" ? source.excerpt : "";
            const excerptPreview = excerpt
              ? ` · ${excerpt.slice(0, 120)}${excerpt.length > 120 ? "…" : ""}`
              : "";
            return (
              <button
                type="button"
                className="citation"
                aria-label={getCopy(language).source(number, page)}
                title={`${book} · ${page}${excerptPreview}`}
                onClick={() => onSource(number)}
              >
                {children}
              </button>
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
      {answer}
    </ReactMarkdown>
  );
}

# Demo script (target: 2 minutes)

## Before recording

1. Confirm the live frontend, API health endpoint, catalog, and one complete
   cited answer work. The repository does not include the corpus or Chroma
   index, so this live path cannot be reproduced from a fresh clone alone.
2. Use the exact page request below only after checking it again in the
   recording environment. Do not invent an answer or claim a source is correct
   without inspecting its excerpt.
3. If a live request fails, say so plainly and explain the expected flow from
   the architecture diagram. Do not show a fabricated answer or source card.

| Time | Say | Do on screen |
|---|---|---|
| 0:00–0:20 | “Сурах Бичиг AI explores how students can ask Mongolian questions about selected Grade 10–11 textbooks and inspect retrieved sources.” | Show the live app and identify the selected-book limitation. |
| 0:20–0:40 | “Textbook mode retrieves text for the selected grade and subject. General mode is separate and does not provide textbook citations.” | Select Grade 11 Social Studies and Textbook mode. |
| 0:40–1:25 | “I am asking for one specific reader page so we can inspect what the system retrieved.” | Enter `nomnii 54r huudsiig tailbarla`. Submit and show the answer, source excerpt, and Medle reader page label if the live check succeeds. |
| 1:25–1:45 | “A citation is a place to verify the answer, not a guarantee that generated text is correct.” | Expand Sources and compare the excerpt with the answer. |
| 1:45–2:00 | “The current corpus is limited, and broader student testing and source verification remain future work.” | Close with the README roadmap and live link. |

## Likely judge questions

- **Why this stack?** React/Vite provides the browser UI, FastAPI exposes the
  streaming API, Chroma stores the local text index, and Gemini provides
  embeddings and configurable answer generation.
- **How does it scale?** The current index, catalog, and images are local
  deployment assets. Shared durable storage and load/cost testing are future
  work; horizontal scaling is not claimed as implemented.
- **What was hardest?** Keeping extracted textbook data, page metadata,
  retrieval, and citations aligned while making limitations visible.

## Failure plan

If the live site or provider fails, state that it failed. Show the architecture
and explain the intended sequence without substituting mock textbook data or a
cached answer. The current repository does not contain a seeded offline demo.

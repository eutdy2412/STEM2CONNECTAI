# Demo Script: STEM2Connect AI (Target 5:30)

## Preparation

- Open the frontend and, before presenting, confirm locally or in the deployed
  environment whether live API/citation access is available.
- Do not state a deployment URL or live answer quality unless it has been
  verified.
- Keep the Mongolian interface available for the subject selection.
- Prepare only a generic statement about the expected answer; do not promise a
  specific result.

## Script

### 0:00–0:35 — Problem and impact

**Say:** “Students can find general explanations online, but that does not
always connect them to the textbook their class is using. STEM2Connect AI lets
learners choose a represented Mongolian grade and subject and ask in Mongolian,
with the goal of producing an explanation grounded in retrieved textbook text.
This is a selected 12-book catalog, not complete textbook coverage.”

### 0:35–1:05 — Choose grade, subject, and Textbook mode

**Do:** Select a grade and Physics. Leave Textbook mode selected.

**Say:** “First I choose the represented grade and subject. Textbook mode
retrieves relevant local chunks for that selection. It can show the passage and
a Medle reader page label, while clearly keeping General mode separate.”

### 1:05–1:35 — Ask a concise Mongolian Physics pressure question

**Do:** Enter: “Даралттай холбоотой үндсэн ойлголтыг тайлбарлана уу.”

**Say:** “The demo question asks for a basic explanation of pressure. I am not
asking for a whole chapter. A useful Textbook response should explain the
concept and units at a general level and point to relevant textbook material.”

### 1:35–2:25 — Show the response and citations

**Do:** Send the question. If it responds, point to the streamed answer and
open Sources. Review the excerpt and Medle page label. Do not claim that a
page label is a guaranteed physical page or exact deep link.

**Say:** “The interface streams status and then the answer. I am checking the
retrieved excerpt and source label, not assuming the generated wording is
authoritative. If the response is text-only or has an image warning, that status
is also visible.”

### 2:25–2:55 — Compare General mode

**Do:** Switch to General mode.

**Say:** “General mode does not search the selected textbook or add textbook
citations. It does not require grade and subject selection. It should be treated
as general AI knowledge that needs verification.”

### 2:55–3:30 — Source-count control

**Do:** Return to Textbook mode and show the source-count options: 3, 5, 8, 10,
13, or 15. Briefly change the value and explain that the default is 5.

**Say:** “The source count controls how many retrieved results the user
requests. It is a retrieval-control choice, not a guarantee that every source
is relevant or that more sources are always better.”

### 3:30–4:10 — Tutorial and history

**Do:** Open “How to use,” briefly show the grade, mode, sources, citations,
history, and legal sections. Then show the sidebar history and explain local
storage.

**Say:** “The short tutorial can be reopened at any time. Chats can be
searched, renamed, reopened, or deleted in this browser. History is stored in
local storage, not synchronized across devices or stored server-side.”

### 4:10–4:55 — Limitations, legal, and sources

**Say:** “The repository does not include the raw textbook files or matching
index, so cloning alone cannot run the full tutor. Textbook coverage is limited.
Answers and retrieval can be wrong or incomplete. Eleven pages currently use
deterministic fallback chunk boundaries that need semantic review. Image context
is optional and text-only remains an allowed fallback.”

**Say:** “The project team's reported understanding is that limited educational
use is lawful for the intended purpose; that is not a legal determination or
legal advice. Textbook content remains with its rights holders. The
repository's MIT license covers original project code and materials only;
source/provider permissions must be checked. Medle and econtent.edu.mn are
source references explored in the project, not an affiliation or endorsement.”

### 4:55–5:30 — Close

**Say:** “The result is a transparent textbook-question prototype: choose a
grade and subject, retrieve relevant text, compare modes, inspect sources, and
manage local chat history. The next step is independent evaluation of citation
accuracy, retrieval quality, live provider behavior, source permissions, and
broader Mongolian question coverage.”

## Live-failure fallback

If catalog loading, live answer generation, or citations fail:

- State that the live step is unavailable and do not invent a result.
- Show the existing UI and architecture from the README/API documentation, or
  stop at the completed controls and explain the expected flow.
- Do not paste a fake answer or invent source cards.
- Do not claim that the provider, deployment, or citations were verified.
- If an offline or documented test result is mentioned, label it as an offline
  check and do not turn it into a live-provider result.

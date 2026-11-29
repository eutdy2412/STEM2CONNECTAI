# STEM2Connect AI

**Tagline:** A textbook-grounded Mongolian tutor for selected Grade 10–11 science and social science questions.

## Elevator Pitch

STEM2Connect AI is an early student-facing prototype that helps learners ask questions about 12 selected Mongolian textbooks: six subjects for Grade 10 and six subjects for Grade 11. It combines a React/Vite interface with FastAPI retrieval and a configurable Gemini chat model to answer in context, show retrieved textbook sources, and optionally use related textbook page images.

## Problem

Students asking a Mongolian-language question may need more than a general chatbot response: they need an explanation connected to the textbooks they are studying. The project addresses this need for a limited part of the curriculum by bringing selected textbook passages into a chat experience.

No learning-outcome study or measured impact is claimed. The value described here is the project's intended approach, not a demonstrated result.

## Solution

A student chooses Grade 10 or 11 and a represented subject, or can instead use General mode. In Textbook mode, the learner asks a question and the FastAPI backend retrieves matching text chunks from a local Chroma index, then sends the retrieved text and, when available, associated local textbook page images to the configured Gemini chat model.

The browser displays streamed status and answer updates. Answers can include citations to retrieved excerpts and Medle reader page labels when they are available. Source cards can open the associated Medle book reader, although this is a book-level link rather than a guaranteed link to the exact cited page.

This is a prototype for 12 selected books, not a complete Mongolian textbook catalog and not a complete Grade 10–11 curriculum.

## Features

- **Grade 10 and Grade 11 catalog coverage:** 12 selected books, with six subjects represented in each grade.
- **Textbook and General modes:** Textbook mode searches the selected book; General mode does not search a textbook or provide textbook citations and does not require grade or subject selection.
- **Configurable source retrieval:** Learners can choose 3, 5, 8, 10, 13, or 15 retrieved sources, with 5 as the default.
- **Cited textbook answers:** Retrieved excerpts and available Medle reader page labels are shown alongside generated answers.
- **Optional page-image context:** FastAPI resolves local PNG/JPEG images associated with retrieved text chunks and sends valid images together with the text to Gemini. Image context is text retrieval first; there is no image-vector search or image embedding in the current runtime index.
- **Clear image fallbacks:** The interface reports whether page images were used, used partially, or unavailable and continues text-only when no valid images can be sent.
- **Streaming interaction:** The React/Vite frontend receives server-sent events for retrieval status, sources, image status, answer text, and completion.
- **Browser chat history:** Recent chat context is saved in browser `localStorage` on the same browser and sent to the API for follow-up requests; it is not synchronized or stored on the server.

## How It Was Built

- **Frontend:** React and Vite.
- **Backend:** Python FastAPI and Uvicorn.
- **Text index:** Chroma, storing a local text index in `ingestion/data/chroma_full_corpus_gemini_embedding_2`.
- **Text embeddings:** Gemini Embedding 2.
- **Answer generation:** A configurable Gemini chat model selected through `GEMINI_CHAT_MODEL`.
- **Data preparation:** Local ingestion scripts in `ingestion/`.
- **Streaming:** Server-sent events connect retrieval and answer generation to the browser UI.
- **Page context:** Local page manifests and PNG/JPEG files associated with retrieved chunks are sent from the server to Gemini only when available.

### AI and retrieval flow

1. The frontend sends the question, selected grade and subject, and recent limited chat context.
2. FastAPI selects text chunks by querying the local Chroma text index.
3. The backend reads optional local page manifests associated with those chunks.
4. The retrieved textbook text and valid page images, if available, are provided to the configured Gemini chat model.
5. The backend validates and streams the answer and source information to the React interface.

Gemini Embedding 2 creates the text embeddings in the current local index. The chat model is environment-configurable rather than fixed in application code.

## Challenges and What We Learned

- Building a working prototype requires the catalog, Chroma index, and raw textbook manifests/images to be available together; the public repository does not include all of these data sets.
- Mongolian retrieval, relevance, and answer quality require broader review and systematic testing.
- Eleven pages currently use deterministic fallback boundaries for 220 text chunks. These boundaries are not semantically reviewed and are not model-approved chunk boundaries.
- Page-image context depends on preserving local manifest and image layout and on provider and source permissions.
- Source citation details and retrieved passage relevance still need independent verification.
- Retrieval can select a wrong or incomplete passage, and generated answers can be wrong or incomplete. Neither retrieved passages nor generated answers should be treated as guaranteed authoritative.
- The Medle page values in the API are reader labels such as `ХУУДАС N`, not a verified physical printed folio. Missing or invalid page labels are marked unknown.
- Live model quality, Gemini account authorization, quota, image-input behavior, and provider availability still need verification for the project account.
- Hosting, cost, SSE behavior, and data persistence need live verification; offline checks do not establish provider authorization or answer quality.

## Future Work

- Expand and independently verify Mongolian retrieval relevance and citation accuracy.
- Semantically review the 11 pages currently using fallback chunk boundaries.
- Build a systematic Mongolian-question test set, including unsupported and out-of-catalog questions.
- Verify the configured live chat model's authorization and quota and evaluate image-input behavior.
- Measure answer usefulness and retrieval quality with informed student and teacher review.
- Evaluate cost, latency, streaming reliability, and safe hosting behavior.
- Improve data persistence and cold-start behavior for the deployment.
- Add broader abuse controls and monitoring.
- Continue only with textbook material for which permission is confirmed.

## Sources and Credits

- Textbook source material explored in the project is associated with **Medle** ([medle.mn](https://medle.mn/)).
- An older repository exploration script also references **econtent.edu.mn**; it is not evidence of a source partnership or endorsement.
- The project is an exploration and development effort, not a claim of partnership or endorsement.
- Google Gemini and Gemini Embedding 2 provide chat and text-embedding services.
- GitHub Copilot assisted with code development and documentation.
- The React/Vite frontend and FastAPI backend use their respective open-source ecosystems.

### Permissions and legal status

The project team reports consulting a lawyer and understands that its limited public-education use is lawful for the intended purpose. This describes the team's understanding, not a blanket legal determination or legal advice.

Textbook content remains the property of its respective rights holders. No official partnership or endorsement is claimed. Source permissions, redistribution rights, and provider permissions must be checked before hosting or transmitting textbook material. The project should use only textbook material for which permission is confirmed.

## Status and Submission Details

- **Project status:** Early prototype; no live end-to-end answer-quality validation or production impact measurement is documented.
- **Hosted demo:** [TEAM/PERSONAL INPUT NEEDED: confirmed hosted demo URL, or explicitly state that no public demo is available]
- **Demo video:** [TEAM/PERSONAL INPUT NEEDED: confirmed public demo video URL; if none, state “Not available yet”]
- **Team:** [TEAM/PERSONAL INPUT NEEDED: team member names and roles]
- **Mentors/advisors:** [TEAM/PERSONAL INPUT NEEDED: mentor names and contributions, or state none]
- **Repository:** [TEAM/PERSONAL INPUT NEEDED: confirmed public repository URL]
- **Screenshots:** [TEAM/PERSONAL INPUT NEEDED: confirmed screenshot or GIF URLs, or list only screenshots already verified]
- **Personal motivation:** [TEAM/PERSONAL INPUT NEEDED: the student's personal motivation and observed problem, if the student chooses to include it]

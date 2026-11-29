## MVP scope
- Core user: Mongolian Grade 10–11 learners using the selected textbooks.
- Core problem: General AI answers may not match the learner's textbook or provide a source they can check.
- Core feature: In Textbook mode, retrieve relevant passages for the selected grade, subject, and book, generate a grounded answer, and show its source excerpt and available page label.
- Demo path: Open the live app → choose grade and subject → ask a known-good textbook question → show the streamed answer and its source.
- In scope: The 12 currently selected books; text retrieval from Chroma with grade/subject/book filters; Gemini answer generation; visible sources; associated page images when available.
- Out of scope (later): Additional book sets and grades; student accounts and server-synced history; image-vector search; claims of guaranteed accuracy or measured learning outcomes.

## Key decisions
- We use React/Vite for the browser UI and FastAPI for the API because those are the existing deployed components.
- We use Chroma for text-vector retrieval and Gemini Embedding 2 for the matching query and document embeddings.
- We retrieve text before resolving optional page images; the project does not use image embeddings or image-vector search.
- We keep chat history in browser localStorage rather than presenting it as server-synced history.
- We use the existing `tutor_api/` package instead of moving the API to `backend/src/`, which would change the current import and deployment paths.
- We do not add fabricated sample answers or textbook records. The public clone needs the separately held, permissioned corpus and matching index to run the full tutor.

## Judging criteria

The hackathon criteria provided by the team are weighted equally at 20%.

| Criterion | Where it is shown |
|---|---|
| Problem & Impact | README problem, intended users, limitations, and evaluation roadmap |
| Use of AI | README and architecture diagram: text retrieval, Gemini embeddings, and configured Gemini chat generation |
| Functionality | Live demo, API documentation, and demo script |
| Learning & Growth | README challenges and learning sections |
| Presentation | README links, screenshot, demo video, and slides when provided |

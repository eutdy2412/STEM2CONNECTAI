# Presentation Outline (5–7 Slides)

## Slide 1 — Problem

- Title: “Textbook-grounded questions for Mongolian students”
- Visual: simple flow from student question to textbook context
- Speaker prompt: Explain that general search and AI answers do not necessarily
  match a student's selected textbook. Avoid invented impact numbers or personal
  stories.

## Slide 2 — Solution and user flow

- Title: “Choose, ask, retrieve, inspect”
- Visual: grade → subject → mode → question → answer/sources
- Speaker prompt: Identify Textbook and General modes. Textbook mode uses
  selected grade and subject; General mode has no textbook search or citations.
- Mention the selected catalog: 12 represented books across grades 10 and 11,
  with six subjects each.

## Slide 3 — Product demo

- Title: “STEM2Connect AI in action”
- Visual: screenshots or the live UI if verified
- Speaker prompt: Choose Grade 10 or 11 and Physics, enter a concise Mongolian
  pressure question, and show the response without promising a particular
  answer. If the live demo works, open Sources and describe only what is visible.
- Add a demo fallback: if live generation or sources fail, explain the flow from
  prepared UI/architecture materials without fabricating output.

## Slide 4 — How it works

- Title: “Retrieval, Gemini, and streaming”
- Visual: React/Vite → FastAPI/SSE → Chroma text retrieval → Gemini
- Speaker prompt: Gemini Embedding 2 creates the current local text index.
  `GEMINI_CHAT_MODEL` configures answer generation and has no hard-coded chat
  model default. Associated local page images can be sent as context; the app
  does not perform image-vector search.
- State that the React app stores chat history in browser local storage.

## Slide 5 — Product controls

- Title: “Modes, source count, tutorial, and history”
- Visual: four UI control cards
- Speaker prompt: Show 3/5/8/10/13/15 source options, the default of 5,
  reopenable tutorial, chat search/history, and language/theme controls.
- Emphasize that source count changes retrieval count; it does not certify
  source relevance.

## Slide 6 — Limitations and legal/sources (required limitation slide)

- Title: “What is not yet verified”
- Visual: two columns: “Technical limits” and “Sources/legal”
- Technical prompts:
  - The 12-book catalog is limited and the public repository lacks data needed
    to run the full tutor from a clone.
  - Answer quality and retrieval relevance need broader Mongolian evaluation.
  - Eleven pages use 220 fallback chunk boundaries that await semantic review.
  - Live provider authorization, quota, chat-model behavior, and image input
    require verification.
  - Offline tests and index-integrity checks do not prove live answer quality.
- Sources/legal prompts:
  - Textbook content remains the property of rights holders.
  - Existing docs report that the project team consulted a lawyer and understands
    limited educational use may be lawful; this is reported understanding,
    not a legal determination or advice.
  - The repository's MIT license covers original project code and materials
    only. Confirm source and provider permissions before broader distribution
    or image transmission.
  - Medle and econtent.edu.mn are documented source references explored in the
    project, not proof of affiliation or endorsement.

## Slide 7 — Next steps and close

- Title: “Evaluate, verify, and expand carefully”
- Visual: retrieval/citation evaluation, live provider checks, permissions,
  source coverage, and feedback
- Speaker prompt: Focus on independent verification and informed student/teacher
  feedback. Do not claim measured impact or deployment success until evidence
  exists.

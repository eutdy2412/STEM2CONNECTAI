# AI Disclosure

## AI assistance used

GitHub Copilot, using the Copilot SDK in VS Code, assisted the project team
with implementation, debugging, and documentation tasks. The project team
reviewed, tested, and edited the resulting changes; this disclosure does not
claim that every generated line was written by a student or without review.

## AI used by the application

- **Text embeddings:** the repository's text index uses Gemini Embedding 2.
- **Answer generation:** the FastAPI backend uses a configurable
  `GEMINI_CHAT_MODEL` environment setting to request streamed answer
  generation from Gemini.
- The `.env.example` template uses `your-enabled-chat-model-id` as a
  placeholder. It does not identify the model configured in a deployment.
- The application may use associated local textbook page images as server-side
  context. It does not perform image-vector search or send image files to the
  browser. Legal and provider permissions must be confirmed before this context
  is enabled.

## Retrieval and accuracy

In Textbook mode, FastAPI retrieves text chunks from a local Chroma index and
can stream a Gemini-generated answer with visible source excerpts and Medle
reader page labels. General mode does not search the selected textbook and does
not provide textbook citations.

AI-generated answers may be wrong, incomplete, or poorly matched to retrieved
material. Retrieval can also choose an incomplete or incorrect passage. Sources
and citations should be checked rather than treated as guaranteed authority.
The repository documents offline checks and a curated live pilot in
`docs/evaluation.md`. The pilot covers selected cases only and does not
establish broad answer quality, production reliability, or provider
authorization. Do not name a deployed chat model without independent
verification of the deployment configuration.

## Textbook sources and attribution

The project uses selected textbook material associated with Medle. Existing
project documentation also mentions exploration of material associated with
econtent.edu.mn; this is not a claim of partnership or endorsement. Textbook
content remains the property of its respective rights holders.

Source cards show retrieved excerpts and Medle reader page labels where
available. A Medle reader link is book-level navigation and is not guaranteed
to open the exact cited page.

The repository's MIT license covers original project code and materials only.
It does not establish permission or reuse rights for textbook material.

## Legal statement

The project team reports consulting a lawyer and understanding that limited
public-education use is lawful for the intended purpose. This is the project
team's reported understanding, not a legal determination, blanket legal
guarantee, or legal advice. Source permissions and provider permissions remain
areas that require confirmation before broader hosting or transmission.

## Data and privacy

Chat history and the saved system prompt are stored in the browser's local
storage. The API receives a limited recent chat context and the user's prompt
preferences and submission instructions, then sends the relevant request
context to the configured AI provider. The current implementation does not
provide server-side chat history, account sign-in, or server-side feedback
storage.

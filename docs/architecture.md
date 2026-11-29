# Architecture

![Architecture diagram](images/architecture.svg)

The React/Vite frontend collects the learner's question and selected grade,
subject, mode, and recent chat context. It sends the request to the FastAPI
service and renders server-sent events (SSE) for retrieval status, sources,
image status, and the answer.

For textbook questions, FastAPI uses the local Chroma text index to retrieve
text chunks for the selected book. Gemini Embedding 2 is used for text
embeddings; the query and indexed text use the same embedding model. The API
does not search image embeddings.

After text retrieval, the API can resolve associated page images from local
manifests. Valid images, when available, are sent with the retrieved text to
the configured Gemini chat model. Missing images do not prevent text-only
answers. Confirm source and provider permissions before enabling image context.

The chat model's ID is supplied through `GEMINI_CHAT_MODEL`; it is not given a
code default. Chroma, the chunk catalog, and raw page assets are held outside
the public repository. A fresh clone therefore needs the compatible,
permissioned data and index before it can serve real textbook questions.

The frontend stores chat history in browser `localStorage`. The API receives
only a limited recent context with a request; it does not provide
cross-device/server-side chat history.

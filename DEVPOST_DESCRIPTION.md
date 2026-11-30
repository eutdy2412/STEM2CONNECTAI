# Devpost Description

## Title

Сурах Бичиг AI

## One-line summary

Learn from your own textbook: a Mongolian-language tutor prototype for
questions about selected Grade 10–11 textbooks.

## Problem and intended impact

Students studying science and social studies may want to ask questions in
Mongolian and connect an explanation back to a textbook page. STEM2CONNECT
explores a textbook-grounded way to do that. Its intended impact is to make
selected textbook material easier to ask about and review; no user study or
learning-outcome results have been measured.

## Solution

The browser prototype lets a student choose a grade and subject and submit a
question. A FastAPI service is designed to retrieve matching text from a
textbook index, ask a configured Gemini chat model to answer from those
passages, synthesize a direct answer in its own words instead of returning a
reordered list of chunks, and return exact `[n]` source markers with the
response. Students can also save a response-style system prompt and add
one-time instructions for each submission. The interface and backend are
separate from an older Streamlit UI, whose adapter is not connected to the
retrieval service.

The local source inventory currently represents 12 selected books across
grades 10 and 11—not 14 and not the full curriculum.

## Technology and AI

- React and Vite for the browser interface.
- FastAPI for the browser-facing API.
- Chroma for local vector-index storage.
- Gemini 3.5 Flash-Lite for selected chunk-boundary detection.
- Gemini Embedding 2 for text embeddings.
- The tutor backend requires a Gemini chat model ID in `GEMINI_CHAT_MODEL`;
  that ID has not been verified for this project.
- GitHub Copilot assisted with code development and documentation.

Eleven pages (220 chunks) currently use deterministic fallback boundaries and
are awaiting semantic review; these are not model-approved boundaries. A
curated live pilot found the expected page among returned sources in 50/50
questions. A manual audit found the first claim supported by its cited excerpt
in 48/48 completed answers; two requests failed before citation review. These
are targeted pilot measurements, not general accuracy evidence. See
[evaluation notes](docs/evaluation.md) for definitions and limitations.
Gemini 3.5 Flash-Lite refers to selected boundary-detection work, not a
verified tutor chat model.

## What was learned

Preparing a tutor involves more than building a chat screen: page extraction,
chunking, indexing, retrieval, and source display all need to work together.
An index passing integrity checks does not prove that the right passage will be
retrieved or that a generated answer is correct. Mongolian question testing,
source review, and answer-quality evaluation remain necessary.

## Data credits

The current extraction code queries textbook content from Medle
([medle.mn](https://medle.mn/)). An older exploratory script references
econtent.edu.mn. The local textbook files and index are not included here, so
the provenance of every indexed item cannot be audited from this repository.
No official partnership or endorsement is claimed. Permissions should be
confirmed before redistributing content or hosting the project.

## Status and limitations

- The public repository does not include the textbook chunks or Chroma index.
  A clone alone will not run a working tutor; the compatible local data and
  index are prerequisites.
- Current coverage is 12 selected books for grades 10–11.
- Eleven pages (220 chunks) have deterministic fallback boundaries awaiting
  semantic review.
- The index is text-only and contains zero image embeddings.
- Broader live answer quality and student learning outcomes have not been
  validated.
- The public frontend is available at
  [stem2connectai-1.onrender.com](https://stem2connectai-1.onrender.com/);
  a demo recording exists, but its public link is not published yet.

## Source code

[GitHub repository](https://github.com/eutdy2412/STEM2CONNECTAI)

## Demo

The live frontend is available at
https://stem2connectai-1.onrender.com/. A demo recording exists, but its public
link is not published yet.

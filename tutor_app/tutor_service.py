"""Server-side adapter for the future retrieval and answer-generation backend."""

from .tutor_contract import TutorRequest, TutorResponse


class TutorServiceNotConnected(RuntimeError):
    """Raised until retrieval and answer generation are available."""


def get_tutor_response(request: TutorRequest) -> TutorResponse:
    """Return a source-grounded result once a real backend is connected.

    Deliberately does not fabricate an answer or citation while the RAG backend
    is unavailable. Credentials and retrieval must remain in this server-side
    adapter when the integration is added.
    """
    del request
    raise TutorServiceNotConnected("Tutor service is not connected yet.")

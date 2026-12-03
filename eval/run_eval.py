#!/usr/bin/env python3
"""Run the golden textbook retrieval and generation evaluation set."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tutor_api.backend import RagRequestTelemetry, TutorBackend
from ingestion.stages.embed_store import settings_from_collection


OUTCOMES = {"answered", "clarification", "not_found", "error"}
JUDGE_INSTRUCTION = (
    "Evaluate the tutor answer using only the supplied textbook excerpts. "
    "Give synthesis_quality a 1-5 score for clear, cohesive, pedagogical synthesis. "
    "Give faithfulness a 1-5 score for factual support by the excerpts and citations. "
    "Do not reward claims that are unsupported by the excerpts. Return only the "
    "requested JSON object."
)
JUDGE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "synthesis_quality": {"type": "INTEGER", "minimum": 1, "maximum": 5},
        "faithfulness": {"type": "INTEGER", "minimum": 1, "maximum": 5},
    },
    "required": ["synthesis_quality", "faithfulness"],
}


def load_cases(path: Path) -> list[dict[str, Any]]:
    try:
        cases = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not load evaluation cases from {path}.") from error
    if not isinstance(cases, list) or not cases:
        raise ValueError("The evaluation file must contain a non-empty JSON array.")
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Every evaluation case must be a JSON object.")
        required = {
            "id",
            "grade",
            "subject_id",
            "source_subject",
            "book_id",
            "question",
            "expected_pages",
            "expected_keywords",
            "expected_outcome",
        }
        missing = required.difference(case)
        if missing:
            raise ValueError(
                f"Evaluation case is missing required fields: {', '.join(sorted(missing))}."
            )
        if case["expected_outcome"] not in OUTCOMES - {"error"}:
            raise ValueError(
                f"Evaluation case {case['id']} has an unsupported expected outcome."
            )
    return cases


def _source_page_span(source: Mapping[str, Any]) -> tuple[int, int] | None:
    if source.get("page_known") is not True:
        return None
    try:
        start = int(source.get("page"))
        end = int(source.get("page_end", start))
    except (TypeError, ValueError):
        return None
    if start < 1 or end < start:
        return None
    return start, end


def measure_case(
    case: Mapping[str, Any],
    answer: str,
    sources: Sequence[Mapping[str, Any]],
    outcome: str,
) -> dict[str, Any]:
    returned_pages = {
        page
        for source in sources
        if (span := _source_page_span(source)) is not None
        for page in range(span[0], span[1] + 1)
    }
    expected_pages = {
        page for page in case.get("expected_pages", []) if isinstance(page, int)
    }
    page_recall = (
        len(expected_pages.intersection(returned_pages)) / len(expected_pages)
        if expected_pages
        else None
    )

    retrieved_text = " ".join(
        " ".join(str(source.get("excerpt", "")).split()).casefold()
        for source in sources
    )
    expected_keywords = [
        " ".join(keyword.split()).casefold()
        for keyword in case.get("expected_keywords", [])
        if isinstance(keyword, str) and keyword.strip()
    ]
    matched_keywords = [
        keyword for keyword in expected_keywords if keyword in retrieved_text
    ]
    keyword_recall = (
        len(matched_keywords) / len(expected_keywords)
        if expected_keywords
        else None
    )

    markers = [int(marker) for marker in re.findall(r"\[(\d+)\]", answer)]
    source_numbers = {
        number
        for source in sources
        if isinstance((number := source.get("n")), int) and number > 0
    }
    citation_valid = all(marker in source_numbers for marker in markers)
    if outcome == "answered":
        citation_valid = citation_valid and bool(markers)

    return {
        "page_recall": page_recall,
        "keyword_recall": keyword_recall,
        "matched_keywords": matched_keywords,
        "citation_valid": citation_valid,
        "outcome": outcome,
        "outcome_correct": outcome == case["expected_outcome"],
    }


async def _collect_case(
    backend: TutorBackend,
    case: Mapping[str, Any],
    top_k: int,
    telemetry_path: Path,
) -> tuple[dict[str, Any], RagRequestTelemetry, list[dict[str, Any]]]:
    request_id = str(uuid4())
    telemetry = RagRequestTelemetry(
        request_id=request_id,
        mode="textbook",
        grade=case["grade"],
        subject=case["source_subject"],
        book_id=case["book_id"],
        raw_query=case["question"],
        top_k=top_k,
        log_path=telemetry_path,
    )
    history = [
        SimpleNamespace(role=message["role"], text=message["text"])
        for message in case.get("history", [])
    ]
    request = SimpleNamespace(
        chat_id=f"eval-{case['id']}",
        mode="textbook",
        grade=case["grade"],
        subject_id=case["subject_id"],
        question=case["question"],
        history=history,
        ui_language=case.get("ui_language", "mn"),
        source_limit=top_k,
        system_prompt="",
        answer_instructions="",
        _telemetry=telemetry,
    )
    subject = {
        "subject_id": case["subject_id"],
        "source_subject": case["source_subject"],
        "book_id": str(case["book_id"]),
    }
    events = [event async for event in backend.chat_events(request, subject)]
    answer = "".join(
        event.get("data", {}).get("text", "")
        for event in events
        if event.get("event") == "delta"
        and isinstance(event.get("data", {}).get("text"), str)
    )
    sources = [
        source
        for event in events
        if event.get("event") == "sources"
        for source in event.get("data", {}).get("sources", [])
        if isinstance(source, dict)
    ]
    done = next(
        (
            event.get("data", {})
            for event in reversed(events)
            if event.get("event") == "done"
        ),
        {},
    )
    outcome = done.get("outcome")
    if outcome not in OUTCOMES:
        outcome = "error"
    telemetry.finish(outcome)
    metrics = measure_case(case, answer, sources, outcome)
    result = {
        "id": case["id"],
        "category": case.get("category", "uncategorized"),
        "question": case["question"],
        "answer": answer,
        "sources": sources,
        **metrics,
    }
    return result, telemetry, events


async def _judge_result(
    client: Any,
    model: str,
    result: Mapping[str, Any],
) -> dict[str, int]:
    from google.genai import types

    evidence = [
        {
            "source": source.get("n"),
            "page": source.get("page_label"),
            "excerpt": str(source.get("excerpt", ""))[:1800],
        }
        for source in result["sources"]
    ]
    response = await client.aio.models.generate_content(
        model=model,
        contents=json.dumps(
            {
                "question": result["question"],
                "answer": result["answer"],
                "textbook_excerpts": evidence,
            },
            ensure_ascii=False,
        ),
        config=types.GenerateContentConfig(
            system_instruction=JUDGE_INSTRUCTION,
            response_mime_type="application/json",
            response_schema=JUDGE_SCHEMA,
            temperature=0,
            max_output_tokens=128,
        ),
    )
    text = getattr(response, "text", None)
    if not isinstance(text, str):
        raise RuntimeError(f"Gemini judge returned no score for {result['id']}.")
    try:
        scores = json.loads(text)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Gemini judge returned invalid JSON for {result['id']}.") from error
    validated = {}
    for key in ("synthesis_quality", "faithfulness"):
        value = scores.get(key) if isinstance(scores, dict) else None
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
            raise RuntimeError(f"Gemini judge returned an invalid {key} score.")
        validated[key] = value
    return validated


def _average(values: Sequence[float | int]) -> float | None:
    return sum(values) / len(values) if values else None


def print_report(
    results: Sequence[Mapping[str, Any]],
    telemetry: Sequence[RagRequestTelemetry],
) -> None:
    print("Golden RAG evaluation")
    print(
        f"{'Case':38} {'Outcome':14} {'Pages':8} {'Keywords':10} "
        f"{'Citations':10} {'Expected':10}"
    )
    for result in results:
        pages = result["page_recall"]
        keywords = result["keyword_recall"]
        print(
            f"{result['id'][:38]:38} "
            f"{result['outcome']:14} "
            f"{'n/a' if pages is None else f'{pages:.0%}':8} "
            f"{'n/a' if keywords is None else f'{keywords:.0%}':10} "
            f"{'valid' if result['citation_valid'] else 'invalid':10} "
            f"{'pass' if result['outcome_correct'] else 'mismatch':10}"
        )

    page_scores = [
        result["page_recall"]
        for result in results
        if result["page_recall"] is not None
    ]
    keyword_scores = [
        result["keyword_recall"]
        for result in results
        if result["keyword_recall"] is not None
    ]
    stage_averages = {
        stage: _average([getattr(entry, stage) for entry in telemetry])
        for stage in ("rewrite_ms", "retrieval_ms", "generation_ms", "total_ms")
    }
    print("\nSummary")
    print(f"Page recall: {_format_percent(_average(page_scores))}")
    print(f"Keyword recall: {_format_percent(_average(keyword_scores))}")
    print(
        f"Citation validity: {sum(result['citation_valid'] for result in results)}"
        f"/{len(results)}"
    )
    print(
        f"Outcome accuracy: {sum(result['outcome_correct'] for result in results)}"
        f"/{len(results)}"
    )
    print(
        "Average stage latency (ms): "
        + ", ".join(
            f"{stage.removesuffix('_ms')}={_format_number(value)}"
            for stage, value in stage_averages.items()
        )
    )
    judged = [
        result["judge"]
        for result in results
        if isinstance(result.get("judge"), dict)
    ]
    if judged:
        print(
            "Gemini judge averages (1–5): "
            f"synthesis={_format_number(_average([item['synthesis_quality'] for item in judged]))}, "
            f"faithfulness={_format_number(_average([item['faithfulness'] for item in judged]))}"
        )


def _format_percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _format_number(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1f}"


async def run_eval(cases: Sequence[Mapping[str, Any]], top_k: int, use_judge: bool) -> int:
    backend = TutorBackend()
    judge_client = None
    try:
        if use_judge:
            collection = await asyncio.to_thread(backend._collection)
            settings = settings_from_collection(collection)
            judge_client = backend._client_factory(
                settings,
                backend._api_key_loader(),
            )
        with tempfile.TemporaryDirectory(prefix="rag-eval-") as directory:
            telemetry_path = Path(directory) / "rag_events.jsonl"
            results = []
            telemetry = []
            for case in cases:
                result, entry, _events = await _collect_case(
                    backend,
                    case,
                    top_k,
                    telemetry_path,
                )
                if use_judge and result["outcome"] == "answered" and result["answer"]:
                    result["judge"] = await _judge_result(
                        judge_client,
                        backend.chat_model,
                        result,
                    )
                results.append(result)
                telemetry.append(entry)
            print_report(results, telemetry)
            return 1 if any(result["outcome"] == "error" for result in results) else 0
    finally:
        if judge_client is not None:
            close_client = getattr(getattr(judge_client, "aio", None), "aclose", None)
            if callable(close_client):
                await close_client()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path(__file__).with_name("golden_questions.json"),
        help="Path to a JSON array of golden evaluation cases.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        choices=range(3, 16),
        default=5,
        help="Number of textbook sources to retrieve (3–15).",
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="Ask Gemini to score synthesis quality and faithfulness.",
    )
    args = parser.parse_args(argv)
    try:
        cases = load_cases(args.cases)
        return asyncio.run(run_eval(cases, args.top_k, args.judge))
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Evaluation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

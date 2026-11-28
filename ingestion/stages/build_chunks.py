import argparse
import hashlib
import json
import os
import re
import warnings
from pathlib import Path

if __package__:
    from .chunking_policy import MAX_CHUNK_CHARS, add_char_limit_boundaries
else:
    from chunking_policy import MAX_CHUNK_CHARS, add_char_limit_boundaries


PROJECT_FOLDER = Path(__file__).resolve().parents[2]
BOUNDARY_FOLDER = PROJECT_FOLDER / "ingestion" / "data" / "boundaries"
SECTION_FOLDER = PROJECT_FOLDER / "ingestion" / "data" / "sections"
PAGE_FOLDER = PROJECT_FOLDER / "ingestion" / "data" / "pages"
CHUNK_FOLDER = PROJECT_FOLDER / "ingestion" / "data" / "chunks"


def first_value(mapping, names, default=None):
    for name in names:
        if name in mapping:
            return mapping[name]
    return default


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def deterministic_chunk_id(parts):
    digest = hashlib.sha256(canonical_json(parts).encode("utf-8")).hexdigest()
    return "chunk-" + digest[:20]


def find_page_json(page_id, page_folder=PAGE_FOLDER, grade=None, subject=None):
    page_folder = Path(page_folder)
    if grade is not None:
        grade_name = str(grade)
        if grade_name.isdigit():
            grade_name = grade_name + "rangi"
        subject_candidate = None
        for subject_dir in page_folder.rglob(grade_name):
            if subject_dir.is_dir():
                subject_candidate = subject_dir
                break
        if subject_candidate is not None:
            if subject is not None:
                candidate = subject_candidate / str(subject) / (page_id + ".json")
                if candidate.is_file():
                    return candidate
            found = sorted(subject_candidate.rglob(page_id + ".json"))
            if found:
                return found[0]
    exact = page_folder.rglob(page_id + ".json")
    for path in exact:
        return path
    for path in sorted(page_folder.rglob("*.json")):
        if path.stem == page_id:
            return path
    return None


def find_sections_json(page_id, section_folder=SECTION_FOLDER, project_folder=PROJECT_FOLDER,
                      grade=None, subject=None):
    section_folder = Path(section_folder)
    if grade is not None and subject is not None:
        grade_name = str(grade)
        if grade_name.isdigit():
            grade_name += "rangi"
        specific_roots = (
            section_folder,
            Path(project_folder) / "books timeline" / "SaT filtered files",
        )
        for root in specific_roots:
            specific = root / grade_name / str(subject) / (page_id + ".json")
            if specific.is_file():
                return specific
    candidates = [
        section_folder / (page_id + ".json"),
        section_folder / "pages" / (page_id + ".json"),
        project_folder / "books timeline" / "SaT filtered files",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    for directory in candidates:
        if directory.is_dir():
            found = sorted(directory.rglob(page_id + ".json"))
            if found:
                return found[0]
    return None


def load_sections(page_id, boundary=None, section_folder=SECTION_FOLDER,
                  project_folder=PROJECT_FOLDER):
    embedded = None
    if isinstance(boundary, dict):
        embedded = first_value(boundary, ("sections", "section_records"), None)
    if isinstance(embedded, list):
        records = embedded
    else:
        grade = first_value(boundary or {}, ("grade",), None)
        subject = first_value(boundary or {}, ("subject",), None)
        path = find_sections_json(
            page_id, section_folder, project_folder, grade=grade, subject=subject
        )
        if path is None:
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        records = data.get("sections", data if isinstance(data, list) else [])

    normalized = []
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            continue
        section_id = first_value(record, ("section_id", "id"), f"{page_id}_s{index:03d}")
        text = record.get("text")
        start = first_value(record, ("start_char", "start", "start_offset"))
        end = first_value(record, ("end_char", "end", "end_offset"))
        normalized.append({
            "section_id": str(section_id),
            "text": text if isinstance(text, str) else "",
            "start_char": start,
            "end_char": end,
            "overlap_chars": record.get("overlap_chars", 0),
        })
    return normalized


def load_page(page_id, page_folder=PAGE_FOLDER, grade=None, subject=None):
    path = find_page_json(page_id, page_folder, grade, subject)
    if path is None:
        return None, None
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle), path


def preserve_sections(original_text, sections):
    preserved = []
    for section in sections:
        start = section.get("start_char")
        end = section.get("end_char")
        if (
            isinstance(start, int)
            and isinstance(end, int)
            and 0 <= start <= end <= len(original_text)
        ):
            text = original_text[start:end]
        else:
            text = section.get("text", "")
            start = None
            end = None
        preserved.append({
            "section_id": section["section_id"],
            "text": text,
            "start_char": start,
            "end_char": end,
            "overlap_chars": section.get("overlap_chars", 0),
        })
    return preserved


def assemble_section_text(sections):
    sections = list(sections)

    def source_span(section):
        start = section.get("start_char")
        end = section.get("end_char")
        text = section.get("text", "")
        if (
            isinstance(start, int)
            and isinstance(end, int)
            and 0 <= start <= end
            and isinstance(text, str)
            and len(text) == end - start
        ):
            return start, end, text
        return None

    positioned = []
    fallback = []
    previous_positioned = None
    for section in sections:
        text = section.get("text", "")
        if not isinstance(text, str):
            text = ""
        span = source_span(section)
        if span is not None:
            positioned.append(span)
            previous_positioned = span
        else:
            overlap = section.get("overlap_chars", 0)
            if (
                previous_positioned is not None
                and isinstance(overlap, int)
                and 0 < overlap <= len(text)
                and overlap <= len(previous_positioned[2])
                and previous_positioned[2].endswith(text[:overlap])
            ):
                start = previous_positioned[1] - overlap
                span = (start, start + len(text), text)
                positioned.append(span)
                previous_positioned = span
            else:
                fallback.append((text, overlap))
                previous_positioned = None

    merged = []
    for start, end, text in sorted(positioned, key=lambda span: span[0]):
        if not merged or start > merged[-1][1]:
            merged.append([start, end, text])
            continue

        prior_start, prior_end, prior_text = merged[-1]
        overlap_end = min(prior_end, end)
        overlap = max(0, overlap_end - start)
        text_offset = start - prior_start
        if prior_text[text_offset:text_offset + overlap] != text[:overlap]:
            raise ValueError("overlapping source spans contain inconsistent text")
        if end > prior_end:
            merged[-1][1] = end
            merged[-1][2] += text[overlap:]

    pieces = [span[2] for span in merged]
    assembled = "".join(pieces)
    for text, overlap in fallback:
        trim = 0
        if isinstance(overlap, int) and 0 < overlap <= len(text):
            if assembled.endswith(text[:overlap]):
                trim = overlap
        piece = text[trim:]
        pieces.append(piece)
        assembled += piece
    return "".join(pieces)


def get_boundary_specs(boundary_document):
    if isinstance(boundary_document, list):
        return boundary_document
    if not isinstance(boundary_document, dict):
        raise ValueError("boundary JSON must be an object or a list")
    if boundary_document.get("fallback_used") is True or boundary_document.get(
        "processing_status"
    ) == "fallback":
        raise ValueError(
            "Fallback boundary output must be reviewed and regenerated before chunking"
        )
    specs = first_value(boundary_document, ("boundaries", "chunks", "boundary"), None)
    if isinstance(specs, list):
        return specs
    if any(name in boundary_document for name in (
        "section_ids", "sections", "start_section_id", "end_section_id",
        "start_char", "end_char", "start_offset", "end_offset",
    )):
        return [boundary_document]
    return []


def is_gemini_boundary_document(boundary_document):
    return (
        isinstance(boundary_document, dict)
        and isinstance(boundary_document.get("boundaries"), list)
        and all(isinstance(item, str) for item in boundary_document["boundaries"])
        and isinstance(boundary_document.get("images"), list)
        and isinstance(boundary_document.get("standalone_image_sections"), list)
    )


def build_gemini_specs(boundary_document, boundary_name, sections, page):
    """Build text specs and separate image-only specs for unassigned page images."""
    page_id = page_id_from_name(boundary_name)
    section_ids = [section["section_id"] for section in sections]
    section_positions = {section_id: index for index, section_id in enumerate(section_ids)}
    standalone_ids = boundary_document["standalone_image_sections"]
    if (
        any(not isinstance(section_id, str) for section_id in standalone_ids)
        or len(standalone_ids) != len(set(standalone_ids))
        or any(section_id not in section_positions for section_id in standalone_ids)
    ):
        raise ValueError("standalone_image_sections contains invalid section IDs")

    end_ids = boundary_document["boundaries"]
    end_positions = []
    for section_id in end_ids:
        if section_id not in section_positions:
            raise ValueError("boundaries contains an unknown section ID")
        end_positions.append(section_positions[section_id])
    if end_positions != sorted(set(end_positions)):
        raise ValueError("boundaries section IDs must be unique and ordered")

    fallback_requested = (
        boundary_document.get("fallback_used") is True
        or boundary_document.get("processing_status") == "fallback"
    )
    if fallback_requested:
        expected_keys = {
            "grade",
            "subject",
            "page_index",
            "processing_status",
            "fallback_used",
            "boundaries",
            "images",
            "standalone_image_sections",
            "fallback_reason",
            "failure",
        }
        expected_failure = {
            "category": "model_output_validation_failed",
            "failure": "model_output_validation_failed",
        }
        if (
            set(boundary_document) != expected_keys
            or boundary_document.get("processing_status") != "fallback"
            or boundary_document.get("fallback_used") is not True
            or boundary_document.get("fallback_reason")
            != "model_output_validation_failed"
            or boundary_document.get("failure") != expected_failure
            or boundary_document.get("page_index") != (page or {}).get("page_index")
            or end_ids != section_ids[:-1]
            or standalone_ids
        ):
            raise ValueError("Fallback boundary output is not a validated deterministic fallback")

    end_ids = add_char_limit_boundaries(
        section_ids,
        {section["section_id"]: section["text"] for section in sections},
        end_ids,
        standalone_ids,
    )
    end_positions = [section_positions[section_id] for section_id in end_ids]

    ranges = []
    start = 0
    for end in end_positions:
        ranges.append(section_ids[start:end + 1])
        start = end + 1
    if start < len(section_ids):
        ranges.append(section_ids[start:])

    chunk_section_ids = []
    standalone_set = set(standalone_ids)
    for section_range in ranges:
        current = []
        for section_id in section_range:
            if section_id in standalone_set:
                if current:
                    chunk_section_ids.append(current)
                    current = []
                chunk_section_ids.append([section_id])
            else:
                current.append(section_id)
        if current:
            chunk_section_ids.append(current)
    if [section_id for chunk_ids in chunk_section_ids for section_id in chunk_ids] != section_ids:
        raise ValueError("Gemini boundaries do not cover source sections in order")

    known_ids, known_paths, _ = page_images(page or {})
    gemini_image_paths = {}
    assignments = {}
    image_pattern = re.compile(rf"^{re.escape(page_id)}_i(\d+)$")
    if fallback_requested:
        page_index = boundary_document.get("page_index")
        if not isinstance(page_index, int) or isinstance(page_index, bool):
            raise ValueError("Fallback boundary output has an invalid page index")
        if any(
            not isinstance(image, dict)
            or set(image) != {"image_id", "section_ids"}
            for image in boundary_document["images"]
        ):
            raise ValueError("Fallback boundary output contains an invalid image record")
        manifest_ids = (page or {}).get("image_ids")
        if manifest_ids:
            if (
                not isinstance(manifest_ids, list)
                or len(manifest_ids) != len(known_paths)
                or any(not isinstance(image_id, str) or not image_id for image_id in manifest_ids)
                or len(manifest_ids) != len(set(manifest_ids))
            ):
                raise ValueError("Fallback source manifest contains invalid image IDs")
            expected_image_ids = known_ids
        else:
            if __package__:
                from .run_boundaries import _image_items
            else:
                from run_boundaries import _image_items

            expected_image_ids = [
                image["image_id"] for image in _image_items(page or {}, page_index)
            ]
        if (
            [image.get("image_id") for image in boundary_document["images"]]
            != expected_image_ids
            or any(image.get("section_ids") != [] for image in boundary_document["images"])
        ):
            raise ValueError("Fallback boundary output does not preserve unassigned page images")

    for image in boundary_document["images"]:
        if not isinstance(image, dict):
            raise ValueError("images must contain assignment objects")
        image_id = image.get("image_id")
        assigned_ids = image.get("section_ids")
        if (
            not isinstance(image_id, str)
            or not isinstance(assigned_ids, list)
            or any(not isinstance(section_id, str) for section_id in assigned_ids)
            or any(section_id not in section_positions for section_id in assigned_ids)
        ):
            raise ValueError("images contains an invalid assignment")
        if image_id in assignments:
            raise ValueError("images contains a duplicate image ID")
        assignments[image_id] = set(assigned_ids)

        source_index = known_ids.index(image_id) if image_id in known_ids else None
        if source_index is None:
            match = image_pattern.fullmatch(image_id)
            if match:
                source_index = int(match.group(1)) - 1
        if source_index is None or not 0 <= source_index < len(known_paths):
            raise ValueError(f"no source image path for assigned image {image_id}")
        source_path = known_paths[source_index]
        if not source_path:
            raise ValueError(f"no source image path for assigned image {image_id}")
        gemini_image_paths[image_id] = source_path

    grade = (page or {}).get("grade")
    if grade is None:
        grade = boundary_document.get("grade")
        if isinstance(grade, str) and grade.endswith("rangi"):
            grade = grade[:-5]
    subject = (page or {}).get("subject", boundary_document.get("subject"))
    page_index = (page or {}).get("page_index", boundary_document.get("page_index"))

    specs = []
    for chunk_ids in chunk_section_ids:
        assigned_image_ids = [
            image_id for image_id, assigned_ids in assignments.items()
            if assigned_ids.intersection(chunk_ids)
        ]
        specs.append({
            "page_id": page_id,
            "grade": grade,
            "subject": subject,
            "page_index": page_index,
            "section_ids": chunk_ids,
            "_assigned_image_ids": assigned_image_ids,
            "_resolved_image_paths": {
                image_id: gemini_image_paths[image_id]
                for image_id in assigned_image_ids
            },
        })
    for image_id, assigned_ids in assignments.items():
        if assigned_ids:
            continue
        specs.append({
            "page_id": page_id,
            "grade": grade,
            "subject": subject,
            "page_index": page_index,
            "section_ids": [],
            "_assigned_image_ids": [image_id],
            "_resolved_image_paths": {image_id: gemini_image_paths[image_id]},
        })
    return specs


def boundary_page_id(boundary, default=None):
    return str(first_value(boundary, (
        "page_id", "page", "page_name", "page_file", "source_page",
        "page_key",
    ), default or "")).strip()


def page_id_from_name(name):
    return Path(str(name)).stem


def select_sections(all_sections, spec):
    if isinstance(spec.get("section_ids"), list):
        wanted = [str(item) for item in spec["section_ids"]]
        by_id = {section["section_id"]: section for section in all_sections}
        return [by_id[item] for item in wanted if item in by_id]

    if (
        any(name in spec for name in ("image_ids", "images", "shared_image_ids",
                                       "include_all_images"))
        and not any(name in spec for name in (
            "sections", "start_section_id", "end_section_id",
            "start_char", "end_char", "start_offset", "end_offset",
        ))
    ):
        return []

    embedded = spec.get("sections")
    if isinstance(embedded, list):
        selected = []
        for item in embedded:
            if isinstance(item, dict):
                section_id = first_value(item, ("section_id", "id"))
                if section_id:
                    by_id = {section["section_id"]: section for section in all_sections}
                    if str(section_id) in by_id:
                        selected.append(by_id[str(section_id)])
                    else:
                        selected.append(item)
                else:
                    selected.append(item)
            elif isinstance(item, str):
                by_id = {section["section_id"]: section for section in all_sections}
                if item in by_id:
                    selected.append(by_id[item])
        return selected

    start_id = first_value(spec, ("start_section_id", "first_section_id"))
    end_id = first_value(spec, ("end_section_id", "last_section_id"))
    if start_id is not None or end_id is not None:
        by_id = {section["section_id"]: section for section in all_sections}
        ids = list(by_id)
        start_index = ids.index(str(start_id)) if start_id is not None and str(start_id) in by_id else 0
        end_index = ids.index(str(end_id)) if end_id is not None and str(end_id) in by_id else len(ids) - 1
        if end_index < start_index:
            return []
        return all_sections[start_index:end_index + 1]

    start = first_value(spec, ("start_char", "start", "start_offset"))
    end = first_value(spec, ("end_char", "end", "end_offset"))
    if isinstance(start, int) and isinstance(end, int):
        return [
            section for section in all_sections
            if isinstance(section["start_char"], int)
            and section["start_char"] < end
            and section["end_char"] > start
        ]
    return list(all_sections)


def page_images(page):
    urls = first_value(page or {}, ("image_urls", "source_urls", "urls"), [])
    paths = first_value(page or {}, ("image_paths", "image_files"), [])
    ids = first_value(page or {}, ("image_ids",), [])
    if not isinstance(urls, list):
        urls = []
    if not isinstance(paths, list):
        paths = []
    if not isinstance(ids, list):
        ids = []

    count = max(len(urls), len(paths), len(ids))
    image_ids = []
    image_paths = []
    for index in range(count):
        explicit_id = ids[index] if index < len(ids) else None
        path = paths[index] if index < len(paths) else None
        url = urls[index] if index < len(urls) else None
        seed = explicit_id or path or url or f"image-{index + 1}"
        image_id = str(explicit_id) if explicit_id else hashlib.sha256(
            str(seed).encode("utf-8")
        ).hexdigest()[:16]
        image_ids.append(image_id)
        image_paths.append(path if isinstance(path, str) else "")
    return image_ids, image_paths, urls


def selected_images(spec, page, page_id):
    assigned = spec.get("_assigned_image_ids")
    if isinstance(assigned, list):
        return list(assigned)
    known_ids, known_paths, known_urls = page_images(page)
    requested = first_value(spec, ("image_ids", "images", "shared_image_ids"), None)
    if isinstance(requested, list):
        selected_ids = []
        for item in requested:
            if isinstance(item, dict):
                image_id = first_value(item, ("image_id", "id"))
                path = first_value(item, ("image_path", "path"))
            else:
                image_id = str(item)
                path = None
            if image_id is not None and str(image_id) in known_ids:
                selected_ids.append(str(image_id))
            elif path is not None:
                try:
                    index = known_paths.index(str(path))
                    selected_ids.append(known_ids[index])
                except ValueError:
                    pass
        return selected_ids

    if spec.get("include_all_images") is True:
        return list(known_ids)
    return []


def validate_chunk_sections(original_text, all_sections, chunk_sections, chunk_id):
    seen = set()
    for section in chunk_sections:
        section_id = section["section_id"]
        if section_id in seen:
            raise ValueError(f"{chunk_id}: duplicate section {section_id}")
        seen.add(section_id)
        start = section.get("start_char")
        end = section.get("end_char")
        if isinstance(start, int) and isinstance(end, int):
            if section["text"] != original_text[start:end]:
                raise ValueError(f"{chunk_id}: section text differs from original source")
    for section_id in seen:
        if section_id not in {item["section_id"] for item in all_sections}:
            raise ValueError(f"{chunk_id}: section {section_id} is not from source")


def validate_source_coverage(original_text, all_sections, chunks):
    if not original_text:
        return
    all_ids = [section["section_id"] for section in all_sections]
    seen_ids = []
    for chunk in chunks:
        seen_ids.extend(chunk["section_ids"])
    if len(seen_ids) != len(set(seen_ids)):
        raise ValueError("source sections are duplicated across chunks")
    if set(seen_ids) != set(all_ids):
        missing = sorted(set(all_ids) - set(seen_ids))
        extra = sorted(set(seen_ids) - set(all_ids))
        raise ValueError(f"section coverage mismatch; missing={missing}, extra={extra}")

    intervals = []
    for section in all_sections:
        start = section.get("start_char")
        end = section.get("end_char")
        if isinstance(start, int) and isinstance(end, int):
            intervals.append((start, end))
    intervals.sort()
    cursor = 0
    for start, end in intervals:
        if start < cursor:
            raise ValueError(f"source text is duplicated at character range [{start}, {end})")
        if start != cursor:
            raise ValueError(f"source text coverage gap at character {cursor}")
        cursor = end
    if cursor != len(original_text):
        raise ValueError("source text coverage does not reach end of original text")


def valid_existing_output(path, chunk):
    if not path.is_file():
        return False
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
        return existing == chunk
    except (json.JSONDecodeError, OSError):
        return False


def write_json_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def assemble_boundary_document(boundary_document, boundary_name,
                               section_folder=SECTION_FOLDER,
                               page_folder=PAGE_FOLDER,
                               project_folder=PROJECT_FOLDER):
    if is_gemini_boundary_document(boundary_document):
        page_id = page_id_from_name(boundary_name)
        page, _ = load_page(
            page_id, page_folder, boundary_document.get("grade"),
            boundary_document.get("subject"),
        )
        if page is None:
            raise ValueError(f"source page not found for {page_id}")
        original_text = page.get("text", "")
        source_sections = preserve_sections(
            original_text,
            load_sections(page_id, boundary_document, section_folder, project_folder),
        )
        specs = build_gemini_specs(boundary_document, boundary_name, source_sections, page)
    else:
        specs = get_boundary_specs(boundary_document)
    chunks = []
    page_cache = {}
    section_cache = {}

    for spec_index, spec in enumerate(specs, start=1):
        page_id = boundary_page_id(spec)
        if not page_id:
            page_id = page_id_from_name(boundary_name)
        page_id = page_id_from_name(page_id)
        spec_grade = first_value(spec, ("grade",), None)
        spec_subject = first_value(spec, ("subject",), None)
        page_key = (page_id, str(spec_grade) if spec_grade is not None else None,
                    str(spec_subject) if spec_subject is not None else None)

        if page_key not in page_cache:
            page_cache[page_key] = load_page(
                page_id, page_folder, spec_grade, spec_subject
            )
        page, page_path = page_cache[page_key]
        original_text = page.get("text", "") if page else first_value(
            spec, ("original_text", "source_text"), ""
        )
        section_key = (page_id, original_text)
        if section_key not in section_cache:
            all_sections = load_sections(page_id, spec, section_folder, project_folder)
            section_cache[section_key] = preserve_sections(original_text, all_sections)
        all_sections = section_cache[section_key]

        selected = select_sections(all_sections, spec)
        validate_chunk_sections(original_text, all_sections, selected, f"{page_id} spec {spec_index}")
        section_ids = [section["section_id"] for section in selected]
        image_ids = selected_images(spec, page or {}, page_id)

        page_index = first_value(spec, ("page_index", "page_number"), page.get("page_index") if page else None)
        page_end = first_value(spec, ("page_end", "page_range_end"), page_index)
        page_start = first_value(spec, ("page_start", "page_range_start"), page_index)
        grade = first_value(spec, ("grade",), page.get("grade") if page else None)
        subject = first_value(spec, ("subject",), page.get("subject") if page else None)
        book_id = first_value(spec, ("book_id",), page.get("book_id") if page else None)
        page_link = first_value(spec, ("source_url", "page_link"),
                                page.get("page_link") if page else None)
        source_urls = first_value(spec, ("source_urls",), [])
        if not isinstance(source_urls, list):
            source_urls = []
        if page_link and page_link not in source_urls:
            source_urls = [page_link] + source_urls

        _, image_paths, image_urls = page_images(page or {})
        selected_paths = []
        resolved_paths = spec.get("_resolved_image_paths", {})
        for index, image_id in enumerate(image_ids):
            if image_id in resolved_paths:
                selected_paths.append(resolved_paths[image_id])
            else:
                known_ids, known_paths, _ = page_images(page or {})
                if image_id in known_ids:
                    selected_paths.append(known_paths[known_ids.index(image_id)])
        if "_assigned_image_ids" not in spec:
            source_urls.extend(url for url in image_urls if url not in source_urls)

        id_seed = {
            "grade": grade,
            "subject": subject,
            "book_id": book_id,
            "page_start": page_start,
            "page_end": page_end,
            "section_ids": section_ids,
            "image_ids": image_ids,
        }
        chunk_id = deterministic_chunk_id(id_seed)
        chunk = {
            "chunk_id": chunk_id,
            "grade": grade,
            "subject": subject,
            "book": str(book_id) if book_id is not None else None,
            "book_id": str(book_id) if book_id is not None else None,
            "page_start": page_start,
            "page_end": page_end,
            "page_range": [page_start, page_end],
            "section_ids": section_ids,
            "text": assemble_section_text(selected),
            "image_ids": image_ids,
            "image_paths": selected_paths,
            "source_url": page_link,
            "source_urls": source_urls,
        }
        if not chunk["text"] and not chunk["image_ids"] and not chunk["image_paths"]:
            continue

        if len(chunk["text"]) > MAX_CHUNK_CHARS:
            warnings.warn(
                f"{chunk_id} has {len(chunk['text'])} characters across "
                f"{len(section_ids)} source sections, exceeding the "
                f"{MAX_CHUNK_CHARS}-character chunk limit",
                RuntimeWarning,
                stacklevel=2,
            )
        chunks.append(chunk)

        if page:
            validate_chunk_sections(original_text, all_sections, selected, chunk_id)

    return chunks


def process(boundary_folder=BOUNDARY_FOLDER, section_folder=SECTION_FOLDER,
            page_folder=PAGE_FOLDER, chunk_folder=CHUNK_FOLDER,
            project_folder=PROJECT_FOLDER):
    boundary_folder = Path(boundary_folder)
    chunk_folder = Path(chunk_folder)
    chunk_folder.mkdir(parents=True, exist_ok=True)
    paths = sorted(boundary_folder.rglob("*.json")) if boundary_folder.exists() else []
    processed = 0
    resumed = 0
    chunks_total = 0
    failures = []

    for boundary_path in paths:
        try:
            document = json.loads(boundary_path.read_text(encoding="utf-8"))
            chunks = assemble_boundary_document(
                document, boundary_path.name, section_folder, page_folder, project_folder
            )
            for chunk in chunks:
                page_key = chunk_page_key(chunk)
                output_path = chunk_folder / (chunk["chunk_id"] + ".json")
                if valid_existing_output(output_path, chunk):
                    resumed += 1
                else:
                    write_json_atomic(output_path, chunk)
                    processed += 1
                chunks_total += 1
        except (json.JSONDecodeError, UnicodeDecodeError, OSError, KeyError, TypeError, ValueError) as error:
            failures.append({"boundary_file": str(boundary_path), "error": str(error)})

    summary = {
        "boundary_files": len(paths),
        "chunks": chunks_total,
        "processed": processed,
        "resumed_valid_chunks": resumed,
        "failures": failures,
    }
    return summary


def chunk_page_key(chunk):
    grade = chunk.get("grade")
    subject = chunk.get("subject")
    return f"{grade}/{subject}/{chunk['page_start']}-{chunk['page_end']}"


def main():
    parser = argparse.ArgumentParser(description="Assemble deterministic chunks from accepted boundaries")
    parser.add_argument("--boundaries", type=Path, default=BOUNDARY_FOLDER)
    parser.add_argument("--sections", type=Path, default=SECTION_FOLDER)
    parser.add_argument("--pages", type=Path, default=PAGE_FOLDER)
    parser.add_argument("--output", type=Path, default=CHUNK_FOLDER)
    args = parser.parse_args()
    print(json.dumps(process(args.boundaries, args.sections, args.pages, args.output),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

MAX_CHUNK_CHARS = 1500


def add_char_limit_boundaries(
    section_ids,
    section_text,
    boundary_ids,
    standalone_image_sections,
):
    positions = {section_id: index for index, section_id in enumerate(section_ids)}
    boundaries = set(boundary_ids)
    standalone = set(standalone_image_sections)
    chunks = []
    current = []

    for section_id in section_ids:
        if section_id in standalone:
            if current:
                chunks.append(current)
                current = []
            continue

        current.append(section_id)
        if section_id in boundaries:
            chunks.append(current)
            current = []

    if current:
        chunks.append(current)

    expanded_boundaries = set(boundaries)
    for chunk in chunks:
        current_chars = 0
        previous_section_id = None
        for section_id in chunk:
            section_chars = len(section_text.get(section_id, ""))
            if (
                previous_section_id is not None
                and current_chars + section_chars > MAX_CHUNK_CHARS
            ):
                expanded_boundaries.add(previous_section_id)
                current_chars = 0
            current_chars += section_chars
            previous_section_id = section_id

    return sorted(expanded_boundaries, key=positions.__getitem__)

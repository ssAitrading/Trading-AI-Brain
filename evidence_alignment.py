"""Pure diagnostics for timestamp-based speech/frame associations."""


def summarize_evidence_alignment(linked_transcript):
    """Summarize temporal links without implying that proximity proves relevance."""
    counts = {
        "segments_total": 0,
        "segments_with_frames": 0,
        "within_segment": 0,
        "nearest_fallback": 0,
        "segments_without_frames": 0,
    }
    fallback_offsets = []
    for segment in linked_transcript if isinstance(linked_transcript, list) else []:
        if not isinstance(segment, dict):
            continue
        counts["segments_total"] += 1
        related = segment.get("related_frames")
        if not isinstance(related, list) or not related:
            counts["segments_without_frames"] += 1
            continue
        counts["segments_with_frames"] += 1
        for frame in related:
            if not isinstance(frame, dict):
                continue
            match_type = frame.get("match_type")
            if match_type == "within_segment":
                counts["within_segment"] += 1
            elif match_type == "nearest_fallback":
                counts["nearest_fallback"] += 1
                offset = frame.get("offset_from_segment_midpoint_seconds")
                if isinstance(offset, (int, float)) and not isinstance(offset, bool):
                    fallback_offsets.append(abs(float(offset)))
    counts["fallback_max_abs_offset_seconds"] = (
        round(max(fallback_offsets), 3) if fallback_offsets else None
    )
    counts["fallback_mean_abs_offset_seconds"] = (
        round(sum(fallback_offsets) / len(fallback_offsets), 3)
        if fallback_offsets else None
    )
    counts["interpretation"] = (
        "Temporal proximity only; a linked frame does not prove that it depicts "
        "the chart event described in the speech."
    )
    return counts

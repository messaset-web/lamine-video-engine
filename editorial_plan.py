"""Editorial production-plan builder for LAMINE VIDEO ENGINE."""
from datetime import datetime, timezone
import math


def build_editorial_plan(source_info, *, title, objective, audience, narration, source_notes):
    if not isinstance(source_info, dict):
        raise ValueError("Source inspection data must be an object")
    fields = {
        "title": (title, 3, 140),
        "objective": (objective, 20, 1200),
        "audience": (audience, 3, 240),
        "narration": (narration, 30, 12000),
        "source_notes": (source_notes, 10, 2000),
    }
    cleaned = {}
    for name, (value, minimum, maximum) in fields.items():
        if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
            raise ValueError(f"Invalid {name}: expected {minimum}-{maximum} characters")
        cleaned[name] = value.strip()

    return {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "product": "LAMINE VIDEO ENGINE · Editorial Studio",
        "source": dict(source_info),
        "editorial_brief": cleaned,
        "production_structure": [
            {"section": "opening", "purpose": "Introduce the subject and editorial question", "asset": "creator-produced opening"},
            {"section": "source_material", "purpose": "Present only material the creator is entitled to use", "asset": "documented source footage"},
            {"section": "original_analysis", "purpose": "Add substantial explanation, critique, or reporting", "asset": "original narration and supporting visuals"},
            {"section": "closing", "purpose": "Conclude with findings and source acknowledgements", "asset": "creator-produced closing"},
        ],
        "integrity": {
            "source_media_replaced": False,
            "rights_verified_by_engine": False,
            "platform_acceptance_guaranteed": False,
            "note": "A production plan is not proof of ownership, permission, originality, or platform monetization eligibility.",
        },
    }


def build_timeline(source_info, segments):
    """Validate creator-authored timeline instructions against source duration."""
    if not isinstance(source_info, dict):
        raise ValueError("Source inspection data must be an object")
    try:
        duration = float(source_info.get("duration", 0))
    except (TypeError, ValueError):
        duration = 0
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Source duration is unavailable or invalid; timeline cannot be validated")
    if not isinstance(segments, list) or not 1 <= len(segments) <= 12:
        raise ValueError("Provide between 1 and 12 timeline segments")

    allowed_types = {"voiceover", "title_card", "image", "chapter", "explanation"}
    cleaned = []
    for index, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict):
            raise ValueError(f"Segment {index} must be an object")
        kind = segment.get("type")
        title = segment.get("title")
        notes = segment.get("notes", "")
        try:
            start = float(segment.get("start"))
            end = float(segment.get("end"))
        except (TypeError, ValueError):
            raise ValueError(f"Segment {index}: start and end must be numbers")
        if not math.isfinite(start) or not math.isfinite(end):
            raise ValueError(f"Segment {index}: start and end must be finite numbers")
        if kind not in allowed_types:
            raise ValueError(f"Segment {index}: unsupported element type")
        if not isinstance(title, str) or not 2 <= len(title.strip()) <= 120:
            raise ValueError(f"Segment {index}: title must contain 2-120 characters")
        if not isinstance(notes, str) or len(notes.strip()) > 1000:
            raise ValueError(f"Segment {index}: notes must not exceed 1000 characters")
        if start < 0 or end <= start or end > duration:
            raise ValueError(f"Segment {index}: timing must fit within the {duration:.2f}s source")
        cleaned.append({
            "order": index,
            "start_seconds": round(start, 3),
            "end_seconds": round(end, 3),
            "duration_seconds": round(end - start, 3),
            "type": kind,
            "title": title.strip(),
            "notes": notes.strip(),
            "asset_status": "creator_asset_required",
        })

    cleaned.sort(key=lambda item: (item["start_seconds"], item["end_seconds"]))
    for previous, current in zip(cleaned, cleaned[1:]):
        if current["start_seconds"] < previous["end_seconds"]:
            raise ValueError("Timeline segments overlap; adjust their start and end times")
    return {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "product": "LAMINE VIDEO ENGINE · Timeline EDL",
        "source": dict(source_info),
        "segments": cleaned,
        "render_status": "planning_only_not_rendered",
        "integrity": {
            "source_media_replaced": False,
            "source_media_removed": False,
            "note": "This edit decision list describes creator-supplied additions. It does not render them or establish rights to source or added assets.",
        },
    }

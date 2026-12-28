"""Editorial production-plan builder for LAMINE VIDEO ENGINE."""
from datetime import datetime, timezone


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

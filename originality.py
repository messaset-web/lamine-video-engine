"""Integrity and provenance helpers for LAMINE Originality Studio.

These helpers document source properties and creator-declared contributions.
They do not assess copyright ownership or predict platform review outcomes.
"""
from datetime import datetime, timezone


RIGHTS_STATUSES = {"owned", "licensed", "permission", "public_domain", "other"}


def build_provenance_manifest(source_info, *, rights_status, contribution, added_assets=None):
    if rights_status not in RIGHTS_STATUSES:
        raise ValueError("Unsupported rights status")
    if not isinstance(contribution, str) or len(contribution.strip()) < 20:
        raise ValueError("Describe the original editorial contribution (at least 20 characters)")
    if not isinstance(source_info, dict):
        raise ValueError("Source inspection data must be an object")
    if added_assets is None:
        normalized_assets = []
    elif not isinstance(added_assets, list) or any(
        not isinstance(asset, dict) for asset in added_assets
    ):
        raise ValueError("Added assets must be a list of asset description objects")
    else:
        normalized_assets = [dict(asset) for asset in added_assets]

    return {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "product": "LAMINE VIDEO ENGINE · Originality Studio",
        "source": dict(source_info),
        "rights_declaration": {
            "status": rights_status,
            "verified_by_engine": False,
        },
        "creator_contribution": contribution.strip(),
        "added_assets": normalized_assets,
        "integrity_note": (
            "This report documents declared production steps only. "
            "It does not establish ownership, licensing, originality under any platform policy, "
            "or immunity from copyright claims or automated matching."
        ),
    }

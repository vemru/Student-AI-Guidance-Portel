"""Evidence references for material claims.

Seam for the future evidence module (BONUS.md: ``evidence`` — source metadata,
freshness, authority, citations). Nothing here verifies, fetches, or ingests
anything: every reference produced today comes from
:func:`local_directory_record`, which reports ``verified_at=None`` and no
``academic_year``, so no caller can read a freshness claim that does not exist
yet. When the verification/ingestion modules land they add constructors here
instead of changing the answer contract.

THREAT_MODEL.md: the system must be able to answer "no verified data found",
and a claim must be attributable. This module is how attribution is carried.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

LOCAL_DIRECTORY_KIND = "local_directory_record"
LOCAL_DIRECTORY_AUTHORITY = "portal_directory"


@dataclass(frozen=True)
class EvidenceReference:
    """Where one material claim came from, and how far it can be trusted."""

    kind: str
    source_name: str
    authority: str
    note: str
    url: Optional[str] = None
    verified_at: Optional[datetime] = None
    academic_year: Optional[str] = None


def local_directory_record(source_name: str, url: Optional[str] = None) -> EvidenceReference:
    """A stored row in this portal's own database; never live-verified."""
    return EvidenceReference(
        kind=LOCAL_DIRECTORY_KIND,
        source_name=source_name,
        authority=LOCAL_DIRECTORY_AUTHORITY,
        note=(
            "Stored in this portal's local directory and not verified against the "
            "official source during this request."
        ),
        url=url,
        verified_at=None,
        academic_year=None,
    )

"""Evidence references and the verified-fact read/write seam.

Two halves:

- References (``EvidenceReference``, ``EvidenceView``): where one material claim came from and
  how far it can be trusted. ``local_directory_record`` stays the fail-safe
  answer for every scheme whose criteria were never checked against an
  official source.
- Verified facts (``record_verified_fact`` / ``resolve_opportunity``): the
  write and read seam for facts established from an official, permitted
  source (DATA_MODEL.md: ``evidence_sources`` + ``verified_facts``).

THREAT_MODEL.md: the system must be able to answer "no verified data found",
and a claim must be attributable. This module is how attribution is carried,
and how a verified value safely overrides an unverified directory field at
read time — never the other way around.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional, Sequence
import posixpath
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.db import models
from app.services.eligibility import CONTROLLED_CATEGORY_VOCABULARY

LOCAL_DIRECTORY_KIND = "local_directory_record"
LOCAL_DIRECTORY_AUTHORITY = "portal_directory"
VERIFIED_FACT_KIND = "verified_fact"
OFFICIAL_AUTHORITY = "official_source"

# A fact that does not depend on a specific academic year lives under this
# key; the resolver falls back to it when no year-specific fact exists.
CYCLE_INDEPENDENT = "cycle_independent"

SOURCE_CLASS_OFFICIAL = "official"
TERMS_STATUS_PERMITTED = "permitted"

# Hosts accepted as official sources and their confirmation status.
ACPC_S3WAAS_TENANT_PREFIX = "/s35938b4d054136e5d59ada6ec9c295d7a/"
S3WAAS_CDN_HOST = "cdnbbsr.s3waas.gov.in"

# Only confirmed=True domains are accepted by the loader without an explicit override.
OFFICIAL_SOURCE_ALLOWLIST: dict[str, bool] = {
    # National Scholarship Portal (Government of India).
    "scholarships.gov.in": False,
    # ACPC — Admission Committee for Professional Courses, Gujarat.
    "acpc.gujarat.gov.in": True,
    "jacpcldce.ac.in": False,            # [needs confirmation]
    "gujacpc.admissions.nic.in": True,
    # NIC S3WaaS CDN (restricted strictly to ACPC Gujarat tenant prefix)
    "cdnbbsr.s3waas.gov.in": True,
    # Gujarat Technological University.
    "gtu.ac.in": False,                  # [needs confirmation]
    # All India Council for Technical Education.
    "aicte-india.org": False,            # [needs confirmation]
    # Digital Gujarat Portal.
    "digitalgujarat.gov.in": False,      # [needs confirmation]
}

OFFICIAL_SOURCE_DOMAINS = frozenset(OFFICIAL_SOURCE_ALLOWLIST.keys())


def is_official_domain_confirmed(url_or_domain: str) -> bool:
    """Check whether a domain is allowlisted AND marked confirmed=True."""
    if "://" in url_or_domain:
        try:
            validate_official_url(url_or_domain)
        except ValueError:
            return False
        parts = urlsplit(url_or_domain)
        host = (parts.hostname or "").lower().rstrip(".")
    else:
        host = url_or_domain.lower().rstrip(".")
        if host == S3WAAS_CDN_HOST or host.endswith("." + S3WAAS_CDN_HOST):
            return False
    for domain, confirmed in OFFICIAL_SOURCE_ALLOWLIST.items():
        if host == domain or host.endswith("." + domain):
            return confirmed
    return False
UNVERIFIED_DIRECTORY_CAVEAT = (
    "Criteria for this scheme come from the unverified portal directory and "
    "were not checked against the official source in this request."
)


class EvidenceView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: str
    source_name: str
    authority: str
    note: str
    url: Optional[str] = None
    verified_at: Optional[datetime] = None
    academic_year: Optional[str] = None

    @classmethod
    def from_fact(
        cls, fact: models.VerifiedFact, source: models.EvidenceSource
    ) -> "EvidenceView":
        """Citation view for one verified fact and its official source.

        The read path serialises ``EvidenceReference`` objects via
        ``from_attributes``; this constructor is the seam for callers that
        hold a raw ``VerifiedFact`` row instead.
        """
        return cls(
            kind="verified_fact",
            source_name=source.publisher or source.domain,
            authority="official_source",
            note=(
                "Backed by verified facts from an official source"
                + (
                    f", last checked {fact.verified_at.date().isoformat()}"
                    if fact.verified_at is not None
                    else ""
                )
                + "."
            ),
            url=source.url,
            verified_at=fact.verified_at,
            academic_year=fact.effective_academic_year,
        )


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


# --- official-source allowlist ---------------------------------------------

def validate_official_url(url: str) -> str:
    """Validate a source URL against the official allowlist.

    Requires https, rejects embedded credentials (userinfo), and matches
    the hostname exactly or as a subdomain of an allowlisted domain. No
    substring matching: gtu.ac.in.evil.com and evilgtu.ac.in are not
    ac.in sources.

    For cdnbbsr.s3waas.gov.in, normalises the path first (rejecting traversal
    '..', consecutive slashes '//', percent-encoded variants) and enforces the
    full ACPC tenant prefix /s35938b4d054136e5d59ada6ec9c295d7a/.
    """
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise ValueError("Official source URLs must use https")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Official source URLs must not embed credentials")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise ValueError("Official source URL has no host")
    if not any(host == domain or host.endswith("." + domain) for domain in OFFICIAL_SOURCE_DOMAINS):
        raise ValueError(f"Host '{host}' is not an allowlisted official source")

    if host == S3WAAS_CDN_HOST or host.endswith("." + S3WAAS_CDN_HOST):
        raw_path = parts.path or ""
        if not raw_path.startswith("/"):
            raw_path = "/" + raw_path
        if ".." in raw_path:
            raise ValueError("Path must not contain traversal '..'")
        if "//" in raw_path:
            raise ValueError("Path must not contain consecutive slashes '//'")

        lower_raw = raw_path.lower()
        if "%2e" in lower_raw:
            raise ValueError("Percent-encoded path traversal '%2e' is rejected")
        if "%2f%2f" in lower_raw:
            raise ValueError("Percent-encoded consecutive slashes '%2f%2f' are rejected")

        unquoted = unquote(raw_path)
        if ".." in unquoted:
            raise ValueError("Decoded path traversal '..' is rejected")
        if "//" in unquoted:
            raise ValueError("Decoded consecutive slashes '//' are rejected")

        norm_path = posixpath.normpath(unquoted)
        if not norm_path.startswith("/"):
            norm_path = "/" + norm_path

        if ".." in norm_path:
            raise ValueError("Normalised path must not contain '..'")

        if not (raw_path.startswith(ACPC_S3WAAS_TENANT_PREFIX) and norm_path.startswith(ACPC_S3WAAS_TENANT_PREFIX)):
            raise ValueError(
                f"Host '{host}' is only permitted under tenant prefix '{ACPC_S3WAAS_TENANT_PREFIX}'"
            )

    return url
_SUBJECT_SCHOLARSHIP = "scholarship"
_SUBJECT_COLLEGE = "college"
_SUBJECT_PATHWAY = "pathway"

def _is_valid_category_marks_mapping(value: Any) -> bool:
    if not isinstance(value, dict) or not value:
        return False
    if "default" not in value:
        return False
    for cat, marks in value.items():
        if not isinstance(cat, str):
            return False
        if cat.lower() in ("pwd", "is_pwd", "disabled", "ph"):
            return False
        cat_norm = cat.strip().lower()
        if cat != "default" and cat_norm not in CONTROLLED_CATEGORY_VOCABULARY:
            return False
        if isinstance(marks, bool) or not isinstance(marks, (int, float)):
            return False
        if marks < 0 or marks > 100:
            return False
    return True
def _is_valid_branch_mapping(value: Any) -> bool:
    from app.services.pathway_eligibility import BRANCH_VOCABULARY, canonical_branch

    if isinstance(value, str):
        return value.strip().lower() == "any"
    if isinstance(value, list):
        if not value:
            return False
        for item in value:
            if not isinstance(item, str):
                return False
            norm = item.strip().lower()
            if (
                canonical_branch(item) is None
                and norm not in BRANCH_VOCABULARY.values()
            ):
                return False
        return True
    if isinstance(value, dict):
        if not value:
            return False
        for k, v in value.items():
            if not isinstance(k, str):
                return False
            norm_k = k.strip().lower()
            if (
                canonical_branch(k) is None
                and norm_k not in BRANCH_VOCABULARY.values()
            ):
                return False
            if isinstance(v, list):
                for target in v:
                    if not isinstance(target, str):
                        return False
                    norm_t = target.strip().lower()
                    if (
                        norm_t != "any"
                        and canonical_branch(target) is None
                        and norm_t not in BRANCH_VOCABULARY.values()
                    ):
                        return False
            elif v is not None and not isinstance(v, (bool, str, int)):
                return False
        return True
    return False
def _is_valid_pathway_requirements(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    mapping = value.get("min_marks_percent_by_category")
    if not _is_valid_category_marks_mapping(mapping):
        return False
    if "min_marks_percent_pwd" in value:
        pwd_val = value["min_marks_percent_pwd"]
        if isinstance(pwd_val, bool) or not isinstance(pwd_val, (int, float)) or pwd_val < 0 or pwd_val > 100:
            return False
    if "branch_mapping" in value:
        if not _is_valid_branch_mapping(value["branch_mapping"]):
            return False
    allowed_keys = {
        "min_marks_percent_by_category",
        "min_marks_percent_pwd",
        "branch_mapping",
        "accepted_entrance_exams",
        "domicile_required",
        "notes",
    }
    for k in value:
        if k not in allowed_keys:
            return False
    return True

ALLOWED_ADMISSION_RULES_KEYS = frozenset({
    "branch_mapping",
    "requires_entrance_exam",
    "accepted_entrance_exams",
    "entry_semester",
    "reserved_categories",
    "domicile_required",
    "unmodeled_conditions",
    "notes",
})

ALLOWED_ADMISSION_MARKS_KEYS = frozenset({
    "min_marks_percent_default",
    "min_marks_percent_reserved",
    "min_marks_percent_pwd",
    "notes",
})


def _is_valid_admission_rules(value: Any) -> bool:
    if not isinstance(value, dict) or not value:
        return False
    if not (set(value.keys()) <= ALLOWED_ADMISSION_RULES_KEYS):
        return False
    if "branch_mapping" not in value:
        return False
    if not _is_valid_branch_mapping(value["branch_mapping"]):
        return False
    if "requires_entrance_exam" in value and not isinstance(value["requires_entrance_exam"], bool):
        return False
    if "accepted_entrance_exams" in value:
        exams = value["accepted_entrance_exams"]
        if not isinstance(exams, list) or not exams:
            return False
        if not all(isinstance(e, str) and e.strip() for e in exams):
            return False
    if "entry_semester" in value:
        sem = value["entry_semester"]
        if isinstance(sem, bool) or not isinstance(sem, int) or sem < 1:
            return False
    if "reserved_categories" in value:
        cats = value["reserved_categories"]
        if not isinstance(cats, list) or not cats:
            return False
        seen = set()
        for cat in cats:
            if not isinstance(cat, str):
                return False
            norm = cat.strip().lower()
            if not norm or norm in ("default", "general", "open", "ur"):
                return False
            if norm not in CONTROLLED_CATEGORY_VOCABULARY:
                return False
            if norm in seen:
                return False
            seen.add(norm)
    if "domicile_required" in value and not isinstance(value["domicile_required"], bool):
        return False
    if "unmodeled_conditions" in value:
        conds = value["unmodeled_conditions"]
        if not isinstance(conds, list) or not all(isinstance(c, str) and c.strip() for c in conds):
            return False
    if "notes" in value and not isinstance(value["notes"], str):
        return False
    return True


def _is_valid_admission_marks(value: Any) -> bool:
    if not isinstance(value, dict) or not value:
        return False
    if not (set(value.keys()) <= ALLOWED_ADMISSION_MARKS_KEYS):
        return False
    if "min_marks_percent_default" not in value or "min_marks_percent_reserved" not in value:
        return False

    default_m = value["min_marks_percent_default"]
    if isinstance(default_m, bool) or not isinstance(default_m, (int, float)) or default_m < 0 or default_m > 100:
        return False

    reserved_m = value["min_marks_percent_reserved"]
    if isinstance(reserved_m, bool) or not isinstance(reserved_m, (int, float)) or reserved_m < 0 or reserved_m > 100:
        return False

    if reserved_m > default_m:
        return False

    if "min_marks_percent_pwd" in value:
        pwd_m = value["min_marks_percent_pwd"]
        if pwd_m is not None:
            if isinstance(pwd_m, bool) or not isinstance(pwd_m, (int, float)) or pwd_m < 0 or pwd_m > 100:
                return False

    if "notes" in value and not isinstance(value["notes"], str):
        return False

    return True

SCHOLARSHIP_ELIGIBILITY_KEYS = frozenset(
    {
        "state",
        "education_level",
        "min_marks_percent",
        "max_family_income",
        "category",
        "pwd_only",
        "gender_eligibility",
    }
)


def _is_valid_max_family_income(value: Any) -> bool:
    if value == "unlimited":
        return True
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_valid_min_marks(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def _is_non_empty_str(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    val = value.strip()
    return bool(val) and val.lower() != "no_limit"


def _is_valid_category(value: Any) -> bool:
    if value in (None, -1, "no_limit"):
        return False
    if isinstance(value, str):
        return bool(value.strip()) and value.strip().lower() != "no_limit"
    return (
        isinstance(value, list)
        and len(value) > 0
        and all(isinstance(item, str) and item.strip() and item.strip().lower() != "no_limit" for item in value)
    )


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _is_str_or_none(value: Any) -> bool:
    return value is None or isinstance(value, str)


@dataclass(frozen=True)
class FactKeySpec:
    """One allowed ``fact_key``: the model field it writes and its type rule."""

    field_name: str
    subject_types: tuple[str, ...]
    check: Callable[[Any], bool]


FACT_KEYS: dict[str, FactKeySpec] = {
    "state": FactKeySpec("state", (_SUBJECT_SCHOLARSHIP,), _is_non_empty_str),
    "category": FactKeySpec("category", (_SUBJECT_SCHOLARSHIP,), _is_valid_category),
    "education_level": FactKeySpec("education_level", (_SUBJECT_SCHOLARSHIP,), _is_non_empty_str),
    "min_marks_percent": FactKeySpec("min_marks_percent", (_SUBJECT_SCHOLARSHIP,), _is_valid_min_marks),
    "max_family_income": FactKeySpec("max_family_income", (_SUBJECT_SCHOLARSHIP,), _is_valid_max_family_income),
    "pwd_only": FactKeySpec("pwd_only", (_SUBJECT_SCHOLARSHIP,), _is_bool),
    "gender_eligibility": FactKeySpec("gender_eligibility", (_SUBJECT_SCHOLARSHIP,), _is_non_empty_str),
    "deadline": FactKeySpec("deadline", (_SUBJECT_SCHOLARSHIP,), _is_str_or_none),
    "amount": FactKeySpec("amount", (_SUBJECT_SCHOLARSHIP,), _is_str_or_none),
    "apply_link": FactKeySpec("apply_link", (_SUBJECT_SCHOLARSHIP,), _is_str_or_none),
    "courses_offered": FactKeySpec("courses_offered", (_SUBJECT_COLLEGE,), _is_str_or_none),
    "lateral_entry": FactKeySpec("lateral_entry", (_SUBJECT_COLLEGE,), _is_bool),
    "website": FactKeySpec("website", (_SUBJECT_COLLEGE,), _is_str_or_none),
    "admission_url": FactKeySpec("admission_url", (_SUBJECT_COLLEGE,), _is_str_or_none),
    "eligibility_notes": FactKeySpec("eligibility_notes", (_SUBJECT_COLLEGE,), _is_str_or_none),
    "admission.rules": FactKeySpec(
        "admission.rules", (_SUBJECT_PATHWAY,), _is_valid_admission_rules
    ),
    "admission.marks": FactKeySpec(
        "admission.marks", (_SUBJECT_PATHWAY,), _is_valid_admission_marks
    ),
    "admission.requirements": FactKeySpec(
        "admission.requirements", (_SUBJECT_PATHWAY,), _is_valid_pathway_requirements
    ),
    "requirements": FactKeySpec(
        "requirements", (_SUBJECT_PATHWAY,), _is_valid_pathway_requirements
    ),
}


def _scope_covers(authority_scope: Sequence[str], subject_type: str, fact_key: str) -> bool:
    """Each fact key requires an explicit scope entry '<subject_type>.<fact_key>'. No wildcards."""
    qualified = f"{subject_type}.{fact_key}"
    for entry in authority_scope:
        if "*" in entry:
            return False
        if entry == qualified:
            return True
    return False
def fingerprint_content(content: str | bytes) -> str:
    raw_bytes = content if isinstance(content, bytes) else content.encode("utf-8")
    return hashlib.sha256(raw_bytes).hexdigest()


def get_or_create_evidence_source(
    db: Session,
    *,
    url: str,
    content: str | bytes,
    publisher: Optional[str] = None,
    source_class: str = SOURCE_CLASS_OFFICIAL,
    terms_status: str = TERMS_STATUS_PERMITTED,
    authority_scope: Sequence[str] = (),
) -> models.EvidenceSource:
    """Reuse the existing source row when the same URL yields the same content.

    Identity is ``(url, content_fingerprint)``: an unchanged re-fetch returns
    the stored row; changed content creates a second row so the fact that was
    recorded from the old content keeps pointing at it.
    """
    fingerprint = fingerprint_content(content)
    existing = (
        db.query(models.EvidenceSource)
        .filter(
            models.EvidenceSource.url == url,
            models.EvidenceSource.content_fingerprint == fingerprint,
        )
        .first()
    )
    if existing is not None:
        return existing

    source = models.EvidenceSource(
        url=url,
        canonical_url=url,
        publisher=publisher,
        domain=urlsplit(url).hostname or "",
        source_class=source_class,
        retrieved_at=datetime.now(timezone.utc),
        authority_scope=list(authority_scope),
        content_fingerprint=fingerprint,
        terms_status=terms_status,
    )
    db.add(source)
    db.flush()
    return source


# --- writing facts ----------------------------------------------------------

def record_verified_fact(
    db: Session,
    *,
    subject_type: str,
    subject_id: int,
    fact_key: str,
    value: Any,
    url: str,
    content: str | bytes,
    authority_scope: Sequence[str],
    publisher: Optional[str] = None,
    source_class: str = SOURCE_CLASS_OFFICIAL,
    terms_status: str = TERMS_STATUS_PERMITTED,
    academic_year: str = CYCLE_INDEPENDENT,
    effective_from: Optional[datetime] = None,
    effective_to: Optional[datetime] = None,
    confidence: Optional[float] = None,
) -> models.VerifiedFact:
    """Record one verified fact from an official, permitted source.

    Fails closed at every gate: the source must be official and permitted and
    on the allowlist, the ``fact_key`` must be in ``FACT_KEYS`` with a
    correctly typed value, the subject row must exist, and the fact must be
    inside the source's ``authority_scope``. Any violation raises
    ``ValueError`` and writes nothing.

    Eligibility-driving facts must not be null, -1, or 'no_limit'.
    The value is always stored as ``{"value": X}`` so values survive JSON
    round-trips. A pre-existing ``current`` fact for the same subject/key/year
    is marked ``superseded`` (facts are never overwritten).
    """
    if source_class != SOURCE_CLASS_OFFICIAL:
        raise ValueError("A verified fact requires an official source (source_class='official')")
    if terms_status != TERMS_STATUS_PERMITTED:
        raise ValueError("A verified fact requires permitted storage/use (terms_status='permitted')")

    canonical_url = validate_official_url(url)

    spec = FACT_KEYS.get(fact_key)
    if spec is None:
        raise ValueError(f"Unknown fact_key '{fact_key}' — only FACT_KEYS may be recorded")
    if subject_type not in spec.subject_types:
        raise ValueError(f"Fact '{fact_key}' does not apply to subject type '{subject_type}'")

    if fact_key in SCHOLARSHIP_ELIGIBILITY_KEYS:
        if value is None:
            raise ValueError(f"Eligibility fact '{fact_key}' cannot be null (must be an explicit verified value)")
        if value in (-1, "no_limit"):
            raise ValueError(f"Eligibility fact '{fact_key}' cannot be -1 or 'no_limit'")

    if not spec.check(value):
        raise ValueError(f"Fact '{fact_key}' does not accept a value of this type")

    subject_model = {
        _SUBJECT_SCHOLARSHIP: models.Scholarship,
        _SUBJECT_COLLEGE: models.College,
        _SUBJECT_PATHWAY: models.EducationPathway,
    }[subject_type]
    if db.query(subject_model).filter(subject_model.id == subject_id).first() is None:
        raise ValueError(f"No {subject_type} row with id {subject_id}")

    if any("*" in entry for entry in authority_scope):
        raise ValueError(
            "Wildcards are not permitted in authority_scope; each fact key requires an explicit scope"
        )

    if not _scope_covers(authority_scope, subject_type, fact_key):
        raise ValueError(
            f"Source authority_scope does not cover '{subject_type}.{fact_key}'"
        )

    source = get_or_create_evidence_source(
        db,
        url=canonical_url,
        content=content,
        publisher=publisher,
        source_class=source_class,
        terms_status=terms_status,
        authority_scope=authority_scope,
    )

    now = datetime.now(timezone.utc)
    previous = (
        db.query(models.VerifiedFact)
        .filter(
            models.VerifiedFact.subject_type == subject_type,
            models.VerifiedFact.subject_id == subject_id,
            models.VerifiedFact.fact_key == fact_key,
            models.VerifiedFact.effective_academic_year == academic_year,
            models.VerifiedFact.verification_status == "current",
        )
        .all()
    )
    for old in previous:
        old.verification_status = "superseded"
        old.effective_to = old.effective_to or now

    fact = models.VerifiedFact(
        subject_type=subject_type,
        subject_id=subject_id,
        fact_key=fact_key,
        value_json={"value": value},
        evidence_source_id=source.id,
        effective_academic_year=academic_year or CYCLE_INDEPENDENT,
        effective_from=effective_from,
        effective_to=effective_to,
        verified_at=now,
        verification_status="current",
        supersedes_fact_id=previous[-1].id if previous else None,
        confidence=confidence,
    )
    db.add(fact)
    db.flush()

    if subject_type == _SUBJECT_PATHWAY:
        pathway = (
            db.query(models.EducationPathway)
            .filter(models.EducationPathway.id == subject_id)
            .first()
        )
        if pathway is not None:
            current_facts = (
                db.query(models.VerifiedFact)
                .filter(
                    models.VerifiedFact.subject_type == _SUBJECT_PATHWAY,
                    models.VerifiedFact.subject_id == pathway.id,
                    models.VerifiedFact.verification_status == "current",
                )
                .order_by(models.VerifiedFact.id.asc())
                .all()
            )
            merged: dict[str, Any] = {}
            for f in current_facts:
                val = _unwrap(f)
                if isinstance(val, dict):
                    merged.update(val)
            pathway.requirements_json = merged
            if "branch_mapping" in merged:
                pathway.branch_mapping = merged["branch_mapping"]

    db.commit()
    db.refresh(fact)
    return fact


# --- reading facts back -----------------------------------------------------

def _as_utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment.astimezone(timezone.utc)


def _is_expired(effective_to: Optional[datetime], now: datetime) -> bool:
    return effective_to is not None and _as_utc(effective_to) <= _as_utc(now)


@dataclass
class ResolvedOpportunity:
    """A scholarship/college row plus the verified facts that override it.

    ``facts`` holds unwrapped values (``value_json["value"]``);
    ``applied_fields`` maps model field names to the values actually used for
    decisions. ``verified`` is True only when all required eligibility keys
    have verified facts (for scholarships); a row with missing facts has
    verified=False and is reported with directory caveats.
    """

    subject_type: str
    subject_id: int
    row: Any = field(repr=False)
    facts: dict[str, Any]
    applied_fields: dict[str, Any]
    verified: bool
    academic_year: str
    evidence_urls: tuple[str, ...]
    source_names: tuple[str, ...]
    verified_at: Optional[datetime]

    @property
    def view(self) -> "_ResolvedView":
        return _ResolvedView(self.row, self)

    def is_key_verified(self, key: str) -> bool:
        return key in self.facts


class _ResolvedView:
    """Read-only duck-typed view: verified fact values override stored fields.

    The eligibility engine, ranking and answer composers keep reading plain
    attributes (``state``, ``max_family_income``...); this view transparently
    serves a verified value when one exists and the stored row otherwise.
    """

    __slots__ = ("_row", "_resolved")

    def __init__(self, row: Any, resolved: "ResolvedOpportunity") -> None:
        object.__setattr__(self, "_row", row)
        object.__setattr__(self, "_resolved", resolved)

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("Resolved views are read-only")

    @property
    def row(self) -> Any:
        return self._row

    @property
    def resolved(self) -> "ResolvedOpportunity":
        return self._resolved

    def is_field_verified(self, name: str) -> bool:
        return self._resolved.is_key_verified(name)

    @property
    def verified_fact_keys(self) -> frozenset[str]:
        return frozenset(self._resolved.facts.keys())

    def __getattr__(self, name: str) -> Any:
        if name == "is_verified":
            return self._resolved.verified
        if name == "is_field_verified":
            return self.is_field_verified
        if name == "verified_fact_keys":
            return self.verified_fact_keys
        applied = self._resolved.applied_fields
        if name in applied:
            return applied[name]
        return getattr(self._row, name)


def _unwrap(fact: models.VerifiedFact) -> Any:
    """Unwrap ``{"value": X}``; a malformed envelope is ignored, never guessed."""
    wrapped = fact.value_json
    if isinstance(wrapped, dict) and "value" in wrapped:
        return wrapped["value"]
    return None


def resolve_opportunity(
    db: Session,
    row: Any,
    *,
    subject_type: str,
    academic_year: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ResolvedOpportunity:
    """Read the applicable verified facts for one row.

    Selection per fact key: a ``current`` fact whose
    ``effective_academic_year`` equals the requested ``academic_year`` wins;
    otherwise a ``cycle_independent`` fact is used. Facts whose
    ``effective_to`` has passed are ignored. A ``category`` fact stored as a
    list is joined to ``"SC/ST"`` form so the eligibility engine's existing
    token rules apply unchanged.
    """
    now = now or datetime.now(timezone.utc)
    subject_id = getattr(row, "id", None)

    candidates = (
        db.query(models.VerifiedFact, models.EvidenceSource)
        .join(
            models.EvidenceSource,
            models.VerifiedFact.evidence_source_id == models.EvidenceSource.id,
        )
        .filter(
            models.VerifiedFact.subject_type == subject_type,
            models.VerifiedFact.subject_id == subject_id,
            models.VerifiedFact.verification_status == "current",
        )
        .all()
    )

    chosen: dict[str, tuple[models.VerifiedFact, models.EvidenceSource]] = {}
    for fact, source in candidates:
        if _is_expired(fact.effective_to, now):
            continue
        year = fact.effective_academic_year or CYCLE_INDEPENDENT
        if academic_year is not None:
            if year not in (academic_year, CYCLE_INDEPENDENT):
                continue  # a fact for a different cycle
            better = year == academic_year
        else:
            if year != CYCLE_INDEPENDENT:
                continue  # cycle-specific, and no cycle was requested
            better = True
        current = chosen.get(fact.fact_key)
        if current is None or better:
            chosen[fact.fact_key] = (fact, source)

    facts: dict[str, Any] = {}
    applied: dict[str, Any] = {}
    urls: list[str] = []
    names: list[str] = []
    verified_at: Optional[datetime] = None
    for key, (fact, source) in chosen.items():
        value = _unwrap(fact)
        facts[key] = value
        if key == "category" and isinstance(value, list):
            value = "/".join(value)
        applied[FACT_KEYS[key].field_name] = value
        if source.url not in urls:
            urls.append(source.url)
        name = source.publisher or source.domain
        if name not in names:
            names.append(name)
        if fact.verified_at is not None and (
            verified_at is None or _as_utc(fact.verified_at) > _as_utc(verified_at)
        ):
            verified_at = fact.verified_at

    if subject_type == _SUBJECT_SCHOLARSHIP:
        is_fully_verified = bool(chosen) and SCHOLARSHIP_ELIGIBILITY_KEYS.issubset(chosen.keys())
    else:
        is_fully_verified = bool(chosen)

    resolved = ResolvedOpportunity(
        subject_type=subject_type,
        subject_id=subject_id,
        row=row,
        facts=facts,
        applied_fields=applied,
        verified=is_fully_verified,
        academic_year=academic_year or CYCLE_INDEPENDENT,
        evidence_urls=tuple(urls),
        source_names=tuple(names),
        verified_at=verified_at,
    )
    return resolved


def resolve_many(
    db: Session,
    rows: Sequence[Any],
    *,
    subject_type: str,
    academic_year: Optional[str] = None,
) -> list[ResolvedOpportunity]:
    return [
        resolve_opportunity(db, row, subject_type=subject_type, academic_year=academic_year)
        for row in rows
    ]


def resolution_reference(resolved: ResolvedOpportunity) -> Optional[EvidenceReference]:
    """The citation for a resolved opportunity, or None when nothing is verified."""
    if not resolved.facts:
        return None
    return EvidenceReference(
        kind=VERIFIED_FACT_KIND,
        source_name=", ".join(resolved.source_names) or "official source",
        authority=OFFICIAL_AUTHORITY,
        note=(
            "Backed by verified facts from an official source"
            + (
                f", last checked {resolved.verified_at.date().isoformat()}"
                if resolved.verified_at is not None
                else ""
            )
            + "."
        ),
        url=resolved.evidence_urls[0] if resolved.evidence_urls else None,
        verified_at=resolved.verified_at,
        academic_year=resolved.academic_year,
    )


@dataclass(frozen=True)
class ResolvedPathwayFacts:
    pathway: models.EducationPathway
    facts: dict[str, Any]
    sources: dict[str, models.EvidenceSource]
    fact_rows: dict[str, models.VerifiedFact]
    is_verified: bool
    missing_fact_keys: list[str]
    effective_academic_year: str

    @property
    def rules_fact(self) -> Optional[models.VerifiedFact]:
        return self.fact_rows.get("admission.rules") or self.fact_rows.get("admission.requirements")

    @property
    def marks_fact(self) -> Optional[models.VerifiedFact]:
        return self.fact_rows.get("admission.marks") or self.fact_rows.get("admission.requirements")


def resolve_pathway_facts(
    db: Session,
    pathway: models.EducationPathway,
    academic_year: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ResolvedPathwayFacts:
    now = now or datetime.now(timezone.utc)
    target_cycle = academic_year or pathway.effective_academic_year or CYCLE_INDEPENDENT

    candidates = (
        db.query(models.VerifiedFact, models.EvidenceSource)
        .join(
            models.EvidenceSource,
            models.VerifiedFact.evidence_source_id == models.EvidenceSource.id,
        )
        .filter(
            models.VerifiedFact.subject_type == _SUBJECT_PATHWAY,
            models.VerifiedFact.subject_id == pathway.id,
            models.VerifiedFact.verification_status == "current",
        )
        .all()
    )

    chosen: dict[str, tuple[models.VerifiedFact, models.EvidenceSource]] = {}
    for fact, source in candidates:
        if _is_expired(fact.effective_to, now):
            continue
        fact_year = fact.effective_academic_year or CYCLE_INDEPENDENT
        if fact_year != target_cycle and fact_year != CYCLE_INDEPENDENT:
            continue

        key = fact.fact_key
        if key not in chosen:
            chosen[key] = (fact, source)
        else:
            existing_fact, _ = chosen[key]
            existing_year = existing_fact.effective_academic_year or CYCLE_INDEPENDENT
            if fact_year == target_cycle and existing_year != target_cycle:
                chosen[key] = (fact, source)

    facts: dict[str, Any] = {}
    sources: dict[str, models.EvidenceSource] = {}
    fact_rows: dict[str, models.VerifiedFact] = {}
    for key, (fact, source) in chosen.items():
        facts[key] = _unwrap(fact)
        sources[key] = source
        fact_rows[key] = fact

    required_keys = ["admission.rules", "admission.marks"]
    missing = [k for k in required_keys if k not in facts]

    return ResolvedPathwayFacts(
        pathway=pathway,
        facts=facts,
        sources=sources,
        fact_rows=fact_rows,
        is_verified=len(missing) == 0,
        missing_fact_keys=missing,
        effective_academic_year=target_cycle,
    )


def create_pathway_with_verified_fact(
    db: Session,
    *,
    from_level: str,
    to_level: str,
    branch_mapping: Any,
    authority: str,
    state: str,
    requirements: dict[str, Any],
    effective_academic_year: str,
    url: str,
    content: str | bytes,
    authority_scope: Optional[Sequence[str]] = None,
    fact_key: str = "admission.rules",
    publisher: Optional[str] = None,
    source_class: str = SOURCE_CLASS_OFFICIAL,
    terms_status: str = TERMS_STATUS_PERMITTED,
    effective_from: Optional[datetime] = None,
    effective_to: Optional[datetime] = None,
    confidence: Optional[float] = None,
    override_unconfirmed: bool = False,
    pathway_academic_year: Optional[str] = None,
) -> tuple[models.EducationPathway, models.VerifiedFact]:
    """Atomically create an EducationPathway row and its initial current VerifiedFact.

    A pathway row cannot exist without a current verified fact. Both are created
    and linked in a single transaction.
    """
    if not is_official_domain_confirmed(url) and not override_unconfirmed:
        raise ValueError(
            f"Official domain for {url} is allowlisted but unconfirmed. Pass override_unconfirmed=True to proceed."
        )

    if authority_scope is None:
        authority_scope = [f"pathway.{fact_key}"]

    req_dict = dict(requirements)
    if "branch_mapping" not in req_dict and fact_key in ("admission.rules", "admission.requirements"):
        req_dict["branch_mapping"] = branch_mapping
    effective_branch_mapping = req_dict.get("branch_mapping", branch_mapping if branch_mapping is not None else "any")

    p_year = pathway_academic_year or (
        effective_academic_year if effective_academic_year != CYCLE_INDEPENDENT else "2026-2027"
    )

    # 1. Create pathway row with current_fact_id=None
    pathway = models.EducationPathway(
        from_level=from_level,
        to_level=to_level,
        branch_mapping=effective_branch_mapping,
        authority=authority,
        state=state,
        requirements_json=req_dict,
        effective_academic_year=p_year,
        current_fact_id=None,
    )
    db.add(pathway)
    db.flush()  # assigns pathway.id

    # 2. Record verified fact
    fact = record_verified_fact(
        db,
        subject_type=_SUBJECT_PATHWAY,
        subject_id=pathway.id,
        fact_key=fact_key,
        value=req_dict,
        url=url,
        content=content,
        authority_scope=authority_scope,
        publisher=publisher,
        source_class=source_class,
        terms_status=terms_status,
        academic_year=effective_academic_year,
        effective_from=effective_from,
        effective_to=effective_to,
        confidence=confidence,
    )

    db.refresh(pathway)
    return pathway, fact

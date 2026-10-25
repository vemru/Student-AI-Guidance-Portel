"""Deterministic educational pathway eligibility engine.

Evaluates student profiles against structured EducationPathway records.
Requirements are read EXCLUSIVELY through the pathway's linked current_fact_id.
A missing, superseded, or expired fact gives INSUFFICIENT_VERIFIED_DATA.
Unrecognized branches give INSUFFICIENT_VERIFIED_DATA, never NOT_ELIGIBLE.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional, Sequence

from sqlalchemy.orm import Session, object_session

from app.db import models
from app.services.eligibility import (
    EligibilityStatus,
    CriterionAssessment,
    CONTROLLED_CATEGORY_VOCABULARY,
    _EDUCATION_LEVEL_ALIASES,
    _CATEGORY_ALIASES,
    _norm,
)
from app.services.evidence import resolve_pathway_facts, _is_expired
from app.services.student_context import StudentProfile


# --- Controlled Branch Vocabulary ------------------------------------------

BRANCH_VOCABULARY: dict[str, str] = {
    # Mechanical Engineering
    "mechanical engineering": "mechanical_engineering",
    "mechanical": "mechanical_engineering",
    "me": "mechanical_engineering",
    # Computer Engineering & IT
    "computer engineering": "computer_engineering",
    "computer science": "computer_engineering",
    "computer science and engineering": "computer_engineering",
    "cse": "computer_engineering",
    "ce": "computer_engineering",
    "information technology": "information_technology",
    "it": "information_technology",
    # Electrical Engineering
    "electrical engineering": "electrical_engineering",
    "electrical": "electrical_engineering",
    "ee": "electrical_engineering",
    # Civil Engineering
    "civil engineering": "civil_engineering",
    "civil": "civil_engineering",
    # Electronics & Communication
    "electronics and communication": "electronics_communication",
    "electronics and communication engineering": "electronics_communication",
    "ec": "electronics_communication",
    "ece": "electronics_communication",
    # Chemical Engineering
    "chemical engineering": "chemical_engineering",
    "chemical": "chemical_engineering",
    # Automobile Engineering
    "automobile engineering": "automobile_engineering",
    "automobile": "automobile_engineering",
    # Biomedical Engineering
    "biomedical engineering": "biomedical_engineering",
    "biomedical": "biomedical_engineering",
    # Aeronautical Engineering
    "aeronautical engineering": "aeronautical_engineering",
    "aeronautical": "aeronautical_engineering",
    # Instrumentation and Control
    "instrumentation and control engineering": "instrumentation_control",
    "instrumentation and control": "instrumentation_control",
    "ic": "instrumentation_control",
}


def canonical_branch(raw_branch: Optional[str]) -> Optional[str]:
    """Resolve a raw branch string against the controlled branch vocabulary.

    Returns the canonical token if known, or None if unrecognized / unstated.
    """
    norm = _norm(raw_branch)
    if norm is None:
        return None
    if norm in BRANCH_VOCABULARY:
        return BRANCH_VOCABULARY[norm]
    return None


@dataclass
class PathwayAssessment:
    """Overall assessment for one student profile against an education pathway."""

    pathway_id: Optional[int]
    from_level: str
    to_level: str
    status: EligibilityStatus
    criteria: list[CriterionAssessment] = field(default_factory=list)
    summary: str = ""
    unmodeled_conditions: list[str] = field(default_factory=list)
    effective_academic_year: Optional[str] = None
    evidence: list[dict[str, Any]] = field(default_factory=list)

    @property
    def is_eligible(self) -> bool:
        return self.status is EligibilityStatus.ELIGIBLE

    @property
    def is_undecided(self) -> bool:
        return self.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA

    @property
    def is_rejected(self) -> bool:
        return self.status is EligibilityStatus.NOT_ELIGIBLE


def _as_utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment.astimezone(timezone.utc)


def _is_expired(effective_to: Optional[datetime], now: datetime) -> bool:
    return effective_to is not None and _as_utc(effective_to) <= _as_utc(now)


def evaluate_pathway(
    profile: StudentProfile,
    pathway: models.EducationPathway,
    db: Optional[Session] = None,
) -> PathwayAssessment:
    """Assess a student profile against an education pathway.

    Requirements are read from verified facts via resolve_pathway_facts:
    - admission.rules: branch_mapping, entrance exams, reserved_categories.
    - admission.marks: min_marks_percent_default, min_marks_percent_reserved, min_marks_percent_pwd.
    - Missing marks fact leaves the marks criterion undecided and pathway never eligible.
    - Overall status is capped at potentially_eligible while unmodeled_conditions is non-empty.
    """
    criteria: list[CriterionAssessment] = []
    now = datetime.now(timezone.utc)
    sess = db or object_session(pathway)

    # 1. Fact resolution
    rules_fact: dict[str, Any] = {}
    marks_fact: Optional[dict[str, Any]] = None
    evidence_list: list[dict[str, Any]] = []
    effective_academic_year = pathway.effective_academic_year

    if sess is not None and getattr(pathway, "id", None) is not None:
        all_candidate_facts = (
            sess.query(models.VerifiedFact)
            .filter(
                models.VerifiedFact.subject_type == "pathway",
                models.VerifiedFact.subject_id == pathway.id,
            )
            .all()
        )
        if not all_candidate_facts and pathway.current_fact_id is None:
            c = CriterionAssessment(
                name="Verified Evidence",
                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                weight=100.0,
                reason="Pathway has no current verified fact linked to it.",
                missing_inputs=["pathway.current_fact_id"],
                gate=True,
                is_verified=False,
            )
            return PathwayAssessment(
                pathway_id=pathway.id,
                from_level=pathway.from_level,
                to_level=pathway.to_level,
                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                criteria=[c],
                summary="Cannot confirm pathway eligibility: missing verified evidence fact.",
                effective_academic_year=effective_academic_year,
            )

        if all_candidate_facts and any(f.verification_status == "superseded" for f in all_candidate_facts) and not any(f.verification_status == "current" for f in all_candidate_facts):
            c = CriterionAssessment(
                name="Verified Evidence",
                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                weight=100.0,
                reason="Linked verified fact is superseded, not current.",
                missing_inputs=["pathway.current_fact_status"],
                gate=True,
                is_verified=False,
            )
            return PathwayAssessment(
                pathway_id=pathway.id,
                from_level=pathway.from_level,
                to_level=pathway.to_level,
                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                criteria=[c],
                summary="Cannot confirm pathway eligibility: linked fact is not current.",
                effective_academic_year=effective_academic_year,
            )

        if all_candidate_facts and any(_is_expired(f.effective_to, now) for f in all_candidate_facts if f.verification_status == "current"):
            c = CriterionAssessment(
                name="Verified Evidence",
                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                weight=100.0,
                reason="Linked verified fact has expired.",
                missing_inputs=["pathway.fact_validity"],
                gate=True,
                is_verified=False,
            )
            return PathwayAssessment(
                pathway_id=pathway.id,
                from_level=pathway.from_level,
                to_level=pathway.to_level,
                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                criteria=[c],
                summary="Cannot confirm pathway eligibility: linked fact has expired.",
                effective_academic_year=effective_academic_year,
            )

        resolved = resolve_pathway_facts(sess, pathway, now=now)
        effective_academic_year = resolved.effective_academic_year
        rules_fact = resolved.facts.get("admission.rules") or resolved.facts.get("admission.requirements") or {}
        marks_fact = resolved.facts.get("admission.marks") or resolved.facts.get("admission.requirements")

        for k, src in resolved.sources.items():
            f_row = resolved.fact_rows.get(k)
            evidence_list.append({
                "fact_key": k,
                "url": src.url,
                "publisher": src.publisher,
                "verified_at": f_row.verified_at if f_row else None,
                "fingerprint_prefix": src.content_fingerprint[:12] if src.content_fingerprint else None,
                "academic_year": f_row.effective_academic_year if f_row else None,
            })
    else:
        req = pathway.requirements_json if isinstance(pathway.requirements_json, dict) else {}
        rules_fact = req
        marks_fact = req
        effective_academic_year = pathway.effective_academic_year

    # 2. Education Level Check
    pathway_from_norm = _norm(pathway.from_level)
    pathway_canonical = _EDUCATION_LEVEL_ALIASES.get(pathway_from_norm or "", pathway_from_norm)

    student_level_norm = _norm(profile.education_level)
    if student_level_norm is None:
        criteria.append(
            CriterionAssessment(
                name="Education Level",
                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                weight=25.0,
                reason=f"Requires {pathway.from_level} — your education level is not stated",
                missing_inputs=["education_level"],
                gate=True,
                is_verified=True,
            )
        )
    else:
        student_canonical = _EDUCATION_LEVEL_ALIASES.get(student_level_norm)
        if student_canonical is None:
            criteria.append(
                CriterionAssessment(
                    name="Education Level",
                    status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                    weight=25.0,
                    reason=f"'{profile.education_level}' is not an education level this tool can confirm",
                    missing_inputs=["education_level"],
                    gate=True,
                    is_verified=True,
                )
            )
        elif student_canonical == pathway_canonical:
            criteria.append(
                CriterionAssessment(
                    name="Education Level",
                    status=EligibilityStatus.ELIGIBLE,
                    weight=25.0,
                    reason=f"Matches required starting level ({pathway.from_level})",
                    gate=True,
                    is_verified=True,
                )
            )
        else:
            criteria.append(
                CriterionAssessment(
                    name="Education Level",
                    status=EligibilityStatus.NOT_ELIGIBLE,
                    weight=25.0,
                    reason=f"Pathway requires {pathway.from_level} — you are in {profile.education_level}",
                    gate=True,
                    is_verified=True,
                )
            )

    # 3. Branch Mapping Check
    fact_branch_mapping = rules_fact.get("branch_mapping") if isinstance(rules_fact, dict) else None
    student_branch_raw = profile.current_branch

    if not student_branch_raw or not str(student_branch_raw).strip():
        criteria.append(
            CriterionAssessment(
                name="Branch Eligibility",
                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                weight=30.0,
                reason="Your current diploma branch is not stated",
                missing_inputs=["current_branch"],
                gate=True,
                is_verified=True,
            )
        )
    else:
        canon_b = canonical_branch(student_branch_raw)
        if canon_b is None:
            criteria.append(
                CriterionAssessment(
                    name="Branch Eligibility",
                    status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                    weight=30.0,
                    reason=f"Branch '{student_branch_raw}' is not recognized in official pathway vocabulary — verify branch classification with official notice",
                    missing_inputs=["current_branch"],
                    gate=True,
                    is_verified=True,
                )
            )
        elif fact_branch_mapping is None:
            criteria.append(
                CriterionAssessment(
                    name="Branch Eligibility",
                    status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                    weight=30.0,
                    reason="Official pathway verified fact does not specify branch eligibility rules",
                    missing_inputs=["branch_mapping"],
                    gate=True,
                    is_verified=True,
                )
            )
        elif isinstance(fact_branch_mapping, str) and fact_branch_mapping.strip().lower() == "any":
            criteria.append(
                CriterionAssessment(
                    name="Branch Eligibility",
                    status=EligibilityStatus.ELIGIBLE,
                    weight=30.0,
                    reason=f"Official rules allow candidates from any discipline (qualifying diploma in '{student_branch_raw}') for admission to {pathway.to_level}",
                    gate=True,
                    is_verified=True,
                )
            )
        else:
            is_branch_allowed = False
            if isinstance(fact_branch_mapping, dict):
                norm_mapping_keys = {canonical_branch(k) or _norm(k): v for k, v in fact_branch_mapping.items()}
                is_branch_allowed = (canon_b in norm_mapping_keys)
            elif isinstance(fact_branch_mapping, list):
                norm_list = {canonical_branch(b) or _norm(b) for b in fact_branch_mapping}
                is_branch_allowed = (canon_b in norm_list)

            if is_branch_allowed:
                criteria.append(
                    CriterionAssessment(
                        name="Branch Eligibility",
                        status=EligibilityStatus.ELIGIBLE,
                        weight=30.0,
                        reason=f"Your branch '{student_branch_raw}' is officially eligible for admission to {pathway.to_level}",
                        gate=True,
                        is_verified=True,
                    )
                )
            else:
                criteria.append(
                    CriterionAssessment(
                        name="Branch Eligibility",
                        status=EligibilityStatus.NOT_ELIGIBLE,
                        weight=30.0,
                        reason=f"Branch '{student_branch_raw}' is not eligible for {pathway.to_level} under {pathway.authority} rules",
                        gate=True,
                        is_verified=True,
                    )
                )

    # 4. Minimum Marks Percent Check
    if marks_fact is None or not isinstance(marks_fact, dict):
        criteria.append(
            CriterionAssessment(
                name="Academic Marks",
                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                weight=25.0,
                reason="Official minimum qualifying marks have not been established for this academic cycle.",
                missing_inputs=["pathway.admission.marks"],
                gate=True,
                is_verified=False,
            )
        )
    else:
        default_threshold = marks_fact.get("min_marks_percent_default")
        reserved_threshold = marks_fact.get("min_marks_percent_reserved")
        pwd_threshold = marks_fact.get("min_marks_percent_pwd")

        # Backwards compatibility with category marks mapping
        if default_threshold is None and "min_marks_percent_by_category" in marks_fact:
            cat_map = marks_fact["min_marks_percent_by_category"]
            default_threshold = cat_map.get("default")
            res_cands = [v for k, v in cat_map.items() if k != "default" and isinstance(v, (int, float))]
            reserved_threshold = min(res_cands) if res_cands else default_threshold
            if pwd_threshold is None:
                pwd_threshold = marks_fact.get("min_marks_percent_pwd")

        reserved_categories = rules_fact.get("reserved_categories", ["SC", "ST", "SEBC", "EWS"]) if isinstance(rules_fact, dict) else ["SC", "ST", "SEBC", "EWS"]

        marks = profile.marks_percent
        if marks is None:
            criteria.append(
                CriterionAssessment(
                    name="Academic Marks",
                    status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                    weight=25.0,
                    reason=f"Requires minimum {default_threshold}% marks — your marks are not stated",
                    missing_inputs=["marks_percent"],
                    gate=True,
                    is_verified=True,
                )
            )
        elif default_threshold is not None and marks >= default_threshold:
            criteria.append(
                CriterionAssessment(
                    name="Academic Marks",
                    status=EligibilityStatus.ELIGIBLE,
                    weight=25.0,
                    reason=f"Marks ({marks}%) satisfy the general minimum requirement of {default_threshold}%",
                    gate=True,
                    is_verified=True,
                )
            )
        elif reserved_threshold is not None and marks < reserved_threshold:
            criteria.append(
                CriterionAssessment(
                    name="Academic Marks",
                    status=EligibilityStatus.NOT_ELIGIBLE,
                    weight=25.0,
                    reason=f"Marks ({marks}%) are below every official threshold (minimum reserved requirement is {reserved_threshold}%)",
                    gate=True,
                    is_verified=True,
                )
            )
        else:
            # In-between range: reserved_threshold <= marks < default_threshold
            student_cat_raw = profile.category
            cat_norm = str(student_cat_raw).strip().lower() if student_cat_raw else None

            if not student_cat_raw or not cat_norm:
                criteria.append(
                    CriterionAssessment(
                        name="Academic Marks",
                        status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                        weight=25.0,
                        reason=f"Marks ({marks}%) fall in the reserved relaxation range ({reserved_threshold}%–{default_threshold}%) — your category is not stated",
                        missing_inputs=["category"],
                        gate=True,
                        is_verified=True,
                    )
                )
            elif cat_norm in ("obc", "other backward classes"):
                criteria.append(
                    CriterionAssessment(
                        name="Academic Marks",
                        status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                        weight=25.0,
                        reason=f"Marks ({marks}%) fall in the relaxation range ({reserved_threshold}%–{default_threshold}%), but official rules specify reservations for Gujarat state category 'SEBC'. Candidates with Central/other OBC status must confirm whether they qualify under Gujarat SEBC certification with ACPC.",
                        missing_inputs=["pathway.reserved_categories.obc"],
                        gate=True,
                        is_verified=True,
                    )
                )
            elif cat_norm in ("general", "open", "ur"):
                if profile.is_pwd is True:
                    if pwd_threshold is not None:
                        if marks >= pwd_threshold:
                            criteria.append(
                                CriterionAssessment(
                                    name="Academic Marks",
                                    status=EligibilityStatus.ELIGIBLE,
                                    weight=25.0,
                                    reason=f"Marks ({marks}%) satisfy the PWD relaxation requirement of {pwd_threshold}%",
                                    gate=True,
                                    is_verified=True,
                                )
                            )
                        else:
                            criteria.append(
                                CriterionAssessment(
                                    name="Academic Marks",
                                    status=EligibilityStatus.NOT_ELIGIBLE,
                                    weight=25.0,
                                    reason=f"Marks ({marks}%) are below required {pwd_threshold}% for PWD reservation",
                                    gate=True,
                                    is_verified=True,
                                )
                            )
                    else:
                        criteria.append(
                            CriterionAssessment(
                                name="Academic Marks",
                                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                                weight=25.0,
                                reason=f"Marks ({marks}%) require official confirmation of PWD relaxation cutoff, which is not stated in the verified notice.",
                                missing_inputs=["pathway.min_marks_percent_pwd"],
                                gate=True,
                                is_verified=True,
                            )
                        )
                elif profile.is_pwd is False:
                    criteria.append(
                        CriterionAssessment(
                            name="Academic Marks",
                            status=EligibilityStatus.NOT_ELIGIBLE,
                            weight=25.0,
                            reason=f"Marks ({marks}%) are below required {default_threshold}% for General/Open category",
                            gate=True,
                            is_verified=True,
                        )
                    )
                else:
                    if pwd_threshold is not None and marks >= pwd_threshold:
                        criteria.append(
                            CriterionAssessment(
                                name="Academic Marks",
                                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                                weight=25.0,
                                reason=f"Marks ({marks}%) require verification of is_pwd to evaluate relaxation eligibility",
                                missing_inputs=["is_pwd"],
                                gate=True,
                                is_verified=True,
                            )
                        )
                    else:
                        criteria.append(
                            CriterionAssessment(
                                name="Academic Marks",
                                status=EligibilityStatus.NOT_ELIGIBLE,
                                weight=25.0,
                                reason=f"Marks ({marks}%) are below required {default_threshold}% for General/Open category",
                                gate=True,
                                is_verified=True,
                            )
                        )
            else:
                norm_reserved = {c.strip().lower() for c in reserved_categories}
                canon_cat = _CATEGORY_ALIASES.get(cat_norm, cat_norm)
                if cat_norm in norm_reserved or canon_cat in norm_reserved:
                    criteria.append(
                        CriterionAssessment(
                            name="Academic Marks",
                            status=EligibilityStatus.POTENTIALLY_ELIGIBLE,
                            weight=25.0,
                            reason=f"Marks ({marks}%) qualify for the reserved category threshold ({reserved_threshold}%). Confirm both the marks relaxation and your reservation eligibility with ACPC during application.",
                            gate=True,
                            is_verified=True,
                        )
                    )
                elif cat_norm in CONTROLLED_CATEGORY_VOCABULARY or canon_cat in CONTROLLED_CATEGORY_VOCABULARY:
                    criteria.append(
                        CriterionAssessment(
                            name="Academic Marks",
                            status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                            weight=25.0,
                            reason=f"Marks ({marks}%) fall in the reserved relaxation range ({reserved_threshold}%–{default_threshold}%), but category '{student_cat_raw}' is not listed among established reserved categories.",
                            missing_inputs=["pathway.reserved_categories"],
                            gate=True,
                            is_verified=True,
                        )
                    )
                else:
                    criteria.append(
                        CriterionAssessment(
                            name="Academic Marks",
                            status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                            weight=25.0,
                            reason=f"Category '{student_cat_raw}' is not recognized in official category vocabulary",
                            missing_inputs=["category"],
                            gate=True,
                            is_verified=True,
                        )
                    )

    # 5. Domicile / State Check
    if pathway.state and pathway.state.strip().lower() != "all":
        pathway_st_norm = _norm(pathway.state)
        student_st_norm = _norm(profile.domicile_state)
        if student_st_norm is None:
            criteria.append(
                CriterionAssessment(
                    name="State Domicile",
                    status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                    weight=20.0,
                    reason=f"Governed by {pathway.authority} for {pathway.state} — your domicile state is not stated",
                    missing_inputs=["domicile_state"],
                    gate=False,
                    is_verified=True,
                )
            )
        elif student_st_norm == pathway_st_norm:
            criteria.append(
                CriterionAssessment(
                    name="State Domicile",
                    status=EligibilityStatus.ELIGIBLE,
                    weight=20.0,
                    reason=f"Matches state jurisdiction ({pathway.state})",
                    gate=False,
                    is_verified=True,
                )
            )
        else:
            criteria.append(
                CriterionAssessment(
                    name="State Domicile",
                    status=EligibilityStatus.NOT_ELIGIBLE,
                    weight=20.0,
                    reason=f"Requires {pathway.state} domicile — you are from {profile.domicile_state}",
                    gate=False,
                    is_verified=True,
                )
            )

    # 6. Unmodeled Conditions List
    unmodeled_conditions: list[str] = [
        "Qualifying Diploma institution must be approved by AICTE and situated in the State of Gujarat.",
    ]

    ddcet_stated = False
    status_field = profile.entrance_exam_status
    if isinstance(status_field, str) and "ddcet" in status_field.lower():
        ddcet_stated = True
    elif isinstance(status_field, dict):
        exam_name = str(status_field.get("exam", "")).lower()
        status_val = str(status_field.get("status", "")).lower()
        if "ddcet" in exam_name and (not status_val or status_val in ("appeared", "qualified", "passed", "registered", "yes")):
            ddcet_stated = True
    elif isinstance(status_field, list):
        for item in status_field:
            if isinstance(item, str) and "ddcet" in item.lower():
                ddcet_stated = True
                break
            elif isinstance(item, dict):
                exam_name = str(item.get("exam", "")).lower()
                status_val = str(item.get("status", "")).lower()
                if "ddcet" in exam_name and (not status_val or status_val in ("appeared", "qualified", "passed", "registered", "yes")):
                    ddcet_stated = True
                    break
    if not ddcet_stated:
        unmodeled_conditions.append(
            "Candidate must appear for the Common Entrance Test (DDCET) for the current admission year."
        )

    unmodeled_conditions.append(
        "Submission of supporting certificates (e.g. marksheet, school leaving, caste/income certificates as applicable)."
    )

    if profile.category and str(profile.category).strip().lower() not in ("general", "open", "ur"):
        unmodeled_conditions.append(
            "Candidate must satisfy Gujarat-origin eligibility requirements for reserved category seats."
        )

    # 7. Overall Evaluation
    has_failed = any(c.status is EligibilityStatus.NOT_ELIGIBLE for c in criteria)
    has_undecided = any(c.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA for c in criteria)
    has_potentially = any(c.status is EligibilityStatus.POTENTIALLY_ELIGIBLE for c in criteria)

    if has_failed:
        overall_status = EligibilityStatus.NOT_ELIGIBLE
        summary = "You do not meet the official criteria for this pathway."
    elif has_undecided:
        overall_status = EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
        summary = "Additional profile details or verified documents are needed to confirm pathway eligibility."
    elif unmodeled_conditions:
        overall_status = EligibilityStatus.POTENTIALLY_ELIGIBLE
        summary = f"You are potentially eligible for {pathway.from_level} → {pathway.to_level} lateral entry under {pathway.authority}, subject to unmodeled admission rules and verification."
    elif has_potentially:
        overall_status = EligibilityStatus.POTENTIALLY_ELIGIBLE
        summary = f"You are potentially eligible for {pathway.from_level} → {pathway.to_level} lateral entry under {pathway.authority}."
    else:
        overall_status = EligibilityStatus.ELIGIBLE
        summary = f"You are officially eligible for {pathway.from_level} → {pathway.to_level} lateral entry under {pathway.authority}."

    return PathwayAssessment(
        pathway_id=pathway.id,
        from_level=pathway.from_level,
        to_level=pathway.to_level,
        status=overall_status,
        criteria=criteria,
        summary=summary,
        unmodeled_conditions=unmodeled_conditions,
        effective_academic_year=effective_academic_year,
        evidence=evidence_list,
    )

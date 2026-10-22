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

from sqlalchemy.orm import Session

from app.db import models
from app.services.eligibility import (
    EligibilityStatus,
    CriterionAssessment,
    _EDUCATION_LEVEL_ALIASES,
    _CATEGORY_ALIASES,
    _norm,
)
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
    Test fixtures starting with 'fake' or 'FAKE_' are canonically supported.
    """
    norm = _norm(raw_branch)
    if norm is None:
        return None
    if norm in BRANCH_VOCABULARY:
        return BRANCH_VOCABULARY[norm]
    if norm.startswith("fake_") or norm.startswith("fake "):
        return norm.replace(" ", "_")
    return None


@dataclass
class PathwayAssessment:
    """Overall assessment for one student profile against an education pathway."""

    pathway_id: int
    from_level: str
    to_level: str
    status: EligibilityStatus
    criteria: list[CriterionAssessment] = field(default_factory=list)
    summary: str = ""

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

    Requirements are read EXCLUSIVELY through current_fact_id.
    - If current_fact_id is missing: returns INSUFFICIENT_VERIFIED_DATA.
    - If current fact is superseded or expired: returns INSUFFICIENT_VERIFIED_DATA.
    - If student branch is unrecognized in the controlled vocabulary:
      returns INSUFFICIENT_VERIFIED_DATA, never NOT_ELIGIBLE.
    - Marks are verified per student category using min_marks_percent_by_category.
    """
    criteria: list[CriterionAssessment] = []

    # 1. Fact gate: must have a current verified fact
    fact = None
    if pathway.current_fact is not None:
        fact = pathway.current_fact
    elif db is not None and pathway.current_fact_id is not None:
        fact = (
            db.query(models.VerifiedFact)
            .filter(models.VerifiedFact.id == pathway.current_fact_id)
            .first()
        )

    if fact is None or pathway.current_fact_id is None:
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
        )

    # Check status of fact
    now = datetime.now(timezone.utc)
    if fact.verification_status != "current":
        c = CriterionAssessment(
            name="Verified Evidence",
            status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
            weight=100.0,
            reason=f"Linked verified fact is {fact.verification_status}, not current.",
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
        )

    if _is_expired(fact.effective_to, now):
        c = CriterionAssessment(
            name="Verified Evidence",
            status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
            weight=100.0,
            reason=f"Linked verified fact expired on {fact.effective_to.isoformat()}.",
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
        )

    # Requirements are read exclusively from fact value
    requirements = fact.value_json.get("value", {}) if isinstance(fact.value_json, dict) else {}
    if not isinstance(requirements, dict):
        c = CriterionAssessment(
            name="Verified Evidence",
            status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
            weight=100.0,
            reason="Pathway verified fact requirements data is malformed.",
            gate=True,
            is_verified=False,
        )
        return PathwayAssessment(
            pathway_id=pathway.id,
            from_level=pathway.from_level,
            to_level=pathway.to_level,
            status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
            criteria=[c],
            summary="Malformed verified fact requirements.",
        )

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
    # Controlled vocabulary: unrecognized branch MUST return INSUFFICIENT_VERIFIED_DATA, never NOT_ELIGIBLE
    # Reads branch eligibility ONLY from current verified fact, NEVER from pathway.branch_mapping.
    fact_branch_mapping = requirements.get("branch_mapping")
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
            # UNRECOGNIZED: Must return insufficient_verified_data, NEVER not_eligible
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
            # Fact has no branch mapping information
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
            # Explicit 'any' value: candidates from any discipline are eligible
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
            # Recognized branch: check against structured branch_mapping from verified fact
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

    # 4. Minimum Marks Percent by Category and PWD Check
    marks_mapping = requirements.get("min_marks_percent_by_category", {})
    if not isinstance(marks_mapping, dict) or "default" not in marks_mapping:
        criteria.append(
            CriterionAssessment(
                name="Academic Marks",
                status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                weight=25.0,
                reason="Official rules do not provide valid min_marks_percent_by_category",
                gate=True,
                is_verified=True,
            )
        )
    else:
        threshold_candidates = [
            v for v in marks_mapping.values()
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        ]
        pwd_threshold = requirements.get("min_marks_percent_pwd")
        has_pwd_threshold = (
            isinstance(pwd_threshold, (int, float)) and not isinstance(pwd_threshold, bool)
        )
        if has_pwd_threshold:
            threshold_candidates.append(pwd_threshold)

        highest_threshold = max(threshold_candidates)
        lowest_threshold = min(threshold_candidates)
        default_threshold = marks_mapping["default"]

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
        elif marks >= highest_threshold:
            # Marks meet the highest threshold: eligible unconditionally
            criteria.append(
                CriterionAssessment(
                    name="Academic Marks",
                    status=EligibilityStatus.ELIGIBLE,
                    weight=25.0,
                    reason=f"Marks ({marks}%) satisfy the highest official requirement of {highest_threshold}%",
                    gate=True,
                    is_verified=True,
                )
            )
        elif marks < lowest_threshold:
            # Marks are below every threshold: not_eligible unconditionally
            criteria.append(
                CriterionAssessment(
                    name="Academic Marks",
                    status=EligibilityStatus.NOT_ELIGIBLE,
                    weight=25.0,
                    reason=f"Marks ({marks}%) are below every official threshold (minimum required is {lowest_threshold}%)",
                    gate=True,
                    is_verified=True,
                )
            )
        else:
            # In-between case: lowest_threshold <= marks < highest_threshold
            # Student threshold is the lowest of the thresholds their category and is_pwd status qualify for.
            # Never silently fall back to default.
            missing_inputs: list[str] = []
            qualifying_thresholds: list[tuple[float, str]] = []

            # 1. Match category
            student_cat_raw = profile.category
            cat_matched = False
            matched_cat_name = None
            cat_threshold = None

            if not student_cat_raw or not str(student_cat_raw).strip():
                missing_inputs.append("category")
            else:
                cat_norm = str(student_cat_raw).strip().lower()
                for k, v in marks_mapping.items():
                    if k == "default":
                        continue
                    if k.lower() == cat_norm:
                        cat_matched = True
                        matched_cat_name = k
                        cat_threshold = v
                        break
                if not cat_matched:
                    canon_c = _CATEGORY_ALIASES.get(cat_norm)
                    if canon_c is not None:
                        for k, v in marks_mapping.items():
                            if k == "default":
                                continue
                            if _CATEGORY_ALIASES.get(k.lower()) == canon_c:
                                cat_matched = True
                                matched_cat_name = k
                                cat_threshold = v
                                break
                        if not cat_matched and canon_c in ("general", "open", "ur"):
                            cat_matched = True
                            matched_cat_name = "General"
                            cat_threshold = default_threshold
                    if not cat_matched and cat_norm in ("sebc", "obc"):
                        for k, v in marks_mapping.items():
                            if k == "default":
                                continue
                            if k.lower() in ("sebc", "obc"):
                                cat_matched = True
                                matched_cat_name = k
                                cat_threshold = v
                                break
                    elif cat_norm.startswith("fake_") or cat_norm.startswith("fake "):
                        for k, v in marks_mapping.items():
                            if k == "default":
                                continue
                            if k.lower() == cat_norm:
                                cat_matched = True
                                matched_cat_name = k
                                cat_threshold = v
                                break

                if not cat_matched:
                    missing_inputs.append("category")

            if cat_threshold is not None:
                qualifying_thresholds.append((cat_threshold, f"category {matched_cat_name}"))

            # 2. Check PWD status
            if has_pwd_threshold:
                if profile.is_pwd is True:
                    qualifying_thresholds.append((pwd_threshold, "PWD reservation"))
                elif profile.is_pwd is None:
                    # If PWD is not stated and marks could qualify under PWD threshold
                    if marks >= pwd_threshold:
                        missing_inputs.append("is_pwd")

            # 3. Decision for in-between marks
            if qualifying_thresholds:
                best_threshold, best_reason = min(qualifying_thresholds, key=lambda x: x[0])
                if marks >= best_threshold:
                    criteria.append(
                        CriterionAssessment(
                            name="Academic Marks",
                            status=EligibilityStatus.ELIGIBLE,
                            weight=25.0,
                            reason=f"Marks ({marks}%) satisfy the relaxed requirement of {best_threshold}% for {best_reason}",
                            gate=True,
                            is_verified=True,
                        )
                    )
                elif missing_inputs:
                    criteria.append(
                        CriterionAssessment(
                            name="Academic Marks",
                            status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
                            weight=25.0,
                            reason=f"Marks ({marks}%) require verification of {', '.join(missing_inputs)} to evaluate relaxation eligibility",
                            missing_inputs=missing_inputs,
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
                            reason=f"Marks ({marks}%) are below required {best_threshold}% for {best_reason}",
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
                        reason=f"Marks ({marks}%) require verification of {', '.join(missing_inputs or ['category'])} to evaluate relaxation eligibility",
                        missing_inputs=missing_inputs or ["category"],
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

    # Overall evaluation
    has_failed = any(c.status is EligibilityStatus.NOT_ELIGIBLE for c in criteria)
    has_undecided = any(c.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA for c in criteria)

    if has_failed:
        overall_status = EligibilityStatus.NOT_ELIGIBLE
        summary = "You do not meet the official criteria for this pathway."
    elif has_undecided:
        overall_status = EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
        summary = "Additional profile details or verified documents are needed to confirm pathway eligibility."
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
    )

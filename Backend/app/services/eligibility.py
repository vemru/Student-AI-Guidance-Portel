"""Deterministic scholarship and pathway eligibility engine.

Four outcomes per criterion and overall (PRD):
- ``eligible``: every required criterion could be evaluated and passed.
- ``potentially_eligible``: all evaluated criteria passed, but at least one
  non-gate input is missing (the student can apply once they supply it).
- ``not_eligible``: at least one criterion definitely failed.
- ``insufficient_verified_data``: crucial profile or scheme data is missing
  at a gate (state, category, education level, PWD status, or gender when
  restricted).

THREAT_MODEL.md: deterministic checks only. Semantic similarity and language
models may rank or explain, but they must NEVER decide an eligibility
verdict.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional, Sequence


class EligibilityStatus(str, Enum):
    ELIGIBLE = "eligible"
    POTENTIALLY_ELIGIBLE = "potentially_eligible"
    NOT_ELIGIBLE = "not_eligible"
    INSUFFICIENT_VERIFIED_DATA = "insufficient_verified_data"


@dataclass
class StudentProfile:
    """Inputs to eligibility evaluation.

    Every field is optional: ``None`` means "not stated", which is deliberately
    different from a stated ``0`` or ``False``. The legacy recommendation API
    fills these from its request payload; the counsellor fills them from
    ``student_profiles`` (DATA_MODEL.md).
    """

    state: Optional[str] = None
    category: Optional[str] = None
    education_level: Optional[str] = None
    marks_percent: Optional[float] = None
    family_income: Optional[int] = None
    is_pwd: Optional[bool] = None
    gender: Optional[str] = None
    current_branch: Optional[str] = None
    domicile_state: Optional[str] = None
    entrance_exam_status: Optional[list] = None
    documents_available: Optional[list] = None

    def __post_init__(self):
        if self.state is None and self.domicile_state is not None:
            self.state = self.domicile_state
        elif self.domicile_state is None and self.state is not None:
            self.domicile_state = self.state


@dataclass
class CriterionAssessment:
    """One criterion's outcome, in the four PRD status values.

    ``missing_inputs`` names the profile field (``family_income``) or, with a
    ``scheme.`` prefix, the opportunity field (``scheme.min_marks_percent``)
    that has to be supplied before the criterion can be decided.

    ``gate`` marks a criterion that decides whether the scheme applies to the
    student at all (state, category, education level, PWD-only, gender). An undecided
    gate makes the whole assessment ``insufficient_verified_data`` instead of
    ``potentially_eligible``; the flag lives on the assessment so the registry
    stays the extension seam.
    """

    name: str
    status: EligibilityStatus
    weight: float
    reason: str
    missing_inputs: list[str] = field(default_factory=list)
    gate: bool = False
    is_verified: bool = False

    @property
    def eligible(self) -> bool:
        return self.status is EligibilityStatus.ELIGIBLE


@dataclass
class EligibilityAssessment:
    status: EligibilityStatus
    score: float
    title: str
    criteria: list[CriterionAssessment]
    opportunity_id: Optional[int] = None
    missing_inputs: list[str] = field(default_factory=list)

    @property
    def eligible(self) -> bool:
        return self.status is EligibilityStatus.ELIGIBLE

    def criterion(self, name: str) -> Optional[CriterionAssessment]:
        return next((c for c in self.criteria if c.name == name), None)

    @property
    def failed(self) -> list[CriterionAssessment]:
        return [c for c in self.criteria if c.status is EligibilityStatus.NOT_ELIGIBLE]

    @property
    def undecided(self) -> list[CriterionAssessment]:
        return [
            c for c in self.criteria if c.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
        ]


# --- criterion result constructors -----------------------------------------

def _pass_(name: str, weight: float, reason: str, is_verified: bool = False) -> CriterionAssessment:
    return CriterionAssessment(name, EligibilityStatus.ELIGIBLE, weight, reason, is_verified=is_verified)


def _fail(name: str, weight: float, reason: str, is_verified: bool = False) -> CriterionAssessment:
    return CriterionAssessment(name, EligibilityStatus.NOT_ELIGIBLE, weight, reason, is_verified=is_verified)


def _unknown(
    name: str,
    weight: float,
    reason: str,
    *missing_inputs: str,
    gate: bool = False,
    is_verified: bool = False,
) -> CriterionAssessment:
    return CriterionAssessment(
        name=name,
        status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
        weight=weight,
        reason=reason,
        missing_inputs=list(missing_inputs),
        gate=gate,
        is_verified=is_verified,
    )


def _is_ver(scheme: Any, key: str) -> bool:
    checker = getattr(scheme, "is_field_verified", None)
    if callable(checker):
        return bool(checker(key))
    return False


def _norm(value: Any) -> Optional[str]:
    """Case/whitespace-insensitive comparison key; blank strings are unstated."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped.lower() or None


def _rupees(amount: int) -> str:
    return f"₹{amount:,}"


# Controlled vocabularies: aliases map user-entered and crawled spellings
# down to the canonical token used for comparisons.

_EDUCATION_LEVEL_ALIASES: dict[str, str] = {
    # Class 9-10 / secondary
    "class 9": "class 9-10",
    "class 10": "class 9-10",
    "class 9-10": "class 9-10",
    "10th": "class 9-10",
    "ssc": "class 9-10",
    "secondary": "class 9-10",
    # Class 11-12 / higher secondary
    "class 11": "class 11-12",
    "class 12": "class 11-12",
    "class 11-12": "class 11-12",
    "11th": "class 11-12",
    "12th": "class 11-12",
    "hsc": "class 11-12",
    "intermediate": "class 11-12",
    "higher secondary": "class 11-12",
    "senior secondary": "class 11-12",
    # Diploma / polytechnic
    "diploma": "diploma",
    "polytechnic": "diploma",
    # Undergraduate
    "ug": "ug",
    "undergraduate": "ug",
    "graduation": "ug",
    "graduate": "ug",
    "degree": "ug",
    "bachelor": "ug",
    "bachelors": "ug",
    "bachelor's": "ug",
    # Postgraduate
    "pg": "pg",
    "postgraduate": "pg",
    "post-graduate": "pg",
    "post graduate": "pg",
    "post-graduation": "pg",
    "master": "pg",
    "masters": "pg",
    "master's": "pg",
    # Doctorate
    "phd": "phd",
    "ph.d": "phd",
    "doctorate": "phd",
    "doctoral": "phd",
}

_CATEGORY_ALIASES: dict[str, str] = {
    "general": "general",
    "open": "general",
    "unreserved": "general",
    "ur": "general",
    "sc": "sc",
    "scheduled caste": "sc",
    "scheduled castes": "sc",
    "st": "st",
    "scheduled tribe": "st",
    "scheduled tribes": "st",
    "obc": "obc",
    "other backward class": "obc",
    "other backward classes": "obc",
    "ews": "ews",
    "economically weaker section": "ews",
    "minority": "minority",
    "minorities": "minority",
    "sebc": "sebc",
    "socially and educationally backward classes": "sebc",
}

CONTROLLED_CATEGORY_VOCABULARY: frozenset[str] = frozenset(
    _CATEGORY_ALIASES.keys()
) | frozenset(_CATEGORY_ALIASES.values())

_GENDER_ALIASES: dict[str, str] = {
    "female": "female",
    "woman": "female",
    "women": "female",
    "girl": "female",
    "girls": "female",
    "male": "male",
    "man": "male",
    "men": "male",
    "boy": "male",
    "boys": "male",
    "other": "other",
    "non-binary": "other",
    "nonbinary": "other",
    "non binary": "other",
}


def _split_tokens(value: str) -> list[str]:
    """'SC/ST' -> ['sc', 'st']; '&' and ',' act as separators too."""
    tokens = (part.strip() for part in value.replace("&", "/").replace(",", "/").split("/"))
    return [token for token in tokens if token]


# --- criteria ---------------------------------------------------------------

def _check_state(profile: StudentProfile, scheme: Any) -> CriterionAssessment:
    weight = 20.0
    is_ver = _is_ver(scheme, "state")
    scheme_state = _norm(getattr(scheme, "state", None))
    if scheme_state is None:
        return _unknown(
            "State", weight, "The scheme record does not state a domicile requirement",
            "scheme.state", gate=True, is_verified=is_ver,
        )
    if scheme_state in ("all india", "all"):
        return _pass_("State", weight, "Available across all states (All India)", is_verified=is_ver)

    profile_state = _norm(profile.state)
    if profile_state is None:
        return _unknown(
            "State", weight,
            f"Restricted to {getattr(scheme, 'state')} — your domicile state is not stated",
            "state", gate=True, is_verified=is_ver,
        )
    if scheme_state == profile_state:
        return _pass_("State", weight, f"Open to your state ({profile.state})", is_verified=is_ver)
    return _fail(
        "State", weight, f"Restricted to {getattr(scheme, 'state')} — you are from {profile.state}",
        is_verified=is_ver,
    )


def _check_category(profile: StudentProfile, scheme: Any) -> CriterionAssessment:
    weight = 20.0
    is_ver = _is_ver(scheme, "category")
    raw_scheme = getattr(scheme, "category", None)
    scheme_category = _norm(raw_scheme)
    if scheme_category is None:
        return _unknown(
            "Category", weight, "The scheme record does not state a category requirement",
            "scheme.category", gate=True, is_verified=is_ver,
        )
    if scheme_category == "all":
        return _pass_("Category", weight, "Open to all categories", is_verified=is_ver)

    scheme_tokens = _split_tokens(scheme_category)
    scheme_known = {
        _CATEGORY_ALIASES[token] for token in scheme_tokens if token in _CATEGORY_ALIASES
    }
    scheme_unrecognised = [
        token for token in scheme_tokens if token not in _CATEGORY_ALIASES
    ]

    profile_category = _norm(profile.category)
    if profile_category is None:
        return _unknown(
            "Category", weight,
            f"Reserved for {raw_scheme} — your category is not stated",
            "category", gate=True, is_verified=is_ver,
        )
    student_known = _CATEGORY_ALIASES.get(profile_category)
    if student_known is None:
        return _unknown(
            "Category", weight,
            f"'{profile.category}' is not a category this tool can confirm against "
            f"{raw_scheme} — check how it is recorded",
            "category", gate=True, is_verified=is_ver,
        )
    if student_known in scheme_known:
        return _pass_(
            "Category", weight, f"Your category ({profile.category}) is covered by {raw_scheme}",
            is_verified=is_ver,
        )
    if scheme_unrecognised:
        return _unknown(
            "Category", weight,
            f"The scheme record states category '{raw_scheme}' — part of it is not a "
            "category this tool can confirm",
            "scheme.category", gate=True, is_verified=is_ver,
        )
    return _fail(
        "Category", weight,
        f"Reserved for {raw_scheme} — you are {profile.category}",
        is_verified=is_ver,
    )


def _check_education(profile: StudentProfile, scheme: Any) -> CriterionAssessment:
    weight = 20.0
    is_ver = _is_ver(scheme, "education_level")
    raw_scheme = getattr(scheme, "education_level", None)
    scheme_level = _norm(raw_scheme)
    if scheme_level is None:
        return _unknown(
            "Education Level", weight,
            "The scheme record does not state an education level", "scheme.education_level",
            gate=True, is_verified=is_ver,
        )
    scheme_known = _EDUCATION_LEVEL_ALIASES.get(scheme_level)
    if scheme_known is None:
        return _unknown(
            "Education Level", weight,
            f"The scheme record states education level '{raw_scheme}', which is not a "
            "level this tool can confirm",
            "scheme.education_level", gate=True, is_verified=is_ver,
        )

    profile_level = _norm(profile.education_level)
    if profile_level is None:
        return _unknown(
            "Education Level", weight,
            f"Requires {raw_scheme} — your education level is not stated",
            "education_level", gate=True, is_verified=is_ver,
        )
    student_known = _EDUCATION_LEVEL_ALIASES.get(profile_level)
    if student_known is None:
        return _unknown(
            "Education Level", weight,
            f"'{profile.education_level}' is not a level this tool can confirm against "
            f"{raw_scheme} — check how it is recorded",
            "education_level", gate=True, is_verified=is_ver,
        )
    if scheme_known == student_known:
        return _pass_(
            "Education Level", weight, f"Matches your education level ({profile.education_level})",
            is_verified=is_ver,
        )
    return _fail(
        "Education Level", weight,
        f"Requires {raw_scheme} — you are in "
        f"{profile.education_level}",
        is_verified=is_ver,
    )


def _check_income(profile: StudentProfile, scheme: Any) -> CriterionAssessment:
    weight = 15.0
    ceiling = getattr(scheme, "max_family_income", None)
    is_ver = _is_ver(scheme, "max_family_income")

    if ceiling == "unlimited":
        return _pass_(
            "Family Income", weight,
            "Official rules confirm no family income limit",
            is_verified=is_ver,
        )

    if ceiling is None:
        return _pass_(
            "Family Income", weight,
            "The scheme record does not state an income limit — confirm the ceiling with "
            "the scheme's listing",
            is_verified=False,
        )

    if profile.family_income is None:
        return _unknown(
            "Family Income", weight,
            f"Income limit is {_rupees(ceiling)} — your family income is not stated",
            "family_income",
            is_verified=is_ver,
        )
    if profile.family_income <= ceiling:
        headroom = ceiling - profile.family_income
        return _pass_(
            "Family Income", weight,
            f"Your family income ({_rupees(profile.family_income)}) is within the "
            f"{_rupees(ceiling)} limit ({_rupees(headroom)} headroom)",
            is_verified=is_ver,
        )
    return _fail(
        "Family Income", weight,
        f"Income limit is {_rupees(ceiling)} — yours is {_rupees(profile.family_income)}",
        is_verified=is_ver,
    )


def _check_marks(profile: StudentProfile, scheme: Any) -> CriterionAssessment:
    weight = 15.0
    is_ver = _is_ver(scheme, "min_marks_percent")
    required = getattr(scheme, "min_marks_percent", None)
    if required is None:
        return _unknown(
            "Marks", weight, "The scheme record does not state a marks requirement",
            "scheme.min_marks_percent", is_verified=is_ver,
        )
    if required <= 0:
        return _pass_("Marks", weight, "No minimum marks requirement", is_verified=is_ver)

    if profile.marks_percent is None:
        return _unknown(
            "Marks", weight, f"Requires {required}% — your marks are not stated",
            "marks_percent", is_verified=is_ver,
        )
    if profile.marks_percent >= required:
        surplus = profile.marks_percent - required
        return _pass_(
            "Marks", weight,
            f"You have {profile.marks_percent}% — requirement is {required}% "
            f"(+{surplus:.1f}% above cutoff)",
            is_verified=is_ver,
        )
    shortfall = required - profile.marks_percent
    return _fail(
        "Marks", weight,
        f"Requires {required}% — you have {profile.marks_percent}% "
        f"({shortfall:.1f}% below cutoff)",
        is_verified=is_ver,
    )


def _check_pwd(profile: StudentProfile, scheme: Any) -> CriterionAssessment:
    weight = 10.0
    is_ver = _is_ver(scheme, "pwd_only")
    if not getattr(scheme, "pwd_only", False):
        return _pass_("PWD Status", weight, "Open to all candidates (PWD not required)", is_verified=is_ver)
    if profile.is_pwd is None:
        return _unknown(
            "PWD Status", weight,
            "Reserved for PWD candidates — your PWD status is not stated", "is_pwd",
            gate=True, is_verified=is_ver,
        )
    if profile.is_pwd:
        return _pass_("PWD Status", weight, "Reserved for PWD candidates — you qualify", is_verified=is_ver)
    return _fail("PWD Status", weight, "Exclusively for PWD candidates", is_verified=is_ver)


def _check_gender(profile: StudentProfile, scheme: Any) -> CriterionAssessment:
    """Gender is a gate, not a ranking signal.

    A NULL scholarship value means open to all. The criterion carries weight
    0.0 so adding it does not change existing match scores; it still decides
    eligibility and can make the overall status ``insufficient_verified_data``.
    """
    weight = 0.0
    is_ver = _is_ver(scheme, "gender_eligibility")
    raw_scheme = getattr(scheme, "gender_eligibility", None)
    scheme_gender = _norm(raw_scheme)
    if scheme_gender is None or scheme_gender in {"all", "any", "open"}:
        return _pass_("Gender", weight, "Open to all genders", is_verified=is_ver)

    scheme_known = _GENDER_ALIASES.get(scheme_gender)
    if scheme_known is None:
        return _unknown(
            "Gender", weight,
            f"The scheme record states gender eligibility '{raw_scheme}', which is not "
            "a value this tool can confirm",
            "scheme.gender_eligibility", gate=True, is_verified=is_ver,
        )

    profile_gender = _norm(profile.gender)
    if profile_gender is None:
        return _unknown(
            "Gender", weight,
            f"Restricted to {raw_scheme} candidates — your gender is not stated",
            "gender", gate=True, is_verified=is_ver,
        )
    student_known = _GENDER_ALIASES.get(profile_gender)
    if student_known is None:
        return _unknown(
            "Gender", weight,
            f"'{profile.gender}' is not a gender this tool can confirm — check how it is "
            "recorded",
            "gender", gate=True, is_verified=is_ver,
        )
    if student_known == scheme_known:
        return _pass_(
            "Gender", weight, f"Matches the scheme's gender requirement ({raw_scheme})",
            is_verified=is_ver,
        )
    return _fail(
        "Gender", weight,
        f"Restricted to {raw_scheme} candidates — your profile does not match",
        is_verified=is_ver,
    )


_CRITERION_CHECKS: list[Callable[[StudentProfile, Any], CriterionAssessment]] = [
    _check_state,
    _check_category,
    _check_education,
    _check_income,
    _check_marks,
    _check_pwd,
    _check_gender,
]


def _criterion_score(criterion: CriterionAssessment) -> float:
    if criterion.status is EligibilityStatus.ELIGIBLE:
        return criterion.weight
    if criterion.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA:
        # Half weight: an unverified criterion must rank below a verified one
        # without being scored like a decided failure.
        return criterion.weight / 2.0
    return 0.0


def evaluate(profile: StudentProfile, opportunity: Any) -> EligibilityAssessment:
    """Assess one scholarship or pathway against the student profile.

    ``opportunity`` is duck-typed: any object exposing ``state``, ``category``,
    ``education_level``, ``min_marks_percent``, ``max_family_income``,
    ``pwd_only``, and ``gender_eligibility`` can be evaluated.

    Assessment rules:
    - If any criterion is ``NOT_ELIGIBLE``, the assessment is ``NOT_ELIGIBLE``.
    - Otherwise, if any *gate* criterion (state, category, education level,
      PWD-only, gender) is undecided, the assessment is
      ``INSUFFICIENT_VERIFIED_DATA`` (we cannot confirm the opportunity applies
      to this student).
    - Otherwise, if any non-gate criterion is undecided (e.g., income, marks),
      the assessment is ``POTENTIALLY_ELIGIBLE`` (they meet every gate, and can
      apply once the missing number is supplied).
    - Otherwise, every criterion is ``ELIGIBLE``: assessment is ``ELIGIBLE``.
    """
    criteria = [check(profile, opportunity) for check in _CRITERION_CHECKS]

    failed = [c for c in criteria if c.status is EligibilityStatus.NOT_ELIGIBLE]
    undecided = [
        c for c in criteria if c.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    ]

    if failed:
        status = EligibilityStatus.NOT_ELIGIBLE
    elif not undecided:
        status = EligibilityStatus.ELIGIBLE
    elif any(
        c.gate or any(m.startswith("scheme.") for m in c.missing_inputs)
        for c in undecided
    ):
        status = EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    else:
        status = EligibilityStatus.POTENTIALLY_ELIGIBLE

    missing_inputs: list[str] = []
    for criterion in criteria:
        for input_name in criterion.missing_inputs:
            if input_name not in missing_inputs:
                missing_inputs.append(input_name)

    total_weight = sum(criterion.weight for criterion in criteria)
    score = (
        round(sum(_criterion_score(c) for c in criteria) / total_weight * 100, 1)
        if total_weight > 0
        else 0.0
    )

    return EligibilityAssessment(
        status=status,
        score=score,
        title=getattr(opportunity, "title", "") or "",
        criteria=criteria,
        opportunity_id=getattr(opportunity, "id", None),
        missing_inputs=missing_inputs,
    )

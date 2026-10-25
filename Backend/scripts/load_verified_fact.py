#!/usr/bin/env python3
"""CLI loader for verified facts and education pathways.

Safety guarantees:
1. Dry-run by default: requires an explicit `--write` flag to persist changes.
2. Reads the official notice exclusively from a local file (`--notice-file`).
3. Computes SHA-256 fingerprint; does not store unvetted sensitive payloads.
4. Refuses allowlisted domains marked unconfirmed unless `--override-unconfirmed` is passed.
5. Prints only a non-sensitive summary (fingerprint prefix, IDs, status).
6. Atomically links the EducationPathway row and VerifiedFact in a single transaction.
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db import models
from app.services.evidence import (
    validate_official_url,
    is_official_domain_confirmed,
    fingerprint_content,
    record_verified_fact,
    create_pathway_with_verified_fact,
    _is_valid_admission_rules,
    _is_valid_admission_marks,
    _is_valid_pathway_requirements,
    CYCLE_INDEPENDENT,
)


def parse_args(args: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Load an official verified fact and education pathway."
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--create",
        action="store_true",
        help="Create a new pathway and record its initial verified fact",
    )
    mode_group.add_argument(
        "--add-fact",
        action="store_true",
        help="Add an additional verified fact to an existing pathway",
    )
    mode_group.add_argument(
        "--supersede",
        action="store_true",
        help="Supersede an existing verified fact for the pathway and cycle",
    )

    parser.add_argument(
        "--notice-file",
        required=True,
        type=str,
        help="Path to local file containing the official notice content",
    )
    parser.add_argument(
        "--url",
        required=True,
        type=str,
        help="Official notice URL (must be allowlisted)",
    )
    parser.add_argument(
        "--fact-key",
        choices=["admission.rules", "admission.marks", "admission.requirements"],
        default="admission.rules",
        type=str,
        help="Fact key to record (admission.rules, admission.marks, admission.requirements)",
    )
    parser.add_argument(
        "--from-level",
        default="Diploma",
        type=str,
        help="Starting education level (e.g. Diploma)",
    )
    parser.add_argument(
        "--to-level",
        default="Undergraduate",
        type=str,
        help="Destination education level (e.g. Undergraduate)",
    )
    parser.add_argument(
        "--authority",
        default="ACPC",
        type=str,
        help="Governing authority (e.g. ACPC)",
    )
    parser.add_argument(
        "--state",
        default="Gujarat",
        type=str,
        help="Jurisdiction state (e.g. Gujarat)",
    )
    parser.add_argument(
        "--academic-year",
        default="2026-2027",
        type=str,
        help="Effective academic year for fact (e.g. 2026-2027 or cycle_independent)",
    )
    parser.add_argument(
        "--pathway-cycle",
        type=str,
        default=None,
        help="Academic cycle for the pathway row (defaults to academic-year if not cycle_independent, else 2026-2027)",
    )
    parser.add_argument(
        "--publisher",
        default="Admission Committee for Professional Courses, Gujarat",
        type=str,
        help="Official publisher name",
    )
    parser.add_argument(
        "--requirements-file",
        type=str,
        default=None,
        help="JSON file containing structured pathway requirements/rules/marks",
    )
    parser.add_argument(
        "--payload-file",
        type=str,
        default=None,
        help="Alias for --requirements-file",
    )
    parser.add_argument(
        "--branch-mapping-file",
        type=str,
        default=None,
        help="JSON file containing eligible branch mappings",
    )
    parser.add_argument(
        "--pathway-id",
        type=int,
        default=None,
        help="Target pathway ID (optional, found by levels/authority/state if omitted)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        default=False,
        help="Explicitly commit changes to the database (default is dry-run)",
    )
    parser.add_argument(
        "--override-unconfirmed",
        action="store_true",
        default=False,
        help="Override confirmation check for allowlisted domains marked unconfirmed",
    )
    return parser.parse_args(args)


def main(cli_args: Optional[list[str]] = None) -> int:
    args = parse_args(cli_args)

    # 1. Read notice exclusively from file (raw bytes, PDF allowed)
    notice_path = Path(args.notice_file)
    if not notice_path.is_file():
        sys.stderr.write(f"Error: notice file '{args.notice_file}' does not exist or is not a file.\n")
        return 1

    try:
        raw_bytes = notice_path.read_bytes()
    except Exception as e:
        sys.stderr.write(f"Error reading notice file: {e}\n")
        return 1

    # 2. Validate URL against official allowlist
    try:
        canonical_url = validate_official_url(args.url)
    except ValueError as e:
        sys.stderr.write(f"Security error: {e}\n")
        return 2

    # 3. Check domain confirmation status
    if not is_official_domain_confirmed(canonical_url) and not args.override_unconfirmed:
        sys.stderr.write(
            f"Error: source domain for '{canonical_url}' is in the official allowlist "
            f"but marked unconfirmed. Use --override-unconfirmed to proceed.\n"
        )
        return 3

    # 4. Load payload
    payload_file = args.requirements_file or args.payload_file
    if payload_file:
        try:
            with open(payload_file, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except Exception as e:
            sys.stderr.write(f"Error reading payload file: {e}\n")
            return 4
    else:
        if args.fact_key == "admission.rules":
            payload = {
                "branch_mapping": "any",
                "requires_entrance_exam": True,
                "accepted_entrance_exams": ["DDCET"],
                "entry_semester": 3,
                "reserved_categories": ["SC", "ST", "SEBC", "EWS"],
            }
        elif args.fact_key == "admission.marks":
            payload = {
                "min_marks_percent_default": 45.0,
                "min_marks_percent_reserved": 40.0,
            }
        else:
            payload = {
                "min_marks_percent_by_category": {
                    "min_marks_percent_default": 45.0,
                    "SEBC": 40.0,
                    "SC": 40.0,
                    "ST": 40.0,
                    "EWS": 40.0,
                },
                "min_marks_percent_pwd": 40.0,
                "branch_mapping": "any",
                "domicile_required": True,
            }

    if args.branch_mapping_file:
        try:
            with open(args.branch_mapping_file, "r", encoding="utf-8") as f:
                branch_mapping = json.load(f)
        except Exception as e:
            sys.stderr.write(f"Error reading branch mapping file: {e}\n")
            return 4
        payload["branch_mapping"] = branch_mapping

    # Validate payload against fact_key spec
    if args.fact_key == "admission.rules":
        if not _is_valid_admission_rules(payload):
            sys.stderr.write("Validation error: rules payload is invalid.\n")
            return 4
    elif args.fact_key == "admission.marks":
        if not _is_valid_admission_marks(payload):
            sys.stderr.write("Validation error: marks payload is invalid.\n")
            return 4
    elif args.fact_key == "admission.requirements":
        if not _is_valid_pathway_requirements(payload):
            sys.stderr.write("Validation error: requirements payload is invalid.\n")
            return 4

    fingerprint = fingerprint_content(raw_bytes)
    fingerprint_prefix = fingerprint[:12]

    # Effective academic year for pathway row
    pathway_cycle = args.pathway_cycle or (
        args.academic_year if args.academic_year != CYCLE_INDEPENDENT else "2026-2027"
    )

    db_url = os.environ.get("DATABASE_URL", "sqlite:///:memory:")
    if db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+psycopg2://", 1)
    engine = create_engine(db_url)
    models.Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        def find_existing_pathway():
            if args.pathway_id:
                return db.query(models.EducationPathway).filter(models.EducationPathway.id == args.pathway_id).first()
            q = (
                db.query(models.EducationPathway)
                .filter(
                    models.EducationPathway.from_level == args.from_level,
                    models.EducationPathway.to_level == args.to_level,
                    models.EducationPathway.authority == args.authority,
                    models.EducationPathway.state == args.state,
                )
            )
            # Match exact cycle if available
            cand = q.filter(models.EducationPathway.effective_academic_year == pathway_cycle).first()
            if cand:
                return cand
            return q.first()

        # Handle --create
        if args.create:
            existing = (
                db.query(models.EducationPathway)
                .filter(
                    models.EducationPathway.from_level == args.from_level,
                    models.EducationPathway.to_level == args.to_level,
                    models.EducationPathway.authority == args.authority,
                    models.EducationPathway.state == args.state,
                    models.EducationPathway.effective_academic_year == pathway_cycle,
                )
                .first()
            )
            if existing is not None:
                sys.stderr.write(
                    f"Error: pathway already exists for cycle '{pathway_cycle}' (id: {existing.id}). "
                    f"Use --add-fact or --supersede.\n"
                )
                return 6

            if not args.write:
                summary = {
                    "mode": "dry-run",
                    "status": "validated_not_persisted",
                    "action": "create",
                    "fingerprint_prefix": fingerprint_prefix,
                    "authority": args.authority,
                    "state": args.state,
                    "academic_year": args.academic_year,
                    "pathway_cycle": pathway_cycle,
                    "from_level": args.from_level,
                    "to_level": args.to_level,
                    "fact_key": args.fact_key,
                    "pathway_id": None,
                    "fact_id": None,
                }
                print(json.dumps(summary, indent=2))
                return 0

            branch_mapping = payload.get("branch_mapping", "any")
            pathway, fact = create_pathway_with_verified_fact(
                db,
                from_level=args.from_level,
                to_level=args.to_level,
                branch_mapping=branch_mapping,
                authority=args.authority,
                state=args.state,
                requirements=payload,
                effective_academic_year=args.academic_year,
                pathway_academic_year=pathway_cycle,
                url=canonical_url,
                content=raw_bytes,
                fact_key=args.fact_key,
                authority_scope=[f"pathway.{args.fact_key}"],
                publisher=args.publisher,
                override_unconfirmed=args.override_unconfirmed,
            )

            summary = {
                "mode": "write",
                "status": "persisted",
                "action": "create",
                "fingerprint_prefix": fingerprint_prefix,
                "authority": pathway.authority,
                "state": pathway.state,
                "academic_year": fact.effective_academic_year,
                "pathway_cycle": pathway.effective_academic_year,
                "from_level": pathway.from_level,
                "to_level": pathway.to_level,
                "fact_key": fact.fact_key,
                "pathway_id": pathway.id,
                "fact_id": fact.id,
            }
            print(json.dumps(summary, indent=2))
            return 0

        # Handle --add-fact
        elif args.add_fact:
            pathway = find_existing_pathway()
            if pathway is None:
                sys.stderr.write("Error: pathway not found. Use --create first.\n")
                return 6

            existing_fact = (
                db.query(models.VerifiedFact)
                .filter(
                    models.VerifiedFact.subject_type == "pathway",
                    models.VerifiedFact.subject_id == pathway.id,
                    models.VerifiedFact.fact_key == args.fact_key,
                    models.VerifiedFact.effective_academic_year == args.academic_year,
                    models.VerifiedFact.verification_status == "current",
                )
                .first()
            )
            if existing_fact is not None:
                sys.stderr.write(
                    f"Error: current fact for fact_key '{args.fact_key}' and cycle '{args.academic_year}' "
                    f"already exists (id: {existing_fact.id}). Use --supersede to replace it.\n"
                )
                return 6

            if not args.write:
                summary = {
                    "mode": "dry-run",
                    "status": "add_fact_validated_not_persisted",
                    "action": "add_fact",
                    "fingerprint_prefix": fingerprint_prefix,
                    "authority": pathway.authority,
                    "state": pathway.state,
                    "academic_year": args.academic_year,
                    "pathway_cycle": pathway.effective_academic_year,
                    "from_level": pathway.from_level,
                    "to_level": pathway.to_level,
                    "fact_key": args.fact_key,
                    "pathway_id": pathway.id,
                    "fact_id": None,
                }
                print(json.dumps(summary, indent=2))
                return 0

            fact = record_verified_fact(
                db,
                subject_type="pathway",
                subject_id=pathway.id,
                fact_key=args.fact_key,
                value=payload,
                url=canonical_url,
                content=raw_bytes,
                authority_scope=[f"pathway.{args.fact_key}"],
                publisher=args.publisher,
                academic_year=args.academic_year,
            )

            summary = {
                "mode": "write",
                "status": "fact_added_persisted",
                "action": "add_fact",
                "fingerprint_prefix": fingerprint_prefix,
                "authority": pathway.authority,
                "state": pathway.state,
                "academic_year": fact.effective_academic_year,
                "pathway_cycle": pathway.effective_academic_year,
                "from_level": pathway.from_level,
                "to_level": pathway.to_level,
                "fact_key": fact.fact_key,
                "pathway_id": pathway.id,
                "fact_id": fact.id,
            }
            print(json.dumps(summary, indent=2))
            return 0

        # Handle --supersede
        elif args.supersede:
            pathway = find_existing_pathway()
            if pathway is None:
                sys.stderr.write("Error: pathway not found. Use --create first.\n")
                return 6

            existing_fact = (
                db.query(models.VerifiedFact)
                .filter(
                    models.VerifiedFact.subject_type == "pathway",
                    models.VerifiedFact.subject_id == pathway.id,
                    models.VerifiedFact.fact_key == args.fact_key,
                    models.VerifiedFact.effective_academic_year == args.academic_year,
                    models.VerifiedFact.verification_status == "current",
                )
                .first()
            )
            if existing_fact is None:
                sys.stderr.write(
                    f"Error: no existing current fact found for fact_key '{args.fact_key}' "
                    f"and cycle '{args.academic_year}' to supersede.\n"
                )
                return 6

            existing_source = (
                db.query(models.EvidenceSource)
                .filter(models.EvidenceSource.id == existing_fact.evidence_source_id)
                .first()
            )
            existing_fp_prefix = (
                existing_source.content_fingerprint[:12] if existing_source else None
            )

            if not args.write:
                summary = {
                    "mode": "dry-run",
                    "status": "supersede_validated_not_persisted",
                    "action": "supersede",
                    "fingerprint_prefix": fingerprint_prefix,
                    "authority": pathway.authority,
                    "state": pathway.state,
                    "academic_year": args.academic_year,
                    "pathway_cycle": pathway.effective_academic_year,
                    "from_level": pathway.from_level,
                    "to_level": pathway.to_level,
                    "fact_key": args.fact_key,
                    "pathway_id": pathway.id,
                    "supersedes_fact_id": existing_fact.id,
                    "supersedes_fingerprint_prefix": existing_fp_prefix,
                }
                print(json.dumps(summary, indent=2))
                return 0

            fact = record_verified_fact(
                db,
                subject_type="pathway",
                subject_id=pathway.id,
                fact_key=args.fact_key,
                value=payload,
                url=canonical_url,
                content=raw_bytes,
                authority_scope=[f"pathway.{args.fact_key}"],
                publisher=args.publisher,
                academic_year=args.academic_year,
            )

            summary = {
                "mode": "write",
                "status": "superseded_persisted",
                "action": "supersede",
                "fingerprint_prefix": fingerprint_prefix,
                "authority": pathway.authority,
                "state": pathway.state,
                "academic_year": fact.effective_academic_year,
                "pathway_cycle": pathway.effective_academic_year,
                "from_level": pathway.from_level,
                "to_level": pathway.to_level,
                "fact_key": fact.fact_key,
                "pathway_id": pathway.id,
                "fact_id": fact.id,
                "superseded_fact_id": existing_fact.id,
                "superseded_fingerprint_prefix": existing_fp_prefix,
            }
            print(json.dumps(summary, indent=2))
            return 0

    except Exception as e:
        db.rollback()
        sys.stderr.write(f"Persistence error: {e}\n")
        return 5
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

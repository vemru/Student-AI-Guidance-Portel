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

# Ensure backend app is importable
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db import models
from app.services.evidence import (
    validate_official_url,
    is_official_domain_confirmed,
    fingerprint_content,
    create_pathway_with_verified_fact,
    _is_valid_pathway_requirements,
)


def parse_args(args: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Load an official verified fact and education pathway."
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
        default="2024-2025",
        type=str,
        help="Effective academic year (e.g. 2024-2025)",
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
        help="JSON file containing structured pathway requirements",
    )
    parser.add_argument(
        "--branch-mapping-file",
        type=str,
        default=None,
        help="JSON file containing eligible branch mappings",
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

    # 1. Read notice exclusively from file
    notice_path = Path(args.notice_file)
    if not notice_path.is_file():
        sys.stderr.write(f"Error: notice file '{args.notice_file}' does not exist or is not a file.\n")
        return 1

    try:
        content = notice_path.read_text(encoding="utf-8")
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

    # 4. Load requirements and branch mapping
    if args.requirements_file:
        try:
            with open(args.requirements_file, "r", encoding="utf-8") as f:
                requirements = json.load(f)
        except Exception as e:
            sys.stderr.write(f"Error reading requirements file: {e}\n")
            return 4
    else:
        # Default official ACPC D2D requirements structure
        requirements = {
            "min_marks_percent_by_category": {
                "default": 45.0,
                "SEBC": 40.0,
                "SC": 40.0,
                "ST": 40.0,
                "EWS": 40.0,
            },
            "domicile_required": True,
        }

    if not _is_valid_pathway_requirements(requirements):
        sys.stderr.write("Validation error: requirements payload is invalid.\n")
        return 4

    if args.branch_mapping_file:
        try:
            with open(args.branch_mapping_file, "r", encoding="utf-8") as f:
                branch_mapping = json.load(f)
        except Exception as e:
            sys.stderr.write(f"Error reading branch mapping file: {e}\n")
            return 4
    else:
        # Default ACPC D2D lateral entry branch mapping
        branch_mapping = {
            "mechanical_engineering": ["mechanical_engineering", "automobile_engineering"],
            "computer_engineering": ["computer_engineering", "information_technology"],
            "electrical_engineering": ["electrical_engineering"],
            "civil_engineering": ["civil_engineering"],
        }

    fingerprint = fingerprint_content(content)
    fingerprint_prefix = fingerprint[:12]

    # 5. Database operations (dry-run vs write)
    db_url = os.environ.get("DATABASE_URL", "sqlite:///:memory:")
    engine = create_engine(db_url)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        if not args.write:
            # DRY-RUN: Do not persist changes
            summary = {
                "mode": "dry-run",
                "status": "validated_not_persisted",
                "fingerprint_prefix": fingerprint_prefix,
                "authority": args.authority,
                "state": args.state,
                "academic_year": args.academic_year,
                "from_level": args.from_level,
                "to_level": args.to_level,
                "pathway_id": None,
                "fact_id": None,
            }
            print(json.dumps(summary, indent=2))
            return 0

        # WRITE: Persist changes atomically
        pathway, fact = create_pathway_with_verified_fact(
            db,
            from_level=args.from_level,
            to_level=args.to_level,
            branch_mapping=branch_mapping,
            authority=args.authority,
            state=args.state,
            requirements=requirements,
            effective_academic_year=args.academic_year,
            url=canonical_url,
            content=content,
            authority_scope=[f"pathway.*"],
            publisher=args.publisher,
            override_unconfirmed=args.override_unconfirmed,
        )

        summary = {
            "mode": "write",
            "status": "persisted",
            "fingerprint_prefix": fingerprint_prefix,
            "authority": pathway.authority,
            "state": pathway.state,
            "academic_year": pathway.effective_academic_year,
            "from_level": pathway.from_level,
            "to_level": pathway.to_level,
            "pathway_id": pathway.id,
            "fact_id": fact.id,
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

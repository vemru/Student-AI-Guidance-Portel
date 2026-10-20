"""The migration is the artifact a deployed database actually runs.

`Base.metadata.create_all` (used by the test suite) and the ORM can hide
migration drift: the models declare `updated_at` with a server default, so a
migration column that lacks it only misbehaves on a real deployment. These
tests run the migration's own `upgrade()` against a throwaway SQLite database
and inspect what it created.
"""

import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect

from app.db import models

MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "a7c41d9e2b60_add_student_profile_tables.py"
)

TABLES = {
    "student_profiles": models.StudentProfile,
    "student_preferences": models.StudentPreferences,
}


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "add_student_profile_tables", MIGRATION_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_upgrade_creates_the_tables_with_updated_at_server_defaults():
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        migration = _load_migration()
        migration.op = Operations(MigrationContext.configure(connection))
        migration.upgrade()

        inspector = inspect(connection)
        for table, model in TABLES.items():
            columns = {c["name"]: c for c in inspector.get_columns(table)}
            assert columns, f"{table} was not created"
            assert columns["updated_at"]["default"] is not None, (
                f"{table}.updated_at has no server default in the migration; "
                "deployed rows would get NULL even though the model declares one"
            )
            assert model.updated_at.server_default is not None


def test_upgrade_is_additive_for_users_data():
    """Downgrade must drop only the two new tables, never touch users."""
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT NOT NULL)"
        )
        migration = _load_migration()
        migration.op = Operations(MigrationContext.configure(connection))
        migration.upgrade()
        assert inspect(connection).has_table("student_profiles")

        migration.downgrade()

        inspector = inspect(connection)
        assert not inspector.has_table("student_profiles")
        assert not inspector.has_table("student_preferences")
        assert inspector.has_table("users")

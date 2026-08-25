"""Import Base + all models so alembic and tests see every table."""

from app.db import models  # noqa: F401
from app.db.database import Base

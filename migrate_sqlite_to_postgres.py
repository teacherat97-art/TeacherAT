"""One-time migration of the bundled TeacherAT SQLite data to PostgreSQL.

Usage:
  set DATABASE_URL=postgresql://...   # Windows CMD
  python migrate_sqlite_to_postgres.py

The target database should be empty. Existing rows are not overwritten.
"""
from __future__ import annotations
import os
from pathlib import Path
from sqlalchemy import create_engine, select, text, update
from werkzeug.security import generate_password_hash
from models import db
import models  # noqa: F401 - registers all models in metadata

BASE_DIR = Path(__file__).resolve().parent
SOURCE_DB = BASE_DIR / "instance" / "teacherat.db"
raw_target = (os.getenv("DATABASE_URL") or "").strip()
admin_email = (os.getenv("ADMIN_EMAIL") or "teacherat97@gmail.com").strip().lower()
admin_password = os.getenv("ADMIN_PASSWORD") or ""
if not raw_target:
    raise SystemExit("DATABASE_URL is required.")
if len(admin_password) < 12:
    raise SystemExit("ADMIN_PASSWORD of at least 12 characters is required for a safe migration.")
if raw_target.startswith("postgres://"):
    target_url = "postgresql+psycopg://" + raw_target[len("postgres://"):]
elif raw_target.startswith("postgresql://"):
    target_url = "postgresql+psycopg://" + raw_target[len("postgresql://"):]
else:
    target_url = raw_target
if not target_url.startswith("postgresql"):
    raise SystemExit("The target DATABASE_URL must be PostgreSQL.")
if not SOURCE_DB.exists():
    raise SystemExit(f"Source SQLite database not found: {SOURCE_DB}")

source = create_engine(f"sqlite:///{SOURCE_DB.as_posix()}")
target = create_engine(target_url, pool_pre_ping=True)
metadata = db.metadata
metadata.create_all(target)

with source.connect() as src, target.begin() as dst:
    for table in metadata.sorted_tables:
        existing = dst.execute(select(table).limit(1)).first()
        if existing is not None:
            print(f"SKIP {table.name}: target table is not empty")
            continue
        rows = [dict(row) for row in src.execute(select(table)).mappings().all()]
        if rows:
            dst.execute(table.insert(), rows)
        print(f"{table.name}: {len(rows)} rows copied")

# Always replace the migrated administrator password with the production
# ADMIN_PASSWORD so an old/default SQLite password is never carried to production.
user_table = metadata.tables.get("user")
if user_table is None:
    raise SystemExit("User table metadata is missing.")
with target.begin() as conn:
    result = conn.execute(
        update(user_table)
        .where(user_table.c.email == admin_email)
        .values(
            password_hash=generate_password_hash(admin_password),
            role="admin",
            is_active_account=True,
        )
    )
    if result.rowcount != 1:
        raise SystemExit(f"Expected exactly one administrator row for {admin_email}; found {result.rowcount}.")

# Explicit integer IDs were copied, so align PostgreSQL sequences.
with target.begin() as conn:
    for table in metadata.sorted_tables:
        if "id" not in table.c:
            continue
        table_name = table.name.replace('"', '""')
        quoted = f'"{table_name}"'
        conn.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence(:table_name, 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {quoted}), 1), "
                f"COALESCE((SELECT MAX(id) FROM {quoted}), 0) > 0)"
            ),
            {"table_name": quoted},
        )
print("Migration complete.")

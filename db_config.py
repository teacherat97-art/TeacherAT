from __future__ import annotations
import os


def database_uri() -> str:
    raw = (os.getenv("DATABASE_URL") or "").strip()
    if raw:
        if raw.startswith("postgres://"):
            return "postgresql+psycopg://" + raw[len("postgres://"):]
        if raw.startswith("postgresql://"):
            return "postgresql+psycopg://" + raw[len("postgresql://"):]
        return raw

    if os.getenv("VERCEL"):
        raise RuntimeError(
            "DATABASE_URL is required on Vercel. Connect a PostgreSQL database in Vercel Storage/Marketplace."
        )
    return "sqlite:///teacherat.db"

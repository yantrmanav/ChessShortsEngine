"""Apply supabase/schema.sql to the configured Supabase Postgres database."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    load_dotenv(root / "dashboard" / ".env")
    load_dotenv(root / "worker" / ".env")

    pw = os.getenv("DATABASE_PASSWORD", "ChessShortsEngine")
    dsn = f"postgresql://postgres.rysijkvidzuzrdscgfql:{pw}@aws-1-ap-south-1.pooler.supabase.com:5432/postgres"

    sql_path = Path(__file__).resolve().parent / "schema.sql"
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_path.read_text(encoding="utf-8"))
            cur.execute(
                "alter table public.videos "
                "add column if not exists generation_time_sec real, "
                "add column if not exists video_duration_sec real, "
                "add column if not exists video_url text, "
                "add column if not exists upload_requested boolean not null default false;"
            )
            cur.execute(
                "select tablename from pg_tables where schemaname = 'public' order by tablename;"
            )
            tables = [r[0] for r in cur.fetchall()]
            print("Supabase tables ready:", tables)


if __name__ == "__main__":
    main()

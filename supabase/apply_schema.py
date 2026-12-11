"""Apply supabase/schema.sql and column migrations to Supabase Postgres."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv


MIGRATIONS = [
    "alter table public.videos add column if not exists pgn_hash text;",
    "alter table public.videos add column if not exists pgn_text text;",
    "alter table public.videos add column if not exists eco_code text not null default '';",
    "alter table public.videos add column if not exists video_genre text not null default 'CHAOS_BLUNDER';",
    "alter table public.videos add column if not exists b2_key text;",
    "alter table public.videos add column if not exists b2_size_bytes bigint not null default 0;",
    "alter table public.videos add column if not exists storage_provider text not null default 'b2';",
    "alter table public.videos add column if not exists excitement_score integer not null default 0;",
    "alter table public.videos add column if not exists engagement_rate real not null default 0;",
    "alter table public.videos add column if not exists last_metrics_sync timestamptz;",
    "alter table public.videos add column if not exists scheduled_for timestamptz;",
    "alter table public.videos add column if not exists generation_time_sec real;",
    "alter table public.videos add column if not exists video_duration_sec real;",
    "alter table public.videos add column if not exists video_url text;",
    "alter table public.videos add column if not exists upload_requested boolean not null default false;",
    "alter table public.videos add column if not exists facebook_video_id text;",
]


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    load_dotenv(root / "dashboard" / ".env")
    load_dotenv(root / "worker" / ".env")

    pw = os.getenv("DATABASE_PASSWORD", "ChessShortsEngine")
    dsn = f"postgresql://postgres.rysijkvidzuzrdscgfql:{pw}@aws-1-ap-south-1.pooler.supabase.com:5432/postgres"

    sql_path = Path(__file__).resolve().parent / "schema.sql"
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            for stmt in MIGRATIONS:
                try:
                    cur.execute(stmt)
                except Exception:
                    pass
            cur.execute(sql_path.read_text(encoding="utf-8"))
            cur.execute(
                "select tablename from pg_tables where schemaname = 'public' order by tablename;"
            )
            tables = [r[0] for r in cur.fetchall()]
            print("Supabase tables ready:", tables)


if __name__ == "__main__":
    main()

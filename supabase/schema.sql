-- Supabase Schema for ChessShortsEngine
-- Run this in your Supabase SQL Editor

create table if not exists public.videos (
  id uuid primary key default gen_random_uuid(),
  game_id text unique not null,
  platform text not null, -- 'lichess', 'chesscom', 'lichess_gm', 'local'
  opening_name text not null default 'Chess Game',
  theme text not null default 'Midnight Indigo',
  title text not null,
  description text not null default '',
  tags jsonb not null default '[]'::jsonb,
  instagram_caption text not null default '',
  suggested_audio_mood text not null default 'High-Tempo Phonk',
  roast_popup text not null default '',
  engagement_question text not null default '',
  user_won boolean,
  status text not null default 'Rendered', -- 'Queued', 'Rendered', 'Private/Draft', 'Published', 'Failed'
  youtube_video_id text,
  instagram_media_id text,
  video_url text,
  upload_requested boolean not null default false,
  views bigint not null default 0,
  likes bigint not null default 0,
  shares bigint not null default 0,
  comments bigint not null default 0,
  generation_time_sec real,
  video_duration_sec real,
  title_refreshed boolean not null default false,
  published_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.settings (
  id integer primary key default 1,
  max_uploads_per_day integer not null default 3,
  min_eval_swing_to_render integer not null default 150,
  enable_voiceover boolean not null default true,
  enable_gm_fallback boolean not null default true,
  backlog_requested boolean not null default false,
  backlog_limit integer not null default 100,
  updated_at timestamptz not null default now()
);

insert into public.settings (id, max_uploads_per_day, min_eval_swing_to_render, enable_voiceover, enable_gm_fallback, backlog_requested, backlog_limit)
values (1, 3, 150, true, true, false, 100)
on conflict (id) do nothing;

create table if not exists public.analytics_logs (
  id uuid primary key default gen_random_uuid(),
  video_id uuid references public.videos(id) on delete cascade,
  views bigint not null default 0,
  likes bigint not null default 0,
  shares bigint not null default 0,
  comments bigint not null default 0,
  recorded_at timestamptz not null default now()
);

create table if not exists public.title_refreshes (
  id uuid primary key default gen_random_uuid(),
  video_id uuid references public.videos(id) on delete cascade,
  youtube_video_id text not null,
  old_title text not null,
  new_title text not null,
  views_at_refresh bigint not null default 0,
  created_at timestamptz not null default now()
);

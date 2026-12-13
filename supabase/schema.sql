-- Supabase Schema for ChessShortsEngine v3 (B2 Private Storage, 4000+ Archive Queue, Auto-Scheduler & Analytics)

create table if not exists public.videos (
  id uuid primary key default gen_random_uuid(),
  game_id text unique not null,
  pgn_hash text,
  pgn_text text,
  platform text not null default 'lichess',
  opening_name text not null default 'Chess Game',
  eco_code text not null default '',
  video_genre text not null default 'CHAOS_BLUNDER',
  theme text not null default 'Midnight Indigo',
  title text not null default 'Chess Short #Shorts',
  description text not null default '',
  tags jsonb not null default '[]'::jsonb,
  instagram_caption text not null default '',
  suggested_audio_mood text not null default 'High-Tempo Phonk',
  roast_popup text not null default '',
  engagement_question text not null default '',
  user_won boolean,
  excitement_score integer not null default 0,
  status text not null default 'queued', -- 'queued', 'rendering', 'ready', 'scheduled', 'published', 'failed'
  youtube_video_id text,
  instagram_media_id text,
  facebook_video_id text,
  video_url text,
  b2_key text,
  b2_size_bytes bigint not null default 0,
  storage_provider text not null default 'b2',
  upload_requested boolean not null default false,
  scheduled_for timestamptz,
  views bigint not null default 0,
  likes bigint not null default 0,
  shares bigint not null default 0,
  comments bigint not null default 0,
  engagement_rate real not null default 0,
  generation_time_sec real,
  video_duration_sec real,
  title_refreshed boolean not null default false,
  last_metrics_sync timestamptz,
  published_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_videos_status on public.videos(status);
create index if not exists idx_videos_pgn_hash on public.videos(pgn_hash);
create index if not exists idx_videos_genre on public.videos(video_genre);

create table if not exists public.settings (
  id integer primary key default 1,
  max_uploads_per_day integer not null default 5,
  min_eval_swing_to_render integer not null default 150,
  enable_voiceover boolean not null default true,
  enable_gm_fallback boolean not null default true,
  backlog_requested boolean not null default false,
  backlog_limit integer not null default 100,
  updated_at timestamptz not null default now()
);

insert into public.settings (id, max_uploads_per_day, min_eval_swing_to_render, enable_voiceover, enable_gm_fallback, backlog_requested, backlog_limit)
values (1, 5, 150, true, true, false, 100)
on conflict (id) do nothing;

create table if not exists public.automation_settings (
  id integer primary key default 1,
  master_autopilot_enabled boolean not null default true,
  min_daily_uploads integer not null default 4,
  max_daily_uploads integer not null default 4,
  active_window_start text not null default '08:30',
  active_window_end text not null default '22:15',
  timezone text not null default 'Asia/Kolkata',
  youtube_auto_publish boolean not null default true,
  instagram_auto_publish boolean not null default true,
  rendering_paused boolean not null default false,
  render_batch_size integer not null default 15,
  last_worker_heartbeat timestamptz,
  last_worker_status text not null default 'idle',
  updated_at timestamptz not null default now()
);

insert into public.automation_settings (id)
values (1)
on conflict (id) do nothing;

create table if not exists public.daily_schedule (
  id uuid primary key default gen_random_uuid(),
  schedule_date date not null,
  slot_index integer not null,
  scheduled_for timestamptz not null,
  video_id uuid references public.videos(id) on delete set null,
  status text not null default 'scheduled', -- 'scheduled', 'published', 'skipped'
  published_at timestamptz,
  created_at timestamptz not null default now(),
  unique (schedule_date, slot_index)
);

create table if not exists public.video_metrics_history (
  id uuid primary key default gen_random_uuid(),
  video_id uuid references public.videos(id) on delete cascade,
  views bigint not null default 0,
  likes bigint not null default 0,
  comments bigint not null default 0,
  shares bigint not null default 0,
  engagement_rate real not null default 0,
  recorded_at timestamptz not null default now()
);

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

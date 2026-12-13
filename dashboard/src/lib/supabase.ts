import { createClient, SupabaseClient } from "@supabase/supabase-js";

export interface VideoRecord {
  id: string;
  game_id: string;
  platform: string;
  opening_name: string;
  eco_code?: string;
  video_genre?: string;
  theme: "Midnight Indigo" | "Emerald Obsidian" | string;
  title: string;
  description: string;
  tags: string[];
  instagram_caption: string;
  suggested_audio_mood: string;
  roast_popup: string;
  engagement_question: string;
  user_won: boolean | null;
  excitement_score?: number;
  status: string;
  youtube_video_id: string | null;
  instagram_media_id: string | null;
  facebook_video_id?: string | null;
  published_at?: string | null;
  video_url?: string | null;
  b2_key?: string | null;
  b2_size_bytes?: number | null;
  storage_provider?: string | null;
  upload_requested?: boolean;
  views: number;
  likes: number;
  shares: number;
  comments: number;
  engagement_rate?: number;
  generation_time_sec?: number | null;
  video_duration_sec?: number | null;
  title_refreshed: boolean;
  created_at: string;
}

export interface AutomationSettings {
  id: number;
  master_autopilot_enabled: boolean;
  min_daily_uploads: number;
  max_daily_uploads: number;
  active_window_start: string;
  active_window_end: string;
  timezone: string;
  youtube_auto_publish: boolean;
  instagram_auto_publish: boolean;
  rendering_paused: boolean;
  render_batch_size: number;
  last_worker_heartbeat: string | null;
  last_worker_status: string;
}

export interface ScheduleSlot {
  id: string;
  schedule_date: string;
  slot_index: number;
  scheduled_for: string;
  video_id: string | null;
  status: string;
  published_at: string | null;
  video?: {
    id: string;
    game_id: string;
    title: string;
    video_genre?: string;
    theme?: string;
    status: string;
    opening_name?: string;
  } | null;
}

export interface EngineSettings {
  id: number;
  max_uploads_per_day: number;
  min_eval_swing_to_render: number;
  enable_voiceover: boolean;
  enable_gm_fallback: boolean;
  backlog_requested: boolean;
  backlog_limit: number;
}

const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "";

export const isSupabaseConfigured = Boolean(supabaseUrl && supabaseAnonKey);

export const supabase: SupabaseClient | null = isSupabaseConfigured
  ? createClient(supabaseUrl, supabaseAnonKey)
  : null;

export const DEMO_VIDEOS: VideoRecord[] = [
  {
    id: "demo-1",
    game_id: "lichess_9xK2mP",
    platform: "lichess",
    opening_name: "Italian Game",
    theme: "Midnight Indigo",
    title: "Spot the move 7 checkmate! #Shorts",
    description: "Wild Italian Game trap!\n#chess #chessedits #checkmate #chesspuzzle #blitzchess #shorts",
    tags: ["chess", "chess shorts", "checkmate", "italian game", "chess puzzle"],
    instagram_caption: "Spot the move 7 checkmate!\nOpening: Italian Game • 3+0 Blitz\n\n#chess #chessreels #checkmate #chesspuzzle #chesstactics #blitzchess #chessmemes #chesslife",
    suggested_audio_mood: "High-Tempo Phonk",
    roast_popup: "BRO HUNG EVERYTHING",
    engagement_question: "Would you have found Nf3# under 10 seconds?",
    user_won: true,
    status: "Published",
    youtube_video_id: "yt_demo_1",
    instagram_media_id: "ig_demo_1",
    views: 14820,
    likes: 1120,
    shares: 215,
    comments: 84,
    title_refreshed: false,
    created_at: new Date().toISOString(),
  },
  {
    id: "demo-2",
    game_id: "chesscom_77ab12",
    platform: "chesscom",
    opening_name: "Sicilian Defense",
    theme: "Emerald Obsidian",
    title: "My brain disconnected on move 14 #Shorts",
    description: "Pure chaos in the Sicilian Defense!\n#chess #chessedits #checkmate #chesspuzzle #blitzchess #shorts",
    tags: ["chess", "sicilian defense", "chess blunder", "chess memes", "shorts"],
    instagram_caption: "My brain disconnected on move 14\nOpening: Sicilian Defense • 3+0 Blitz\n\n#chess #chessreels #checkmate #chesspuzzle #chesstactics #blitzchess #chessmemes #chesslife",
    suggested_audio_mood: "Tense Cinematic",
    roast_popup: "MY BRAIN DISCONNECTED",
    engagement_question: "Is the knight sacrifice ever sound here?",
    user_won: false,
    status: "Private/Draft",
    youtube_video_id: "yt_demo_2",
    instagram_media_id: null,
    views: 6410,
    likes: 430,
    shares: 72,
    comments: 41,
    title_refreshed: true,
    created_at: new Date(Date.now() - 86400000).toISOString(),
  },
  {
    id: "demo-3",
    game_id: "lichess_gm_5512",
    platform: "lichess_gm",
    opening_name: "Queen's Gambit",
    theme: "Midnight Indigo",
    title: "Insane GM queen sacrifice! #Shorts",
    description: "Wait for the final deflection in this Queen's Gambit!\n#chess #chessedits #checkmate #chesspuzzle #blitzchess #shorts",
    tags: ["chess", "queens gambit", "queen sacrifice", "chess tactics", "shorts"],
    instagram_caption: "Insane GM queen sacrifice!\nOpening: Queen's Gambit • 1+0 Bullet\n\n#chess #chessreels #checkmate #chesspuzzle #chesstactics #blitzchess #chessmemes #chesslife",
    suggested_audio_mood: "High-Tempo Phonk",
    roast_popup: "PURE TACTICAL CHAOS",
    engagement_question: "Did White miss the only defense on move 19?",
    user_won: true,
    status: "Rendered",
    youtube_video_id: null,
    instagram_media_id: null,
    views: 9230,
    likes: 710,
    shares: 134,
    comments: 53,
    title_refreshed: false,
    created_at: new Date(Date.now() - 2 * 86400000).toISOString(),
  },
];

export const DEMO_SETTINGS: EngineSettings = {
  id: 1,
  max_uploads_per_day: 3,
  min_eval_swing_to_render: 150,
  enable_voiceover: true,
  enable_gm_fallback: true,
  backlog_requested: false,
  backlog_limit: 100,
};

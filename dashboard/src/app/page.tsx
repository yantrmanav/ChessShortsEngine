"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  BarChart3,
  CalendarClock,
  Check,
  Clock,
  Copy,
  Edit3,
  Film,
  Flame,
  HardDrive,
  Lightbulb,
  PauseCircle,
  Play,
  PlayCircle,
  Plus,
  RefreshCw,
  Search,
  Send,
  Settings2,
  Sparkles,
  Trash2,
  TrendingUp,
  UploadCloud,
  Wand2,
  X,
  Zap,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AutomationSettings,
  DEMO_SETTINGS,
  DEMO_VIDEOS,
  EngineSettings,
  ScheduleSlot,
  supabase,
  VideoRecord,
} from "@/lib/supabase";

type Tab = "overview" | "library" | "lab" | "controls";

const DEFAULT_AUTOMATION: AutomationSettings = {
  id: 1,
  master_autopilot_enabled: true,
  min_daily_uploads: 4,
  max_daily_uploads: 4,
  active_window_start: "08:30",
  active_window_end: "22:15",
  timezone: "Asia/Kolkata",
  youtube_auto_publish: true,
  instagram_auto_publish: true,
  rendering_paused: false,
  render_batch_size: 15,
  last_worker_heartbeat: null,
  last_worker_status: "idle",
};

export default function DashboardPage() {
  const [tab, setTab] = useState<Tab>("overview");
  const [videos, setVideos] = useState<VideoRecord[]>(DEMO_VIDEOS);
  const [settings, setSettings] = useState<EngineSettings>(DEMO_SETTINGS);
  const [automation, setAutomation] = useState<AutomationSettings>(DEFAULT_AUTOMATION);
  const [schedule, setSchedule] = useState<ScheduleSlot[]>([]);
  const [b2Bytes, setB2Bytes] = useState<number>(0);

  const [dbConnected, setDbConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [savingSettings, setSavingSettings] = useState(false);
  const [triggeringWorker, setTriggeringWorker] = useState(false);
  const [pruningB2, setPruningB2] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [genreFilter, setGenreFilter] = useState<string>("ALL");
  const [themeFilter, setThemeFilter] = useState<string>("ALL");
  const [editingVideo, setEditingVideo] = useState<VideoRecord | null>(null);
  const [previewVideo, setPreviewVideo] = useState<VideoRecord | null>(null);
  const [previewSignedUrl, setPreviewSignedUrl] = useState<string | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);

  const [pushingId, setPushingId] = useState<string | null>(null);
  const [regenId, setRegenId] = useState<string | null>(null);
  const [refreshingMetricId, setRefreshingMetricId] = useState<string | null>(null);
  const [toast, setToast] = useState<{ text: string; isError?: boolean } | null>(null);
  const [creatingOpen, setCreatingOpen] = useState(false);
  const [newGameForm, setNewGameForm] = useState({
    game_id: "",
    opening_name: "Italian Game",
    title: "",
    status: "queued",
  });

  const showToast = useCallback((text: string, isError = false) => {
    setToast({ text, isError });
    setTimeout(() => setToast(null), 5000);
  }, []);

  const refreshData = useCallback(async () => {
    setLoading(true);
    try {
      const [vRes, sRes, aRes] = await Promise.all([
        fetch("/api/videos", { cache: "no-store" }),
        fetch("/api/settings", { cache: "no-store" }),
        fetch("/api/automation", { cache: "no-store" }),
      ]);
      const [vJson, sJson, aJson] = await Promise.all([vRes.json(), sRes.json(), aRes.json()]);
      if (Array.isArray(vJson.videos)) setVideos(vJson.videos);
      if (sJson.settings) setSettings(sJson.settings);
      if (aJson.automation) setAutomation(aJson.automation);
      if (Array.isArray(aJson.schedule)) setSchedule(aJson.schedule);
      if (typeof aJson.b2_bytes === "number") setB2Bytes(aJson.b2_bytes);
      setDbConnected(Boolean(vJson.configured));
    } catch {
      // keep existing state
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshData();
  }, [refreshData]);

  // Real-time Supabase channel subscription when anon key is configured
  useEffect(() => {
    if (!supabase) return;
    const channel = supabase
      .channel("chess-studio-live")
      .on("postgres_changes", { event: "*", schema: "public", table: "videos" }, () => refreshData())
      .on("postgres_changes", { event: "*", schema: "public", table: "daily_schedule" }, () => refreshData())
      .on("postgres_changes", { event: "*", schema: "public", table: "automation_settings" }, () => refreshData())
      .subscribe();
    return () => {
      supabase?.removeChannel(channel);
    };
  }, [refreshData]);

  const pipelineCounts = useMemo(() => {
    const norm = (s: string) => s.toLowerCase();
    return {
      indexed: videos.length,
      queued: videos.filter((v) => norm(v.status) === "queued").length,
      rendering: videos.filter((v) => norm(v.status) === "rendering").length,
      ready: videos.filter((v) => ["ready", "rendered"].includes(norm(v.status))).length,
      draft: videos.filter((v) => norm(v.status) === "private/draft").length,
      published: videos.filter((v) => norm(v.status) === "published").length,
    };
  }, [videos]);

  useEffect(() => {
    if (pipelineCounts.rendering === 0 && pipelineCounts.queued === 0) return;
    const id = setInterval(() => refreshData(), 10000);
    return () => clearInterval(id);
  }, [pipelineCounts.rendering, pipelineCounts.queued, refreshData]);

  const totals = useMemo(() => {
    const views = videos.reduce((acc, v) => acc + (v.views || 0), 0);
    const likes = videos.reduce((acc, v) => acc + (v.likes || 0), 0);
    const shares = videos.reduce((acc, v) => acc + (v.shares || 0), 0);
    const comments = videos.reduce((acc, v) => acc + (v.comments || 0), 0);
    const engagementRate =
      views > 0 ? (((likes + shares + comments) / views) * 100).toFixed(1) : "0.0";
    const timed = videos.filter((v) => typeof v.generation_time_sec === "number" && (v.generation_time_sec || 0) > 0);
    const avgGenSec = timed.length
      ? (timed.reduce((a, v) => a + (v.generation_time_sec || 0), 0) / timed.length).toFixed(1)
      : "—";
    return { views, likes, shares, comments, engagementRate, avgGenSec };
  }, [videos]);

  const genreStats = useMemo(() => {
    const map: Record<string, { genre: string; count: number; views: number; engSum: number }> = {};
    for (const v of videos) {
      const g = v.video_genre || "CHAOS_BLUNDER";
      if (!map[g]) map[g] = { genre: g, count: 0, views: 0, engSum: 0 };
      map[g].count += 1;
      map[g].views += v.views || 0;
      map[g].engSum += Number(v.engagement_rate || 0);
    }
    return Object.values(map)
      .map((item) => ({
        genre: item.genre,
        shortName: item.genre.replace(/_/g, " "),
        count: item.count,
        avgViews: Math.round(item.views / Math.max(1, item.count)),
        avgEng: Number(((item.engSum / Math.max(1, item.count)) * 100).toFixed(1)),
      }))
      .sort((a, b) => b.avgViews - a.avgViews);
  }, [videos]);

  const topGenre = genreStats[0]?.shortName || "CHAOS BLUNDER";
  const uniqueGenres = useMemo(
    () => Array.from(new Set(videos.map((v) => v.video_genre || "CHAOS_BLUNDER"))),
    [videos]
  );

  const filteredVideos = useMemo(() => {
    return videos.filter((v) => {
      const st = v.status.toLowerCase();
      const matchesStatus = statusFilter === "ALL" || st === statusFilter.toLowerCase();
      const matchesGenre = genreFilter === "ALL" || (v.video_genre || "CHAOS_BLUNDER") === genreFilter;
      const matchesTheme = themeFilter === "ALL" || v.theme === themeFilter;
      const q = searchQuery.trim().toLowerCase();
      const matchesQuery =
        !q ||
        v.title.toLowerCase().includes(q) ||
        v.opening_name.toLowerCase().includes(q) ||
        v.game_id.toLowerCase().includes(q);
      return matchesStatus && matchesGenre && matchesTheme && matchesQuery;
    });
  }, [videos, statusFilter, genreFilter, themeFilter, searchQuery]);

  const trendChartData = useMemo(() => {
    return [...videos]
      .slice(0, 12)
      .reverse()
      .map((v, idx) => ({
        name: v.game_id.slice(-6) || `#${idx + 1}`,
        views: v.views || 0,
      }));
  }, [videos]);

  const b2GbUsed = (b2Bytes / 1024 ** 3).toFixed(2);
  const b2Pct = Math.min(100, Math.round((b2Bytes / (10 * 1024 ** 3)) * 100));

  const nextSlotCountdown = useMemo(() => {
    const upcoming = schedule.find((s) => s.status === "scheduled" && new Date(s.scheduled_for) > new Date());
    if (!upcoming) return "No pending slots today";
    const diffMs = new Date(upcoming.scheduled_for).getTime() - Date.now();
    const mins = Math.max(1, Math.round(diffMs / 60000));
    const hrs = Math.floor(mins / 60);
    return hrs > 0 ? `Next slot in ${hrs}h ${mins % 60}m` : `Next slot in ${mins}m`;
  }, [schedule]);

  const handleWatchVideo = async (v: VideoRecord) => {
    setPreviewVideo(v);
    setPreviewSignedUrl(null);
    setLoadingPreview(true);
    try {
      const res = await fetch(`/api/video-url?id=${encodeURIComponent(v.id)}`);
      const json = await res.json();
      if (res.ok && json.url) {
        setPreviewSignedUrl(json.url);
      } else {
        showToast(json.error || "Could not load video stream", true);
      }
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleToggleAutomation = async (patch: Partial<AutomationSettings>) => {
    const next = { ...automation, ...patch };
    setAutomation(next);
    const res = await fetch("/api/automation", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(next),
    });
    if (res.ok) {
      showToast("Autopilot settings updated");
    } else {
      showToast("Failed to update autopilot settings", true);
    }
  };

  const handleTriggerWorker = async () => {
    setTriggeringWorker(true);
    try {
      const res = await fetch("/api/worker/trigger", { method: "POST" });
      const json = await res.json();
      if (res.ok) {
        showToast("GitHub Actions worker triggered! Rendering batch now.");
      } else {
        showToast(json.error || "Failed to trigger worker", true);
      }
    } finally {
      setTriggeringWorker(false);
    }
  };

  const handlePruneB2 = async () => {
    const all3Older30h = videos.filter(
      (v) =>
        v.b2_key &&
        v.youtube_video_id &&
        v.instagram_media_id &&
        v.facebook_video_id &&
        v.published_at &&
        Date.now() - new Date(v.published_at).getTime() >= 30 * 3600 * 1000
    ).length;
    const msg =
      all3Older30h > 0
        ? `Delete ${all3Older30h} B2 file(s) already published to ALL 3 platforms (YT+IG+FB) for >=30 hours?`
        : "No B2 files have been published on all 3 platforms (YT+IG+FB) for >=30h yet. Check individual YT/IG/FB badges in Video Library or use Free B2 on specific rows.";
    if (all3Older30h === 0) {
      showToast(msg, false);
      return;
    }
    if (!confirm(msg)) return;
    setPruningB2(true);
    try {
      const res = await fetch("/api/b2/prune", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "all3_30h" }),
      });
      const json = await res.json();
      if (res.ok) {
        showToast(
          `Pruned ${json.pruned} B2 video(s) (YT+IG+FB >=30h). Kept ${json.skipped_not_all3 || 0} missing a platform & ${json.skipped_under_30h || 0} under 30h.`
        );
        await refreshData();
      } else {
        showToast(json.error || "B2 prune failed", true);
      }
    } finally {
      setPruningB2(false);
    }
  };

  const handleFreeB2File = async (v: VideoRecord) => {
    if (!confirm(`Delete "${v.title}" from Backblaze B2 storage (keeps Supabase record & stats)?`)) return;
    const res = await fetch("/api/b2/prune", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "free_b2_file", videoId: v.id }),
    });
    const json = await res.json();
    if (res.ok) {
      showToast(`Freed B2 file for ${v.game_id}.`);
      await refreshData();
    } else {
      showToast(json.error || "Free B2 failed", true);
    }
  };

  const handleToggleRenderPause = async () => {
    const nextPaused = !automation.rendering_paused;
    await handleToggleAutomation({ rendering_paused: nextPaused });
    showToast(
      nextPaused
        ? "Rendering PAUSED. In-flight renders will finish safely; scheduled YT/IG/FB uploads continue."
        : "Rendering RESUMED! Queued games will continue rendering from where they left off."
    );
  };

  const handlePushToSocials = async (v: VideoRecord) => {
    setPushingId(v.id);
    try {
      const res = await fetch(`/api/videos/${v.id}/publish`, { method: "POST" });
      const json = await res.json();
      if (res.ok) {
        showToast(
          json.ig_draft_created
            ? `Pushed "${v.title}" to Instagram & queued for YouTube!`
            : `Queued for YouTube. IG note: ${json.ig_error || "queued for worker"}`,
          Boolean(json.ig_error && !json.ig_draft_created)
        );
        await refreshData();
      } else {
        showToast(json.error || "Push failed", true);
      }
    } finally {
      setPushingId(null);
    }
  };

  const handleRegenerateMetadata = async (v: VideoRecord) => {
    setRegenId(v.id);
    try {
      const res = await fetch(`/api/videos/${v.id}/regenerate`, { method: "POST" });
      if (res.ok) {
        showToast(`Regenerated fresh Groq metadata for ${v.game_id}`);
        await refreshData();
      }
    } finally {
      setRegenId(null);
    }
  };

  const handleRefreshMetrics = async (v: VideoRecord) => {
    setRefreshingMetricId(v.id);
    try {
      const res = await fetch(`/api/videos/${v.id}/metrics`, { method: "POST" });
      const json = await res.json();
      showToast(json.note || "Metrics synced.", !res.ok);
      if (res.ok) await refreshData();
    } finally {
      setRefreshingMetricId(null);
    }
  };

  const handleCopy = async (v: VideoRecord) => {
    const text = `${v.instagram_caption}\n\nTags: ${(v.tags || []).join(", ")}`;
    await navigator.clipboard.writeText(text);
    setCopiedId(v.id);
    setTimeout(() => setCopiedId(null), 1800);
  };

  const handleSaveSettings = async (triggerBacklog = false) => {
    setSavingSettings(true);
    const updated = { ...settings, backlog_requested: triggerBacklog || settings.backlog_requested };
    setSettings(updated);
    try {
      await fetch("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(updated),
      });
      await fetch("/api/automation", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(automation),
      });
      if (triggerBacklog) {
        const trigRes = await fetch("/api/worker/trigger", { method: "POST" });
        if (trigRes.ok) {
          showToast("4,000+ Archive Backfill queued & GitHub Actions worker started!");
        } else {
          showToast("Backfill queued in Supabase (will run on next 7-min tick).");
        }
      } else {
        showToast("Settings saved.");
      }
    } finally {
      setSavingSettings(false);
    }
  };

  const handleCreateVideo = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await fetch("/api/videos", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(newGameForm),
    });
    if (res.ok) {
      setCreatingOpen(false);
      setNewGameForm({ game_id: "", opening_name: "Italian Game", title: "", status: "queued" });
      await refreshData();
    }
  };

  const handleUpdateVideo = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingVideo) return;
    const res = await fetch(`/api/videos/${editingVideo.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: editingVideo.title,
        description: editingVideo.description,
        instagram_caption: editingVideo.instagram_caption,
        status: editingVideo.status,
        views: Number(editingVideo.views || 0),
        likes: Number(editingVideo.likes || 0),
        comments: Number(editingVideo.comments || 0),
        shares: Number(editingVideo.shares || 0),
      }),
    });
    if (res.ok) {
      setEditingVideo(null);
      await refreshData();
    }
  };

  const handleDeleteVideo = async (v: VideoRecord) => {
    if (!confirm(`Delete "${v.title}" from Supabase & B2?`)) return;
    const res = await fetch(`/api/videos/${v.id}`, { method: "DELETE" });
    if (res.ok) {
      setVideos((prev) => prev.filter((item) => item.id !== v.id));
      showToast("Deleted video and freed storage.");
    }
  };

  const handleSwapSlotVideo = async (slot: ScheduleSlot) => {
    const readyList = videos.filter((v) => ["ready", "rendered"].includes(v.status.toLowerCase()) && v.id !== slot.video_id);
    if (readyList.length === 0) {
      showToast("No other ready videos available to swap.", true);
      return;
    }
    const nextVid = readyList[0];
    const res = await fetch(`/api/schedule/${slot.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ video_id: nextVid.id }),
    });
    if (res.ok) {
      showToast(`Swapped slot #${slot.slot_index} to "${nextVid.title}"`);
      await refreshData();
    }
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
      {/* Top Command Bar */}
      <header className="glass-panel mb-5 rounded-3xl p-5">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          <div className="flex items-center gap-4">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-amber-400/25 to-indigo-500/25 text-amber-300 ring-1 ring-white/15">
              <Flame className="h-6 w-6" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-xl font-bold tracking-tight text-white sm:text-2xl">
                  ChessShortsEngine Studio
                </h1>
                <span className="inline-flex items-center gap-1 rounded-full bg-white/5 px-2.5 py-0.5 text-[11px] font-medium text-slate-300 ring-1 ring-white/10">
                  <Sparkles className="h-3 w-3 text-amber-400" /> @moon.struckboy
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300 ring-1 ring-emerald-500/20">
                  {dbConnected ? "Live Sync" : "Demo"}
                </span>
              </div>
              <p className="mt-0.5 text-xs text-slate-400">
                Worker: <span className="text-slate-200">{automation.last_worker_status}</span> •{" "}
                {nextSlotCountdown} • B2 Storage:{" "}
                <span className="text-sky-300">{b2GbUsed} GB / 10.00 GB Free ({b2Pct}%)</span>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <ToggleChip
              label="Autopilot"
              active={automation.master_autopilot_enabled}
              onClick={() => handleToggleAutomation({ master_autopilot_enabled: !automation.master_autopilot_enabled })}
            />
            <ToggleChip
              label="YT Auto"
              active={automation.youtube_auto_publish}
              onClick={() => handleToggleAutomation({ youtube_auto_publish: !automation.youtube_auto_publish })}
            />
            <ToggleChip
              label="IG Auto"
              active={automation.instagram_auto_publish}
              onClick={() => handleToggleAutomation({ instagram_auto_publish: !automation.instagram_auto_publish })}
            />
            <button
              onClick={handleToggleRenderPause}
              title={
                automation.rendering_paused
                  ? "Resume queue rendering from where it left off"
                  : "Pause new renders cleanly (in-flight video finishes without crashing)"
              }
              className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold transition ring-1 ${
                automation.rendering_paused
                  ? "bg-emerald-500/20 text-emerald-300 ring-emerald-400/40 hover:bg-emerald-500/30"
                  : "bg-rose-500/15 text-rose-200 ring-rose-500/35 hover:bg-rose-500/25"
              }`}
            >
              {automation.rendering_paused ? (
                <>
                  <PlayCircle className="h-3.5 w-3.5" /> Resume Rendering
                </>
              ) : (
                <>
                  <PauseCircle className="h-3.5 w-3.5" /> Pause Rendering
                </>
              )}
            </button>
            <button
              disabled={triggeringWorker}
              onClick={handleTriggerWorker}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-amber-500 to-orange-500 px-3.5 py-2 text-xs font-semibold text-slate-950 shadow-lg shadow-amber-500/20 transition hover:brightness-110 disabled:opacity-50"
            >
              <Zap className="h-3.5 w-3.5" /> {triggeringWorker ? "Starting..." : "Run Worker Now"}
            </button>
            <button
              disabled={pruningB2}
              onClick={handlePruneB2}
              title="Prune Published from B2"
              className="inline-flex items-center gap-1.5 rounded-xl bg-white/5 px-3 py-2 text-xs font-medium text-slate-200 ring-1 ring-white/10 hover:bg-white/10 disabled:opacity-50"
            >
              <HardDrive className="h-3.5 w-3.5 text-sky-400" /> Prune B2
            </button>
            <button
              onClick={refreshData}
              className="inline-flex items-center gap-1.5 rounded-xl bg-white/5 px-3 py-2 text-xs font-medium text-slate-200 ring-1 ring-white/10 hover:bg-white/10"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            </button>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-white/10 pt-4">
          <div className="flex flex-wrap items-center gap-1 rounded-2xl bg-black/35 p-1 ring-1 ring-white/10">
            <TabBtn active={tab === "overview"} onClick={() => setTab("overview")} icon={<BarChart3 className="h-4 w-4" />} label="Overview & Schedule" />
            <TabBtn active={tab === "library"} onClick={() => setTab("library")} icon={<Film className="h-4 w-4" />} label="Video Library" />
            <TabBtn active={tab === "lab"} onClick={() => setTab("lab")} icon={<Lightbulb className="h-4 w-4" />} label="Optimization Lab" />
            <TabBtn active={tab === "controls"} onClick={() => setTab("controls")} icon={<Settings2 className="h-4 w-4" />} label="Controls" />
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <PipelinePill label="Indexed" count={pipelineCounts.indexed} color="text-slate-200 bg-white/5" />
            <PipelinePill label="Queued" count={pipelineCounts.queued} color="text-slate-300 bg-white/5" />
            <PipelinePill
              label="Rendering"
              count={pipelineCounts.rendering}
              pulse={pipelineCounts.rendering > 0}
              color={pipelineCounts.rendering > 0 ? "text-amber-300 bg-amber-500/15 ring-1 ring-amber-500/30" : "text-slate-400 bg-white/5"}
            />
            <PipelinePill label="Ready" count={pipelineCounts.ready} color="text-sky-300 bg-sky-500/15" />
            <PipelinePill label="Published" count={pipelineCounts.published} color="text-emerald-300 bg-emerald-500/15" />
          </div>
        </div>
      </header>

      {tab === "overview" && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              icon={<Play className="h-5 w-5 text-sky-400" />}
              glow="from-sky-500/20 to-transparent"
              label="Total Combined Views"
              value={totals.views.toLocaleString()}
              sub={`${totals.likes.toLocaleString()} likes • ${totals.comments} comments`}
            />
            <KpiCard
              icon={<Film className="h-5 w-5 text-amber-400" />}
              glow="from-amber-500/20 to-transparent"
              label="Archive Progress"
              value={`${pipelineCounts.ready + pipelineCounts.published} / ${pipelineCounts.indexed}`}
              sub={`${pipelineCounts.queued} queued in backlog`}
            />
            <KpiCard
              icon={<TrendingUp className="h-5 w-5 text-emerald-400" />}
              glow="from-emerald-500/20 to-transparent"
              label="Top Genre & Eng."
              value={`${totals.engagementRate}%`}
              sub={`Top: ${topGenre}`}
            />
            <KpiCard
              icon={<Clock className="h-5 w-5 text-rose-400" />}
              glow="from-rose-500/20 to-transparent"
              label="Avg Render Time"
              value={totals.avgGenSec === "—" ? "—" : `${totals.avgGenSec}s`}
              sub={`${automation.min_daily_uploads}-${automation.max_daily_uploads} daily auto-slots`}
            />
          </div>

          {/* Today's Upload Schedule Timeline */}
          <div className="glass-panel rounded-3xl p-6">
            <div className="mb-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <CalendarClock className="h-5 w-5 text-amber-400" />
                <h2 className="text-base font-semibold text-white">
                  6-Hour Peak Upload Schedule ({automation.timezone})
                </h2>
              </div>
              <span className="text-xs text-slate-400">{schedule.length} upcoming slots</span>
            </div>

            {schedule.length === 0 ? (
              <p className="text-sm text-slate-400">
                Schedule will be auto-generated on the next 7-minute worker tick (click <strong>Run Worker Now</strong> to generate immediately).
              </p>
            ) : (
              <div className="grid max-h-[420px] grid-cols-1 gap-3 overflow-y-auto pr-1 md:grid-cols-3 lg:grid-cols-4">
                {schedule.map((slot) => {
                  const slotTheme = slot.video?.theme;
                  const borderAccent =
                    slotTheme === "Emerald Obsidian"
                      ? "border-t-2 border-t-emerald-400/80"
                      : slotTheme === "Midnight Indigo"
                      ? "border-t-2 border-t-blue-400/80"
                      : "";
                  const dt = new Date(slot.scheduled_for);
                  const dateLabel = dt.toLocaleDateString([], { month: "short", day: "numeric" });
                  const timeLabel = dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
                  return (
                  <div key={slot.id} className={`rounded-2xl bg-white/[0.03] p-4 ring-1 ring-white/10 ${borderAccent}`}>
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-amber-300">{dateLabel} • Slot #{slot.slot_index}</span>
                      <StatusBadge status={slot.status} />
                    </div>
                    <div className="mt-1.5 flex items-center justify-between gap-2 text-xs text-slate-400">
                      <span>{timeLabel}</span>
                      {slotTheme && <ThemeBadge theme={slotTheme} compact />}
                    </div>
                    <div className="mt-2 line-clamp-2 text-sm font-medium text-white">
                      {slot.video?.title || "Auto-assign next ready video"}
                    </div>
                    <div className="mt-1 text-[11px] text-slate-500">
                      {slot.video?.video_genre?.replace(/_/g, " ") || "Pending"}
                    </div>
                    {slot.status === "scheduled" && (
                      <div className="mt-3 flex gap-1.5">
                        <button
                          onClick={() => handleSwapSlotVideo(slot)}
                          className="rounded-lg bg-white/5 px-2 py-1 text-[11px] text-slate-200 ring-1 ring-white/10 hover:bg-white/10"
                        >
                          Swap
                        </button>
                        {slot.video?.id && (
                          <button
                            onClick={() => handlePushToSocials({ id: slot.video!.id, title: slot.video!.title } as VideoRecord)}
                            className="rounded-lg bg-indigo-500/20 px-2 py-1 text-[11px] text-indigo-200 ring-1 ring-indigo-500/30 hover:bg-indigo-500/30"
                          >
                            Publish Now
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Views Trajectory */}
          <div className="glass-panel rounded-3xl p-6">
            <h2 className="mb-4 text-base font-semibold text-white">Views Trajectory</h2>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={trendChartData}>
                  <defs>
                    <linearGradient id="viewsGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#38BDF8" stopOpacity={0.45} />
                      <stop offset="95%" stopColor="#38BDF8" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                  <XAxis dataKey="name" stroke="#94A3B8" fontSize={12} />
                  <YAxis stroke="#94A3B8" fontSize={12} />
                  <Tooltip contentStyle={{ backgroundColor: "rgba(15,23,42,0.92)", borderColor: "rgba(255,255,255,0.12)", borderRadius: "12px" }} />
                  <Area type="monotone" dataKey="views" stroke="#38BDF8" strokeWidth={2.5} fill="url(#viewsGrad)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {tab === "lab" && (
        <div className="space-y-6">
          <div className="glass-panel rounded-3xl p-6">
            <div className="mb-3 flex items-center gap-2">
              <Lightbulb className="h-5 w-5 text-amber-400" />
              <h2 className="text-base font-semibold text-white">What to Improve (Auto-Learning Insights)</h2>
            </div>
            <p className="text-sm text-slate-300">
              {genreStats.length > 1
                ? `${genreStats[0].shortName} (${genreStats[0].avgViews} avg views) is outperforming ${genreStats[genreStats.length - 1].shortName}. The scheduler automatically boosts top genres (80%) while reserving 20% for exploration.`
                : "Publish more videos across diverse genres to unlock genre-vs-views optimization weights."}
            </p>
          </div>

          <div className="glass-panel rounded-3xl p-6">
            <h2 className="mb-4 text-base font-semibold text-white">Performance by Chess Genre</h2>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={genreStats.slice(0, 8)}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                  <XAxis dataKey="shortName" stroke="#94A3B8" fontSize={11} />
                  <YAxis stroke="#94A3B8" fontSize={12} />
                  <Tooltip contentStyle={{ backgroundColor: "rgba(15,23,42,0.92)", borderColor: "rgba(255,255,255,0.12)", borderRadius: "12px" }} />
                  <Bar dataKey="avgViews" fill="#6366F1" radius={[8, 8, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {tab === "controls" && (
        <div className="glass-panel rounded-3xl p-6">
          <h2 className="mb-6 text-base font-semibold text-white">Automation & Backfill Controls</h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <InputField
              label="Min Daily Uploads"
              type="number"
              value={String(automation.min_daily_uploads)}
              onChange={(v) => setAutomation({ ...automation, min_daily_uploads: Number(v) })}
            />
            <InputField
              label="Max Daily Uploads"
              type="number"
              value={String(automation.max_daily_uploads)}
              onChange={(v) => setAutomation({ ...automation, max_daily_uploads: Number(v) })}
            />
            <InputField
              label="Render Batch / Tick"
              type="number"
              value={String(automation.render_batch_size)}
              onChange={(v) => setAutomation({ ...automation, render_batch_size: Number(v) })}
            />
            <InputField
              label="Active Window Start"
              value={automation.active_window_start}
              onChange={(v) => setAutomation({ ...automation, active_window_start: v })}
            />
            <InputField
              label="Active Window End"
              value={automation.active_window_end}
              onChange={(v) => setAutomation({ ...automation, active_window_end: v })}
            />
            <InputField
              label="Min Eval Swing (cp)"
              type="number"
              value={String(settings.min_eval_swing_to_render)}
              onChange={(v) => setSettings({ ...settings, min_eval_swing_to_render: Number(v) })}
            />
          </div>

          <div className="mt-6 flex flex-wrap gap-3">
            <button
              disabled={savingSettings}
              onClick={() => handleSaveSettings(false)}
              className="rounded-xl bg-white/10 px-4 py-2.5 text-sm font-medium text-white ring-1 ring-white/10 hover:bg-white/15"
            >
              Save Settings
            </button>
            <button
              disabled={savingSettings}
              onClick={() => handleSaveSettings(true)}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-blue-600 px-4 py-2.5 text-sm font-medium text-white shadow-lg shadow-indigo-500/25"
            >
              <RefreshCw className="h-4 w-4" /> Queue 4,000+ Archive Backfill
            </button>
          </div>
        </div>
      )}

      {tab === "library" && (
        <div className="space-y-4">
          <div className="glass-panel flex flex-col justify-between gap-3 rounded-2xl p-4 sm:flex-row sm:items-center">
            <div className="flex flex-1 flex-wrap items-center gap-3">
              <div className="relative flex-1 min-w-[200px] max-w-sm">
                <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  placeholder="Search title, opening, or game ID..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full rounded-xl bg-black/40 py-2 pl-9 pr-3 text-sm text-white ring-1 ring-white/10 focus:outline-none"
                />
              </div>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-xl bg-black/40 px-3 py-2 text-sm text-slate-200 ring-1 ring-white/10"
              >
                <option value="ALL">All Statuses</option>
                <option value="queued">Queued</option>
                <option value="rendering">Rendering</option>
                <option value="ready">Ready</option>
                <option value="scheduled">Scheduled</option>
                <option value="Private/Draft">Private/Draft</option>
                <option value="published">Published</option>
                <option value="failed">Failed</option>
              </select>
              <select
                value={genreFilter}
                onChange={(e) => setGenreFilter(e.target.value)}
                className="rounded-xl bg-black/40 px-3 py-2 text-sm text-slate-200 ring-1 ring-white/10"
              >
                <option value="ALL">All Genres</option>
                {uniqueGenres.map((g) => (
                  <option key={g} value={g}>
                    {g.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
              <select
                value={themeFilter}
                onChange={(e) => setThemeFilter(e.target.value)}
                className="rounded-xl bg-black/40 px-3 py-2 text-sm text-slate-200 ring-1 ring-white/10"
              >
                <option value="ALL">All Boards (Blue &amp; Green)</option>
                <option value="Midnight Indigo">Blue Board (Midnight Indigo)</option>
                <option value="Emerald Obsidian">Green Board (Emerald Obsidian)</option>
              </select>
            </div>

            <button
              onClick={() => setCreatingOpen(true)}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-blue-600 px-4 py-2 text-sm font-medium text-white"
            >
              <Plus className="h-4 w-4" /> Add / Queue
            </button>
          </div>

          <div className="glass-panel overflow-hidden rounded-3xl">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-white/10 bg-white/[0.03] text-xs uppercase text-slate-400">
                  <tr>
                    <th className="px-5 py-4">Video & Genre</th>
                    <th className="px-5 py-4">Theme / Opening</th>
                    <th className="px-5 py-4">Storage / Render</th>
                    <th className="px-5 py-4">Status</th>
                    <th className="px-5 py-4">Engagement</th>
                    <th className="px-5 py-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {filteredVideos.map((v) => (
                    <tr key={v.id} className="transition hover:bg-white/[0.03]">
                      <td className="px-5 py-4">
                        <div className="font-semibold text-white">{v.title}</div>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          <span className="rounded-md bg-indigo-500/15 px-2 py-0.5 text-[11px] font-medium text-indigo-300 ring-1 ring-indigo-500/25">
                            {(v.video_genre || "CHAOS_BLUNDER").replace(/_/g, " ")}
                          </span>
                          {v.roast_popup && (
                            <span className="rounded-md bg-rose-500/15 px-2 py-0.5 text-[11px] font-medium text-rose-300">
                              {v.roast_popup}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-5 py-4 text-slate-300">
                        <ThemeBadge theme={v.theme} />
                        <div className="mt-1 text-xs text-slate-500">
                          {v.eco_code ? `${v.eco_code} • ` : ""}{v.opening_name}
                        </div>
                      </td>
                      <td className="px-5 py-4 text-xs text-slate-300">
                        <div>{v.generation_time_sec ? `${v.generation_time_sec}s render` : "—"}</div>
                        <div className="text-slate-500">
                          {v.b2_key ? "B2 Private" : v.video_url ? "Supabase" : "Queued"}
                        </div>
                      </td>
                      <td className="px-5 py-4">
                        <StatusBadge status={v.status} />
                        <div className="mt-1.5 flex items-center gap-1 text-[10px] font-semibold">
                          <span
                            title={v.youtube_video_id ? `YouTube ID: ${v.youtube_video_id}` : "Not uploaded to YouTube"}
                            className={`rounded px-1.5 py-0.5 ${
                              v.youtube_video_id ? "bg-emerald-500/20 text-emerald-300" : "bg-white/5 text-slate-500"
                            }`}
                          >
                            YT {v.youtube_video_id ? "✓" : "—"}
                          </span>
                          <span
                            title={v.instagram_media_id ? `Instagram ID: ${v.instagram_media_id}` : "Not uploaded to Instagram"}
                            className={`rounded px-1.5 py-0.5 ${
                              v.instagram_media_id ? "bg-pink-500/20 text-pink-300" : "bg-white/5 text-slate-500"
                            }`}
                          >
                            IG {v.instagram_media_id ? "✓" : "—"}
                          </span>
                          <span
                            title={v.facebook_video_id ? `Facebook ID: ${v.facebook_video_id}` : "Not uploaded to Facebook"}
                            className={`rounded px-1.5 py-0.5 ${
                              v.facebook_video_id ? "bg-blue-500/20 text-blue-300" : "bg-white/5 text-slate-500"
                            }`}
                          >
                            FB {v.facebook_video_id ? "✓" : "—"}
                          </span>
                        </div>
                      </td>
                      <td className="px-5 py-4 text-slate-300">
                        <div className="font-medium text-white">{(v.views || 0).toLocaleString()} views</div>
                        <div className="text-xs text-slate-400">
                          {v.likes} likes • {v.comments} cmts • {v.shares} shares
                        </div>
                      </td>
                      <td className="px-5 py-4 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {(v.b2_key || v.video_url) && (
                            <button
                              onClick={() => handleWatchVideo(v)}
                              title="Play from Private B2 / Storage"
                              className="inline-flex items-center gap-1 rounded-lg bg-sky-500/15 px-2.5 py-1.5 text-xs font-medium text-sky-300 ring-1 ring-sky-500/30 hover:bg-sky-500/25"
                            >
                              <Play className="h-3.5 w-3.5" /> Watch
                            </button>
                          )}
                          <button
                            disabled={pushingId === v.id}
                            onClick={() => handlePushToSocials(v)}
                            title="Publish to YT & IG"
                            className="inline-flex items-center gap-1 rounded-lg bg-indigo-500/20 px-2.5 py-1.5 text-xs font-medium text-indigo-200 ring-1 ring-indigo-500/30 hover:bg-indigo-500/30 disabled:opacity-50"
                          >
                            <Send className="h-3.5 w-3.5" /> {pushingId === v.id ? "..." : "Push"}
                          </button>
                          <button
                            disabled={regenId === v.id}
                            onClick={() => handleRegenerateMetadata(v)}
                            title="Regenerate Groq Title & Caption"
                            className="inline-flex items-center rounded-lg bg-white/5 p-1.5 text-amber-300 ring-1 ring-white/10 hover:bg-white/10"
                          >
                            <Wand2 className={`h-3.5 w-3.5 ${regenId === v.id ? "animate-spin" : ""}`} />
                          </button>
                          <button
                            disabled={refreshingMetricId === v.id}
                            onClick={() => handleRefreshMetrics(v)}
                            title="Refresh Metrics"
                            className="inline-flex items-center rounded-lg bg-white/5 p-1.5 text-slate-200 ring-1 ring-white/10 hover:bg-white/10"
                          >
                            <Activity className={`h-3.5 w-3.5 ${refreshingMetricId === v.id ? "animate-spin text-sky-400" : ""}`} />
                          </button>
                          <button
                            onClick={() => handleCopy(v)}
                            title="Copy Caption"
                            className="inline-flex items-center rounded-lg bg-white/5 p-1.5 text-slate-200 ring-1 ring-white/10 hover:bg-white/10"
                          >
                            {copiedId === v.id ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
                          </button>
                          <button
                            onClick={() => setEditingVideo({ ...v })}
                            title="Edit"
                            className="inline-flex items-center rounded-lg bg-white/5 p-1.5 text-slate-200 ring-1 ring-white/10 hover:bg-white/10"
                          >
                            <Edit3 className="h-3.5 w-3.5" />
                          </button>
                          {v.b2_key && (
                            <button
                              onClick={() => handleFreeB2File(v)}
                              title="Delete MP4 from B2 storage only"
                              className="inline-flex items-center rounded-lg bg-sky-500/15 p-1.5 text-sky-300 ring-1 ring-sky-500/25 hover:bg-sky-500/25"
                            >
                              <HardDrive className="h-3.5 w-3.5" />
                            </button>
                          )}
                          <button
                            onClick={() => handleDeleteVideo(v)}
                            title="Delete"
                            className="inline-flex items-center rounded-lg bg-rose-500/15 p-1.5 text-rose-400 ring-1 ring-rose-500/25 hover:bg-rose-500/25"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                  {filteredVideos.length === 0 && (
                    <tr>
                      <td colSpan={6} className="px-5 py-12 text-center text-slate-500">
                        No videos match your filter.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {previewVideo && (
        <Modal title={previewVideo.title} onClose={() => { setPreviewVideo(null); setPreviewSignedUrl(null); }}>
          <div className="flex flex-col items-center gap-4">
            {loadingPreview ? (
              <div className="py-16 text-sm text-slate-400">Generating signed B2 stream URL...</div>
            ) : previewSignedUrl ? (
              <video
                controls
                autoPlay
                playsInline
                src={previewSignedUrl}
                className="max-h-[68vh] w-auto rounded-2xl border border-white/10 bg-black"
              />
            ) : (
              <div className="py-10 text-sm text-rose-400">Video stream unavailable.</div>
            )}
          </div>
        </Modal>
      )}

      {creatingOpen && (
        <Modal title="Queue / Add Video" onClose={() => setCreatingOpen(false)}>
          <form onSubmit={handleCreateVideo} className="space-y-4">
            <InputField label="Game ID" value={newGameForm.game_id} onChange={(v) => setNewGameForm({ ...newGameForm, game_id: v })} placeholder="lichess_abc123" />
            <InputField label="Opening" value={newGameForm.opening_name} onChange={(v) => setNewGameForm({ ...newGameForm, opening_name: v })} />
            <InputField label="Title (#Shorts)" value={newGameForm.title} onChange={(v) => setNewGameForm({ ...newGameForm, title: v })} />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setCreatingOpen(false)} className="rounded-xl bg-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
              <button type="submit" className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white">Create</button>
            </div>
          </form>
        </Modal>
      )}

      {editingVideo && (
        <Modal title="Edit Video & Metrics" onClose={() => setEditingVideo(null)}>
          <form onSubmit={handleUpdateVideo} className="space-y-3">
            <InputField label="Title" value={editingVideo.title} onChange={(v) => setEditingVideo({ ...editingVideo, title: v })} />
            <label className="block text-sm">
              <span className="text-slate-400">Instagram Caption</span>
              <textarea
                rows={3}
                value={editingVideo.instagram_caption}
                onChange={(e) => setEditingVideo({ ...editingVideo, instagram_caption: e.target.value })}
                className="mt-1 w-full rounded-xl bg-black/40 p-2.5 text-sm text-white ring-1 ring-white/10"
              />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="block text-sm">
                <span className="text-slate-400">Status</span>
                <select
                  value={editingVideo.status}
                  onChange={(e) => setEditingVideo({ ...editingVideo, status: e.target.value })}
                  className="mt-1 w-full rounded-xl bg-black/40 px-3 py-2 text-sm text-white ring-1 ring-white/10"
                >
                  <option value="queued">queued</option>
                  <option value="ready">ready</option>
                  <option value="scheduled">scheduled</option>
                  <option value="Private/Draft">Private/Draft</option>
                  <option value="published">published</option>
                  <option value="failed">failed</option>
                </select>
              </label>
              <InputField label="Views" type="number" value={String(editingVideo.views || 0)} onChange={(v) => setEditingVideo({ ...editingVideo, views: Number(v) })} />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setEditingVideo(null)} className="rounded-xl bg-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
              <button type="submit" className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white">Save Changes</button>
            </div>
          </form>
        </Modal>
      )}

      {toast && (
        <div
          className={`glass-panel fixed right-5 bottom-5 z-50 max-w-md rounded-2xl px-4 py-3 text-xs font-medium shadow-2xl ${
            toast.isError ? "border-amber-500/40 text-amber-200" : "border-emerald-500/40 text-emerald-200"
          }`}
        >
          {toast.text}
        </div>
      )}
    </div>
  );
}

function ToggleChip({ label, active, onClick }: { label: string; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold ring-1 transition ${
        active
          ? "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30"
          : "bg-white/5 text-slate-400 ring-white/10"
      }`}
    >
      <span className={`h-2 w-2 rounded-full ${active ? "bg-emerald-400" : "bg-slate-500"}`} />
      {label}
    </button>
  );
}

function TabBtn({ active, onClick, icon, label }: { active: boolean; onClick: () => void; icon: React.ReactNode; label: string }) {
  return (
    <button
      onClick={onClick}
      className={`flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-medium transition sm:text-sm ${
        active ? "bg-gradient-to-r from-indigo-500 to-blue-600 text-white shadow-lg shadow-indigo-500/25" : "text-slate-400 hover:text-white"
      }`}
    >
      {icon} {label}
    </button>
  );
}

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-md">
      <div className="glass-panel w-full max-w-lg rounded-3xl p-6">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-semibold text-white">{title}</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-white"><X className="h-5 w-5" /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

function InputField({ label, value, onChange, placeholder, type = "text" }: { label: string; value: string; onChange: (v: string) => void; placeholder?: string; type?: string }) {
  return (
    <label className="block text-sm">
      <span className="text-slate-400">{label}</span>
      <input
        type={type}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 w-full rounded-xl bg-black/40 px-3 py-2 text-sm text-white ring-1 ring-white/10 focus:outline-none"
      />
    </label>
  );
}

function KpiCard({ icon, glow, label, value, sub }: { icon: React.ReactNode; glow: string; label: string; value: string; sub: string }) {
  return (
    <div className="glass-panel relative overflow-hidden rounded-3xl p-5">
      <div className={`pointer-events-none absolute inset-0 bg-gradient-to-br ${glow} opacity-60`} />
      <div className="relative">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</span>
          <div className="rounded-xl bg-white/5 p-2 ring-1 ring-white/10">{icon}</div>
        </div>
        <div className="mt-3 text-2xl font-bold text-white">{value}</div>
        <div className="mt-1 text-xs text-slate-400">{sub}</div>
      </div>
    </div>
  );
}

function PipelinePill({ label, count, color, pulse = false }: { label: string; count: number; color: string; pulse?: boolean }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ${color}`}>
      {pulse && <span className="h-2 w-2 animate-ping rounded-full bg-amber-400" />}
      <span>{label}:</span>
      <span className="font-bold">{count}</span>
    </span>
  );
}

function ThemeBadge({ theme, compact = false }: { theme: string; compact?: boolean }) {
  const isGreen = theme === "Emerald Obsidian";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-lg px-2 py-0.5 text-[11px] font-medium ring-1 ${
        isGreen
          ? "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30"
          : "bg-blue-500/15 text-blue-300 ring-blue-500/30"
      }`}
    >
      <span className="grid h-3 w-3 grid-cols-2 overflow-hidden rounded-[2px] ring-1 ring-white/20">
        <span className="bg-slate-200" />
        <span className={isGreen ? "bg-[#2E6F40]" : "bg-[#3B5998]"} />
        <span className={isGreen ? "bg-[#2E6F40]" : "bg-[#3B5998]"} />
        <span className="bg-slate-200" />
      </span>
      {compact ? (isGreen ? "Green" : "Blue") : isGreen ? "Green Board" : "Blue Board"}
    </span>
  );
}

function StatusBadge({ status }: { status: string }) {
  const s = status.toLowerCase();
  const style =
    s === "published"
      ? "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30"
      : s === "private/draft" || s === "scheduled"
      ? "bg-amber-500/15 text-amber-300 ring-amber-500/30"
      : s === "ready" || s === "rendered"
      ? "bg-sky-500/15 text-sky-300 ring-sky-500/30"
      : s === "rendering"
      ? "bg-amber-500/20 text-amber-200 ring-amber-400/40 animate-pulse"
      : s === "failed"
      ? "bg-rose-500/15 text-rose-300 ring-rose-500/30"
      : "bg-slate-500/15 text-slate-300 ring-slate-500/30";
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ${style}`}>
      <UploadCloud className="h-3 w-3" />
      {status}
    </span>
  );
}

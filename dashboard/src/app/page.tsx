"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AreaChart as AreaIcon,
  BarChart3,
  Check,
  Clock,
  Copy,
  Edit3,
  Film,
  Flame,
  Play,
  Plus,
  RefreshCw,
  Search,
  Send,
  Settings2,
  Sparkles,
  Trash2,
  TrendingUp,
  UploadCloud,
  X,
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
  DEMO_SETTINGS,
  DEMO_VIDEOS,
  EngineSettings,
  VideoRecord,
} from "@/lib/supabase";

type Tab = "overview" | "studio" | "controls";

export default function DashboardPage() {
  const [tab, setTab] = useState<Tab>("overview");
  const [videos, setVideos] = useState<VideoRecord[]>(DEMO_VIDEOS);
  const [settings, setSettings] = useState<EngineSettings>(DEMO_SETTINGS);
  const [dbConnected, setDbConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [savingSettings, setSavingSettings] = useState(false);
  const [backlogStatus, setBacklogStatus] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [editingVideo, setEditingVideo] = useState<VideoRecord | null>(null);
  const [previewVideo, setPreviewVideo] = useState<VideoRecord | null>(null);
  const [pushingId, setPushingId] = useState<string | null>(null);
  const [refreshingMetricId, setRefreshingMetricId] = useState<string | null>(null);
  const [pushNotice, setPushNotice] = useState<{ text: string; isError?: boolean } | null>(null);
  const [creatingOpen, setCreatingOpen] = useState(false);
  const [newGameForm, setNewGameForm] = useState({
    game_id: "",
    opening_name: "Italian Game",
    title: "",
    instagram_caption: "",
    status: "Queued" as VideoRecord["status"],
  });

  const refreshData = useCallback(async () => {
    setLoading(true);
    try {
      const [vRes, sRes] = await Promise.all([
        fetch("/api/videos", { cache: "no-store" }),
        fetch("/api/settings", { cache: "no-store" }),
      ]);
      const vJson = await vRes.json();
      const sJson = await sRes.json();
      if (Array.isArray(vJson.videos)) setVideos(vJson.videos);
      if (sJson.settings) setSettings(sJson.settings);
      setDbConnected(Boolean(vJson.configured));
    } catch {
      // keep fallback state
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshData();
  }, [refreshData]);

  const pipelineCounts = useMemo(() => {
    return {
      queued: videos.filter((v) => v.status === "Queued").length,
      rendering: videos.filter((v) => v.status === "Rendering").length,
      completed: videos.filter((v) => ["Rendered", "Private/Draft", "Published"].includes(v.status)).length,
      draft: videos.filter((v) => v.status === "Private/Draft").length,
      published: videos.filter((v) => v.status === "Published").length,
    };
  }, [videos]);

  useEffect(() => {
    if (pipelineCounts.rendering === 0 && pipelineCounts.queued === 0) return;
    const id = setInterval(() => {
      refreshData();
    }, 8000);
    return () => clearInterval(id);
  }, [pipelineCounts.rendering, pipelineCounts.queued, refreshData]);

  const totals = useMemo(() => {
    const views = videos.reduce((acc, v) => acc + (v.views || 0), 0);
    const likes = videos.reduce((acc, v) => acc + (v.likes || 0), 0);
    const shares = videos.reduce((acc, v) => acc + (v.shares || 0), 0);
    const comments = videos.reduce((acc, v) => acc + (v.comments || 0), 0);
    const engagementRate =
      views > 0 ? (((likes + shares + comments) / views) * 100).toFixed(1) : "0.0";
    const timed = videos.filter((v) => typeof v.generation_time_sec === "number" && v.generation_time_sec! > 0);
    const avgGenSec = timed.length
      ? (timed.reduce((a, v) => a + (v.generation_time_sec || 0), 0) / timed.length).toFixed(1)
      : "—";
    return { views, likes, shares, comments, count: videos.length, engagementRate, avgGenSec };
  }, [videos]);

  const filteredVideos = useMemo(() => {
    return videos.filter((v) => {
      const matchesStatus = statusFilter === "ALL" || v.status === statusFilter;
      const q = searchQuery.trim().toLowerCase();
      const matchesQuery =
        !q ||
        v.title.toLowerCase().includes(q) ||
        v.opening_name.toLowerCase().includes(q) ||
        v.game_id.toLowerCase().includes(q);
      return matchesStatus && matchesQuery;
    });
  }, [videos, statusFilter, searchQuery]);

  const trendChartData = useMemo(() => {
    return [...videos]
      .slice(0, 12)
      .reverse()
      .map((v, idx) => ({
        name: v.game_id.slice(-6) || `#${idx + 1}`,
        views: v.views || 0,
        engagement: (v.likes || 0) + (v.comments || 0) + (v.shares || 0),
      }));
  }, [videos]);

  const themeChartData = useMemo(() => {
    const map: Record<string, { theme: string; views: number; count: number }> = {
      "Midnight Indigo": { theme: "Theme A (Indigo)", views: 0, count: 0 },
      "Emerald Obsidian": { theme: "Theme B (Emerald)", views: 0, count: 0 },
    };
    for (const v of videos) {
      const bucket = map[v.theme] ?? { theme: v.theme, views: 0, count: 0 };
      bucket.views += v.views || 0;
      bucket.count += 1;
      map[v.theme] = bucket;
    }
    return Object.values(map);
  }, [videos]);

  const openingChartData = useMemo(() => {
    const map: Record<string, { opening: string; wins: number; total: number; views: number }> = {};
    for (const v of videos) {
      const key = v.opening_name || "Chess";
      if (!map[key]) map[key] = { opening: key, wins: 0, total: 0, views: 0 };
      map[key].total += 1;
      if (v.user_won) map[key].wins += 1;
      map[key].views += v.views || 0;
    }
    return Object.values(map).map((item) => ({
      opening: item.opening.length > 14 ? `${item.opening.slice(0, 14)}…` : item.opening,
      winRate: item.total ? Math.round((item.wins / item.total) * 100) : 0,
      views: item.views,
    }));
  }, [videos]);

  const handleCopy = async (v: VideoRecord) => {
    const text = `${v.instagram_caption}\n\nTags: ${(v.tags || []).join(", ")}`;
    await navigator.clipboard.writeText(text);
    setCopiedId(v.id);
    setTimeout(() => setCopiedId(null), 1800);
  };

  const handleSaveSettings = async (triggerBacklog = false) => {
    setSavingSettings(true);
    const updated = {
      ...settings,
      backlog_requested: triggerBacklog || settings.backlog_requested,
    };
    setSettings(updated);
    try {
      const res = await fetch("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(updated),
      });
      if (res.ok) {
        const json = await res.json();
        if (json.settings) setSettings(json.settings);
      }
      if (triggerBacklog) {
        setBacklogStatus("Backlog scan queued for worker!");
        setTimeout(() => setBacklogStatus(null), 3000);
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
      setNewGameForm({
        game_id: "",
        opening_name: "Italian Game",
        title: "",
        instagram_caption: "",
        status: "Queued",
      });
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
    if (!confirm(`Delete "${v.title}" from Supabase?`)) return;
    const res = await fetch(`/api/videos/${v.id}`, { method: "DELETE" });
    if (res.ok) {
      setVideos((prev) => prev.filter((item) => item.id !== v.id));
    }
  };

  const handlePushToSocials = async (v: VideoRecord) => {
    setPushingId(v.id);
    try {
      const res = await fetch(`/api/videos/${v.id}/publish`, { method: "POST" });
      const json = await res.json();
      if (res.ok) {
        if (json.ig_draft_created) {
          setPushNotice({
            text: `Pushed "${v.title}" to Instagram Draft & queued for YouTube Private!`,
          });
        } else {
          setPushNotice({
            text: `Queued for YouTube Private. IG note: ${json.ig_error || "queued for worker"}`,
            isError: Boolean(json.ig_error),
          });
        }
        setTimeout(() => setPushNotice(null), 6000);
        await refreshData();
      } else {
        setPushNotice({ text: json.error || "Push failed", isError: true });
        setTimeout(() => setPushNotice(null), 6000);
      }
    } finally {
      setPushingId(null);
    }
  };

  const handleRefreshMetrics = async (v: VideoRecord) => {
    setRefreshingMetricId(v.id);
    try {
      const res = await fetch(`/api/videos/${v.id}/metrics`, { method: "POST" });
      const json = await res.json();
      setPushNotice({ text: json.note || "Metrics synced.", isError: !res.ok });
      setTimeout(() => setPushNotice(null), 4000);
      if (res.ok) await refreshData();
    } finally {
      setRefreshingMetricId(null);
    }
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
      {/* Frosted Glass Header */}
      <header className="glass-panel mb-8 flex flex-col justify-between gap-4 rounded-3xl p-5 sm:flex-row sm:items-center">
        <div className="flex items-center gap-4">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-amber-400/25 to-indigo-500/25 text-amber-300 ring-1 ring-white/15">
            <Flame className="h-6 w-6" />
          </div>
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-xl font-bold tracking-tight text-white sm:text-2xl">
                ChessShortsEngine Studio
              </h1>
              <span className="inline-flex items-center gap-1 rounded-full bg-white/5 px-2.5 py-0.5 text-[11px] font-medium text-slate-300 ring-1 ring-white/10">
                <Sparkles className="h-3 w-3 text-amber-400" /> @BlunderVault
              </span>
            </div>
            <p className="mt-0.5 text-xs text-slate-400 sm:text-sm">
              Lichess + Chess.com •{" "}
              {dbConnected ? (
                <span className="text-emerald-400">Live Supabase Sync</span>
              ) : (
                <span className="text-amber-400">Demo Mode</span>
              )}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            onClick={refreshData}
            className="flex items-center gap-1.5 rounded-xl bg-white/5 px-3.5 py-2 text-xs font-medium text-slate-200 ring-1 ring-white/10 transition hover:bg-white/10"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> Sync
          </button>
          <div className="flex items-center gap-1 rounded-2xl bg-black/35 p-1 ring-1 ring-white/10">
            <button
              onClick={() => setTab("overview")}
              className={`flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-medium transition ${
                tab === "overview"
                  ? "bg-gradient-to-r from-indigo-500 to-blue-600 text-white shadow-lg shadow-indigo-500/25"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <BarChart3 className="h-4 w-4" /> Overview
            </button>
            <button
              onClick={() => setTab("studio")}
              className={`flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-medium transition ${
                tab === "studio"
                  ? "bg-gradient-to-r from-indigo-500 to-blue-600 text-white shadow-lg shadow-indigo-500/25"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <Film className="h-4 w-4" /> Studio & Queue
            </button>
            <button
              onClick={() => setTab("controls")}
              className={`flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-medium transition ${
                tab === "controls"
                  ? "bg-gradient-to-r from-indigo-500 to-blue-600 text-white shadow-lg shadow-indigo-500/25"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <Settings2 className="h-4 w-4" /> Controls
            </button>
          </div>
        </div>
      </header>

      {/* Live Pipeline Status Strip */}
      <div className="glass-panel mb-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl px-5 py-3.5 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <PipelinePill label="Queued" count={pipelineCounts.queued} color="text-slate-300 bg-white/5" />
          <PipelinePill
            label="Rendering"
            count={pipelineCounts.rendering}
            pulse={pipelineCounts.rendering > 0}
            color={pipelineCounts.rendering > 0 ? "text-amber-300 bg-amber-500/15 ring-1 ring-amber-500/30" : "text-slate-300 bg-white/5"}
          />
          <PipelinePill label="Completed" count={pipelineCounts.completed} color="text-sky-300 bg-sky-500/15" />
          <PipelinePill label="Private / Draft" count={pipelineCounts.draft} color="text-amber-300 bg-amber-500/15" />
          <PipelinePill label="Published" count={pipelineCounts.published} color="text-emerald-300 bg-emerald-500/15" />
          <span className="text-slate-400">
            Free Storage: {videos.filter((v) => v.video_url).length} / ~120 videos (1 GB)
          </span>
        </div>
        {pushNotice && (
          <span
            className={`rounded-full px-3 py-1 ring-1 ${
              pushNotice.isError
                ? "bg-amber-500/15 text-amber-200 ring-amber-500/30"
                : "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30"
            }`}
          >
            {pushNotice.text}
          </span>
        )}
      </div>

      {tab === "overview" ? (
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
              label="Videos Tracked"
              value={totals.count.toString()}
              sub="1080x1920 @ 60fps"
            />
            <KpiCard
              icon={<TrendingUp className="h-5 w-5 text-emerald-400" />}
              glow="from-emerald-500/20 to-transparent"
              label="Engagement Rate"
              value={`${totals.engagementRate}%`}
              sub={`${totals.shares} shares across platforms`}
            />
            <KpiCard
              icon={<Clock className="h-5 w-5 text-rose-400" />}
              glow="from-rose-500/20 to-transparent"
              label="Avg Render Time"
              value={totals.avgGenSec === "—" ? "—" : `${totals.avgGenSec}s`}
              sub={`Daily cap: ${settings.max_uploads_per_day}/day`}
            />
          </div>

          {/* Views & Engagement Area Chart */}
          <div className="glass-panel rounded-3xl p-6">
            <div className="mb-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <AreaIcon className="h-5 w-5 text-sky-400" />
                <h2 className="text-base font-semibold text-white">
                  Views & Engagement Trajectory
                </h2>
              </div>
              <span className="text-xs text-slate-400">Latest {trendChartData.length} renders</span>
            </div>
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
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "rgba(15, 23, 42, 0.92)",
                      borderColor: "rgba(255,255,255,0.12)",
                      borderRadius: "12px",
                      color: "#F8FAFC",
                    }}
                  />
                  <Area type="monotone" dataKey="views" stroke="#38BDF8" strokeWidth={2.5} fill="url(#viewsGrad)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="glass-panel rounded-3xl p-6">
              <h2 className="mb-4 text-base font-semibold text-white">
                Theme A (Midnight Indigo) vs Theme B (Emerald Obsidian)
              </h2>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={themeChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis dataKey="theme" stroke="#94A3B8" fontSize={12} />
                    <YAxis stroke="#94A3B8" fontSize={12} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "rgba(15, 23, 42, 0.92)",
                        borderColor: "rgba(255,255,255,0.12)",
                        borderRadius: "12px",
                        color: "#F8FAFC",
                      }}
                    />
                    <Bar dataKey="views" fill="#6366F1" radius={[10, 10, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="glass-panel rounded-3xl p-6">
              <h2 className="mb-4 text-base font-semibold text-white">
                Opening Views vs Win Rate (%)
              </h2>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={openingChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis dataKey="opening" stroke="#94A3B8" fontSize={12} />
                    <YAxis stroke="#94A3B8" fontSize={12} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "rgba(15, 23, 42, 0.92)",
                        borderColor: "rgba(255,255,255,0.12)",
                        borderRadius: "12px",
                        color: "#F8FAFC",
                      }}
                    />
                    <Bar dataKey="views" fill="#10B981" radius={[10, 10, 0, 0]} />
                    <Bar dataKey="winRate" fill="#F59E0B" radius={[10, 10, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </div>
      ) : tab === "controls" ? (
        <div className="glass-panel rounded-3xl p-6">
          <div className="mb-6 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <Activity className="h-5 w-5 text-indigo-400" />
              <h2 className="text-base font-semibold text-white">
                Live Worker Controls & Backlog Trigger
              </h2>
            </div>
            {backlogStatus && (
              <span className="rounded-full bg-emerald-500/15 px-3 py-1 text-xs font-medium text-emerald-300 ring-1 ring-emerald-500/30">
                {backlogStatus}
              </span>
            )}
          </div>

          <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="flex items-center justify-between rounded-2xl bg-white/[0.03] p-4 ring-1 ring-white/10">
              <div>
                <div className="text-sm font-medium text-white">AI Voiceover (Edge-TTS)</div>
                <div className="text-xs text-slate-400">Speak intro hook & blunder roast</div>
              </div>
              <input
                type="checkbox"
                checked={settings.enable_voiceover}
                onChange={(e) => setSettings({ ...settings, enable_voiceover: e.target.checked })}
                className="h-5 w-5 accent-indigo-500"
              />
            </label>

            <label className="flex items-center justify-between rounded-2xl bg-white/[0.03] p-4 ring-1 ring-white/10">
              <div>
                <div className="text-sm font-medium text-white">GM Fallback Feed</div>
                <div className="text-xs text-slate-400">Use Lichess TV if no user game in 24h</div>
              </div>
              <input
                type="checkbox"
                checked={settings.enable_gm_fallback}
                onChange={(e) => setSettings({ ...settings, enable_gm_fallback: e.target.checked })}
                className="h-5 w-5 accent-indigo-500"
              />
            </label>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <label className="block text-sm">
              <span className="text-slate-400">Max Uploads / Day</span>
              <input
                type="number"
                min={1}
                max={20}
                value={settings.max_uploads_per_day}
                onChange={(e) => setSettings({ ...settings, max_uploads_per_day: Number(e.target.value) })}
                className="mt-1.5 w-full rounded-xl bg-black/40 px-3 py-2.5 text-white ring-1 ring-white/10 focus:ring-indigo-500 focus:outline-none"
              />
            </label>

            <label className="block text-sm">
              <span className="text-slate-400">Min Eval Swing (cp)</span>
              <input
                type="number"
                min={50}
                max={800}
                step={25}
                value={settings.min_eval_swing_to_render}
                onChange={(e) => setSettings({ ...settings, min_eval_swing_to_render: Number(e.target.value) })}
                className="mt-1.5 w-full rounded-xl bg-black/40 px-3 py-2.5 text-white ring-1 ring-white/10 focus:ring-indigo-500 focus:outline-none"
              />
            </label>

            <label className="block text-sm">
              <span className="text-slate-400">Backlog Scan Limit</span>
              <input
                type="number"
                min={10}
                max={500}
                step={10}
                value={settings.backlog_limit}
                onChange={(e) => setSettings({ ...settings, backlog_limit: Number(e.target.value) })}
                className="mt-1.5 w-full rounded-xl bg-black/40 px-3 py-2.5 text-white ring-1 ring-white/10 focus:ring-indigo-500 focus:outline-none"
              />
            </label>
          </div>

          <div className="mt-6 flex flex-wrap gap-3">
            <button
              disabled={savingSettings}
              onClick={() => handleSaveSettings(false)}
              className="flex items-center gap-2 rounded-xl bg-white/10 px-4 py-2.5 text-sm font-medium text-white ring-1 ring-white/10 transition hover:bg-white/15 disabled:opacity-50"
            >
              Save Settings
            </button>
            <button
              disabled={savingSettings}
              onClick={() => handleSaveSettings(true)}
              className="flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-blue-600 px-4 py-2.5 text-sm font-medium text-white shadow-lg shadow-indigo-500/25 transition hover:brightness-110 disabled:opacity-50"
            >
              <RefreshCw className="h-4 w-4" /> Queue Backlog Scan
            </button>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="glass-panel flex flex-col justify-between gap-3 rounded-2xl p-4 sm:flex-row sm:items-center">
            <div className="flex flex-1 items-center gap-3">
              <div className="relative flex-1 max-w-sm">
                <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  placeholder="Search title, opening, or game ID..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full rounded-xl bg-black/40 py-2 pl-9 pr-3 text-sm text-white ring-1 ring-white/10 focus:ring-indigo-500 focus:outline-none"
                />
              </div>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-xl bg-black/40 px-3 py-2 text-sm text-slate-200 ring-1 ring-white/10 focus:ring-indigo-500 focus:outline-none"
              >
                <option value="ALL">All Statuses</option>
                <option value="Rendering">Rendering</option>
                <option value="Published">Published</option>
                <option value="Private/Draft">Private/Draft</option>
                <option value="Rendered">Rendered</option>
                <option value="Queued">Queued</option>
              </select>
            </div>

            <button
              onClick={() => setCreatingOpen(true)}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-blue-600 px-4 py-2 text-sm font-medium text-white shadow-lg shadow-indigo-500/25 transition hover:brightness-110"
            >
              <Plus className="h-4 w-4" /> Add / Queue Video
            </button>
          </div>

          <div className="glass-panel overflow-hidden rounded-3xl">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-white/10 bg-white/[0.03] text-xs uppercase text-slate-400">
                  <tr>
                    <th className="px-5 py-4">Video & Roast</th>
                    <th className="px-5 py-4">Theme / Opening</th>
                    <th className="px-5 py-4">Render</th>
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
                          {v.roast_popup && (
                            <span className="rounded-md bg-rose-500/15 px-2 py-0.5 text-[11px] font-medium text-rose-300 ring-1 ring-rose-500/25">
                              {v.roast_popup}
                            </span>
                          )}
                          <span className="text-xs text-slate-400">{v.suggested_audio_mood}</span>
                        </div>
                      </td>
                      <td className="px-5 py-4 text-slate-300">
                        <div>{v.theme}</div>
                        <div className="text-xs text-slate-500">{v.opening_name}</div>
                      </td>
                      <td className="px-5 py-4 text-xs text-slate-300">
                        <div>{v.generation_time_sec ? `${v.generation_time_sec}s render` : "—"}</div>
                        <div className="text-slate-500">
                          {v.video_duration_sec ? `${v.video_duration_sec}s len` : v.platform}
                        </div>
                      </td>
                      <td className="px-5 py-4">
                        <StatusBadge status={v.status} />
                      </td>
                      <td className="px-5 py-4 text-slate-300">
                        <div className="font-medium text-white">
                          {(v.views || 0).toLocaleString()} views
                        </div>
                        <div className="text-xs text-slate-400">
                          {v.likes} likes • {v.comments} cmts • {v.shares} shares
                        </div>
                      </td>
                      <td className="px-5 py-4 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {v.video_url && (
                            <button
                              onClick={() => setPreviewVideo(v)}
                              title="Watch Video"
                              className="inline-flex items-center gap-1 rounded-lg bg-sky-500/15 px-2.5 py-1.5 text-xs font-medium text-sky-300 ring-1 ring-sky-500/30 hover:bg-sky-500/25"
                            >
                              <Play className="h-3.5 w-3.5" /> Watch
                            </button>
                          )}
                          <button
                            disabled={pushingId === v.id}
                            onClick={() => handlePushToSocials(v)}
                            title="Push to YouTube (Private) & Instagram (Draft)"
                            className="inline-flex items-center gap-1 rounded-lg bg-indigo-500/20 px-2.5 py-1.5 text-xs font-medium text-indigo-200 ring-1 ring-indigo-500/30 hover:bg-indigo-500/30 disabled:opacity-50"
                          >
                            <Send className="h-3.5 w-3.5" /> {pushingId === v.id ? "..." : "Push"}
                          </button>
                          <button
                            disabled={refreshingMetricId === v.id}
                            onClick={() => handleRefreshMetrics(v)}
                            title="Refresh Reel / Short Metrics"
                            className="inline-flex items-center rounded-lg bg-white/5 p-1.5 text-slate-200 ring-1 ring-white/10 hover:bg-white/10 disabled:opacity-50"
                          >
                            <Activity className={`h-3.5 w-3.5 ${refreshingMetricId === v.id ? "animate-spin text-sky-400" : ""}`} />
                          </button>
                          <button
                            onClick={() => handleCopy(v)}
                            title="Copy Caption & Tags"
                            className="inline-flex items-center gap-1 rounded-lg bg-white/5 px-2.5 py-1.5 text-xs font-medium text-slate-200 ring-1 ring-white/10 hover:bg-white/10"
                          >
                            {copiedId === v.id ? (
                              <Check className="h-3.5 w-3.5 text-emerald-400" />
                            ) : (
                              <Copy className="h-3.5 w-3.5" />
                            )}
                          </button>
                          <button
                            onClick={() => setEditingVideo({ ...v })}
                            title="Edit Video"
                            className="inline-flex items-center rounded-lg bg-white/5 p-1.5 text-slate-200 ring-1 ring-white/10 hover:bg-white/10"
                          >
                            <Edit3 className="h-3.5 w-3.5" />
                          </button>
                          <button
                            onClick={() => handleDeleteVideo(v)}
                            title="Delete Video"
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

      {previewVideo && previewVideo.video_url && (
        <Modal title={previewVideo.title} onClose={() => setPreviewVideo(null)}>
          <div className="flex flex-col items-center gap-4">
            <video
              controls
              autoPlay
              playsInline
              src={previewVideo.video_url}
              className="max-h-[68vh] w-auto rounded-2xl border border-white/10 bg-black"
            />
            <div className="w-full rounded-xl bg-black/40 p-3 text-xs text-slate-300 ring-1 ring-white/10">
              <div className="font-medium text-white">Instagram Caption</div>
              <p className="mt-1 whitespace-pre-wrap text-slate-400">{previewVideo.instagram_caption}</p>
            </div>
          </div>
        </Modal>
      )}

      {creatingOpen && (
        <Modal title="Queue / Add Video" onClose={() => setCreatingOpen(false)}>
          <form onSubmit={handleCreateVideo} className="space-y-4">
            <InputField
              label="Game ID"
              value={newGameForm.game_id}
              onChange={(v) => setNewGameForm({ ...newGameForm, game_id: v })}
              placeholder="lichess_abc123"
            />
            <InputField
              label="Opening"
              value={newGameForm.opening_name}
              onChange={(v) => setNewGameForm({ ...newGameForm, opening_name: v })}
            />
            <InputField
              label="Title (#Shorts)"
              value={newGameForm.title}
              onChange={(v) => setNewGameForm({ ...newGameForm, title: v })}
              placeholder="Insane Queen Sacrifice! #Shorts"
            />
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setCreatingOpen(false)}
                className="rounded-xl bg-white/10 px-4 py-2 text-sm text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white"
              >
                Create
              </button>
            </div>
          </form>
        </Modal>
      )}

      {editingVideo && (
        <Modal title="Edit Video & Metrics" onClose={() => setEditingVideo(null)}>
          <form onSubmit={handleUpdateVideo} className="space-y-3">
            <InputField
              label="Title"
              value={editingVideo.title}
              onChange={(v) => setEditingVideo({ ...editingVideo, title: v })}
            />
            <label className="block text-sm">
              <span className="text-slate-400">Instagram Caption</span>
              <textarea
                rows={3}
                value={editingVideo.instagram_caption}
                onChange={(e) => setEditingVideo({ ...editingVideo, instagram_caption: e.target.value })}
                className="mt-1 w-full rounded-xl bg-black/40 p-2.5 text-sm text-white ring-1 ring-white/10 focus:ring-indigo-500 focus:outline-none"
              />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="block text-sm">
                <span className="text-slate-400">Status</span>
                <select
                  value={editingVideo.status}
                  onChange={(e) =>
                    setEditingVideo({
                      ...editingVideo,
                      status: e.target.value as VideoRecord["status"],
                    })
                  }
                  className="mt-1 w-full rounded-xl bg-black/40 px-3 py-2 text-sm text-white ring-1 ring-white/10"
                >
                  <option value="Queued">Queued</option>
                  <option value="Rendered">Rendered</option>
                  <option value="Private/Draft">Private/Draft</option>
                  <option value="Published">Published</option>
                  <option value="Failed">Failed</option>
                </select>
              </label>
              <InputField
                label="Views"
                type="number"
                value={String(editingVideo.views || 0)}
                onChange={(v) => setEditingVideo({ ...editingVideo, views: Number(v) })}
              />
            </div>
            <div className="grid grid-cols-3 gap-3">
              <InputField
                label="Likes"
                type="number"
                value={String(editingVideo.likes || 0)}
                onChange={(v) => setEditingVideo({ ...editingVideo, likes: Number(v) })}
              />
              <InputField
                label="Comments"
                type="number"
                value={String(editingVideo.comments || 0)}
                onChange={(v) => setEditingVideo({ ...editingVideo, comments: Number(v) })}
              />
              <InputField
                label="Shares"
                type="number"
                value={String(editingVideo.shares || 0)}
                onChange={(v) => setEditingVideo({ ...editingVideo, shares: Number(v) })}
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEditingVideo(null)}
                className="rounded-xl bg-white/10 px-4 py-2 text-sm text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white"
              >
                Save Changes
              </button>
            </div>
          </form>
        </Modal>
      )}

      {pushNotice && (
        <div
          className={`glass-panel fixed right-5 bottom-5 z-50 max-w-md rounded-2xl px-4 py-3 text-xs font-medium shadow-2xl ${
            pushNotice.isError ? "border-amber-500/40 text-amber-200" : "border-emerald-500/40 text-emerald-200"
          }`}
        >
          {pushNotice.text}
        </div>
      )}
    </div>
  );
}

function Modal({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-md">
      <div className="glass-panel w-full max-w-lg rounded-3xl p-6">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-semibold text-white">{title}</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <X className="h-5 w-5" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

function InputField({
  label,
  value,
  onChange,
  placeholder,
  type = "text",
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  type?: string;
}) {
  return (
    <label className="block text-sm">
      <span className="text-slate-400">{label}</span>
      <input
        type={type}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 w-full rounded-xl bg-black/40 px-3 py-2 text-sm text-white ring-1 ring-white/10 focus:ring-indigo-500 focus:outline-none"
      />
    </label>
  );
}

function KpiCard({
  icon,
  glow,
  label,
  value,
  sub,
}: {
  icon: React.ReactNode;
  glow: string;
  label: string;
  value: string;
  sub: string;
}) {
  return (
    <div className={`glass-panel relative overflow-hidden rounded-3xl p-5`}>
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

function PipelinePill({
  label,
  count,
  color,
  pulse = false,
}: {
  label: string;
  count: number;
  color: string;
  pulse?: boolean;
}) {
  return (
    <span className={`inline-flex items-center gap-2 rounded-full px-3 py-1 font-medium ${color}`}>
      {pulse && <span className="h-2 w-2 animate-ping rounded-full bg-amber-400" />}
      <span>{label}:</span>
      <span className="font-bold">{count}</span>
    </span>
  );
}

function StatusBadge({ status }: { status: VideoRecord["status"] }) {
  const styles: Record<VideoRecord["status"], string> = {
    Published: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30",
    "Private/Draft": "bg-amber-500/15 text-amber-300 ring-amber-500/30",
    Rendered: "bg-sky-500/15 text-sky-300 ring-sky-500/30",
    Rendering: "bg-amber-500/20 text-amber-200 ring-amber-400/40 animate-pulse",
    Queued: "bg-slate-500/15 text-slate-300 ring-slate-500/30",
    Failed: "bg-rose-500/15 text-rose-300 ring-rose-500/30",
  };
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ${
        styles[status] || styles.Rendered
      }`}
    >
      <UploadCloud className="h-3 w-3" />
      {status}
    </span>
  );
}

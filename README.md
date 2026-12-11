# ChessShortsEngine — Full-Stack Automated Chess Shorts & Reels Platform

24/7 automated chess video engine and creator analytics studio split into three components:
- **`/worker`**: Docker-ready & Windows-ready Python engine (Lichess + Chess.com live/backlog/GM fallback, Stockfish tactical analysis, Edge-TTS voiceover, Groq AI SEO + roast commentary, 1080x1920 60fps H.264 renderer, zero-storage YouTube/Instagram uploader, 6h analytics & title refresher).
- **`/dashboard`**: Next.js (App Router) + Tailwind CSS + Recharts + Supabase Creator Studio (Overview KPIs, Theme A vs B & Opening charts, Video Queue & Studio with 1-click Copy Caption & Tags, Backlog Scan trigger & daily upload limits).
- **`/supabase`**: PostgreSQL schema (`schema.sql`) for `videos`, `settings`, and `title_refreshes`.

---

## 1. Supabase Setup
1. Create a free Supabase project and run [`supabase/schema.sql`](supabase/schema.sql) in the SQL Editor.
2. Copy your Project URL, Anon Key, and Service Role Key.

## 2. Worker Setup (Windows or Ubuntu VPS / Docker)

### Windows Local / Startup
```powershell
cd worker
pip install -r requirements.txt
python setup_assets.py
copy .env.example .env
# Fill GROQ_API_KEY, IG_USER_ID, IG_ACCESS_TOKEN, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY in .env
# Place YouTube OAuth client_secrets.json in worker/credentials/client_secrets.json
```
- **Run live mode**: `python -m src.main --mode live`
- **Run backlog scan (top exciting games)**: `python -m src.main --mode backlog --limit 100`
- **Run local PGN**: `python -m src.main --pgn game.pgn --no-upload`
- **Auto-start on Windows boot**: Press `Win + R` -> `shell:startup`, and place a shortcut to `worker/start_watcher.bat` inside.

### Docker (24/7 Ubuntu VPS)
```bash
cd worker
cp .env.example .env
docker compose up -d --build
```

## 3. Next.js Creator Dashboard (Vercel-Ready)
```bash
cd dashboard
npm install
cp .env.local.example .env.local
# Fill NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY
npm run dev
```
Deploy `/dashboard` directly to Vercel with the same two `NEXT_PUBLIC_SUPABASE_*` environment variables.

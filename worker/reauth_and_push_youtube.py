"""Re-authenticate YouTube OAuth locally, then immediately publish Movie 1 LIVE
and natively schedule Videos #2-#6 on YouTube at their exact Supabase times.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from google_auth_oauthlib.flow import InstalledAppFlow

from src.config import load_config
from src.db_sync import SupabaseSync
from src.metadata_gen import ViralMetadata
from src.uploader import YOUTUBE_SCOPES, upload_to_youtube

LINEUP_FILES = {
    "movie_thriller_cuGB96D2": ROOT / "output" / "movies" / "Movie1_Thriller_The_c3_Ambush.mp4",
    "movie_cartoon_XBtUrDti": ROOT / "output" / "movies" / "Movie2_Cartoon_Call_An_Ambulance.mp4",
    "showcase_pure3d_cuGB96D2": ROOT / "output" / "showcase_3d" / "lichess_cuGB96D2_pure3d.mp4",
    "showcase_pure3d_8EZDkB6H": ROOT / "output" / "showcase_3d" / "lichess_8EZDkB6H_pure3d.mp4",
    "showcase_hybrid3d_cuGB96D2": ROOT / "output" / "showcase_3d" / "lichess_cuGB96D2_hybrid3d.mp4",
    "showcase_hybrid3d_8EZDkB6H": ROOT / "output" / "showcase_3d" / "lichess_8EZDkB6H_hybrid3d.mp4",
}


def main() -> None:
    cfg = load_config()
    cfg.youtube_privacy = "public"
    cfg.enable_youtube_upload = True

    flow = InstalledAppFlow.from_client_secrets_file(str(cfg.credentials_path), YOUTUBE_SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    token_json = creds.to_json()
    cfg.youtube_token_path.write_text(token_json, encoding="utf-8")
    (cfg.root_dir / "credentials" / "token.json").write_text(token_json, encoding="utf-8")
    print("[reauth] Saved fresh YouTube token to youtube_token.json & token.json!", flush=True)

    db = SupabaseSync(cfg)
    for gid, mp4_path in LINEUP_FILES.items():
        res = db.client.table("videos").select("*").eq("game_id", gid).limit(1).execute()
        if not res.data:
            continue
        row = res.data[0]
        if row.get("youtube_video_id"):
            print(f"[skip] {gid} already on YT: {row['youtube_video_id']}")
            continue

        sched_for = row.get("scheduled_for")
        publish_at = None
        if sched_for:
            dt = datetime.fromisoformat(str(sched_for).replace("Z", "+00:00")).astimezone(timezone.utc)
            if dt > datetime.now(timezone.utc):
                publish_at = dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        meta = ViralMetadata(
            title=row["title"],
            description=row["description"],
            tags=row.get("tags") or [],
            instagram_caption=row.get("instagram_caption") or "",
            suggested_audio_mood=row.get("suggested_audio_mood") or "",
            roast_popup=row.get("roast_popup") or "",
            voiceover_intro="",
            voiceover_roast="",
            engagement_question=row.get("engagement_question") or "",
        )
        yt_id = upload_to_youtube(mp4_path, meta, cfg, publish_at=publish_at)
        if yt_id:
            db.client.table("videos").update(
                {"youtube_video_id": yt_id, "updated_at": datetime.now(timezone.utc).isoformat()}
            ).eq("game_id", gid).execute()
            mode = f"SCHEDULED @ {publish_at}" if publish_at else "LIVE PUBLIC"
            print(f"[YT OK] {gid} -> https://youtube.com/shorts/{yt_id} ({mode})", flush=True)


if __name__ == "__main__":
    main()

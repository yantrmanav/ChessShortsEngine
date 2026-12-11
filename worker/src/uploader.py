"""Zero-storage YouTube Shorts & Instagram Reels uploader + auto-pinned comments."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from src.config import AppConfig
from src.metadata_gen import ViralMetadata


YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


@dataclass
class UploadResult:
    youtube_video_id: str | None = None
    instagram_media_id: str | None = None
    status: str = "Rendered"  # "Rendered", "Private/Draft", "Published"


def get_youtube_service(cfg: AppConfig) -> Any:
    """Authenticate and return a YouTube Data API v3 resource."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = None
    token_path = cfg.youtube_token_path
    secrets_path = cfg.credentials_path

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), YOUTUBE_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not secrets_path.exists():
                raise FileNotFoundError(
                    f"Missing YouTube OAuth client_secrets.json at {secrets_path}"
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(secrets_path), YOUTUBE_SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def upload_to_youtube(
    mp4_path: Path,
    meta: ViralMetadata,
    cfg: AppConfig,
) -> str | None:
    """Upload MP4 to YouTube Shorts via videos().insert()."""
    if not cfg.enable_youtube_upload or not cfg.credentials_path.exists():
        return None

    from googleapiclient.http import MediaFileUpload

    youtube = get_youtube_service(cfg)
    body = {
        "snippet": {
            "title": meta.title,
            "description": meta.description,
            "tags": meta.tags,
            "categoryId": "20",  # Gaming
        },
        "status": {
            "privacyStatus": cfg.youtube_privacy,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(str(mp4_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    video_id = response.get("id")

    if video_id and cfg.youtube_privacy == "public" and meta.engagement_question:
        try:
            youtube.commentThreads().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": video_id,
                        "topLevelComment": {
                            "snippet": {"textOriginal": meta.engagement_question}
                        },
                    }
                },
            ).execute()
        except Exception as exc:
            print(f"[uploader] YouTube comment post skipped: {exc}")

    return video_id


def upload_to_instagram(
    mp4_path: Path,
    meta: ViralMetadata,
    cfg: AppConfig,
    presigned_url: str | None = None,
) -> str | None:
    """Upload Reel to Instagram via presigned B2 URL or direct Meta rupload."""
    if not cfg.enable_instagram_upload or not cfg.ig_user_id or not cfg.ig_access_token:
        return None

    base_graph = "https://graph.facebook.com/v21.0"
    if presigned_url:
        init_resp = requests.post(
            f"{base_graph}/{cfg.ig_user_id}/media",
            params={
                "media_type": "REELS",
                "video_url": presigned_url,
                "caption": meta.instagram_caption,
                "access_token": cfg.ig_access_token,
            },
            timeout=30,
        )
        init_resp.raise_for_status()
        container_id = init_resp.json()["id"]
    else:
        init_resp = requests.post(
            f"{base_graph}/{cfg.ig_user_id}/media",
            params={
                "media_type": "REELS",
                "upload_type": "resumable",
                "caption": meta.instagram_caption,
                "access_token": cfg.ig_access_token,
            },
            timeout=30,
        )
        init_resp.raise_for_status()
        init_data = init_resp.json()
        container_id = init_data["id"]
        upload_uri = init_data.get(
            "uri", f"https://rupload.facebook.com/ig-api-upload/v21.0/{container_id}"
        )

        file_size = os.path.getsize(mp4_path)
        with open(mp4_path, "rb") as f:
            up_resp = requests.post(
                upload_uri,
                headers={
                    "Authorization": f"OAuth {cfg.ig_access_token}",
                    "offset": "0",
                    "file_size": str(file_size),
                },
                data=f,
                timeout=120,
            )
        up_resp.raise_for_status()

    if not cfg.enable_instagram_publish:
        # Leave as uploaded Reel draft container without publishing publicly
        return container_id

    pub_resp = requests.post(
        f"{base_graph}/{cfg.ig_user_id}/media_publish",
        params={"creation_id": container_id, "access_token": cfg.ig_access_token},
        timeout=30,
    )
    pub_resp.raise_for_status()
    media_id = pub_resp.json().get("id")

    if media_id and meta.engagement_question:
        try:
            requests.post(
                f"{base_graph}/{media_id}/comments",
                params={"message": meta.engagement_question, "access_token": cfg.ig_access_token},
                timeout=15,
            )
        except Exception as exc:
            print(f"[uploader] Instagram comment post skipped: {exc}")

    return media_id


def upload_video(
    mp4_path: Path,
    meta: ViralMetadata,
    cfg: AppConfig,
    presigned_url: str | None = None,
) -> UploadResult:
    yt_id: str | None = None
    ig_id: str | None = None

    try:
        yt_id = upload_to_youtube(mp4_path, meta, cfg)
    except Exception as exc:
        print(f"[uploader] YouTube upload skipped/failed: {exc}")

    try:
        ig_id = upload_to_instagram(mp4_path, meta, cfg, presigned_url=presigned_url)
    except Exception as exc:
        print(f"[uploader] Instagram upload skipped/failed: {exc}")

    if (ig_id and cfg.enable_instagram_publish) or (yt_id and cfg.youtube_privacy == "public"):
        status = "Published"
    elif yt_id or ig_id:
        status = "Private/Draft"
    else:
        status = "Rendered"

    return UploadResult(youtube_video_id=yt_id, instagram_media_id=ig_id, status=status)

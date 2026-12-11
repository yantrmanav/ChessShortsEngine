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
    "https://www.googleapis.com/auth/youtube.readonly",
]


@dataclass
class UploadResult:
    youtube_video_id: str | None = None
    instagram_media_id: str | None = None
    facebook_video_id: str | None = None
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


def _resolve_ig_user_id(ig_user_id: str, access_token: str) -> str:
    """If ig_user_id is a Facebook Page ID, resolve its linked instagram_business_account.id."""
    if ig_user_id.startswith("1784"):
        return ig_user_id
    try:
        r = requests.get(
            f"https://graph.facebook.com/v21.0/{ig_user_id}",
            params={"fields": "instagram_business_account{id}", "access_token": access_token},
            timeout=10,
        )
        if r.ok:
            ig_acct = (r.json().get("instagram_business_account") or {}).get("id")
            if ig_acct:
                return str(ig_acct)
    except Exception:
        pass
    return ig_user_id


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
    ig_id = _resolve_ig_user_id(cfg.ig_user_id, cfg.ig_access_token)
    container_id: str | None = None
    if presigned_url:
        init_resp = requests.post(
            f"{base_graph}/{ig_id}/media",
            params={
                "media_type": "REELS",
                "video_url": presigned_url,
                "caption": meta.instagram_caption,
                "access_token": cfg.ig_access_token,
            },
            timeout=30,
        )
        if init_resp.ok:
            container_id = init_resp.json().get("id")
        else:
            print(f"[uploader] IG video_url init failed ({init_resp.status_code}: {init_resp.text}); trying resumable binary upload...")

    if not container_id:
        init_resp = requests.post(
            f"{base_graph}/{ig_id}/media",
            params={
                "media_type": "REELS",
                "upload_type": "resumable",
                "caption": meta.instagram_caption,
                "access_token": cfg.ig_access_token,
            },
            timeout=30,
        )
        if not init_resp.ok:
            raise RuntimeError(f"IG resumable init failed ({init_resp.status_code}): {init_resp.text}")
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
        if not up_resp.ok:
            raise RuntimeError(f"IG binary rupload failed ({up_resp.status_code}): {up_resp.text}")

    if not cfg.enable_instagram_publish:
        # Leave as uploaded Reel draft container without publishing publicly
        return container_id

    import time

    # Wait for Meta to finish downloading/processing the Reel container
    for _ in range(18):
        st_resp = requests.get(
            f"{base_graph}/{container_id}",
            params={"fields": "status_code", "access_token": cfg.ig_access_token},
            timeout=15,
        )
        if st_resp.status_code == 200:
            code = st_resp.json().get("status_code")
            if code == "FINISHED":
                break
            if code == "ERROR":
                raise RuntimeError(f"Instagram container processing error: {st_resp.text}")
        time.sleep(4)

    pub_resp = requests.post(
        f"{base_graph}/{ig_id}/media_publish",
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


def _resolve_fb_page_token(page_id: str, token: str) -> str:
    """If token is a User token, exchange it for the Page Access Token via /me/accounts."""
    try:
        r = requests.get(
            "https://graph.facebook.com/v21.0/me/accounts",
            params={"fields": "id,access_token", "access_token": token},
            timeout=10,
        )
        if r.ok:
            for page in r.json().get("data", []):
                if str(page.get("id")) == str(page_id) and page.get("access_token"):
                    return str(page["access_token"])
    except Exception:
        pass
    return token


def upload_to_facebook(
    mp4_path: Path,
    meta: ViralMetadata,
    cfg: AppConfig,
    presigned_url: str | None = None,
) -> str | None:
    """Publish Reel/Short video to Facebook Page (requires pages_manage_posts)."""
    if not cfg.enable_facebook_upload or not cfg.fb_page_id or not cfg.fb_access_token:
        return None

    base_graph = "https://graph.facebook.com/v21.0"
    page_token = _resolve_fb_page_token(cfg.fb_page_id, cfg.fb_access_token)
    if presigned_url:
        resp = requests.post(
            f"{base_graph}/{cfg.fb_page_id}/videos",
            data={
                "file_url": presigned_url,
                "title": meta.title,
                "description": meta.instagram_caption or meta.description,
                "access_token": page_token,
            },
            timeout=60,
        )
    else:
        with open(mp4_path, "rb") as f:
            resp = requests.post(
                f"{base_graph}/{cfg.fb_page_id}/videos",
                data={
                    "title": meta.title,
                    "description": meta.instagram_caption or meta.description,
                    "access_token": page_token,
                },
                files={"source": f},
                timeout=120,
            )
    if not resp.ok:
        raise RuntimeError(f"Facebook upload failed ({resp.status_code}): {resp.text}")
    return resp.json().get("id")


def upload_video(
    mp4_path: Path,
    meta: ViralMetadata,
    cfg: AppConfig,
    presigned_url: str | None = None,
) -> UploadResult:
    yt_id: str | None = None
    ig_id: str | None = None
    fb_id: str | None = None

    try:
        yt_id = upload_to_youtube(mp4_path, meta, cfg)
    except Exception as exc:
        print(f"[uploader] YouTube upload skipped/failed: {exc}")

    try:
        ig_id = upload_to_instagram(mp4_path, meta, cfg, presigned_url=presigned_url)
    except Exception as exc:
        print(f"[uploader] Instagram upload skipped/failed: {exc}")

    try:
        fb_id = upload_to_facebook(mp4_path, meta, cfg, presigned_url=presigned_url)
    except Exception as exc:
        print(f"[uploader] Facebook upload skipped/failed: {exc}")

    if (ig_id and cfg.enable_instagram_publish) or (yt_id and cfg.youtube_privacy == "public") or fb_id:
        status = "Published"
    elif yt_id or ig_id:
        status = "Private/Draft"
    else:
        status = "Rendered"

    return UploadResult(
        youtube_video_id=yt_id,
        instagram_media_id=ig_id,
        facebook_video_id=fb_id,
        status=status,
    )

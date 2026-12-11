"""Local OAuth2 browser helper to generate worker/credentials/token.json."""

from __future__ import annotations

import json
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow


SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

CREDENTIALS_DIR = Path(__file__).resolve().parent / "credentials"
CLIENT_SECRET_FILE = (
    CREDENTIALS_DIR
    / "client_secret_940990809062-5s9l6q7gfbcks02jr0ieb0o368cd6j49.apps.googleusercontent.com.json"
)
TOKEN_FILE = CREDENTIALS_DIR / "token.json"
YOUTUBE_TOKEN_FILE = CREDENTIALS_DIR / "youtube_token.json"


def main() -> None:
    if not CLIENT_SECRET_FILE.exists():
        raise FileNotFoundError(f"Missing client secret file: {CLIENT_SECRET_FILE}")

    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_FILE), SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    token_json = creds.to_json()

    TOKEN_FILE.write_text(token_json, encoding="utf-8")
    YOUTUBE_TOKEN_FILE.write_text(token_json, encoding="utf-8")

    parsed = json.loads(token_json)
    has_token = bool(parsed.get("token"))
    has_refresh = bool(parsed.get("refresh_token"))
    print(f"Saved {TOKEN_FILE}")
    print(f"Verified -> token: {has_token}, refresh_token: {has_refresh}")


if __name__ == "__main__":
    main()

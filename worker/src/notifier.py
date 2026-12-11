"""Windows 10/11 & macOS native desktop notifications."""

from __future__ import annotations

import platform
import subprocess
from pathlib import Path


def send_render_notification(
    video_path: Path,
    title: str,
    suggested_audio_mood: str,
    upload_status: str,
) -> None:
    system = platform.system()
    abs_video = video_path.resolve()
    abs_folder = abs_video.parent

    if system == "Windows":
        try:
            from winotify import Notification, audio

            toast = Notification(
                app_id="ChessShortsEngine",
                title=f"Chess Short Ready ({upload_status})",
                msg=f"{title}\nAudio Mood: {suggested_audio_mood}",
                duration="long",
            )
            toast.set_audio(audio.Default, loop=False)
            toast.add_actions(label="Play Video", launch=str(abs_video))
            toast.add_actions(label="Open Output Folder", launch=str(abs_folder))
            toast.show()
        except Exception as exc:
            print(f"[notifier] Windows notification skipped: {exc}")
    elif system == "Darwin":
        try:
            script = (
                f'display notification "{title} • {suggested_audio_mood} ({upload_status})" '
                f'with title "ChessShortsEngine" sound name "Glass"'
            )
            subprocess.run(["osascript", "-e", script], check=False)
        except Exception as exc:
            print(f"[notifier] macOS notification skipped: {exc}")

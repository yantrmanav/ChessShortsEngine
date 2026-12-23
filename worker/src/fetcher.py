"""Game fetching (live, backlog, GM fallback) and strict anonymization."""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import chess.pgn
import requests


USER_AGENT = "ChessShortsEngine/2.0 (contact: local-automation)"


@dataclass
class AnonymizedGame:
    game_id: str
    platform: str  # "lichess", "chesscom", "lichess_gm", or "local"
    pgn_text: str
    flip_board: bool
    user_color: str  # "white" or "black"
    user_rating: int | None
    opponent_rating: int | None
    time_control_label: str
    format_pill: str
    opening_name: str
    eco_code: str
    pgn_hash: str
    result_raw: str
    termination: str
    user_won: bool | None
    is_gm_fallback: bool = False

    @property
    def top_player_label(self) -> str:
        rating = f" ({self.opponent_rating})" if self.opponent_rating else ""
        return f"Opponent{rating}"

    @property
    def bottom_player_label(self) -> str:
        rating = f" ({self.user_rating})" if self.user_rating else ""
        return f"You{rating}"


def _infer_speed(base_sec: int, inc_sec: int) -> str:
    total = base_sec + 40 * inc_sec
    if total < 180:
        return "Bullet"
    if total < 600:
        return "Blitz"
    if total < 1800:
        return "Rapid"
    return "Classical"


def _format_time_control(raw_tc: str, speed: str = "") -> str:
    raw_tc = (raw_tc or "").strip()
    speed_title = speed.strip().title() if speed else ""

    if "+" in raw_tc:
        parts = raw_tc.split("+", 1)
        try:
            base_sec = int(parts[0])
            inc_sec = int(parts[1])
            mins = base_sec // 60 if base_sec >= 60 else base_sec
            unit = "" if base_sec >= 60 else "s"
            tc_str = f"{mins}{unit}+{inc_sec}"
            if not speed_title:
                speed_title = _infer_speed(base_sec, inc_sec)
            return f"{tc_str} {speed_title}".strip()
        except ValueError:
            pass
    elif raw_tc.isdigit():
        base_sec = int(raw_tc)
        mins = base_sec // 60 if base_sec >= 60 else base_sec
        tc_str = f"{mins}+0" if base_sec >= 60 else f"{base_sec}s"
        if not speed_title:
            speed_title = _infer_speed(base_sec, 0)
        return f"{tc_str} {speed_title}".strip()

    return speed_title or "Chess"


def _parse_int(val: Any) -> int | None:
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _infer_opening_from_game(pgn_game: chess.pgn.Game) -> str:
    """Fallback ECO/opening inference from early mainline moves when PGN omits Opening header."""
    board = pgn_game.board()
    sans: list[str] = []
    for move in list(pgn_game.mainline_moves())[:6]:
        sans.append(board.san(move))
        board.push(move)
    seq = " ".join(sans)
    if seq.startswith("e4 c5 2.") or seq.startswith("e4 c5"):
        return "Sicilian Defense"
    if seq.startswith("e4 c6"):
        return "Caro-Kann Defense"
    if seq.startswith("e4 e6"):
        return "French Defense"
    if seq.startswith("e4 d5"):
        return "Scandinavian Defense"
    if seq.startswith("e4 e5 Nf3 Nc6 Bb5"):
        return "Ruy Lopez"
    if seq.startswith("e4 e5 Nf3 Nc6 Bc4"):
        return "Italian Game"
    if seq.startswith("e4 e5 Nf3 d6"):
        return "Philidor Defense"
    if seq.startswith("e4 e5 f4"):
        return "King's Gambit"
    if seq.startswith("e4 e5 Nc3"):
        return "Vienna Game"
    if seq.startswith("e4 e5"):
        return "King's Pawn Game"
    if seq.startswith("d4 d5 c4"):
        return "Queen's Gambit"
    if seq.startswith("d4 d5 Bf4") or seq.startswith("d4 Nf6 Bf4"):
        return "London System"
    if seq.startswith("d4 Nf6 c4 g6"):
        return "King's Indian Defense"
    if seq.startswith("d4"):
        return "Queen's Pawn Game"
    if seq.startswith("c4"):
        return "English Opening"
    if seq.startswith("Nf3"):
        return "Reti Opening"
    return "Chess Game"


def _build_anonymized_game(
    game_id: str,
    platform: str,
    pgn_text: str,
    user_names: list[str],
    speed_hint: str = "",
    opening_hint: str = "",
    is_gm_fallback: bool = False,
) -> AnonymizedGame | None:
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        return None

    headers = game.headers
    variant = (headers.get("Variant") or "Standard").strip().lower()
    if variant not in ("", "standard") or game.board().uci_variant != "chess":
        return None
    white_name = (headers.get("White") or "").strip().lower()
    black_name = (headers.get("Black") or "").strip().lower()
    normalized_users = {u.strip().lower() for u in user_names if u.strip()}

    result_raw = headers.get("Result", "*")
    if is_gm_fallback:
        # Orient board to the winning side (or White if draw)
        if result_raw == "0-1":
            user_color = "black"
            flip_board = True
            user_rating = _parse_int(headers.get("BlackElo"))
            opp_rating = _parse_int(headers.get("WhiteElo"))
        else:
            user_color = "white"
            flip_board = False
            user_rating = _parse_int(headers.get("WhiteElo"))
            opp_rating = _parse_int(headers.get("BlackElo"))
    elif black_name in normalized_users and white_name not in normalized_users:
        user_color = "black"
        flip_board = True
        user_rating = _parse_int(headers.get("BlackElo"))
        opp_rating = _parse_int(headers.get("WhiteElo"))
    else:
        user_color = "white"
        flip_board = False
        user_rating = _parse_int(headers.get("WhiteElo"))
        opp_rating = _parse_int(headers.get("BlackElo"))

    if result_raw == "1-0":
        user_won = user_color == "white"
    elif result_raw == "0-1":
        user_won = user_color == "black"
    else:
        user_won = None

    format_pill = _format_time_control(headers.get("TimeControl", ""), speed=speed_hint)
    opening_name = (
        opening_hint
        or headers.get("Opening")
        or headers.get("ECOUrl", "").split("/")[-1].replace("-", " ")
        or _infer_opening_from_game(game)
    )
    eco_code = (headers.get("ECO") or "").strip()
    termination = headers.get("Termination", "Normal")

    if flip_board:
        game.headers["White"] = "Opponent"
        game.headers["Black"] = "You"
    else:
        game.headers["White"] = "You"
        game.headers["Black"] = "Opponent"

    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
    clean_pgn = game.accept(exporter)
    moves_only = chess.pgn.StringExporter(headers=False, variations=False, comments=False)
    pgn_hash = hashlib.sha256(game.accept(moves_only).encode("utf-8")).hexdigest()[:24]

    return AnonymizedGame(
        game_id=game_id,
        platform=platform,
        pgn_text=clean_pgn,
        flip_board=flip_board,
        user_color=user_color,
        user_rating=user_rating,
        opponent_rating=opp_rating,
        time_control_label=format_pill,
        format_pill=format_pill,
        opening_name=opening_name,
        eco_code=eco_code,
        pgn_hash=pgn_hash,
        result_raw=result_raw,
        termination=termination,
        user_won=user_won,
        is_gm_fallback=is_gm_fallback,
    )


def fetch_lichess_games(username: str, limit: int = 1, timeout: int = 20) -> list[AnonymizedGame]:
    if not username:
        return []
    url = f"https://lichess.org/api/games/user/{username}?max={limit}&pgnInJson=true&opening=true"
    headers = {"Accept": "application/x-ndjson", "User-Agent": USER_AGENT}
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()

    out: list[AnonymizedGame] = []
    for line in resp.text.splitlines():
        line = line.strip()
        if not line:
            continue
        data = json.loads(line)
        if data.get("status") in {"created", "started"}:
            continue
        pgn_text = data.get("pgn", "")
        if not pgn_text:
            continue
        parsed = _build_anonymized_game(
            game_id=f"lichess_{data['id']}",
            platform="lichess",
            pgn_text=pgn_text,
            user_names=[username],
            speed_hint=data.get("speed", ""),
            opening_hint=(data.get("opening") or {}).get("name", ""),
        )
        if parsed:
            out.append(parsed)
    return out


def fetch_chesscom_latest(username: str, timeout: int = 20) -> list[AnonymizedGame]:
    if not username:
        return []
    now = datetime.now(timezone.utc)
    url = f"https://api.chess.com/pub/player/{username}/games/{now.year}/{now.month:02d}"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    games = resp.json().get("games", [])
    if not games:
        return []
    latest = games[-1]
    pgn_text = latest.get("pgn", "")
    if not pgn_text:
        return []
    game_uuid = latest.get("uuid") or latest.get("url", "").rstrip("/").split("/")[-1]
    parsed = _build_anonymized_game(
        game_id=f"chesscom_{game_uuid}",
        platform="chesscom",
        pgn_text=pgn_text,
        user_names=[username],
        speed_hint=latest.get("time_class", ""),
    )
    return [parsed] if parsed else []


def fetch_chesscom_backlog(username: str, limit: int = 100, timeout: int = 20) -> list[AnonymizedGame]:
    if not username:
        return []
    archives_url = f"https://api.chess.com/pub/player/{username}/games/archives"
    resp = requests.get(archives_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    archives = list(reversed(resp.json().get("archives", [])))

    out: list[AnonymizedGame] = []
    for month_url in archives:
        if len(out) >= limit:
            break
        m_resp = requests.get(month_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        if m_resp.status_code != 200:
            continue
        for g in reversed(m_resp.json().get("games", [])):
            if len(out) >= limit:
                break
            pgn_text = g.get("pgn", "")
            if not pgn_text:
                continue
            game_uuid = g.get("uuid") or g.get("url", "").rstrip("/").split("/")[-1]
            parsed = _build_anonymized_game(
                game_id=f"chesscom_{game_uuid}",
                platform="chesscom",
                pgn_text=pgn_text,
                user_names=[username],
                speed_hint=g.get("time_class", ""),
            )
            if parsed:
                out.append(parsed)
    return out


def fetch_gm_fallback_games(channel: str = "blitz", limit: int = 5, timeout: int = 15) -> list[AnonymizedGame]:
    """Fetch recent top-rated Lichess TV bullet/blitz games as fallback content."""
    url = f"https://lichess.org/api/tv/{channel}?nb={limit}&pgnInJson=true"
    headers = {"Accept": "application/x-ndjson", "User-Agent": USER_AGENT}
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()

    out: list[AnonymizedGame] = []
    for line in resp.text.splitlines():
        line = line.strip()
        if not line:
            continue
        data = json.loads(line)
        pgn_text = data.get("pgn", "")
        if not pgn_text:
            continue
        parsed = _build_anonymized_game(
            game_id=f"gm_{data['id']}",
            platform="lichess_gm",
            pgn_text=pgn_text,
            user_names=[],
            speed_hint=data.get("speed", channel),
            opening_hint=(data.get("opening") or {}).get("name", ""),
            is_gm_fallback=True,
        )
        if parsed:
            out.append(parsed)
    return out


def fetch_live_games(
    lichess_user: str,
    chesscom_user: str,
    is_processed_fn: Any,
) -> list[AnonymizedGame]:
    results: list[AnonymizedGame] = []
    for fn, user in ((fetch_lichess_games, lichess_user), (fetch_chesscom_latest, chesscom_user)):
        if not user:
            continue
        try:
            for g in fn(user):
                if not is_processed_fn(g.game_id):
                    results.append(g)
        except Exception as exc:
            print(f"[fetcher] Warning polling {user}: {exc}")
    return results


def fetch_backlog_games(
    lichess_user: str,
    chesscom_user: str,
    limit: int,
    is_processed_fn: Any,
) -> list[AnonymizedGame]:
    half = max(1, limit // 2)
    candidates: list[AnonymizedGame] = []
    if lichess_user:
        try:
            candidates.extend(fetch_lichess_games(lichess_user, limit=half))
        except Exception as exc:
            print(f"[fetcher] Lichess backlog error: {exc}")
    if chesscom_user:
        try:
            candidates.extend(fetch_chesscom_backlog(chesscom_user, limit=half))
        except Exception as exc:
            print(f"[fetcher] Chess.com backlog error: {exc}")

    return [g for g in candidates if not is_processed_fn(g.game_id)][:limit]


def fetch_all_archive_games(
    lichess_user: str,
    chesscom_user: str,
    max_lichess: int = 2000,
    max_chesscom_months: int = 36,
) -> list[AnonymizedGame]:
    """Incrementally fetch historical archives (up to 4,000+ games) newest-first."""
    out: list[AnonymizedGame] = []
    if chesscom_user:
        try:
            out.extend(fetch_chesscom_backlog(chesscom_user, limit=max_chesscom_months * 150))
        except Exception as exc:
            print(f"[fetcher] Chess.com archive error: {exc}")
    if lichess_user:
        try:
            out.extend(fetch_lichess_games(lichess_user, limit=max_lichess, timeout=45))
        except Exception as exc:
            print(f"[fetcher] Lichess archive error: {exc}")
    return out


def load_pgn_file(pgn_path: str | Path, lichess_user: str, chesscom_user: str) -> AnonymizedGame:
    path = Path(pgn_path)
    pgn_text = path.read_text(encoding="utf-8")
    parsed = _build_anonymized_game(
        game_id=f"local_{path.stem}",
        platform="local",
        pgn_text=pgn_text,
        user_names=[lichess_user, chesscom_user],
    )
    if parsed is None:
        raise ValueError(f"Could not parse PGN from {path}")
    return parsed

"""Groq AI viral metadata, roast commentary & SEO generator with offline fallback."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any


SYSTEM_PROMPT = """You are an elite viral short-form chess creator (GothamChess / viral beat-chess Reels style) breaking channels out of 200-view jail.
Given a Stockfish game summary JSON (including video_archetype, video_genre, tactical_motif, eco_code, opening_name, blunder_maker, and user_won), choose the BEST matching framework from these 5 battle-tested viral hook archetypes and respond ONLY with valid JSON:
  1. PAUSE BEFORE DISASTER (MIDGAME_QUIZ / SACRIFICE_CASCADE / BRILLIANT_MATE): "99% of Players Miss This Back-Rank Mate 👀 #Shorts", flash "WHITE TO WIN IN 3 👀", debate CTA.
  2. GREED PUNISHMENT / FREE PIECE LIE (OPENING_TRAP_PUNISH / GREED_TRAP): "Never Take This Free Piece in Caro-Kann 💀 #Shorts", flash "HE THOUGHT IT WAS FREE 💀".
  3. EVAL ROLLERCOASTER / 1% COMEBACK (COMEBACK / CHAOS_COMEBACK): "Down Bad, Then THIS Happened... 🤯 #Shorts", flash "DEAD LOST → CHECKMATE".
  4. EGO COLLAPSE / GUESS THE ELO (THROW_ROAST / CHAOS_BLUNDER): "1 Move Destroyed His Entire Board 😭 #Shorts", flash "1 MOVE RUINED EVERYTHING".
  5. BULLET PANIC / IMPOSSIBLE SAVE (STALEMATE_TRAP / TIME_SCRAMBLE_CLUTCH / PAWN_PROMOTION_RACE): "0.8s Left and THIS Happened! 😱 #Shorts", flash "0 SECONDS LEFT ⏱️".

STRICT RULES:
- NEVER use engine jargon like "3000 CP", "1692 cp", "centipawns", or boring templates like "Spot the move 20 blunder!" or "Chess Game".
- Use natural human chess drama (free piece, back-rank mate, queen trap, mouse slip, 0s bullet).

Return ONLY valid JSON with these exact keys:
1. "title": Scroll-stopping curiosity-gap, disbelief, or challenge hook (MAX 55 chars INCLUDING " #Shorts").
2. "flash_hook_text": 3-5 uppercase words flashed on the cold-open climax frame at 0.0s (e.g. "HE THOUGHT IT WAS FREE 💀", "BLACK TO WIN IN 1 👀").
3. "cta_overlay": 3-5 word end-screen CTA designed to trigger comments & shares while looping (e.g. "COMMENT 'MATE' IF YOU SAW 👇", "GUESS THEIR ELO BELOW 👇", "WOULD YOU TAKE IT? 🤔").
4. "description": 1-line cliffhanger teaser mentioning the actual opening & motif + CTA question + 6 targeted hashtags.
5. "tags": List of exactly 15 high-volume, rotating YouTube SEO tags tailored to the archetype & opening.
6. "instagram_caption": Punchy 2-line Reels caption with a save/share CTA + 8 rotating hashtags.
7. "suggested_audio_mood": Short mood label (e.g. "8-Bit Mario Beat", "Cinematic Phonk").
8. "roast_popup": Savage, meme-style 3-5 word on-screen roast (self-roast if blunder_maker=="user" and user_won==false, else roast opponent).
9. "voiceover_intro": Ultra-punchy 8-13 word spoken hook for 0.15s that opens with disbelief or challenge.
10. "voiceover_roast": Punchy 6-10 word spoken reaction for the turning point.
11. "engagement_question": Debate-sparking pinned-comment question asking viewers for a number (Elo guess / move) or hot take.

Keep players 100% anonymous. Never invent usernames."""


@dataclass
class ViralMetadata:
    title: str
    description: str
    tags: list[str]
    instagram_caption: str
    suggested_audio_mood: str
    roast_popup: str
    voiceover_intro: str
    voiceover_roast: str
    engagement_question: str
    flash_hook_text: str = "WAIT FOR THE TWIST"
    cta_overlay: str = "COMMENT IF YOU SAW IT!"
    source: str = "fallback"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


DEFAULT_TAGS = [
    "chess",
    "chess shorts",
    "checkmate",
    "chess tactics",
    "chess puzzle",
    "blitz chess",
    "chess blunder",
    "chess comeback",
    "stockfish",
    "chess memes",
    "chess strategy",
    "chess endgame",
    "speed chess",
    "chess highlights",
    "shorts",
]


def _clamp_words(text: str, max_words: int) -> str:
    return " ".join(text.strip().split()[:max_words])


def _format_title(raw: str) -> str:
    clean = raw.replace("#Shorts", "").replace("#shorts", "").strip()
    max_hook_len = 55 - len(" #Shorts")
    if len(clean) > max_hook_len:
        clean = clean[: max_hook_len - 1].rstrip()
    return f"{clean} #Shorts"


def _deterministic_fallback(summary: dict[str, Any]) -> ViralMetadata:
    import random

    comeback = bool(summary.get("comeback"))
    threw_win = bool(summary.get("threw_win"))
    genre = str(summary.get("video_genre") or "CHAOS_BLUNDER")
    result = str(summary.get("result", "GAME OVER")).upper()
    blunder_move = int(summary.get("biggest_blunder_move") or 0)
    blunder_maker = str(summary.get("blunder_maker") or "none")
    user_won = summary.get("user_won")
    total_moves = int(summary.get("total_moves") or 0)
    opening = str(summary.get("opening_name") or "Chess")
    tc = str(summary.get("time_control") or "Blitz")

    if genre == "MIDGAME_QUIZ":
        hook = random.choice([
            "Did I WIN or LOSE from here?",
            "Pause and guess who won this!",
            "Can you read this crazy position?",
        ])
        mood = "Tense Cinematic"
    elif genre == "STALEMATE_TRAP":
        hook = random.choice([
            "The dirtiest stalemate trap ever!",
            "How did this end in STALEMATE?!",
            "Stolen draw from pure defeat!",
        ])
        mood = "Dark Lo-Fi"
    elif genre == "COMEBACK" or (comeback and result == "CHECKMATE"):
        hook = random.choice([
            "Insane comeback from dead lost!",
            "Why you NEVER resign in chess!",
            "Down bad, then THIS happened!",
        ])
        mood = "High-Tempo Phonk"
    elif genre == "THROW_ROAST" or threw_win:
        hook = random.choice([
            "How did I throw this winning game?!",
            "Painful choke in a won position!",
            "Up +6, then my brain left!",
        ])
        mood = "Dramatic Violin"
    elif genre == "MAGNUS_ENDGAME_SQUEEZE":
        hook = random.choice([
            "Magnus-style endgame squeeze!",
            "Converting a +0.6 edge like a GM!",
            "Pure endgame technique clinic!",
        ])
        mood = "Tense Cinematic"
    elif genre == "MAGNUS_SIDELINE_AMBUSH":
        hook = random.choice([
            f"{opening} sideline ambush!",
            "Taking them out of theory on move 2!",
            "Offbeat opening, total domination!",
        ])
        mood = "Dark Lo-Fi"
    elif genre == "OPENING_TRAP_PUNISH":
        hook = random.choice([
            f"{opening} trap punished!",
            "Never fall for this opening trap!",
            f"Refuted in {total_moves} moves!",
        ])
        mood = "High-Tempo Phonk"
    elif genre == "QUIET_MOVE_BOMB":
        hook = random.choice([
            "The quiet move that broke everything!",
            "No capture, no check, +3.0 swing!",
            "Silence before the checkmate storm!",
        ])
        mood = "Tense Cinematic"
    elif genre == "SACRIFICE_CASCADE":
        hook = random.choice([
            "Brilliant sacrifice cascade!",
            "Sacked the piece for pure mate!",
            "Calculated sacrifice from move 12!",
        ])
        mood = "High-Tempo Phonk"
    elif genre == "TIME_SCRAMBLE_CLUTCH":
        hook = random.choice([
            "Under 15 seconds & STILL won!",
            "Pure bullet time-scramble clutch!",
            "Zero clock, 100% instinct!",
        ])
        mood = "High-Tempo Phonk"
    elif genre == "PAWN_PROMOTION_RACE":
        hook = random.choice([
            "Insane pawn promotion race!",
            "Who queens first?!",
            "Passed pawn sprint to victory!",
        ])
        mood = "Tense Cinematic"
    elif genre == "BRILLIANT_MATE" or (result == "CHECKMATE" and total_moves <= 20):
        hook = random.choice([
            f"Brutal {total_moves}-move checkmate!",
            "99% miss this checkmate pattern!",
            "Calculated like a Grandmaster!",
        ])
        mood = "High-Tempo Phonk"
    archetype = str(summary.get("video_archetype") or "GREED_TRAP")
    motif = str(summary.get("tactical_motif") or "tactical blunder")
    eco = str(summary.get("eco_code") or "").strip()
    eco_str = f"[{eco}] " if eco else ""

    mood = "8-Bit Mario Beat"
    if archetype == "GUESS_THE_MOVE":
        hook = random.choice([
            f"99% Miss This {motif.title()}!",
            "Pause Before Move " + str(max(1, blunder_move or total_moves // 2)) + "...",
            "Only 1600+ ELO Finds This!",
        ])
        flash_hook = "CAN YOU FIND THE WIN?!"
        cta_overlay = "COMMENT THE WINNING MOVE!"
    elif archetype == "SPEEDRUN_MATE":
        hook = random.choice([
            f"How He Lost in {total_moves} Moves",
            "Why You NEVER Take That Pawn",
            f"Fastest {opening} Punishment!",
        ])
        flash_hook = f"OVER IN {total_moves} MOVES!"
        cta_overlay = "SEND TO A BLUNDER FRIEND!"
    elif archetype == "CHAOS_COMEBACK":
        hook = random.choice([
            "Dead Lost -> Forced Checkmate?!",
            "How Did The Eval Bar Flip?!",
            "Never Resign a Lost Game!",
        ])
        flash_hook = "WAIT FOR THIS COMEBACK!"
        cta_overlay = "WOULD YOU HAVE RESIGNED?"
    else:
        hook = random.choice([
            "He Thought It Was Free...",
            "1 Move Wrecked His Whole Board",
            "Watch The Eval Bar Explode!",
        ])
        flash_hook = "1 MOVE RUINED EVERYTHING!"
        cta_overlay = f"DID YOU SEE MOVE {max(1, blunder_move or total_moves)}?"

    if blunder_maker == "user" and user_won is False:
        roast = "MY BRAIN DISCONNECTED"
    elif blunder_maker == "opponent":
        roast = "BRO HUNG EVERYTHING"
    elif comeback:
        roast = "NEVER RESIGN MOMENT"
    else:
        roast = "PURE TACTICAL CHAOS"

    q_move = blunder_move if blunder_move > 0 else max(1, total_moves // 2)
    question = f"Move {q_move} ({motif}): did you spot it live or only with the eval bar?"
    vo_intro = f"{hook} Wait for move {q_move}."
    vo_roast = (
        "My brain completely left the building."
        if (blunder_maker == "user" and user_won is False)
        else "And boom — he fell straight into the trap!"
    )

    opening_tag = opening.lower().replace("'", "").replace("-", " ").strip()
    motif_tag = motif.lower().strip()
    rotating_tags = list(dict.fromkeys([
        "chess", "chess shorts", "chesstactics", opening_tag, motif_tag,
        "checkmate", "chesspuzzle", "blitzchess", "chessblunder", "chessmemes",
        "stockfish", "chesscomeback", "chessstrategy", "speedchess", "shorts",
    ]))[:15]

    title = _format_title(hook)
    description = (
        f"{eco_str}{opening} ({total_moves} moves) — {motif} flips everything. {question}\n"
        f"#chess #chesstactics #{opening_tag.replace(' ', '')} #checkmate #chesspuzzle #shorts"
    )
    ig_caption = (
        f"{hook}\n"
        f"{question}\n"
        f"{eco_str}{opening} • {tc} • {motif.title()}\n\n"
        f"#chess #chessreels #chesstactics #checkmate #chesspuzzle #blitzchess #chessmemes #chesslife"
    )
    return ViralMetadata(
        title=title,
        description=description,
        tags=rotating_tags,
        instagram_caption=ig_caption,
        suggested_audio_mood=mood,
        roast_popup=roast,
        voiceover_intro=vo_intro,
        voiceover_roast=vo_roast,
        engagement_question=question,
        flash_hook_text=flash_hook,
        cta_overlay=cta_overlay,
        source="fallback",
    )


def _collect_api_keys(prefix: str, primary: str = "") -> list[str]:
    """Collect one or many API keys from comma-separated or numbered env vars."""
    import os
    import re

    candidates: list[str] = []
    for raw in [primary, os.getenv(prefix, ""), os.getenv(f"{prefix}S", "")]:
        if raw:
            candidates.extend(p.strip() for p in re.split(r"[,;\n]+", raw) if p.strip())

    numbered = sorted(
        (k for k in os.environ if re.fullmatch(rf"{re.escape(prefix)}_?\d+", k)),
        key=lambda name: int(re.search(r"\d+$", name).group()),  # type: ignore[union-attr]
    )
    for env_name in numbered:
        val = os.getenv(env_name, "").strip()
        if val:
            candidates.extend(p.strip() for p in re.split(r"[,;\n]+", val) if p.strip())

    seen: set[str] = set()
    unique: list[str] = []
    for key in candidates:
        if key not in seen:
            seen.add(key)
            unique.append(key)
    return unique


def _parse_json_response(raw: str) -> dict[str, Any]:
    start_i, end_i = raw.find("{"), raw.rfind("}")
    if start_i != -1 and end_i != -1:
        return json.loads(raw[start_i : end_i + 1])
    return json.loads(raw)


def _call_groq_json(
    keys: list[str],
    models: tuple[str, ...],
    system_prompt: str,
    user_payload: dict[str, Any],
    temperature: float = 0.85,
    max_tokens: int = 1600,
) -> tuple[dict[str, Any] | None, str]:
    if not keys:
        return None, ""
    from groq import Groq

    for idx, key in enumerate(keys):
        client = Groq(api_key=key, timeout=15.0)
        for model_name in models:
            try:
                completion = client.chat.completions.create(
                    model=model_name,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": json.dumps(user_payload)},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                raw = completion.choices[0].message.content or ""
                return _parse_json_response(raw), f"groq:{model_name}"
            except Exception as exc:
                err_s = str(exc)
                if any(tok in err_s for tok in ("401", "invalid_api_key", "Invalid API Key")):
                    print(f"[metadata_gen] Groq key #{idx + 1} invalid; trying next key.")
                    break
                if any(tok in err_s for tok in ("model_not_found", "404", "429", "rate_limit_exceeded", "tokens")):
                    continue
                print(f"[metadata_gen] Groq error on {model_name} (key #{idx + 1}): {exc}")
                continue
    return None, ""


def _call_openrouter_json(
    keys: list[str],
    models: tuple[str, ...],
    system_prompt: str,
    user_payload: dict[str, Any],
    temperature: float = 0.85,
    max_tokens: int = 1600,
) -> tuple[dict[str, Any] | None, str]:
    if not keys:
        return None, ""
    import os
    import requests

    site_url = os.getenv("OPENROUTER_SITE_URL", "https://chessshortsengine.vercel.app").strip()
    site_name = os.getenv("OPENROUTER_SITE_NAME", "ChessShortsEngine").strip()

    for idx, key in enumerate(keys):
        for model_name in models:
            try:
                resp = requests.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {key}",
                        "HTTP-Referer": site_url,
                        "X-Title": site_name,
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model_name,
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": json.dumps(user_payload)},
                        ],
                    },
                    timeout=20,
                )
                if resp.status_code in (401, 403):
                    print(f"[metadata_gen] OpenRouter key #{idx + 1} unauthorized ({resp.status_code}); trying next key.")
                    break
                if resp.status_code == 402:
                    print(f"[metadata_gen] OpenRouter key #{idx + 1} insufficient credits on {model_name}; trying next.")
                    continue
                if resp.status_code in (404, 429) or resp.status_code >= 500:
                    continue
                resp.raise_for_status()
                body = resp.json()
                raw = body.get("choices", [{}])[0].get("message", {}).get("content", "")
                if raw:
                    return _parse_json_response(raw), f"openrouter:{model_name}"
            except Exception as exc:
                print(f"[metadata_gen] OpenRouter error on {model_name} (key #{idx + 1}): {exc}")
                continue
    return None, ""


def generate_metadata(
    summary: dict[str, Any],
    groq_api_key: str = "",
    openrouter_api_key: str = "",
) -> ViralMetadata:
    groq_keys = _collect_api_keys("GROQ_API_KEY", groq_api_key)
    openrouter_keys = _collect_api_keys("OPENROUTER_API_KEY", openrouter_api_key)

    groq_models = (
        "openai/gpt-oss-120b",
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "openai/gpt-oss-20b",
        "qwen/qwen3.8-27b",
    )
    openrouter_models = (
        "openai/gpt-4o-mini",
        "openai/gpt-4o",
        "meta-llama/llama-3.3-70b-instruct:free",
        "google/gemini-2.0-flash-001",
    )

    try:
        data, source = _call_groq_json(groq_keys, groq_models, SYSTEM_PROMPT, summary, temperature=0.85, max_tokens=1600)
        if data is None and openrouter_keys:
            print("[metadata_gen] Groq exhausted/unavailable; falling back to OpenRouter.")
            data, source = _call_openrouter_json(
                openrouter_keys, openrouter_models, SYSTEM_PROMPT, summary, temperature=0.85, max_tokens=1600
            )

        if data:
            title = _format_title(str(data.get("title", "")))
            description = str(data.get("description", "")).strip()
            tags = [str(t).strip() for t in (data.get("tags") or DEFAULT_TAGS)][:15]
            while len(tags) < 15:
                tags.append(DEFAULT_TAGS[len(tags) % len(DEFAULT_TAGS)])
            ig_caption = str(data.get("instagram_caption", "")).strip()
            mood = str(data.get("suggested_audio_mood", "High-Tempo Phonk")).strip()
            roast = _clamp_words(str(data.get("roast_popup", "PURE TACTICAL CHAOS")), 5)
            vo_intro = str(data.get("voiceover_intro", title)).strip()
            vo_roast = str(data.get("voiceover_roast", roast)).strip()
            question = str(data.get("engagement_question", "Would you have found this move?")).strip()
            flash_hook = _clamp_words(str(data.get("flash_hook_text", "WAIT FOR THE TWIST")), 6).upper()
            cta_overlay = _clamp_words(str(data.get("cta_overlay", "COMMENT IF YOU SAW IT!")), 6).upper()

            if title and description and ig_caption:
                return ViralMetadata(
                    title=title,
                    description=description,
                    tags=tags,
                    instagram_caption=ig_caption,
                    suggested_audio_mood=mood,
                    roast_popup=roast,
                    voiceover_intro=vo_intro,
                    voiceover_roast=vo_roast,
                    engagement_question=question,
                    flash_hook_text=flash_hook or "WAIT FOR THE TWIST",
                    cta_overlay=cta_overlay or "COMMENT IF YOU SAW IT!",
                    source=source or "groq",
                )
    except Exception as exc:
        print(f"[metadata_gen] AI metadata unavailable ({exc}); using deterministic fallback.")

    return _deterministic_fallback(summary)


def refresh_title_with_groq(
    old_title: str,
    opening: str,
    groq_api_key: str = "",
    openrouter_api_key: str = "",
) -> str:
    """Generate a higher-curiosity title for underperforming Shorts (<500 views after 12h)."""
    groq_keys = _collect_api_keys("GROQ_API_KEY", groq_api_key)
    openrouter_keys = _collect_api_keys("OPENROUTER_API_KEY", openrouter_api_key)
    sys_prompt = 'Return JSON {"title": "..."} with a higher-curiosity chess Shorts title (max 45 chars, no hashtags).'
    payload = {"old_title": old_title, "opening": opening}

    try:
        data, _ = _call_groq_json(
            groq_keys,
            ("llama-3.3-70b-versatile", "llama-3.1-8b-instant"),
            sys_prompt,
            payload,
            temperature=0.85,
            max_tokens=80,
        )
        if data is None and openrouter_keys:
            data, _ = _call_openrouter_json(
                openrouter_keys,
                ("openai/gpt-4o-mini", "openai/gpt-4o", "meta-llama/llama-3.3-70b-instruct:free"),
                sys_prompt,
                payload,
                temperature=0.85,
                max_tokens=80,
            )
        if data:
            new_raw = str(data.get("title", "")).strip()
            if new_raw:
                return _format_title(new_raw)
    except Exception:
        pass
    return _format_title(f"99% miss this {opening} tactic")

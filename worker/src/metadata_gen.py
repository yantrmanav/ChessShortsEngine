"""Groq AI viral metadata, roast commentary & SEO generator with offline fallback."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any


SYSTEM_PROMPT = """You are a viral short-form chess content strategist and meme-savvy chess commentator.
Given a Stockfish game summary JSON (including video_archetype, tactical_motif, eco_code, opening_name, blunder_maker, and user_won), respond ONLY with valid JSON containing these exact keys:
1. "title": Sharpest curiosity-gap, punishment, or challenge hook (MAX 55 chars INCLUDING " #Shorts" at the end). NEVER use generic templates like "Insane Chess Game #42".
2. "description": 1-line game teaser mentioning the opening & tactical motif + 6 targeted hashtags.
3. "tags": List of exactly 15 high-volume, rotating YouTube SEO tags tailored to the archetype & opening.
4. "instagram_caption": Punchy 2-line Reels caption with line breaks and 8 rotating hashtags.
5. "suggested_audio_mood": Short mood label (e.g. "High-Tempo Phonk", "Tense Suspense").
6. "roast_popup": Savage, meme-style 3-5 word on-screen roast (self-roast if blunder_maker=="user" and user_won==false, else roast the opponent).
7. "voiceover_intro": Punchy 1-sentence spoken hook for 0.2s.
8. "voiceover_roast": Punchy 1-sentence spoken roast for the turning point.
9. "engagement_question": Specific pinned-comment question referencing the move/motif (e.g. "Did you spot move 14 before the eval bar flipped?").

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

    # 3 distinct title angles per archetype (under 55 chars with #Shorts)
    if archetype == "GUESS_THE_MOVE":
        hook = random.choice([
            "Can You Spot the Mate in 3?",
            "99% of Players Miss This Sacrifice",
            f"Pause & Find This {motif.title()}!",
        ])
        mood = "Tense Suspense"
    elif archetype == "SPEEDRUN_MATE":
        hook = random.choice([
            f"Checkmate in {total_moves} Moves!",
            "The Move That Made Him Resign",
            f"{opening} Trap Ended It Fast!",
        ])
        mood = "High-Tempo Phonk"
    elif archetype == "CHAOS_COMEBACK":
        hook = random.choice([
            "Down -7.0, Then THIS Happened!",
            "Why Grandmasters Never Resign",
            "0 to 100 Eval Bar Rollercoaster!",
        ])
        mood = "High-Tempo Phonk"
    else:
        hook = random.choice([
            "Bro Thought He Won a Free Queen...",
            "1 Mistake Destroyed His Board",
            "Why GMs NEVER Take This Pawn",
        ])
        mood = "Tense Cinematic"

    if blunder_maker == "user" and user_won is False:
        roast = "MY BRAIN DISCONNECTED"
    elif blunder_maker == "opponent":
        roast = "BRO HUNG EVERYTHING"
    elif comeback:
        roast = "NEVER RESIGN MOMENT"
    else:
        roast = "PURE TACTICAL CHAOS"

    q_move = blunder_move if blunder_move > 0 else max(1, total_moves // 2)
    question = f"Did you spot move {q_move} ({motif}) before the eval bar flipped?"
    vo_intro = f"{hook} Watch this {opening} {motif}."
    vo_roast = (
        "My brain completely disconnected right here."
        if (blunder_maker == "user" and user_won is False)
        else "And that right there is an absolute blunder."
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
        f"{eco_str}{opening} ({total_moves} moves) — {motif} decides it all.\n"
        f"#chess #chesstactics #{opening_tag.replace(' ', '')} #checkmate #chesspuzzle #shorts"
    )
    ig_caption = (
        f"{hook}\n"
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
        source="fallback",
    )


def generate_metadata(summary: dict[str, Any], groq_api_key: str = "") -> ViralMetadata:
    if not groq_api_key:
        return _deterministic_fallback(summary)

    try:
        from groq import Groq

        client = Groq(api_key=groq_api_key, timeout=15.0)
        completion = None
        for model_name in (
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "qwen/qwen3.8-27b",
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ):
            try:
                completion = client.chat.completions.create(
                    model=model_name,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": json.dumps(summary)},
                    ],
                    temperature=0.85,
                    max_tokens=1600,
                )
                break
            except Exception as model_exc:
                err_s = str(model_exc)
                if any(tok in err_s for tok in ("model_not_found", "404", "429", "rate_limit_exceeded", "tokens")):
                    continue
                raise
        if completion is None:
            raise RuntimeError("No accessible Groq model")
        raw = completion.choices[0].message.content or ""
        start_i, end_i = raw.find("{"), raw.rfind("}")
        data = json.loads(raw[start_i : end_i + 1]) if (start_i != -1 and end_i != -1) else json.loads(raw)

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
                source="groq",
            )
    except Exception as exc:
        print(f"[metadata_gen] Groq unavailable ({exc}); using deterministic fallback.")

    return _deterministic_fallback(summary)


def refresh_title_with_groq(old_title: str, opening: str, groq_api_key: str = "") -> str:
    """Generate a higher-curiosity title for underperforming Shorts (<500 views after 12h)."""
    if not groq_api_key:
        return _format_title(f"99% miss this {opening} tactic")
    try:
        from groq import Groq

        client = Groq(api_key=groq_api_key, timeout=12.0)
        completion = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {
                    "role": "system",
                    "content": 'Return JSON {"title": "..."} with a higher-curiosity chess Shorts title (max 45 chars, no hashtags).',
                },
                {
                    "role": "user",
                    "content": json.dumps({"old_title": old_title, "opening": opening}),
                },
            ],
            temperature=0.85,
            max_tokens=80,
            response_format={"type": "json_object"},
        )
        data = json.loads(completion.choices[0].message.content or "{}")
        new_raw = str(data.get("title", "")).strip()
        if new_raw:
            return _format_title(new_raw)
    except Exception:
        pass
    return _format_title(f"99% miss this {opening} tactic")

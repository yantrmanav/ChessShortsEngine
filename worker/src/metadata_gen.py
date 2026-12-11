"""Groq AI viral metadata, roast commentary & SEO generator with offline fallback."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any


SYSTEM_PROMPT = """You are a viral short-form chess content strategist and meme-savvy chess commentator.
Given a Stockfish game summary JSON (including blunder_maker and user_won), respond ONLY with valid JSON containing these exact keys:
1. "title": High-curiosity hook (max 55 chars including " #Shorts" at the end).
2. "description": 1-line game teaser + opening name + 6 targeted hashtags (#chess #chessedits #checkmate #chesspuzzle #blitzchess #shorts).
3. "tags": List of exactly 15 high-volume YouTube SEO tags (strings).
4. "instagram_caption": Punchy 2-line Reels caption with line breaks and 8 hashtags.
5. "suggested_audio_mood": Short mood label (e.g. "High-Tempo Phonk" or "Tense Cinematic").
6. "roast_popup": Savage, meme-style 3-5 word on-screen roast (self-roast if blunder_maker=="user" and user_won==false, else roast the opponent).
7. "voiceover_intro": Punchy 1-sentence spoken hook for 0.2s.
8. "voiceover_roast": Punchy 1-sentence spoken roast for the blunder freeze-frame.
9. "engagement_question": Controversial/tactical question about the blunder move to pin in the comments.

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
    else:
        hook = random.choice([
            f"Move {blunder_move or 10} broke the eval bar!",
            f"Wild {tc} tactical rollercoaster!",
            "One single move flipped everything!",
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
    question = f"Did you spot the winning tactic around move {q_move}, or would you have missed it under time pressure?"
    vo_intro = f"{hook} Watch this {opening} clash."
    vo_roast = (
        "My brain completely disconnected right here."
        if (blunder_maker == "user" and user_won is False)
        else "And that right there is an absolute blunder."
    )

    title = _format_title(hook)
    description = (
        f"Watch this wild {opening} finish!\n"
        f"#chess #chessedits #checkmate #chesspuzzle #blitzchess #shorts"
    )
    ig_caption = (
        f"{hook}\n"
        f"Opening: {opening} • {tc}\n\n"
        f"#chess #chessreels #checkmate #chesspuzzle #chesstactics #blitzchess #chessmemes #chesslife"
    )
    return ViralMetadata(
        title=title,
        description=description,
        tags=DEFAULT_TAGS[:15],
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
                if "model_not_found" in str(model_exc) or "404" in str(model_exc):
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

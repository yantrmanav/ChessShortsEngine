"""Stockfish tactical analyzer, excitement filter, Chaos Eval Bar & pacing engine."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any

import chess
import chess.engine
import chess.pgn

from src.config import EngineConfig, VideoConfig
from src.fetcher import AnonymizedGame


MATE_SCORE_CP = 1500


@dataclass
class AnalyzedMove:
    ply: int
    move_number: int
    is_white: bool
    uci: str
    san: str
    from_square: int
    to_square: int
    piece_symbol: str
    is_capture: bool
    is_check: bool
    is_castle: bool
    is_promotion: bool
    promotion_piece: str | None
    fen_before: str
    fen_after: str
    eval_before_cp: int
    eval_after_cp: int
    cp_loss: int
    eval_swing_cp: int
    classification: str  # "normal", "capture", "check", "inaccuracy", "mistake", "blunder", "great", "brilliant", "checkmate"
    badge: str | None    # "??", "?", "?!", "!", "!!", "#", or None
    best_move_uci: str | None
    refutation_uci: str | None
    duration_sec: float
    freeze_before_sec: float = 0.0
    is_puzzle_hook: bool = False
    is_checkmate_approach: bool = False
    screen_shake: bool = False
    shockwave: bool = False
    is_long_slide: bool = False
    checker_square: int | None = None
    telegraph_square: int | None = None
    camera_zoom_peak: float = 1.0
    tactical_arrow: tuple[int, int, str] | None = None
    chaos_active: bool = False
    story_cue: str = ""


@dataclass
class GameAnalysis:
    game: AnonymizedGame
    moves: list[AnalyzedMove] = field(default_factory=list)
    result_banner: str = "GAME OVER"
    end_hold_sec: float = 1.8
    total_duration_sec: float = 0.0
    is_exciting: bool = True
    excitement_score: int = 0
    blunder_maker: str = "none"  # "user", "opponent", or "none"
    video_genre: str = "CHAOS_BLUNDER"
    video_archetype: str = "GREED_TRAP"  # "GREED_TRAP", "GUESS_THE_MOVE", "CHAOS_COMEBACK", "SPEEDRUN_MATE"
    tactical_motif: str = "tactical blunder"
    midgame_quiz_banner: str = ""
    puzzle_timestamp_sec: float | None = None
    flash_hook_sec: float = 1.35
    flash_hook_move_index: int = 0
    summary_json: dict[str, Any] = field(default_factory=dict)


def _score_to_cp(score: chess.engine.PovScore) -> int:
    white_score = score.white()
    if white_score.is_mate():
        mate_in = white_score.mate()
        return MATE_SCORE_CP if (mate_in is not None and mate_in > 0) else -MATE_SCORE_CP
    cp = white_score.score(mate_score=MATE_SCORE_CP)
    return int(max(-MATE_SCORE_CP, min(MATE_SCORE_CP, cp or 0)))


def _determine_result_banner(board: chess.Board, game: AnonymizedGame) -> str:
    if board.is_checkmate():
        return "CHECKMATE"
    if board.is_stalemate() or board.is_insufficient_material() or board.can_claim_draw():
        return "DRAW"
    term = (game.termination or "").lower()
    if "time" in term:
        return "TIMEOUT"
    if game.result_raw == "1/2-1/2":
        return "DRAW"
    if "resign" in term or "normal" in term:
        return "RESIGNATION"
    return "GAME OVER"


def analyze_game(
    game: AnonymizedGame,
    engine_cfg: EngineConfig,
    video_cfg: VideoConfig,
    stockfish_path: str,
    min_eval_swing_to_render: int = 150,
) -> GameAnalysis:
    pgn_game = chess.pgn.read_game(io.StringIO(game.pgn_text))
    if pgn_game is None:
        raise ValueError("Invalid PGN provided to analyzer.")

    board = pgn_game.board()
    mainline_moves = list(pgn_game.mainline_moves())
    if not mainline_moves:
        raise ValueError("PGN contains no moves.")

    analyzed_moves: list[AnalyzedMove] = []
    limit = chess.engine.Limit(depth=min(12, engine_cfg.depth), time=0.03)

    engine = chess.engine.SimpleEngine.popen_uci(stockfish_path)
    try:
        engine.configure({"Threads": engine_cfg.threads, "Hash": engine_cfg.hash_mb})

        info_start = engine.analyse(board, limit)
        prev_eval = _score_to_cp(info_start["score"])
        prev_best_move: chess.Move | None = (
            info_start["pv"][0] if info_start.get("pv") else None
        )

        biggest_blunder_move = 0
        biggest_blunder_cp = 0
        blunder_maker = "none"
        max_eval_swing = 0
        swing_250_count = 0
        chaos_active = False
        had_deficit = False
        had_lead = False
        comeback = False
        threw_win = False
        has_promotion = False
        has_quiet_bomb = False
        has_opening_trap = False
        has_sacrifice_cascade = False
        has_endgame_squeeze = False
        min_clock_sec: float | None = None
        user_sign = 1 if game.user_color == "white" else -1

        node = pgn_game
        for idx, move in enumerate(mainline_moves):
            node = node.variation(move) if node.variations else node
            clk_match = re.search(r"\[%clk\s+(\d+):(\d+):(\d+(?:\.\d+)?)\]", node.comment or "")
            if clk_match:
                clk_sec = (
                    int(clk_match.group(1)) * 3600
                    + int(clk_match.group(2)) * 60
                    + float(clk_match.group(3))
                )
                if min_clock_sec is None or clk_sec < min_clock_sec:
                    min_clock_sec = clk_sec
            ply = idx + 1
            move_number = (idx // 2) + 1
            is_white = board.turn == chess.WHITE
            fen_before = board.fen()
            san = board.san(move)
            is_capture = board.is_capture(move)
            is_castle = board.is_castling(move)
            piece = board.piece_at(move.from_square)
            piece_symbol = piece.symbol() if piece else "P"
            is_promotion = move.promotion is not None
            promo_piece = (
                chess.piece_symbol(move.promotion).upper() if move.promotion else None
            )

            board.push(move)
            fen_after = board.fen()
            is_check = board.is_check()

            info_after = engine.analyse(board, limit)
            curr_eval = _score_to_cp(info_after["score"])
            next_best_move: chess.Move | None = (
                info_after["pv"][0] if info_after.get("pv") else None
            )

            cp_loss = max(0, prev_eval - curr_eval) if is_white else max(0, curr_eval - prev_eval)
            eval_swing = abs(curr_eval - prev_eval)
            if eval_swing > max_eval_swing:
                max_eval_swing = eval_swing

            if eval_swing > 250:
                swing_250_count += 1
                if swing_250_count >= 2:
                    chaos_active = True

            user_eval = curr_eval * user_sign
            if user_eval <= -250:
                had_deficit = True
            if user_eval >= 250:
                had_lead = True
            if had_deficit and game.user_won is True and user_eval >= 150:
                comeback = True
            if had_lead and game.user_won is False and user_eval <= -150:
                threw_win = True

            classification = "normal"
            badge: str | None = None
            duration = 0.22
            screen_shake = False
            shockwave = is_capture
            zoom_peak = 1.0
            tactical_arrow: tuple[int, int, str] | None = None
            telegraph_sq: int | None = None
            checker_sq: int | None = None

            df = abs(chess.square_file(move.to_square) - chess.square_file(move.from_square))
            dr = abs(chess.square_rank(move.to_square) - chess.square_rank(move.from_square))
            is_long_slide = piece_symbol.upper() in {"R", "B", "Q"} and max(df, dr) >= 4

            if is_check:
                checkers = board.checkers()
                checker_sq = next(iter(checkers), move.to_square)

            is_best = prev_best_move is not None and move == prev_best_move
            was_sharp = abs(prev_eval) < 500
            mover_is_user = (is_white and game.user_color == "white") or (
                not is_white and game.user_color == "black"
            )

            if is_promotion:
                has_promotion = True
            if not is_capture and not is_check and eval_swing >= 250 and is_best:
                has_quiet_bomb = True
            if 7 <= ply <= 30 and (eval_swing >= 250 or cp_loss > 250):
                has_opening_trap = True
            if is_capture and eval_swing >= 200 and is_best:
                has_sacrifice_cascade = True

            # Endgame squeeze check: <= 14 pieces, small +0.4 to +1.3 user edge converted to win
            piece_count = len(board.piece_map())
            if piece_count <= 14 and 40 <= user_eval <= 130 and game.user_won is True:
                has_endgame_squeeze = True

            if board.is_checkmate():
                classification = "checkmate"
                badge = "#"
                duration = 1.3
                zoom_peak = 1.22
                screen_shake = True
            elif cp_loss > 200:
                classification = "blunder"
                badge = "??"
                duration = 1.25
                zoom_peak = 1.20
                telegraph_sq = move.to_square
                if cp_loss > biggest_blunder_cp:
                    biggest_blunder_cp = cp_loss
                    biggest_blunder_move = move_number
                    blunder_maker = "user" if mover_is_user else "opponent"
                if next_best_move is not None:
                    tactical_arrow = (
                        next_best_move.from_square,
                        next_best_move.to_square,
                        "red",
                    )
            elif is_best and was_sharp and (eval_swing >= 120 or is_check):
                classification = "brilliant" if (is_capture and eval_swing >= 200) else "great"
                badge = "!!" if classification == "brilliant" else "!"
                duration = 1.2
                zoom_peak = 1.18
                telegraph_sq = move.to_square
                tactical_arrow = (move.from_square, move.to_square, "green")
            elif 110 < cp_loss <= 200:
                classification = "mistake"
                badge = "?"
                duration = 0.52
                telegraph_sq = move.to_square
            elif 65 <= cp_loss <= 110:
                classification = "inaccuracy"
                badge = "?!"
                duration = 0.45
            elif is_check or is_capture:
                classification = "check" if is_check else "capture"
                duration = 0.48
                screen_shake = True
            elif move_number <= 8:
                duration = 0.17

            analyzed_moves.append(
                AnalyzedMove(
                    ply=ply,
                    move_number=move_number,
                    is_white=is_white,
                    uci=move.uci(),
                    san=san,
                    from_square=move.from_square,
                    to_square=move.to_square,
                    piece_symbol=piece_symbol,
                    is_capture=is_capture,
                    is_check=is_check,
                    is_castle=is_castle,
                    is_promotion=is_promotion,
                    promotion_piece=promo_piece,
                    fen_before=fen_before,
                    fen_after=fen_after,
                    eval_before_cp=prev_eval,
                    eval_after_cp=curr_eval,
                    cp_loss=cp_loss,
                    eval_swing_cp=eval_swing,
                    classification=classification,
                    badge=badge,
                    best_move_uci=prev_best_move.uci() if prev_best_move else None,
                    refutation_uci=next_best_move.uci() if next_best_move else None,
                    duration_sec=duration,
                    screen_shake=screen_shake,
                    shockwave=shockwave,
                    is_long_slide=is_long_slide,
                    checker_square=checker_sq,
                    telegraph_square=telegraph_sq,
                    camera_zoom_peak=zoom_peak,
                    tactical_arrow=tactical_arrow,
                    chaos_active=chaos_active,
                )
            )
            prev_eval = curr_eval
            prev_best_move = next_best_move
    finally:
        engine.quit()

    # Freeze-Frame Puzzle Hook before highest-eval-swing winning move (! or !!)
    winning_candidates = [m for m in analyzed_moves if m.classification in {"great", "brilliant"}]
    if winning_candidates:
        best_moment = max(winning_candidates, key=lambda m: m.eval_swing_cp)
        best_moment.is_puzzle_hook = True
        best_moment.freeze_before_sec = 1.2
        best_moment.duration_sec = max(best_moment.duration_sec, 1.1)

    result_banner = _determine_result_banner(board, game)
    if board.is_checkmate() and analyzed_moves:
        for m in analyzed_moves[-3:]:
            m.is_checkmate_approach = True

    end_hold = 1.85
    total_moves = analyzed_moves[-1].move_number if analyzed_moves else 0
    is_stalemate = board.is_stalemate()
    is_fast_mate = result_banner == "CHECKMATE" and total_moves < 25
    is_exciting = max_eval_swing >= min_eval_swing_to_render or is_fast_mate or is_stalemate
    excitement_score = max_eval_swing + (300 if is_fast_mate else 0) + (250 if is_stalemate else 0) + (200 if comeback else 0)

    # Determine diverse viral video genre (13 genres)
    first_two_sans = [m.san for m in analyzed_moves[:2]]
    is_sideline = any(s in {"Nf3", "c4", "d3", "g3", "b3"} for s in first_two_sans)
    midgame_quiz_banner = ""
    if is_stalemate or (result_banner == "DRAW" and had_deficit):
        video_genre = "STALEMATE_TRAP"
    elif min_clock_sec is not None and min_clock_sec < 15.0 and len(analyzed_moves) >= 20:
        video_genre = "TIME_SCRAMBLE_CLUTCH"
    elif has_promotion and len(analyzed_moves) >= 25:
        video_genre = "PAWN_PROMOTION_RACE"
    elif comeback:
        video_genre = "COMEBACK"
    elif threw_win and blunder_maker == "user":
        video_genre = "THROW_ROAST"
    elif has_opening_trap:
        video_genre = "OPENING_TRAP_PUNISH"
    elif has_quiet_bomb:
        video_genre = "QUIET_MOVE_BOMB"
    elif has_sacrifice_cascade:
        video_genre = "SACRIFICE_CASCADE"
    elif has_endgame_squeeze:
        video_genre = "MAGNUS_ENDGAME_SQUEEZE"
    elif is_sideline and game.user_won is True:
        video_genre = "MAGNUS_SIDELINE_AMBUSH"
    elif (
        len(analyzed_moves) >= 22
        and abs(sum(ord(c) for c in game.game_id)) % 4 == 0
    ):
        turning_idx = max(
            12,
            min(
                len(analyzed_moves) - 8,
                max(range(len(analyzed_moves)), key=lambda i: analyzed_moves[i].eval_swing_cp),
            ),
        )
        analyzed_moves = analyzed_moves[turning_idx:]
        analyzed_moves[0].freeze_before_sec = 2.5
        analyzed_moves[0].is_puzzle_hook = True
        video_genre = "MIDGAME_QUIZ"
        midgame_quiz_banner = "DID I WIN OR LOSE FROM HERE?"
    elif result_banner == "CHECKMATE":
        video_genre = "BRILLIANT_MATE"
    else:
        video_genre = "CHAOS_BLUNDER"

    # Select Storytelling Archetype (A: GREED_TRAP, B: GUESS_THE_MOVE, C: CHAOS_COMEBACK, D: SPEEDRUN_MATE)
    winning_candidates = [m for m in analyzed_moves if m.classification in {"great", "brilliant"}]
    if result_banner == "CHECKMATE" and total_moves < 15:
        video_archetype = "SPEEDRUN_MATE"
        for m in analyzed_moves:
            if m.classification in {"normal", "capture", "check"}:
                m.duration_sec = 0.211
    elif swing_250_count >= 2 or comeback:
        video_archetype = "CHAOS_COMEBACK"
    elif winning_candidates:
        video_archetype = "GUESS_THE_MOVE"
        best_moment = max(winning_candidates, key=lambda m: m.eval_swing_cp)
        best_moment.is_puzzle_hook = True
        best_moment.freeze_before_sec = 2.5
        best_moment.duration_sec = max(best_moment.duration_sec, 1.268)
        side_label = "White" if best_moment.is_white else "Black"
        midgame_quiz_banner = f"{side_label.upper()} TO MOVE & WIN — PAUSE!"
    else:
        video_archetype = "GREED_TRAP"
        blunder_candidates = [m for m in analyzed_moves if m.classification == "blunder"]
        if blunder_candidates:
            worst = max(blunder_candidates, key=lambda m: m.cp_loss)
            worst.is_puzzle_hook = True
            worst.freeze_before_sec = 1.268
            worst.duration_sec = max(worst.duration_sec, 1.268)

    # Pick Climax Flash-Hook move for 0.0s cold open (in media res)
    flash_hook_sec = 1.35 if getattr(video_cfg, "enable_flash_hook_intro", True) and len(analyzed_moves) >= 6 else 0.0
    flash_hook_move_index = 0
    if analyzed_moves:
        for i, m in enumerate(analyzed_moves):
            if m.is_puzzle_hook:
                flash_hook_move_index = i
                break
        else:
            flash_hook_move_index = max(
                range(len(analyzed_moves)),
                key=lambda i: (analyzed_moves[i].eval_swing_cp, 1 if analyzed_moves[i].classification == "checkmate" else 0),
            )

    # Beat-quantized timing & tight budget fit (142 BPM = 0.4225s beat, 0.2113s 8th note)
    _fit_duration_budget(
        analyzed_moves,
        end_hold=end_hold + flash_hook_sec,
        min_dur=video_cfg.target_min_duration,
        max_dur=video_cfg.target_max_duration,
    )

    # Assign dynamic Hormozi-style pattern-interrupt story cues across the timeline
    for idx_m, m in enumerate(analyzed_moves):
        if m.classification == "checkmate":
            m.story_cue = "CHECKMATE!! GG"
        elif m.is_puzzle_hook:
            m.story_cue = "THE TURNING POINT"
        elif m.classification == "blunder":
            m.story_cue = f"MOVE {m.move_number} DISASTER"
        elif m.classification in {"brilliant", "great"}:
            m.story_cue = "GENIUS FIND!!"
        elif m.is_check:
            m.story_cue = "CHECK!!"
        elif idx_m == max(2, flash_hook_move_index - 3) and flash_hook_move_index >= 5:
            m.story_cue = "WATCH CLOSELY..."

    # Compute exact timestamp of puzzle freeze-frame for TTS roast placement
    puzzle_timestamp_sec: float | None = None
    fps = video_cfg.fps
    flash_frames = max(0, int(round(flash_hook_sec * fps))) if flash_hook_sec > 0 else 0
    t_acc = flash_frames / fps
    for m in analyzed_moves:
        if m.freeze_before_sec > 0:
            puzzle_timestamp_sec = t_acc
            t_acc += max(1, int(round(m.freeze_before_sec * fps))) / fps
        t_acc += max(2, int(round(m.duration_sec * fps))) / fps
    total_duration = t_acc + end_hold

    # Detect specific tactical motif for context-aware metadata
    last_san = analyzed_moves[-1].san if analyzed_moves else ""
    if board.is_checkmate() and "N" in last_san:
        tactical_motif = "knight checkmate"
    elif board.is_checkmate() and analyzed_moves and analyzed_moves[-1].to_square in (set(range(0, 8)) | set(range(56, 64))):
        tactical_motif = "back-rank mate"
    elif has_sacrifice_cascade:
        tactical_motif = "piece sacrifice"
    elif has_opening_trap:
        tactical_motif = "opening trap"
    elif has_endgame_squeeze:
        tactical_motif = "endgame squeeze"
    elif any("N" in m.piece_symbol.upper() and m.eval_swing_cp >= 250 for m in analyzed_moves):
        tactical_motif = "knight fork"
    elif is_stalemate:
        tactical_motif = "stalemate swindle"
    else:
        tactical_motif = "tactical blunder"

    summary_json = {
        "opening_name": game.opening_name,
        "eco_code": game.eco_code,
        "total_moves": total_moves,
        "total_plies": len(analyzed_moves),
        "biggest_blunder_move": biggest_blunder_move,
        "biggest_blunder_cp": biggest_blunder_cp,
        "blunder_maker": blunder_maker,
        "max_eval_swing_cp": max_eval_swing,
        "comeback": comeback,
        "threw_win": threw_win,
        "is_stalemate": is_stalemate,
        "video_genre": video_genre,
        "video_archetype": video_archetype,
        "tactical_motif": tactical_motif,
        "result": result_banner,
        "user_won": game.user_won,
        "time_control": game.format_pill,
    }

    return GameAnalysis(
        game=game,
        moves=analyzed_moves,
        result_banner=result_banner,
        end_hold_sec=end_hold,
        total_duration_sec=total_duration,
        is_exciting=is_exciting,
        excitement_score=excitement_score,
        blunder_maker=blunder_maker,
        video_genre=video_genre,
        video_archetype=video_archetype,
        tactical_motif=tactical_motif,
        midgame_quiz_banner=midgame_quiz_banner,
        puzzle_timestamp_sec=puzzle_timestamp_sec,
        flash_hook_sec=flash_hook_sec,
        flash_hook_move_index=flash_hook_move_index,
        summary_json=summary_json,
    )


def _fit_duration_budget(
    moves: list[AnalyzedMove],
    end_hold: float,
    min_dur: float,
    max_dur: float,
) -> None:
    """Smart Duration Cap (18s-40s): reserve dramatic moments, clamp routine moves to [0.10, 0.30]."""
    if not moves:
        return
    dramatic_types = {"blunder", "great", "brilliant"}
    fixed_time = end_hold + sum(
        m.freeze_before_sec + (m.duration_sec if m.classification in dramatic_types else 0.0)
        for m in moves
    )
    routine_moves = [m for m in moves if m.classification not in dramatic_types]
    if not routine_moves:
        return

    current_routine = sum(m.duration_sec for m in routine_moves)
    total = fixed_time + current_routine

    if total > max_dur:
        remaining = max(0.10 * len(routine_moves), max_dur - fixed_time)
        per_move = max(0.10, min(0.30, remaining / len(routine_moves)))
        for m in routine_moves:
            m.duration_sec = round(per_move, 3)
    elif total < min_dur and len(moves) >= 10:
        remaining = min_dur - fixed_time
        per_move = max(0.10, min(0.30, remaining / len(routine_moves)))
        for m in routine_moves:
            if m.duration_sec < per_move:
                m.duration_sec = round(per_move, 3)

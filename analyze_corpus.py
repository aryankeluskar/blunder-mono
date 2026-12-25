"""
Label real Chess.com games (mine.pgn + user example) and GM games with Stockfish 18,
extract a real GM opening book from ~/chess/reference/*.pgn, and save structured
ground-truth JSON for designing and benchmarking Blunder Mono.
"""
import io
import json
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import chess.engine
import chess.pgn

ROOT = Path("/Users/aryank/sm/research/blunder-mono")
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

USER_EXAMPLE_PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.11"]
[Round "?"]
[White "IntrepidOffer"]
[Black "aryankeluskar"]
[Result "0-1"]
[TimeControl "600"]
[WhiteElo "526"]
[BlackElo "485"]
[Termination "aryankeluskar won by checkmate"]
[ECO "C24"]
[EndTime "23:34:58 GMT+0000"]
[Link "https://www.chess.com/game/live/189378301826?username=aryankeluskar"]

1. e4 e5 2. Bc4 Nf6 3. Nh3 d5 4. Bd3 dxe4 5. Bxe4 Nxe4 6. Ng1 Bc5 7. f3 Nd6 8.
Ne2 Qh4+ 9. Ng3 Qf4 10. Rf1 Ne4 11. d3 Nxg3 12. hxg3 Qxg3+ 13. Rf2 Qxf2# 0-1
"""


def win_prob(cp: float) -> float:
    """Chess.com / Lichess logistic win-probability curve from centipawns."""
    import math
    cp_clamped = max(-2000.0, min(2000.0, cp))
    return 1.0 / (1.0 + math.exp(-0.00368208 * cp_clamped))


def score_to_cp(score: chess.engine.PovScore, turn: chess.Color) -> int:
    s = score.pov(turn)
    if s.is_mate():
        m = s.mate()
        return (10000 - abs(m) * 20) if m > 0 else (-10000 + abs(m) * 20)
    return int(s.score())


def classify_move(
    is_best: bool,
    is_mate_move: bool,
    cp_before: int,
    cp_after: int,
) -> str:
    """Chess.com / Lichess-style move classification from win-probability drop."""
    if is_mate_move:
        return "mate"
    wp_before = win_prob(cp_before)
    wp_after = win_prob(cp_after)
    wp_loss = max(0.0, wp_before - wp_after)
    cp_loss = max(0, cp_before - cp_after)

    # Missed mate or walked into forced mate
    if cp_before > -5000 and cp_after <= -5000:
        return "blunder"
    if wp_loss >= 0.20 or (cp_loss >= 250 and abs(cp_before) < 700):
        return "blunder"
    if wp_loss >= 0.10 or (cp_loss >= 110 and abs(cp_before) < 600):
        return "mistake"
    if wp_loss >= 0.05 or (cp_loss >= 55 and abs(cp_before) < 500):
        return "inaccuracy"
    if is_best:
        return "best"
    return "good"


def analyze_single_game(args):
    idx, source, pgn_str, depth = args
    game = chess.pgn.read_game(io.StringIO(pgn_str))
    if game is None:
        return None
    engine = chess.engine.SimpleEngine.popen_uci("/opt/homebrew/bin/stockfish")
    engine.configure({"Threads": 1, "Hash": 32})
    try:
        board = game.board()
        prev_info = engine.analyse(board, chess.engine.Limit(depth=depth))
        moves_out = []
        for ply, move in enumerate(game.mainline_moves(), 1):
            turn = board.turn
            san = board.san(move)
            best_move = prev_info.get("pv", [None])[0]
            best_san = board.san(best_move) if best_move else None
            cp_before = score_to_cp(prev_info["score"], turn)
            board.push(move)
            is_mate = board.is_checkmate()
            if is_mate:
                cp_after = 10000
                after_info = None
            else:
                after_info = engine.analyse(board, chess.engine.Limit(depth=depth))
                cp_after = score_to_cp(after_info["score"], turn)
            label = classify_move(move == best_move, is_mate, cp_before, cp_after)
            moves_out.append({
                "ply": ply,
                "move_num": (ply + 1) // 2,
                "side": "W" if turn == chess.WHITE else "B",
                "san": san,
                "best_san": best_san,
                "cp_before": cp_before,
                "cp_after": cp_after,
                "cp_loss": max(0, cp_before - cp_after),
                "wp_loss": round(max(0.0, win_prob(cp_before) - win_prob(cp_after)), 4),
                "label": label,
            })
            if is_mate:
                break
            prev_info = after_info
        return {
            "id": f"{source}_{idx}",
            "source": source,
            "white": game.headers.get("White", "?"),
            "black": game.headers.get("Black", "?"),
            "white_elo": game.headers.get("WhiteElo", "?"),
            "black_elo": game.headers.get("BlackElo", "?"),
            "eco": game.headers.get("ECO", "?"),
            "result": game.headers.get("Result", "*"),
            "moves": moves_out,
        }
    finally:
        engine.quit()


def read_pgn_strings(path: Path, limit: int | None = None) -> list[str]:
    text = path.read_text(errors="ignore")
    chunks = text.split("\n[Event ")
    out = []
    for i, c in enumerate(chunks):
        s = c if i == 0 else "[Event " + c
        s = s.strip()
        if not s or "[Event " not in s:
            continue
        out.append(s)
        if limit and len(out) >= limit:
            break
    return out


def mine_opening_book():
    """Extract common GM opening move prefixes (plies 1..8) from ~/chess/reference/*.pgn."""
    ref_dir = Path("/Users/aryank/chess/reference")
    prefix_counts = Counter()
    total_games = 0
    for pgn_path in sorted(ref_dir.glob("*.pgn")):
        with pgn_path.open(errors="ignore") as f:
            while True:
                headers = chess.pgn.read_headers(f)
                if headers is None:
                    break
                # Actually parse only first 8 plies fast via text? Use read_game on subset
                break
        # Fast regex parser for first 8 plies (4 full moves) of every GM game
        import re
        text = pgn_path.read_text(errors="ignore")
        for block in text.split("\n\n"):
            block = block.strip()
            if not block or block.startswith("["):
                continue
            # Strip comments/variations
            clean = re.sub(r"\{[^}]*\}", " ", block)
            clean = re.sub(r"\([^)]*\)", " ", clean)
            tokens = re.findall(r"(?:O-O-O|O-O|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?[+#]?)", clean)
            if len(tokens) < 4:
                continue
            total_games += 1
            for k in range(1, min(9, len(tokens) + 1)):
                prefix_counts[tuple(tokens[:k])] += 1

    print(f"Mined opening book from {total_games:,} GM games.")
    for ply in range(1, 9):
        n_50 = sum(1 for k, v in prefix_counts.items() if len(k) == ply and v >= 50)
        n_20 = sum(1 for k, v in prefix_counts.items() if len(k) == ply and v >= 20)
        print(f"  ply {ply}: {n_50} lines (>=50 games), {n_20} lines (>=20 games)")

    book = {
        "total_games": total_games,
        "prefixes": {" ".join(k): v for k, v in prefix_counts.items() if v >= 25},
    }
    (DATA_DIR / "gm_book.json").write_text(json.dumps(book))
    return book


def main():
    mine_opening_book()

    jobs = [(0, "user_example", USER_EXAMPLE_PGN, 12)]
    mine_pgns = read_pgn_strings(Path("/Users/aryank/chess/games/mine.pgn"))
    for i, s in enumerate(mine_pgns):
        jobs.append((i + 1, "mine", s, 12))

    carlsen_pgns = read_pgn_strings(Path("/Users/aryank/chess/reference/Carlsen.pgn"), limit=20)
    for i, s in enumerate(carlsen_pgns):
        jobs.append((i + 1, "carlsen", s, 12))

    nakamura_pgns = read_pgn_strings(Path("/Users/aryank/chess/reference/Nakamura.pgn"), limit=20)
    for i, s in enumerate(nakamura_pgns):
        jobs.append((i + 1, "nakamura", s, 12))

    print(f"Analyzing {len(jobs)} games with Stockfish 18 (depth 12) across {os.cpu_count()} cores...")
    results = []
    with ProcessPoolExecutor(max_workers=min(10, os.cpu_count() or 4)) as ex:
        for res in ex.map(analyze_single_game, jobs):
            if res is not None:
                results.append(res)

    out_path = DATA_DIR / "stockfish_labeled.json"
    out_path.write_text(json.dumps(results, indent=2))

    # Print summary stats
    counts = Counter()
    by_src = {}
    for g in results:
        c = Counter(m["label"] for m in g["moves"])
        counts.update(c)
        by_src.setdefault(g["source"], Counter()).update(c)

    print(f"Saved {len(results)} games ({sum(counts.values())} plies) to {out_path}")
    print("Overall label distribution:", dict(counts))
    for src, c in by_src.items():
        print(f"  {src:12s}: total={sum(c.values()):4d} | {dict(c)}")


if __name__ == "__main__":
    main()

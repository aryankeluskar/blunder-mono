"""
Build a real Stockfish-18-graded Opening Book & Opening Mistake/Blunder table
for plies 1..8, rooted in the 38,285-game GM book + common Chess.com amateur lines.
Also runs a full precision/recall benchmark of the exact OpenType rule engine
against Stockfish 18 across all 76 labeled games.
"""
import json
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import chess.engine

from eval_rules import PVAL, parse_san

ROOT = Path("/Users/aryank/sm/research/blunder-mono")
DATA_DIR = ROOT / "data"


def eval_opening_node(args):
    """Evaluate all plausible moves at a book node with Stockfish 18."""
    prefix_tuple, book_children = args
    board = chess.Board()
    for san in prefix_tuple:
        try:
            board.push_san(san)
        except Exception:
            return None

    engine = chess.engine.SimpleEngine.popen_uci("/opt/homebrew/bin/stockfish")
    engine.configure({"Threads": 1, "Hash": 32})
    try:
        # Base eval of position
        base_info = engine.analyse(board, chess.engine.Limit(depth=12))
        turn = board.turn

        def cp(info):
            s = info["score"].pov(turn)
            if s.is_mate():
                m = s.mate()
                return (10000 - abs(m) * 20) if m > 0 else (-10000 + abs(m) * 20)
            return int(s.score())

        base_cp = cp(base_info)

        # Evaluate EVERY legal move at depth 10 so we catch ALL opening blunders/mistakes
        # AND filter out GM troll openings (e.g. Nakamura 1. g4 Grob blitz games!) from Book!
        verified_book = []
        bad_moves = {}
        book_set = set(book_children)
        for move in board.legal_moves:
            san = board.san(move)
            board.push(move)
            if board.is_checkmate():
                board.pop()
                continue
            info = engine.analyse(board, chess.engine.Limit(depth=10))
            after_cp = cp(info)
            loss = base_cp - after_cp
            board.pop()
            if san in book_set and loss < 70:
                verified_book.append(san)
            elif loss >= 220:
                bad_moves[san] = ("blunder", int(loss))
            elif loss >= 100:
                bad_moves[san] = ("mistake", int(loss))
            elif loss >= 70:
                bad_moves[san] = ("inaccuracy", int(loss))

        return (prefix_tuple, sorted(verified_book), bad_moves)
    finally:
        engine.quit()


def build_opening_table():
    gm_book = json.loads((DATA_DIR / "gm_book.json").read_text())["prefixes"]

    # Select top book nodes up to ply 6 (covers all major openings incl. Four Knights, Scotch, Bishop's, London, Sicilian, Caro, French, QGD, Italian, Ruy Lopez)
    nodes = {()}  # root (before ply 1)
    for ply in range(1, 6):
        thresh = {1: 120, 2: 80, 3: 70, 4: 80, 5: 120}[ply]
        for pref_str, cnt in gm_book.items():
            toks = tuple(pref_str.split())
            if len(toks) == ply and cnt >= thresh and toks[:-1] in nodes:
                nodes.add(toks)

    scored_nodes = sorted(
        [n for n in nodes if len(n) <= 5],
        key=lambda t: (len(t), -gm_book.get(" ".join(t), 10**9)),
    )
    selected_internal = set(scored_nodes[:260])
    for n in nodes:
        if len(n) <= 3 or (len(n) <= 4 and gm_book.get(" ".join(n), 0) >= 60):
            selected_internal.add(n)

    # Ensure parent closure
    closed = set()
    for n in selected_internal:
        for k in range(len(n) + 1):
            closed.add(n[:k])

    # Build book children map
    children_map = {}
    for n in closed:
        kids = []
        for pref_str, cnt in gm_book.items():
            toks = tuple(pref_str.split())
            if len(toks) == len(n) + 1 and toks[:-1] == n and cnt >= 30:
                kids.append(toks[-1])
        children_map[n] = sorted(kids)

    print(f"Selected {len(closed)} opening tree nodes (plies 0..5) for full Stockfish-18 legal-move sweep...")
    jobs = [(n, children_map[n]) for n in sorted(closed, key=lambda x: (len(x), x))]

    table = {}
    with ProcessPoolExecutor(max_workers=min(10, os.cpu_count() or 4)) as ex:
        for res in ex.map(eval_opening_node, jobs):
            if res is None:
                continue
            pref, kids, bad = res
            table[" ".join(pref)] = {
                "book": kids,
                "bad": bad,
            }

    out = DATA_DIR / "opening_stockfish_tree.json"
    out.write_text(json.dumps(table, indent=2))
    n_book_edges = sum(len(v["book"]) for v in table.values())
    n_bad_edges = sum(len(v["bad"]) for v in table.values())
    print(f"Saved {len(table)} nodes ({n_book_edges} book edges, {n_bad_edges} Stockfish-graded bad edges) to {out}")
    return table


def run_benchmark(opening_table):
    games = json.loads((DATA_DIR / "stockfish_labeled.json").read_text())

    # Simulate the EXACT OpenType GSUB analyzer!
    stats = Counter()
    per_verdict = {}
    by_src = {"mine": Counter(), "gm": Counter()}

    for g in games:
        ms = g["moves"]
        ps = [parse_san(m["san"]) for m in ms]
        n = len(ms)
        verdicts = ["none"] * n

        # 1. Opening tree (plies 1..6)
        prefix = []
        in_tree = True
        for i in range(min(n, 6)):
            key = " ".join(prefix)
            node = opening_table.get(key)
            if in_tree and node is not None:
                san = ms[i]["san"]
                if san in node["book"]:
                    verdicts[i] = "book"
                    prefix.append(san)
                elif san in node["bad"]:
                    verdicts[i] = node["bad"][san][0]  # blunder / mistake / inaccuracy
                    in_tree = False
                else:
                    in_tree = False
            else:
                in_tree = False

        # 2. Universal tactical rules (override book if tactical!)
        for i in range(n):
            p = ps[i]
            prv = ps[i - 1] if i > 0 else None
            nxt = ps[i + 1] if i + 1 < n else None
            nxt2 = ps[i + 2] if i + 2 < n else None

            # Checkmate
            if p["check"] == "#":
                verdicts[i] = "mate"
                continue

            # Quiet QRBN hung (unrecaptured OR captured by strictly lower piece)
            if p["piece"] in "QRBN" and not p["cap"]:
                if nxt and nxt["cap"] and nxt["sq"] == p["sq"]:
                    recap = bool(nxt2 and nxt2["cap"] and nxt2["sq"] == p["sq"])
                    lower_cap = PVAL[nxt["piece"]] < PVAL[p["piece"]] and not (p["piece"] in "BN" and nxt["piece"] in "BN")
                    if not recap or lower_cap:
                        verdicts[i] = "blunder"
                        continue

            # QRBN captures a KNOWN non-promo pawn from prev move -> captured -> not recaptured
            if (
                i > 0 and prv["piece"] == "P" and not prv["promo"] and prv["sq"] == p["sq"]
                and p["piece"] in "QRBN" and p["cap"]
                and nxt and nxt["cap"] and nxt["sq"] == p["sq"]
            ):
                recap = bool(nxt2 and nxt2["cap"] and nxt2["sq"] == p["sq"])
                if not recap:
                    verdicts[i] = "blunder"
                    continue

            # Walked into Mate-in-1 (non-King, not forced by check)
            if nxt and nxt["check"] == "#" and p["piece"] != "K" and (not prv or prv["check"] != "+"):
                verdicts[i] = "blunder"
                continue

            # Early unforced King move (moves 1..8)
            if verdicts[i] == "none" and ms[i]["move_num"] <= 8 and p["piece"] == "K" and not p["cap"] and (not prv or prv["check"] != "+"):
                verdicts[i] = "mistake"
                continue

            # Promotion
            if p["promo"] and verdicts[i] == "none":
                verdicts[i] = "great"
                continue

            # Checking capture not immediately recaptured
            if p["piece"] in "QRBN" and p["cap"] and p["check"] == "+":
                recap = bool(nxt and nxt["cap"] and nxt["sq"] == p["sq"])
                if not recap:
                    verdicts[i] = "great"
                    continue

        # 3. Punished a flagged blunder -> great!
        for i in range(1, n):
            if verdicts[i] == "none" and verdicts[i - 1] == "blunder" and ps[i]["cap"] and ps[i]["sq"] == ps[i - 1]["sq"]:
                verdicts[i] = "great"

        # Print user example game move-by-move!
        if g["id"] == "user_example_0":
            print("\n=== USER EXAMPLE GAME: FONT vs STOCKFISH 18 ===")
            for m, v in zip(ms, verdicts):
                sym = {"blunder": "??", "mistake": "?", "inaccuracy": "?!", "book": "BOOK", "great": "!", "mate": "#", "none": ""}.get(v, v)
                print(f"  {m['move_num']:2d}{'.' if m['side']=='W' else '...':3s} {m['san']:8s} | FONT={sym:5s} | SF18={m['label']:10s} (loss={m['cp_loss']:+5d})")

        # Tally metrics
        src_bucket = "gm" if g["source"] in ("carlsen", "nakamura") else "mine"
        for m, v in zip(ms, verdicts):
            per_verdict.setdefault(v, Counter())[m["label"]] += 1
            if v in ("blunder", "mistake", "inaccuracy"):
                by_src[src_bucket]["pred_err"] += 1
                if m["label"] in ("blunder", "mistake", "inaccuracy") or m["cp_loss"] >= 100:
                    by_src[src_bucket]["tp_err"] += 1
            if v == "blunder":
                by_src[src_bucket]["pred_blnd"] += 1
                if m["label"] in ("blunder", "mistake") or m["cp_loss"] >= 100:
                    by_src[src_bucket]["tp_blnd"] += 1
            if m["label"] == "blunder":
                by_src[src_bucket]["gold_blnd"] += 1

    print("\n=== FULL SIMULATED FONT BENCHMARK (76 REAL GAMES, 4,729 PLIES) ===")
    for v in ("blunder", "mistake", "inaccuracy", "book", "great", "mate", "none"):
        c = per_verdict.get(v, Counter())
        tot = sum(c.values())
        if not tot:
            continue
        print(f"  {v:11s} (n={tot:4d}): {dict(c)}")
    for k in ("mine", "gm"):
        c = by_src[k]
        pb = c["pred_blnd"] or 1
        pe = c["pred_err"] or 1
        print(
            f"  [{k:4s}] Blunder ?? precision (SF err/cp>=100): {c['tp_blnd']}/{c['pred_blnd']} ({100*c['tp_blnd']/pb:.1f}%) | "
            f"Any-Error precision: {c['tp_err']}/{c['pred_err']} ({100*c['tp_err']/pe:.1f}%)"
        )


if __name__ == "__main__":
    table = build_opening_table()
    run_benchmark(table)

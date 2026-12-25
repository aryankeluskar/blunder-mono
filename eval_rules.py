"""
Simulate pure-OpenType GSUB rules on the 4,729 Stockfish-18-labeled plies
and measure exact precision/recall per rule across Chess.com games and GM games.
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("/Users/aryank/sm/research/blunder-mono")
games = json.loads((ROOT / "data/stockfish_labeled.json").read_text())
book = json.loads((ROOT / "data/gm_book.json").read_text())["prefixes"]

MOVE_RE = re.compile(
    r"^(O-O-O|O-O)|^([KQRBN])?([a-h])?([1-8])?(x)?([a-h][1-8])(?:=([QRBN]))?([+#])?$"
)


def parse_san(san: str):
    if san.startswith("O-O-O"):
        return {"piece": "O", "cap": False, "sq": "OOO", "promo": None, "check": san[-1] if san[-1] in "+#" else ""}
    if san.startswith("O-O"):
        return {"piece": "O", "cap": False, "sq": "OO", "promo": None, "check": san[-1] if san[-1] in "+#" else ""}
    m = MOVE_RE.match(san)
    if not m:
        return {"piece": "?", "cap": False, "sq": "?", "promo": None, "check": ""}
    return {
        "piece": m.group(2) or "P",
        "cap": bool(m.group(5)),
        "sq": m.group(6),
        "promo": m.group(7),
        "check": m.group(8) or "",
    }


PVAL = {"P": 1, "N": 3, "B": 3, "R": 5, "Q": 9, "K": 100, "O": 0, "?": 0}


def evaluate_rules():
    rule_stats = defaultdict(Counter)
    rule_examples = defaultdict(list)

    for g in games:
        ms = g["moves"]
        ps = [parse_san(m["san"]) for m in ms]
        n = len(ms)
        in_book = True
        prefix = []

        for i in range(n):
            m = ms[i]
            p = ps[i]
            lbl = m["label"]
            cp_loss = m["cp_loss"]
            wp_loss = m["wp_loss"]
            bucket = "bad" if lbl in ("blunder", "mistake", "inaccuracy") else lbl
            is_err = lbl in ("blunder", "mistake")
            is_any_err = lbl in ("blunder", "mistake", "inaccuracy")
            is_good = lbl in ("best", "good", "mate")

            prefix.append(m["san"])
            if in_book and len(prefix) <= 8 and book.get(" ".join(prefix), 0) >= 35:
                rule_stats["BOOK_GM35"][lbl] += 1
            else:
                in_book = False

            nxt = ps[i + 1] if i + 1 < n else None
            nxt2 = ps[i + 2] if i + 2 < n else None
            prv = ps[i - 1] if i - 1 >= 0 else None

            # 1. Checkmate
            if p["check"] == "#":
                rule_stats["CHECKMATE"][lbl] += 1

            # 2. Walked into mate-in-1
            if nxt and nxt["check"] == "#":
                rule_stats["PRE_MATE_ANY"][lbl] += 1
                if nxt["cap"] and nxt["sq"] == p["sq"]:
                    rule_stats["PRE_MATE_HUNG_SQ"][lbl] += 1

            # 3. Direct hanging piece (Q/R/B/N quiet move -> captured on same sq -> NOT recaptured)
            if p["piece"] in "QRBN" and not p["cap"]:
                if nxt and nxt["cap"] and nxt["sq"] == p["sq"]:
                    recaptured = bool(nxt2 and nxt2["cap"] and nxt2["sq"] == p["sq"])
                    if not recaptured:
                        rule_stats["HUNG_QUIET_UNRECAP"][lbl] += 1
                        if len(rule_examples["HUNG_QUIET_UNRECAP"]) < 8:
                            rule_examples["HUNG_QUIET_UNRECAP"].append((g["id"], m["move_num"], m["san"], ms[i+1]["san"], lbl, cp_loss))
                    elif PVAL[nxt["piece"]] < PVAL[p["piece"]] and not (p["piece"] in "BN" and nxt["piece"] in "BN"):
                        rule_stats["HUNG_QUIET_LOWER_CAP"][lbl] += 1

            # 4. Bad capture: Q/R/B/N captures on S -> immediately captured on S -> NOT recaptured
            if p["piece"] in "QRBN" and p["cap"]:
                if nxt and nxt["cap"] and nxt["sq"] == p["sq"]:
                    recaptured = bool(nxt2 and nxt2["cap"] and nxt2["sq"] == p["sq"])
                    if not recaptured:
                        # Extra check: did prev move put a lower piece on S?
                        rule_stats["HUNG_CAP_UNRECAP_ALL"][lbl] += 1
                        if p["piece"] in "QR":
                            rule_stats["HUNG_CAP_UNRECAP_QR"][lbl] += 1
                        if prv and prv["sq"] == p["sq"] and PVAL[prv["piece"]] < PVAL[p["piece"]]:
                            rule_stats["HUNG_CAP_UNRECAP_OVER_LOWER"][lbl] += 1
                        if len(rule_examples["HUNG_CAP_UNRECAP_ALL"]) < 10:
                            rule_examples["HUNG_CAP_UNRECAP_ALL"].append((g["id"], m["move_num"], m["san"], ms[i+1]["san"], lbl, cp_loss))
                    elif PVAL[nxt["piece"]] < PVAL[p["piece"]] and not (p["piece"] in "BN" and nxt["piece"] in "BN"):
                        # Captured with Q/R, recaptured by lower piece, only bad if prev wasn't equal/higher
                        if not (prv and prv["sq"] == p["sq"] and PVAL[prv["piece"]] >= PVAL[p["piece"]]):
                            rule_stats["BAD_TRADE_CAP_LOWER"][lbl] += 1

            # 5. Pawn-hung / Punishing a hung piece (Great move!)
            if p["cap"] and prv and prv["piece"] in "QRBN" and prv["sq"] == p["sq"]:
                recaptured = bool(nxt and nxt["cap"] and nxt["sq"] == p["sq"])
                if not recaptured:
                    rule_stats["PUNISH_HUNG_PIECE"][lbl] += 1
                elif PVAL[p["piece"]] < PVAL[prv["piece"]] and not (p["piece"] in "BN" and prv["piece"] in "BN") and not prv["cap"]:
                    rule_stats["PUNISH_BAD_TRADE"][lbl] += 1

            # 6. Checking capture not immediately recaptured
            if p["piece"] in "QRBN" and p["cap"] and p["check"] == "+":
                recaptured = bool(nxt and nxt["cap"] and nxt["sq"] == p["sq"])
                if not recaptured:
                    rule_stats["CHECK_CAP_UNRECAP"][lbl] += 1

            # 7. Early opening anti-patterns (moves 1..9, not in GM book)
            if not in_book and m["move_num"] <= 9:
                if p["piece"] == "N" and not p["cap"] and p["sq"] in ("a3", "h3", "a6", "h6"):
                    rule_stats["EARLY_KNIGHT_RIM"][lbl] += 1
                if p["piece"] == "P" and not p["cap"] and p["sq"] in ("f3", "f6", "g4", "g5") and m["move_num"] <= 7:
                    rule_stats["EARLY_F_OR_G_PAWN"][lbl] += 1
                if p["piece"] in "NB" and not p["cap"] and p["sq"] in ("b1", "g1", "c1", "f1", "b8", "g8", "c8", "f8") and m["move_num"] >= 3:
                    rule_stats["EARLY_UNDEVELOP"][lbl] += 1
                if p["piece"] == "K" and not p["cap"] and (not prv or prv["check"] != "+") and m["move_num"] <= 8:
                    rule_stats["EARLY_UNFORCED_KING"][lbl] += 1

            # 8. Promotion
            if p["promo"]:
                rule_stats["PROMOTION"][lbl] += 1

            # 9. Castling
            if p["piece"] == "O":
                rule_stats["CASTLING"][lbl] += 1

    print(f"{'RULE':30s} | {'N':4s} | {'BLND':4s} {'MIST':4s} {'INAC':4s} {'GOOD':4s} {'BEST':4s} {'MATE':4s} | {'ERR%':6s} {'ANY_E%':6s} {'GOOD+%':6s}")
    print("-" * 105)
    for name, c in sorted(rule_stats.items()):
        tot = sum(c.values())
        err = c["blunder"] + c["mistake"]
        any_e = err + c["inaccuracy"]
        gp = c["good"] + c["best"] + c["mate"]
        print(
            f"{name:30s} | {tot:4d} | {c['blunder']:4d} {c['mistake']:4d} {c['inaccuracy']:4d} "
            f"{c['good']:4d} {c['best']:4d} {c['mate']:4d} | "
            f"{100*err/tot:5.1f}% {100*any_e/tot:5.1f}% {100*gp/tot:5.1f}%"
        )

    print("\n--- SAMPLE HUNG_QUIET_UNRECAP ---")
    for ex in rule_examples["HUNG_QUIET_UNRECAP"]:
        print(" ", ex)
    print("\n--- SAMPLE HUNG_CAP_UNRECAP_ALL ---")
    for ex in rule_examples["HUNG_CAP_UNRECAP_ALL"]:
        print(" ", ex)


if __name__ == "__main__":
    evaluate_rules()

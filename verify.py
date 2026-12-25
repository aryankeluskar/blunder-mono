#!/usr/bin/env python3
"""Verify Blunder Mono directly via uharfbuzz (real-font benchmark vs Stockfish 18) and hb-view proof sheets."""

from __future__ import annotations

import json
import subprocess
from collections import Counter
from pathlib import Path

import uharfbuzz as hb

ROOT = Path(__file__).resolve().parent
FONT_PATH = ROOT / "dist" / "BlunderMono.ttf"
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "eval"
OUT_DIR.mkdir(exist_ok=True)

SHOWCASE_PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[White "IntrepidOffer (526)"]
[Black "aryankeluskar (485)"]
[Result "0-1"]

1. e4 e5 2. Bc4 Nf6 3. Nh3 d5 4. Bd3 dxe4 5. Bxe4 Nxe4 6. Ng1 Bc5 7. f3 Nd6 8. Ne2 Qh4+ 9. Ng3 Qf4 10. Rf1 Ne4 11. d3 Nxg3 12. hxg3 Qxg3+ 13. Rf2 Qxf2# 0-1

[Event "Opera Game (1858)"]
[White "Paul Morphy"]
[Black "Duke Karl & Count Isouard"]
1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7 8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7 14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0

[Event "Fool's Mate & Clock Comments Test"]
1. f3 e5 2. g4 Qh4# 0-1
1. e4 {[%clk 0:09:59]} 1... e5 {[%clk 0:09:58]} 2. Nc3 {[%clk 0:09:58]} 2... Nc6 {[%clk 0:09:49]} 3. Nf3 Nf6"""


def shape_line(font: hb.Font, text: str, features: dict[str, bool]):
    if not text:
        return [], [], 0
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, features)
    infos = buf.glyph_infos or []
    positions = buf.glyph_positions or []
    names = [font.glyph_to_string(info.codepoint) for info in infos]
    clusters = [info.cluster for info in infos]
    total_adv = sum(pos.x_advance for pos in positions)
    return names, clusters, total_adv


def benchmark_compiled_font(font: hb.Font):
    """Shape ALL 76 Stockfish-18-labeled games through the ACTUAL BlunderMono.ttf binary!"""
    games = json.loads((DATA_DIR / "stockfish_labeled.json").read_text())
    per_badge = {}
    by_src = {"mine": Counter(), "gm": Counter()}
    ss03_mismatches = 0

    for g in games:
        ms = g["moves"]
        # Reconstruct standard single-line PGN movetext and track byte offsets of each move
        parts = []
        spans = []  # (start_byte, end_byte, move_idx)
        cur = 0
        for idx, m in enumerate(ms):
            if m["side"] == "W":
                prefix = f"{m['move_num']}. "
                parts.append(prefix)
                cur += len(prefix.encode("utf-8"))
            s_bytes = m["san"].encode("utf-8")
            spans.append((cur, cur + len(s_bytes), idx))
            parts.append(m["san"])
            cur += len(s_bytes)
            parts.append(" ")
            cur += 1
        line = "".join(parts).strip()

        names, clusters, adv0 = shape_line(font, line, {"calt": True})
        _, _, adv1 = shape_line(font, line, {"calt": True, "ss03": True})

        # Map each emitted badge back to its exact ply via HarfBuzz cluster index!
        ply_verdict = ["none"] * len(ms)
        badge_counts = Counter()
        for gn, cl in zip(names, clusters):
            if gn.startswith("badge."):
                v = gn.split(".", 1)[1]
                badge_counts[v] += 1
                # Find move whose span contains cluster `cl`
                for sb, eb, midx in spans:
                    if sb <= cl < eb:
                        ply_verdict[midx] = v
                        break

        # Verify GPOS ss03 telemetry matches exact badge counts!
        expected_delta = (
            badge_counts["blunder"] * 3000
            + (badge_counts["mistake"] + badge_counts["inacc"]) * 250
            + (badge_counts["great"] + badge_counts["brilliant"] + badge_counts["mate"]) * 10
            + badge_counts["book"] * 1
        )
        if (adv1 - adv0) != expected_delta:
            ss03_mismatches += 1

        src = "gm" if g["source"] in ("carlsen", "nakamura") else "mine"
        for m, v in zip(ms, ply_verdict):
            per_badge.setdefault(v, Counter())[m["label"]] += 1
            if v == "blunder":
                by_src[src]["pb"] += 1
                if m["label"] in ("blunder", "mistake") or m["cp_loss"] >= 100:
                    by_src[src]["tb"] += 1
            if v in ("blunder", "mistake", "inacc"):
                by_src[src]["pe"] += 1
                if m["label"] in ("blunder", "mistake", "inaccuracy") or m["cp_loss"] >= 100:
                    by_src[src]["te"] += 1
            if v in ("great", "brilliant", "mate"):
                by_src[src]["pg"] += 1
                if m["label"] in ("best", "good", "mate"):
                    by_src[src]["tg"] += 1
            if v == "book":
                by_src[src]["pbk"] += 1
                if m["label"] in ("best", "good"):
                    by_src[src]["tbk"] += 1

    print("=== REAL-FONT HARFBUZZ BENCHMARK (BlunderMono.ttf vs Stockfish 18, 76 games / 4,729 plies) ===")
    for v in ("blunder", "mistake", "inacc", "book", "great", "brilliant", "mate"):
        c = per_badge.get(v, Counter())
        print(f"  badge.{v:10s} (n={sum(c.values()):3d}): {dict(c)}")
    for k in ("mine", "gm"):
        c = by_src[k]
        print(
            f"  [{k:4s}] Blunder ?? prec: {c['tb']}/{c['pb']} ({100*c['tb']/max(1,c['pb']):.1f}%) | "
            f"Any-Err prec: {c['te']}/{c['pe']} ({100*c['te']/max(1,c['pe']):.1f}%) | "
            f"Great/!!/# prec: {c['tg']}/{c['pg']} ({100*c['tg']/max(1,c['pg']):.1f}%) | "
            f"Book prec: {c['tbk']}/{c['pbk']} ({100*c['tbk']/max(1,c['pbk']):.1f}%)"
        )
    print(f"  GPOS ss03 telemetry exact-match check: {len(games) - ss03_mismatches}/{len(games)} games matched!")
    assert ss03_mismatches == 0, f"ss03 width mismatch on {ss03_mismatches} games!"

    summary = {
        "games": len(games),
        "plies": sum(len(g["moves"]) for g in games),
        "per_badge": {k: dict(v) for k, v in per_badge.items()},
        "by_source": {k: dict(v) for k, v in by_src.items()},
    }
    (OUT_DIR / "benchmark.json").write_text(json.dumps(summary, indent=2))


def render_proofs():
    configs = [
        ("proof_light.png", "calt=1", "FAF9F6", "1E293B", "0"),
        ("proof_dark.png",  "calt=1", "0F1117", "E2E8F0", "1"),
        ("proof_focus.png", "calt=1,ss01=1", "0F1117", "E2E8F0", "1"),
        ("proof_raw.png",   "calt=0", "FAF9F6", "334155", "0"),
    ]
    for fname, feats, bg, fg, pal in configs:
        out_png = OUT_DIR / fname
        cmd = [
            "hb-view",
            str(FONT_PATH),
            "--font-size=34",
            "--line-space=22",
            "--margin=36",
            f"--background={bg}",
            f"--foreground={fg}",
            f"--font-palette={pal}",
            f"--features={feats}",
            f"--output-file={out_png}",
            SHOWCASE_PGN,
        ]
        subprocess.run(cmd, check=True)
        print(f"Rendered {out_png}")


def main():
    blob = hb.Blob.from_file_path(str(FONT_PATH))
    face = hb.Face(blob)
    assert face.has_layout_substitution, "GSUB failed HarfBuzz sanitization!"
    assert face.has_layout_positioning, "GPOS failed HarfBuzz sanitization!"
    font = hb.Font(face)

    # Guardrail test: headers & URLs must emit ZERO badges
    for safe_line in [
        '[Event "Live Chess"]',
        '[Link "https://www.chess.com/game/live/189378301826?e4=d5&Nh3=1"]',
        '{[%clk 0:09:58.3]}',
    ]:
        names, _, _ = shape_line(font, safe_line, {"calt": True})
        assert not any(n.startswith("badge.") for n in names), f"False badge on {safe_line}: {names}"

    benchmark_compiled_font(font)
    render_proofs()
    print("\nALL VERIFICATION CHECKS PASSED!")


if __name__ == "__main__":
    main()

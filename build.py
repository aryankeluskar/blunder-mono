#!/usr/bin/env python3
r"""Build Blunder Mono: a pure OpenType font that analyzes chess PGNs live with zero JavaScript.

Paste any Chess.com or Lichess PGN into a plain <textarea>, Apple Notes, Figma, or VS Code:
  - Live Staunton chess figurines (♚ ♛ ♜ ♝ ♞) + typographic capture cross (×) inside chess moves
  - Continuous COLRv0 highlighter bars + underlines + vector pill seals (??, ?, ?!, 📖, !, !!, ♛)
  - PGN headers ([Event ...]) and clock comments ({[%clk ...]}) softly dim and stay shielded
  - Verified 38,285-game GM Opening Book + 203 Stockfish-18 opening positions (plies 1-6)
  - Universal Tactical Lookahead Engine (GSUB `IgnoreBaseGlyphs`, moves 1..200)
  - Light & Dark native CPAL palettes (`font-palette`)
  - Stylistic sets:
      * Default (`calt`): Full Review Mode (figurines + highlight bars + seals)
      * `ss01`: Blunders Focus (dims normal & book moves so blunders/tactics leap out)
      * `ss02`: Clean Ink (hides pill seals, keeps figurines & highlights)
      * `ss03`: GPOS Width Telemetry (encodes blunder/mistake/great/book counts in advance width)
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Tuple

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import Glyph
from fontTools.ttLib.tables.C_P_A_L_ import Color

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DIST = ROOT / "dist"
DIST.mkdir(exist_ok=True)

PLEX_REGULAR = Path("/Users/aryank/Library/Fonts/IBMPlexMono-Regular.ttf")
PLEX_BOLD = Path("/Users/aryank/Library/Fonts/IBMPlexMono-SemiBold.ttf")
DEJAVU_SANS = Path("/opt/homebrew/lib/python3.14/site-packages/matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf")

CELL_W = 600
FIG_W = 680
ASCENT = 1040
DESCENT = -280

FILES = list("abcdefgh")
RANKS = list("12345678")
SQUARES = [f"{f}{r}" for f in FILES for r in RANKS]
SAN_CHARS = list("KQRBNOabcdefgh12345678x+#=-")
VERDICTS = ("blunder", "mistake", "inacc", "book", "great", "brilliant", "mate")

FIGURINE_UNICODE = {
    "K": "\u265A",  # ♚
    "Q": "\u265B",  # ♛
    "R": "\u265C",  # ♜
    "B": "\u265D",  # ♝
    "N": "\u265E",  # ♞
}

MOVE_RE = re.compile(
    r"^(O-O-O|O-O)|^([KQRBN])?([a-h])?([1-8])?(x)?([a-h][1-8])(?:=([QRBN]))?([+#])?$"
)


def parse_san(san: str) -> dict:
    if san.startswith("O-O-O"):
        return {"piece": "O", "cap": False, "sq": "OOO", "promo": None, "check": san[-1] if san[-1] in "+#" else ""}
    if san.startswith("O-O"):
        return {"piece": "O", "cap": False, "sq": "OO", "promo": None, "check": san[-1] if san[-1] in "+#" else ""}
    m = MOVE_RE.match(san)
    if not m:
        raise ValueError(f"Cannot parse SAN: {san}")
    return {
        "piece": m.group(2) or "P",
        "cap": bool(m.group(5)),
        "sq": m.group(6),
        "promo": m.group(7),
        "check": m.group(8) or "",
    }


def make_empty_glyph() -> Glyph:
    return Glyph()


def add_glyph(font: TTFont, name: str, glyph: Glyph, width: int, lsb: int | None = None) -> None:
    if name not in font["glyf"].glyphs:
        order = font.getGlyphOrder()
        order.append(name)
        font.setGlyphOrder(order)
    font["glyf"][name] = glyph
    if lsb is None:
        if glyph.numberOfContours != 0:
            glyph.recalcBounds(font["glyf"])
            lsb = glyph.xMin
        else:
            lsb = 0
    font["hmtx"][name] = (int(width), int(lsb))


def copy_glyph(
    src_font: TTFont,
    src_gname: str,
    dst_glyphset,
    sx: float = 1.0,
    sy: float = 1.0,
    dx: float = 0.0,
    dy: float = 0.0,
) -> Glyph:
    src_gs = src_font.getGlyphSet()
    rec = DecomposingRecordingPen(src_gs)
    src_gs[src_gname].draw(rec)
    tt_pen = TTGlyphPen(dst_glyphset)
    t_pen = TransformPen(tt_pen, (sx, 0, 0, sy, dx, dy))
    rec.replay(t_pen)
    g = tt_pen.glyph()
    g.recalcBounds(None)
    return g


def import_centered_glyph(
    src_font: TTFont,
    ch: str,
    target_w: int,
    target_h: int,
    y_bottom: int,
) -> Glyph:
    """Import a glyph from another UPM font (e.g., DejaVuSans 2048 UPM -> 1000 UPM), scaled & centered."""
    cmap = src_font.getBestCmap()
    gn = cmap[ord(ch)]
    g = src_font["glyf"][gn]
    g.recalcBounds(src_font["glyf"])
    bw = max(1, g.xMax - g.xMin)
    bh = max(1, g.yMax - g.yMin)
    sc = min((target_w - 70) / bw, target_h / bh)
    dx = (target_w - bw * sc) / 2.0 - g.xMin * sc
    dy = y_bottom - g.yMin * sc
    return copy_glyph(src_font, gn, None, sx=sc, sy=sc, dx=dx, dy=dy)


def draw_rect(x0: int, y0: int, x1: int, y1: int) -> Glyph:
    pen = TTGlyphPen(None)
    pen.moveTo((x0, y0))
    pen.lineTo((x0, y1))
    pen.lineTo((x1, y1))
    pen.lineTo((x1, y0))
    pen.closePath()
    g = pen.glyph()
    g.recalcBounds(None)
    return g


def draw_rounded_pill(x0: int, y0: int, x1: int, y1: int, r: int) -> Glyph:
    pen = TTGlyphPen(None)
    r = min(r, (x1 - x0) // 2, (y1 - y0) // 2)
    pen.moveTo((x0, y0 + r))
    pen.lineTo((x0, y1 - r))
    pen.qCurveTo((x0, y1), (x0 + r, y1))
    pen.lineTo((x1 - r, y1))
    pen.qCurveTo((x1, y1), (x1, y1 - r))
    pen.lineTo((x1, y0 + r))
    pen.qCurveTo((x1, y0), (x1 - r, y0))
    pen.lineTo((x0 + r, y0))
    pen.qCurveTo((x0, y0), (x0, y0 + r))
    pen.closePath()
    g = pen.glyph()
    g.recalcBounds(None)
    return g


def draw_pill_text(
    bold_font: TTFont,
    chars: str,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    scale: float,
    tracking: float = -35.0,
) -> Glyph:
    cmap = bold_font.getBestCmap()
    src_gs = bold_font.getGlyphSet()
    items = []
    cur_x = 0.0
    for idx, ch in enumerate(chars):
        gn = cmap[ord(ch)]
        g = bold_font["glyf"][gn]
        g.recalcBounds(bold_font["glyf"])
        adv = bold_font["hmtx"][gn][0]
        items.append((gn, cur_x, g.xMin, g.xMax, g.yMin, g.yMax))
        cur_x += adv * scale + (tracking if idx < len(chars) - 1 else 0.0)

    min_x = min(off + xmin * scale for _, off, xmin, _, _, _ in items)
    max_x = max(off + xmax * scale for _, off, _, xmax, _, _ in items)
    min_y = min(ymin * scale for _, _, _, _, ymin, _ in items)
    max_y = max(ymax * scale for _, _, _, _, _, ymax in items)

    cx_target = (x0 + x1) / 2.0
    cy_target = (y0 + y1) / 2.0
    dx = cx_target - (min_x + max_x) / 2.0
    dy = cy_target - (min_y + max_y) / 2.0

    tt_pen = TTGlyphPen(None)
    for gn, off, *_ in items:
        rec = DecomposingRecordingPen(src_gs)
        src_gs[gn].draw(rec)
        t_pen = TransformPen(tt_pen, (scale, 0, 0, scale, off + dx, dy))
        rec.replay(t_pen)

    g = tt_pen.glyph()
    g.recalcBounds(None)
    return g


def draw_book_icon(x0: int, y0: int, x1: int, y1: int) -> Glyph:
    cx = (x0 + x1) // 2
    cy = (y0 + y1) // 2
    w = int((x1 - x0) * 0.56)
    h = int((y1 - y0) * 0.48)
    gap = 16
    half_w = w // 2
    y_bot = cy - h // 2
    y_top = cy + h // 2
    tilt = 32

    def poly(pen, pts):
        area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
        if area > 0:
            pts = list(reversed(pts))
        pen.moveTo(pts[0])
        for p in pts[1:]:
            pen.lineTo(p)
        pen.closePath()

    pen = TTGlyphPen(None)
    poly(pen, [
        (cx - half_w, y_bot + tilt),
        (cx - half_w, y_top + tilt),
        (cx - gap, y_top - 10),
        (cx - gap, y_bot - 10),
    ])
    poly(pen, [
        (cx + gap, y_bot - 10),
        (cx + gap, y_top - 10),
        (cx + half_w, y_top + tilt),
        (cx + half_w, y_bot + tilt),
    ])
    g = pen.glyph()
    g.recalcBounds(None)
    return g


def draw_crown_icon(x0: int, y0: int, x1: int, y1: int) -> Glyph:
    cx = (x0 + x1) // 2
    cy = (y0 + y1) // 2
    w = int((x1 - x0) * 0.58)
    h = int((y1 - y0) * 0.46)
    hw = w // 2
    yb = cy - h // 2
    yt = cy + h // 2
    ym = cy - int(h * 0.05)

    pts = [
        (cx - hw, yb),
        (cx - hw - 18, yt - 25),
        (cx - hw // 2 + 12, ym),
        (cx, yt + 15),
        (cx + hw // 2 - 12, ym),
        (cx + hw + 18, yt - 25),
        (cx + hw, yb),
    ]
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    if area > 0:
        pts = list(reversed(pts))
    pen = TTGlyphPen(None)
    pen.moveTo(pts[0])
    for p in pts[1:]:
        pen.lineTo(p)
    pen.closePath()
    g = pen.glyph()
    g.recalcBounds(None)
    return g


def rgba(hex_str: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    h = hex_str.lstrip("#")
    return (int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16), alpha)


def build_font() -> Tuple[Path, Path]:
    font = TTFont(str(PLEX_REGULAR))
    bold_font = TTFont(str(PLEX_BOLD))
    dejavu_font = TTFont(str(DEJAVU_SANS))

    for tbl in ("GSUB", "GPOS", "GDEF", "COLR", "CPAL"):
        if tbl in font:
            del font[tbl]

    font["hhea"].ascent = ASCENT
    font["hhea"].descent = DESCENT
    font["OS/2"].sTypoAscender = ASCENT
    font["OS/2"].sTypoDescender = DESCENT
    font["OS/2"].usWinAscent = ASCENT
    font["OS/2"].usWinDescent = abs(DESCENT)

    cmap = font.getBestCmap()
    bold_cmap = bold_font.getBestCmap()
    dst_gs = font.getGlyphSet()

    def gname_of(ch: str) -> str:
        return cmap[ord(ch)]

    # ------------------------------------------------------------------
    # 1. Editorial Chess Palettes (Light = Tournament Paper, Dark = Carbon)
    #    Each verdict has: (ink, pill_bg, pill_fg, highlight_wash, underline_bar)
    # ------------------------------------------------------------------
    # Indices:
    #  0-2:  blunder   (ink, pill_bg, white)
    #  3-5:  mistake   (ink, pill_bg, dark_ink)
    #  6-7:  inacc     (ink, pill_bg)
    #  8-9:  book      (ink, pill_bg)
    # 10-11: great     (ink, pill_bg)
    # 12-13: brilliant (ink, pill_bg)
    # 14-15: mate      (ink, pill_bg)
    # 16-17: dim, dim2 (untinted neutrals)
    # 18:    blunder highlight wash
    # 19:    mistake/inacc highlight wash
    # 20:    great highlight wash
    # 21:    brilliant highlight wash
    # 22:    mate highlight wash
    # 23:    book underline subtle bar
    # 24:    capture × muted ink
    pal_light = [
        rgba("#b91c1c"), rgba("#dc2626"), rgba("#ffffff"),  # 0,1,2 blunder
        rgba("#b45309"), rgba("#d97706"), rgba("#171717"),  # 3,4,5 mistake + dark pill ink
        rgba("#92400e"), rgba("#eab308"),                   # 6,7 inacc
        rgba("#6b4423"), rgba("#a67449"),                   # 8,9 book
        rgba("#1d4ed8"), rgba("#2563eb"),                   # 10,11 great
        rgba("#0f766e"), rgba("#0d9488"),                   # 12,13 brilliant
        rgba("#155e36"), rgba("#1f6f43"),                   # 14,15 mate (tournament forest green)
        rgba("#8a867e"),                                    # 16 dim (warm neutral)
        rgba("#c5c1b8"),                                    # 17 dim2 (ss01 muted)
        rgba("#fee2e2"),                                    # 18 blunder wash
        rgba("#fef3c7"),                                    # 19 mistake/inacc wash
        rgba("#dbeafe"),                                    # 20 great wash
        rgba("#ccfbf1"),                                    # 21 brilliant wash
        rgba("#dcfce7"),                                    # 22 mate wash
        rgba("#d9b99b"),                                    # 23 book underline
        rgba("#73706a"),                                    # 24 subtle capture ×
    ]
    pal_dark = [
        rgba("#ff7b7b"), rgba("#dc2626"), rgba("#ffffff"),  # 0,1,2 blunder
        rgba("#ffb057"), rgba("#ea580c"), rgba("#111111"),  # 3,4,5 mistake + dark pill ink
        rgba("#fde047"), rgba("#eab308"),                   # 6,7 inacc
        rgba("#d5a47d"), rgba("#8c5a32"),                   # 8,9 book
        rgba("#7cb4ff"), rgba("#2563eb"),                   # 10,11 great
        rgba("#5eead4"), rgba("#0d9488"),                   # 12,13 brilliant
        rgba("#6ee7b7"), rgba("#10b981"),                   # 14,15 mate
        rgba("#6e6e6e"),                                    # 16 dim
        rgba("#444444"),                                    # 17 dim2
        rgba("#421616"),                                    # 18 blunder wash
        rgba("#3b260b"),                                    # 19 mistake/inacc wash
        rgba("#122745"),                                    # 20 great wash
        rgba("#0d3633"),                                    # 21 brilliant wash
        rgba("#0e3324"),                                    # 22 mate wash
        rgba("#6b4b30"),                                    # 23 book underline
        rgba("#888888"),                                    # 24 subtle capture ×
    ]
    palettes = [pal_light, pal_dark]

    # (ink_idx, pill_bg_idx, pill_fg_idx, wash_idx_or_None, underline_idx_or_None)
    VERDICT_STYLE = {
        "blunder":   (0,  1, 2, 18, 1),
        "mistake":   (3,  4, 2, 19, 4),
        "inacc":     (6,  7, 5, 19, 7),
        "book":      (8,  9, 2, None, 23),
        "great":     (10, 11, 2, 20, 11),
        "brilliant": (12, 13, 2, 21, 13),
        "mate":      (14, 15, 2, 22, 15),
    }

    colr_layers: Dict[str, List[Tuple[str, int]]] = {}
    base_glyphs: List[str] = list(font.getGlyphOrder())
    mark_glyphs: List[str] = []

    def add_base(name: str, glyph: Glyph, width: int) -> None:
        add_glyph(font, name, glyph, width)
        base_glyphs.append(name)

    def add_mark(name: str) -> None:
        add_glyph(font, name, make_empty_glyph(), 0, 0)
        mark_glyphs.append(name)

    add_base("zero.width", make_empty_glyph(), 0)

    # ------------------------------------------------------------------
    # 2. Import Crisp Solid Staunton Chess Figurines (♚ ♛ ♜ ♝ ♞) & ×
    # ------------------------------------------------------------------
    fig_glyphs: Dict[str, str] = {}
    for letter, uni in FIGURINE_UNICODE.items():
        gn = f"fig.{letter}"
        # Crisp Staunton figurine sized nicely to cap-height (760 units tall, baseline -10)
        g = import_centered_glyph(dejavu_font, uni, target_w=FIG_W, target_h=770, y_bottom=-15)
        add_base(gn, g, FIG_W)
        fig_glyphs[letter] = gn

    # Typographic capture cross `×` (centered nicely in 520 width)
    mult_w = 500
    mult_g = import_centered_glyph(dejavu_font, "\u00D7", target_w=mult_w, target_h=340, y_bottom=145)
    add_base("sym.mult.raw", mult_g, mult_w)
    add_base("sym.mult", copy_glyph(font, "sym.mult.raw", dst_gs), mult_w)
    colr_layers["sym.mult"] = [("sym.mult.raw", 24)]

    # Continuous seamless highlight wash & underline bar layer outlines (for CELL_W, FIG_W, mult_w)
    # Overlap ±18 units horizontally so adjacent glyphs form ONE unbroken highlighter bar!
    def make_bg_layers(prefix: str, w: int):
        wash_gn = f"hl.wash.{prefix}"
        ul_gn = f"hl.ul.{prefix}"
        add_base(wash_gn, draw_rect(-18, -110, w + 18, 790), w)
        add_base(ul_gn, draw_rect(-18, -135, w + 18, -62), w)
        return wash_gn, ul_gn

    wash_cell, ul_cell = make_bg_layers("cell", CELL_W)
    wash_fig, ul_fig = make_bg_layers("fig", FIG_W)
    wash_mult, ul_mult = make_bg_layers("mult", mult_w)

    # ------------------------------------------------------------------
    # 3. SemiBold Outlines + COLRv0 Highlighted Move Glyphs (with Figurines & ×!)
    # ------------------------------------------------------------------
    san_gnames = [gname_of(ch) for ch in SAN_CHARS]
    bold_layer_name: Dict[str, str] = {}
    for ch in SAN_CHARS:
        gn = gname_of(ch)
        bgn = f"bold.{gn}"
        add_base(bgn, copy_glyph(bold_font, bold_cmap[ord(ch)], dst_gs), CELL_W)
        bold_layer_name[gn] = bgn

    verdict_char_map: Dict[str, Dict[str, str]] = {v: {} for v in VERDICTS}
    for v in VERDICTS:
        ink_idx, _, _, wash_idx, ul_idx = VERDICT_STYLE[v]
        for ch in SAN_CHARS:
            gn = gname_of(ch)
            out_gn = f"c.{v}.{gn}"
            # Inside chess moves, K/Q/R/B/N render as solid Staunton figurines, x renders as ×!
            if ch in fig_glyphs:
                fg_layer = fig_glyphs[ch]
                w = FIG_W
                w_bg, u_bg = wash_fig, ul_fig
                fallback_g = copy_glyph(font, fg_layer, dst_gs)
            elif ch == "x":
                fg_layer = "sym.mult.raw"
                w = mult_w
                w_bg, u_bg = wash_mult, ul_mult
                fallback_g = copy_glyph(font, "sym.mult.raw", dst_gs)
            else:
                fg_layer = gn if v == "book" else bold_layer_name[gn]
                w = CELL_W
                w_bg, u_bg = wash_cell, ul_cell
                fallback_g = copy_glyph(font if v == "book" else bold_font, gn if v == "book" else bold_cmap[ord(ch)], dst_gs)

            add_base(out_gn, fallback_g, w)
            layers = []
            if wash_idx is not None:
                layers.append((w_bg, wash_idx))
            if ul_idx is not None:
                layers.append((u_bg, ul_idx))
            layers.append((fg_layer, ink_idx))
            colr_layers[out_gn] = layers
            verdict_char_map[v][gn] = out_gn

    # ------------------------------------------------------------------
    # 4. Dimmed ASCII + Dimmed Figurines (for headers, comments, move nums, ss01)
    # ------------------------------------------------------------------
    printable_ascii = [chr(c) for c in range(0x21, 0x7F)]
    dim_map: Dict[str, str] = {}
    dim_ss01_map: Dict[str, str] = {}
    for ch in printable_ascii:
        gn = gname_of(ch)
        dgn = f"dim.{gn}"
        add_base(dgn, copy_glyph(font, gn, dst_gs), CELL_W)
        colr_layers[dgn] = [(gn, 16)]
        dim_map[gn] = dgn

        d2gn = f"dim2.{gn}"
        add_base(d2gn, copy_glyph(font, gn, dst_gs), CELL_W)
        colr_layers[d2gn] = [(gn, 17)]
        dim_ss01_map[gn] = d2gn

    for letter, fgn in fig_glyphs.items():
        d2 = f"dim2.{fgn}"
        add_base(d2, copy_glyph(font, fgn, dst_gs), FIG_W)
        colr_layers[d2] = [(fgn, 17)]
        dim_ss01_map[fgn] = d2
    add_base("dim2.sym.mult", copy_glyph(font, "sym.mult.raw", dst_gs), mult_w)
    colr_layers["dim2.sym.mult"] = [("sym.mult.raw", 17)]
    dim_ss01_map["sym.mult"] = "dim2.sym.mult"

    add_base("dim.space", make_empty_glyph(), CELL_W)
    dim_map["space"] = "dim.space"

    res_chars = list("012/-")
    res_map: Dict[str, str] = {}
    for ch in res_chars:
        gn = gname_of(ch)
        rgn = f"res.{gn}"
        add_base(rgn, copy_glyph(bold_font, bold_cmap[ord(ch)], dst_gs), CELL_W)
        res_map[gn] = rgn

    # ------------------------------------------------------------------
    # 5. Crisp Vector COLRv0 Pill Seals (capped seamlessly at the right of highlight bars!)
    # ------------------------------------------------------------------
    badge_specs = {
        "blunder":   ("??",    820, 0.62, -45.0),
        "mistake":   ("?",     620, 0.64,  0.0),
        "inacc":     ("?!",    800, 0.60, -55.0),
        "book":      ("BOOK",  680, 0.0,   0.0),
        "great":     ("!",     580, 0.64,  0.0),
        "brilliant": ("!!",    760, 0.62, -65.0),
        "mate":      ("CROWN", 720, 0.0,   0.0),
    }
    pill_y0, pill_y1, pill_r = 45, 695, 165
    pad_l, pad_r = 85, 70

    badge_glyphs: Dict[str, str] = {}
    for v, (label_txt, pill_w, sc, trk) in badge_specs.items():
        _, bg_idx, fg_idx, wash_idx, ul_idx = VERDICT_STYLE[v]
        x0 = pad_l
        x1 = pad_l + pill_w
        adv_w = x1 + pad_r

        bg_g = draw_rounded_pill(x0, pill_y0, x1, pill_y1, pill_r)
        if label_txt == "BOOK":
            fg_g = draw_book_icon(x0, pill_y0, x1, pill_y1)
        elif label_txt == "CROWN":
            fg_g = draw_crown_icon(x0, pill_y0, x1, pill_y1)
        else:
            fg_g = draw_pill_text(bold_font, label_txt, x0, pill_y0, x1, pill_y1, sc, trk)

        bg_name = f"badge.{v}.bg"
        fg_name = f"badge.{v}.fg"
        top_name = f"badge.{v}"
        add_base(bg_name, bg_g, adv_w)
        add_base(fg_name, fg_g, adv_w)
        add_base(top_name, fg_g, adv_w)

        layers = []
        # Continue the wash & underline smoothly behind the seal cap!
        if wash_idx is not None:
            cap_wash = f"badge.{v}.wash"
            add_base(cap_wash, draw_rect(-18, -110, x1 + 35, 790), adv_w)
            layers.append((cap_wash, wash_idx))
        if ul_idx is not None:
            cap_ul = f"badge.{v}.ul"
            add_base(cap_ul, draw_rect(-18, -135, x1 + 35, -62), adv_w)
            layers.append((cap_ul, ul_idx))
        layers.append((bg_name, bg_idx))
        layers.append((fg_name, fg_idx))
        colr_layers[top_name] = layers
        badge_glyphs[v] = top_name

    add_base("badge.book.dim", copy_glyph(font, "badge.book.fg", dst_gs), font["hmtx"]["badge.book"][0])
    colr_layers["badge.book.dim"] = [("badge.book.bg", 17), ("badge.book.fg", 2)]

    # ------------------------------------------------------------------
    # 6. Invisible Mark Glyphs (Class 3 in GDEF, width=0)
    # ------------------------------------------------------------------
    PIECES = ("P", "N", "B", "R", "Q", "K", "O", "PrQ", "PrM")
    CAPS = ("q", "x")
    CHKS = ("n", "chk", "mate")

    meta_glyphs: List[str] = []
    for pc in PIECES:
        for cp in CAPS:
            for ck in CHKS:
                mn = f"m.{pc}.{cp}.{ck}"
                add_mark(mn)
                meta_glyphs.append(mn)

    sq_glyphs: List[str] = []
    for sq in SQUARES + ["OO", "OOO"]:
        sn = f"sq.{sq}"
        add_mark(sn)
        sq_glyphs.append(sn)

    verdict_marks = [
        "v.none", "v.tmp_hq", "v.tmp_hp", "v.tmp_cc",
        "v.book", "v.inacc", "v.mistake", "v.blunder", "v.great", "v.brilliant", "v.mate",
    ]
    for vm in verdict_marks:
        add_mark(vm)

    opening_tree = json.loads((DATA / "opening_stockfish_tree.json").read_text())
    sorted_nodes = sorted(opening_tree.keys(), key=lambda s: (len(s.split()) if s else 0, s))
    node_to_id: Dict[str, int] = {k: idx for idx, k in enumerate(sorted_nodes)}
    st_glyphs: List[str] = []
    for idx in range(len(sorted_nodes)):
        stn = f"st.{idx}"
        add_mark(stn)
        st_glyphs.append(stn)

    print(
        f"Glyph inventory: {len(base_glyphs)} base + {len(mark_glyphs)} invisible marks "
        f"= {len(font.getGlyphOrder())} total glyphs"
    )

    # ------------------------------------------------------------------
    # 7. OpenType Feature File (.fea)
    # ------------------------------------------------------------------
    fea: List[str] = []
    fea.append("languagesystem DFLT dflt;")
    fea.append("languagesystem latn dflt;")
    fea.append("")

    fea.append("table GDEF {")
    fea.append(f"  GlyphClassDef [{' '.join(base_glyphs)}], , [{' '.join(mark_glyphs)}], ;")
    fea.append("} GDEF;")
    fea.append("")

    all_ascii_gn = [gname_of(ch) for ch in printable_ascii]
    hdr_in = [gn for gn in (all_ascii_gn + ["space"]) if gn not in ("bracketright",)]
    hdr_out = [dim_map[gn] for gn in hdr_in]
    cmt_in = [gn for gn in (all_ascii_gn + ["space"]) if gn not in ("braceright",)]
    cmt_out = [dim_map[gn] for gn in cmt_in]

    file_gns = [gname_of(f) for f in FILES]
    rank_gns = [gname_of(r) for r in RANKS]
    digit_gns = [gname_of(d) for d in "0123456789"]
    upper_gns = [gname_of(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
    lower_gns = [gname_of(c) for c in "abcdefghijklmnopqrstuvwxyz"]
    lower_nonx_gns = [gname_of(c) for c in "abcdefghijklmnopqrstuvwyz"]
    alnum_gns = upper_gns + lower_gns + digit_gns
    disambig_gns = file_gns + rank_gns
    promo_minor_gns = [gname_of(c) for c in "RNB"]
    promo_all_gns = [gname_of(c) for c in "QRNB"]

    fea.append(f"@FILE = [{' '.join(file_gns)}];")
    fea.append(f"@RANK = [{' '.join(rank_gns)}];")
    fea.append(f"@DIGIT = [{' '.join(digit_gns)}];")
    fea.append(f"@LOWER = [{' '.join(lower_gns)}];")
    fea.append(f"@LOWER_NONX = [{' '.join(lower_nonx_gns)}];")
    fea.append(f"@ALNUM = [{' '.join(alnum_gns)}];")
    fea.append(f"@DISAMBIG = [{' '.join(disambig_gns)}];")
    fea.append(f"@PROMO_MINOR = [{' '.join(promo_minor_gns)}];")
    fea.append(f"@PROMO_ALL = [{' '.join(promo_all_gns)}];")
    fea.append(f"@SAN = [{' '.join(san_gnames)}];")
    fea.append(f"@HDR_IN = [{' '.join(hdr_in)}];")
    fea.append(f"@HDR_OUT = [{' '.join(hdr_out)}];")
    fea.append(f"@CMT_IN = [{' '.join(cmt_in)}];")
    fea.append(f"@CMT_OUT = [{' '.join(cmt_out)}];")
    fea.append(f"@META = [{' '.join(meta_glyphs)}];")
    fea.append(f"@SQ = [{' '.join(sq_glyphs)}];")
    fea.append(f"@V_ANY = [{' '.join(verdict_marks)}];")
    fea.append("@V_NON_MATE = [v.none v.tmp_hq v.tmp_hp v.tmp_cc v.book v.inacc v.mistake v.blunder v.great v.brilliant];")

    def meta_where(pieces=None, caps=None, chks=None) -> List[str]:
        out = []
        for pc in (pieces or PIECES):
            for cp in (caps or CAPS):
                for ck in (chks or CHKS):
                    out.append(f"m.{pc}.{cp}.{ck}")
        return out

    fea.append(f"@M_MATE = [{' '.join(meta_where(chks=('mate',)))}];")
    fea.append(f"@M_CHK = [{' '.join(meta_where(chks=('chk',)))}];")
    fea.append(f"@M_NO_CHK = [{' '.join(meta_where(chks=('n',)))}];")
    fea.append(f"@M_CAP = [{' '.join(meta_where(caps=('x',)))}];")
    fea.append(f"@M_QRBN_Q = [{' '.join(meta_where(pieces=('Q','R','B','N'), caps=('q',)))}];")
    fea.append(f"@M_RBN_Q = [{' '.join(meta_where(pieces=('R','B','N'), caps=('q',)))}];")
    fea.append(f"@M_Q_Q = [{' '.join(meta_where(pieces=('Q',), caps=('q',)))}];")
    fea.append(f"@M_R_Q = [{' '.join(meta_where(pieces=('R',), caps=('q',)))}];")
    fea.append(f"@M_BN_Q = [{' '.join(meta_where(pieces=('B','N'), caps=('q',)))}];")
    fea.append(f"@M_QRBN_X = [{' '.join(meta_where(pieces=('Q','R','B','N'), caps=('x',)))}];")
    fea.append(f"@M_QRBN_X_CHK = [{' '.join(meta_where(pieces=('Q','R','B','N'), caps=('x',), chks=('chk',)))}];")
    fea.append(f"@M_Q_X = [{' '.join(meta_where(pieces=('Q',), caps=('x',)))}];")
    fea.append(f"@M_QR_X = [{' '.join(meta_where(pieces=('Q','R'), caps=('x',)))}];")
    fea.append(f"@M_PAWN = [{' '.join(meta_where(pieces=('P',)))}];")
    fea.append(f"@M_NON_KING = [{' '.join(meta_where(pieces=('P','N','B','R','Q','O','PrQ','PrM')))}];")
    fea.append(f"@M_PRQ = [{' '.join(meta_where(pieces=('PrQ',)))}];")
    fea.append(f"@M_PRM = [{' '.join(meta_where(pieces=('PrM',)))}];")

    for pc in ("P", "N", "B", "R", "Q", "K", "O"):
        for cp in ("q", "x"):
            fea.append(f"@M_{pc}_{cp} = [{' '.join(meta_where(pieces=(pc,), caps=(cp,)))}];")

    for v in VERDICTS:
        fea.append(f"@SAN_{v.upper()} = [{' '.join(verdict_char_map[v][gn] for gn in san_gnames)}];")
    fea.append("")

    # PASS 0: Shield Headers, Comments, Results, Move Numbers
    fea.append("lookup to_hdr { sub @HDR_IN by @HDR_OUT; } to_hdr;")
    fea.append("lookup to_cmt { sub @CMT_IN by @CMT_OUT; } to_cmt;")
    fea.append("lookup pass0a_headers { sub bracketleft by dim.bracketleft; } pass0a_headers;")
    fea.append("lookup pass0b_headers_body {")
    fea.append("  sub [dim.bracketleft @HDR_OUT] @HDR_IN' lookup to_hdr;")
    fea.append("  sub @HDR_OUT bracketright' by dim.bracketright;")
    fea.append("} pass0b_headers_body;")
    fea.append("lookup pass0c_comments { sub braceleft by dim.braceleft; } pass0c_comments;")
    fea.append("lookup pass0d_comments_body {")
    fea.append("  sub [dim.braceleft @CMT_OUT] @CMT_IN' lookup to_cmt;")
    fea.append("  sub @CMT_OUT braceright' by dim.braceright;")
    fea.append("} pass0d_comments_body;")

    fea.append("lookup to_res {")
    for ch in res_chars:
        gn = gname_of(ch)
        fea.append(f"  sub {gn} by {res_map[gn]};")
    fea.append("} to_res;")
    fea.append("lookup pass0e_results {")
    fea.append("  sub one' lookup to_res hyphen' lookup to_res zero' lookup to_res;")
    fea.append("  sub zero' lookup to_res hyphen' lookup to_res one' lookup to_res;")
    fea.append("  sub one' lookup to_res slash' lookup to_res two' lookup to_res hyphen' lookup to_res one' lookup to_res slash' lookup to_res two' lookup to_res;")
    fea.append("} pass0e_results;")

    fea.append("lookup to_dim_digit {")
    for d in "0123456789":
        gn = gname_of(d)
        fea.append(f"  sub {gn} by {dim_map[gn]};")
    fea.append("  sub period by dim.period;")
    fea.append("} to_dim_digit;")
    fea.append("lookup emit_st0 { sub period by dim.period st.0; } emit_st0;")
    fea.append("lookup pass0f_move_nums {")
    fea.append("  sub @DIGIT' lookup to_dim_digit @DIGIT' lookup to_dim_digit @DIGIT' lookup to_dim_digit period' lookup to_dim_digit;")
    fea.append("  sub @DIGIT' lookup to_dim_digit @DIGIT' lookup to_dim_digit period' lookup to_dim_digit;")
    fea.append("  sub one' lookup to_dim_digit period' lookup to_dim_digit period' lookup to_dim_digit period' lookup to_dim_digit;")
    fea.append("  sub one' lookup to_dim_digit period' lookup emit_st0;")
    fea.append("  sub @DIGIT' lookup to_dim_digit period' lookup to_dim_digit;")
    fea.append("  sub dim.period period' lookup to_dim_digit period' lookup to_dim_digit;")
    fea.append("} pass0f_move_nums;")
    fea.append("")

    # PASS 1: Parse Every SAN Move -> [meta, sq, v.none]
    for f in FILES:
        fea.append(f"lookup emit_sq_{f} {{")
        for r in RANKS:
            rgn = gname_of(r)
            fea.append(f"  sub {rgn} by {rgn} m.P.q.n sq.{f}{r};")
        fea.append(f"}} emit_sq_{f};")

    fea.append("lookup pass1a_emit_sq {")
    fea.append("  ignore sub @FILE @RANK' @ALNUM;")
    fea.append("  ignore sub @LOWER @LOWER_NONX @FILE @RANK';")
    for f in FILES:
        fea.append(f"  sub {gname_of(f)} @RANK' lookup emit_sq_{f};")
    fea.append("} pass1a_emit_sq;")

    fea.append("lookup pass1b_refine_meta {")
    for pc in ("Q", "R", "B", "N", "K"):
        pgn = gname_of(pc)
        fea.append(f"  sub {pgn} @FILE @RANK x @FILE @RANK m.P.q.n' by m.{pc}.x.n;")
        fea.append(f"  sub {pgn} @DISAMBIG x @FILE @RANK m.P.q.n' by m.{pc}.x.n;")
        fea.append(f"  sub {pgn} x @FILE @RANK m.P.q.n' by m.{pc}.x.n;")
        fea.append(f"  sub {pgn} @FILE @RANK @FILE @RANK m.P.q.n' by m.{pc}.q.n;")
        fea.append(f"  sub {pgn} @DISAMBIG @FILE @RANK m.P.q.n' by m.{pc}.q.n;")
        fea.append(f"  sub {pgn} @FILE @RANK m.P.q.n' by m.{pc}.q.n;")
    fea.append("  sub @FILE x @FILE @RANK m.P.q.n' by m.P.x.n;")
    fea.append("} pass1b_refine_meta;")

    fea.append("lookup emit_ooo { sub O by O m.O.q.n sq.OOO; } emit_ooo;")
    fea.append("lookup emit_oo { sub O by O m.O.q.n sq.OO; } emit_oo;")
    fea.append("lookup pass1c_castling {")
    fea.append("  ignore sub O hyphen O hyphen O' [hyphen @ALNUM];")
    fea.append("  sub O hyphen O hyphen O' lookup emit_ooo;")
    fea.append("  ignore sub O hyphen O' [hyphen @ALNUM];")
    fea.append("  ignore sub O hyphen O hyphen O';")
    fea.append("  sub O hyphen O' lookup emit_oo;")
    fea.append("} pass1c_castling;")

    fea.append("lookup to_chk {")
    for pc in PIECES:
        for cp in CAPS:
            fea.append(f"  sub m.{pc}.{cp}.n by m.{pc}.{cp}.chk;")
    fea.append("} to_chk;")
    fea.append("lookup to_mate {")
    for pc in PIECES:
        for cp in CAPS:
            fea.append(f"  sub m.{pc}.{cp}.n by m.{pc}.{cp}.mate;")
    fea.append("} to_mate;")

    fea.append("lookup pass1d_promo_chk {")
    fea.append("  sub m.P.q.n' @SQ equal Q numbersign by m.PrQ.q.mate;")
    fea.append("  sub m.P.x.n' @SQ equal Q numbersign by m.PrQ.x.mate;")
    fea.append("  sub m.P.q.n' @SQ equal Q plus by m.PrQ.q.chk;")
    fea.append("  sub m.P.x.n' @SQ equal Q plus by m.PrQ.x.chk;")
    fea.append("  sub m.P.q.n' @SQ equal Q by m.PrQ.q.n;")
    fea.append("  sub m.P.x.n' @SQ equal Q by m.PrQ.x.n;")
    fea.append("  sub m.P.q.n' @SQ equal @PROMO_MINOR numbersign by m.PrM.q.mate;")
    fea.append("  sub m.P.x.n' @SQ equal @PROMO_MINOR numbersign by m.PrM.x.mate;")
    fea.append("  sub m.P.q.n' @SQ equal @PROMO_MINOR plus by m.PrM.q.chk;")
    fea.append("  sub m.P.x.n' @SQ equal @PROMO_MINOR plus by m.PrM.x.chk;")
    fea.append("  sub m.P.q.n' @SQ equal @PROMO_MINOR by m.PrM.q.n;")
    fea.append("  sub m.P.x.n' @SQ equal @PROMO_MINOR by m.PrM.x.n;")
    fea.append("  sub @META' lookup to_mate @SQ numbersign;")
    fea.append("  sub @META' lookup to_chk @SQ plus;")
    fea.append("} pass1d_promo_chk;")

    fea.append("lookup emit_v_after_sym {")
    for gn in ["plus", "numbersign"] + promo_all_gns:
        fea.append(f"  sub {gn} by {gn} v.none;")
    fea.append("} emit_v_after_sym;")
    fea.append("lookup emit_v_after_sq {")
    for sn in sq_glyphs:
        fea.append(f"  sub {sn} by {sn} v.none;")
    fea.append("} emit_v_after_sq;")
    fea.append("lookup pass1e_emit_verdict {")
    fea.append("  sub @META @SQ equal @PROMO_ALL plus' lookup emit_v_after_sym;")
    fea.append("  sub @META @SQ equal @PROMO_ALL numbersign' lookup emit_v_after_sym;")
    fea.append("  ignore sub @META @SQ equal @PROMO_ALL' [plus numbersign];")
    fea.append("  sub @META @SQ equal @PROMO_ALL' lookup emit_v_after_sym;")
    fea.append("  sub @META @SQ plus' lookup emit_v_after_sym;")
    fea.append("  sub @META @SQ numbersign' lookup emit_v_after_sym;")
    fea.append("  ignore sub @META @SQ' [equal plus numbersign];")
    fea.append("  sub @META @SQ' lookup emit_v_after_sq;")
    fea.append("} pass1e_emit_verdict;")
    fea.append("")

    # PASS 2: Opening Book & Stockfish-18 Opening Tree
    child_ids_used = set()
    by_depth: Dict[int, List[Tuple[int, str, dict]]] = {d: [] for d in range(6)}
    for pref_str, node in opening_tree.items():
        d = len(pref_str.split()) if pref_str else 0
        if d < 6:
            by_depth[d].append((node_to_id[pref_str], pref_str, node))
    for d in range(6):
        for nid, pref_str, node in by_depth[d]:
            for mv in node["book"]:
                child_key = f"{pref_str} {mv}".strip()
                if child_key in node_to_id:
                    child_ids_used.add(node_to_id[child_key])
    for cid in sorted(child_ids_used):
        fea.append(f"lookup bk_to_{cid} {{ sub v.none by v.book st.{cid}; }} bk_to_{cid};")

    for d in range(6):
        fea.append(f"lookup pass2_open_ply{d+1} {{")
        fea.append("  lookupflag IgnoreBaseGlyphs;")
        for nid, pref_str, node in by_depth[d]:
            seen_sigs = set()
            for mv in node["book"]:
                p = parse_san(mv)
                sig = (p["piece"], "x" if p["cap"] else "q", p["sq"])
                if sig in seen_sigs:
                    continue
                seen_sigs.add(sig)
                mcls, sqg = f"@M_{sig[0]}_{sig[1]}", f"sq.{sig[2]}"
                child_key = f"{pref_str} {mv}".strip()
                if child_key in node_to_id:
                    fea.append(f"  sub st.{nid} {mcls} {sqg} v.none' lookup bk_to_{node_to_id[child_key]};")
                else:
                    fea.append(f"  sub st.{nid} {mcls} {sqg} v.none' by v.book;")
            for mv, (_, loss) in sorted(node["bad"].items()):
                p = parse_san(mv)
                sig = (p["piece"], "x" if p["cap"] else "q", p["sq"])
                if sig in seen_sigs:
                    continue
                seen_sigs.add(sig)
                mcls, sqg = f"@M_{sig[0]}_{sig[1]}", f"sq.{sig[2]}"
                target_v = "v.blunder" if loss >= 220 else ("v.mistake" if loss >= 100 else "v.inacc")
                fea.append(f"  sub st.{nid} {mcls} {sqg} v.none' by {target_v};")
        fea.append(f"}} pass2_open_ply{d+1};")

    fea.append("lookup pass2_cleanup_states {")
    fea.append("  lookupflag IgnoreBaseGlyphs;")
    for cid in sorted(child_ids_used):
        fea.append(f"  sub v.book st.{cid} by v.book;")
    fea.append("} pass2_cleanup_states;")
    fea.append("")

    # PASS 3: Universal Tactical Lookahead Engine
    fea.append("lookup pass3a_mate_promo {")
    fea.append("  lookupflag IgnoreBaseGlyphs;")
    fea.append("  sub @M_MATE @SQ @V_ANY' by v.mate;")
    fea.append("  sub @M_PRM @SQ v.none' by v.brilliant;")
    fea.append("  sub @M_PRQ @SQ v.none' by v.great;")
    fea.append("} pass3a_mate_promo;")

    fea.append("lookup pass3b_mark_hung {")
    fea.append("  lookupflag IgnoreBaseGlyphs;")
    for sq in SQUARES:
        fea.append(f"  sub @M_QRBN_Q sq.{sq} @V_NON_MATE' @M_CAP sq.{sq} by v.tmp_hq;")
        fea.append(f"  sub @M_PAWN sq.{sq} @V_ANY @M_QRBN_X sq.{sq} @V_NON_MATE' @M_CAP sq.{sq} by v.tmp_hp;")
    fea.append("} pass3b_mark_hung;")

    fea.append("lookup pass3c_resolve_hung {")
    fea.append("  lookupflag IgnoreBaseGlyphs;")
    fea.append("  sub [v.tmp_hq v.tmp_hp]' @META @SQ @V_ANY @M_MATE by v.brilliant;")
    fea.append("  sub @M_RBN_Q @SQ v.tmp_hq' @META @SQ @V_ANY @M_CHK by v.brilliant;")
    for sq in SQUARES:
        fea.append(f"  sub @M_Q_Q sq.{sq} v.tmp_hq' @M_Q_X sq.{sq} @V_ANY @M_CAP sq.{sq} by v.none;")
        fea.append(f"  sub @M_R_Q sq.{sq} v.tmp_hq' @M_QR_X sq.{sq} @V_ANY @M_CAP sq.{sq} by v.none;")
        fea.append(f"  sub @M_BN_Q sq.{sq} v.tmp_hq' @M_QRBN_X sq.{sq} @V_ANY @M_CAP sq.{sq} by v.none;")
        fea.append(f"  sub @M_QRBN_X sq.{sq} v.tmp_hp' @M_CAP sq.{sq} @V_ANY @M_CAP sq.{sq} by v.none;")
    fea.append("  sub @M_RBN_Q @SQ v.tmp_hq' @M_CAP @SQ @V_ANY @M_CAP by v.none;")
    fea.append("} pass3c_resolve_hung;")

    fea.append("lookup pass3c2_commit_blunder {")
    fea.append("  lookupflag IgnoreBaseGlyphs;")
    fea.append("  sub v.tmp_hq by v.blunder;")
    fea.append("  sub v.tmp_hp by v.blunder;")
    fea.append("} pass3c2_commit_blunder;")

    fea.append("lookup pass3d_pre_mate {")
    fea.append("  lookupflag IgnoreBaseGlyphs;")
    fea.append("  sub @M_NO_CHK @SQ @V_ANY @M_NON_KING @SQ @V_NON_MATE' @M_MATE by v.blunder;")
    fea.append("} pass3d_pre_mate;")

    fea.append("lookup pass3e_chk_cap_mark {")
    fea.append("  lookupflag IgnoreBaseGlyphs;")
    fea.append("  sub @M_QRBN_X_CHK @SQ v.none' by v.tmp_cc;")
    fea.append("} pass3e_chk_cap_mark;")
    fea.append("lookup pass3e_chk_cap_clear {")
    fea.append("  lookupflag IgnoreBaseGlyphs;")
    for sq in SQUARES:
        fea.append(f"  sub sq.{sq} v.tmp_cc' @M_CAP sq.{sq} by v.none;")
    fea.append("} pass3e_chk_cap_clear;")
    fea.append("lookup pass3e_chk_cap_commit {")
    fea.append("  lookupflag IgnoreBaseGlyphs;")
    fea.append("  sub v.tmp_cc by v.great;")
    fea.append("} pass3e_chk_cap_commit;")

    fea.append("lookup pass3f_punish_blunder {")
    fea.append("  lookupflag IgnoreBaseGlyphs;")
    for sq in SQUARES:
        fea.append(f"  sub sq.{sq} v.blunder @M_CAP sq.{sq} v.none' by v.great;")
    fea.append("} pass3f_punish_blunder;")
    fea.append("")

    # PASS 4: Highlight Graded Moves + Render Seals + Convert Uncolored Moves to Figurines & ×!
    for v in VERDICTS:
        fea.append(f"lookup paint_{v} {{ sub @SAN by @SAN_{v.upper()}; }} paint_{v};")

    fea.append("lookup pass4a_seed_color {")
    for v in VERDICTS:
        fea.append(f"  sub @SAN' lookup paint_{v} v.{v};")
        fea.append(f"  sub @SAN' lookup paint_{v} @META @SQ v.{v};")
    fea.append("} pass4a_seed_color;")

    for step in range(1, 7):
        fea.append(f"lookup pass4b_prop_{step} {{")
        fea.append("  lookupflag IgnoreMarks;")
        for v in VERDICTS:
            fea.append(f"  sub @SAN' lookup paint_{v} @SAN_{v.upper()};")
        fea.append(f"}} pass4b_prop_{step};")

    # Pass 4c: Convert remaining uncolored SAN moves' piece letters -> Staunton figurines & x -> ×!
    # Anchored strictly on `@FILE @RANK @META` so English words outside chess moves NEVER trigger!
    fea.append("lookup pass4c_figurines {")
    for letter, fgn in fig_glyphs.items():
        lgn = gname_of(letter)
        fea.append(f"  sub {lgn}' @FILE @RANK x @FILE @RANK @META by {fgn};")
        fea.append(f"  sub {lgn}' @DISAMBIG x @FILE @RANK @META by {fgn};")
        fea.append(f"  sub {lgn}' x @FILE @RANK @META by {fgn};")
        fea.append(f"  sub {lgn}' @FILE @RANK @FILE @RANK @META by {fgn};")
        fea.append(f"  sub {lgn}' @DISAMBIG @FILE @RANK @META by {fgn};")
        fea.append(f"  sub {lgn}' @FILE @RANK @META by {fgn};")
    fea.append("  sub x' @FILE @RANK @META by sym.mult;")
    fea.append("} pass4c_figurines;")

    fea.append("lookup pass4d_badges {")
    for v in VERDICTS:
        fea.append(f"  sub v.{v} by {badge_glyphs[v]};")
    fea.append("} pass4d_badges;")
    fea.append("")

    # Feature `calt`
    fea.append("feature calt {")
    for lk in (
        "pass0a_headers", "pass0b_headers_body", "pass0c_comments", "pass0d_comments_body",
        "pass0e_results", "pass0f_move_nums",
        "pass1a_emit_sq", "pass1b_refine_meta", "pass1c_castling", "pass1d_promo_chk", "pass1e_emit_verdict",
        "pass2_open_ply1", "pass2_open_ply2", "pass2_open_ply3", "pass2_open_ply4", "pass2_open_ply5", "pass2_open_ply6",
        "pass2_cleanup_states",
        "pass3a_mate_promo", "pass3b_mark_hung", "pass3c_resolve_hung", "pass3c2_commit_blunder",
        "pass3d_pre_mate", "pass3e_chk_cap_mark", "pass3e_chk_cap_clear", "pass3e_chk_cap_commit", "pass3f_punish_blunder",
        "pass4a_seed_color", "pass4b_prop_1", "pass4b_prop_2", "pass4b_prop_3", "pass4b_prop_4", "pass4b_prop_5", "pass4b_prop_6",
        "pass4c_figurines", "pass4d_badges",
    ):
        fea.append(f"  lookup {lk};")
    fea.append("} calt;")
    fea.append("")

    # Feature `ss01`: Blunders Focus (dims plain moves, figurines & book moves)
    fea.append("feature ss01 {")
    for gn in all_ascii_gn:
        fea.append(f"  sub {gn} by {dim_ss01_map[gn]};")
    for letter, fgn in fig_glyphs.items():
        fea.append(f"  sub {fgn} by {dim_ss01_map[fgn]};")
    fea.append("  sub sym.mult by dim2.sym.mult;")
    for ch in SAN_CHARS:
        gn = gname_of(ch)
        if ch in fig_glyphs:
            fea.append(f"  sub {verdict_char_map['book'][gn]} by {dim_ss01_map[fig_glyphs[ch]]};")
        elif ch == "x":
            fea.append(f"  sub {verdict_char_map['book'][gn]} by dim2.sym.mult;")
        else:
            fea.append(f"  sub {verdict_char_map['book'][gn]} by {dim_ss01_map[gn]};")
    fea.append("  sub badge.book by badge.book.dim;")
    fea.append("} ss01;")
    fea.append("")

    # Feature `ss02`: Hide pill seals (keep figurines & highlight washes)
    fea.append("feature ss02 {")
    for v in VERDICTS:
        fea.append(f"  sub {badge_glyphs[v]} by zero.width;")
    fea.append("  sub badge.book.dim by zero.width;")
    fea.append("} ss02;")
    fea.append("")

    # Feature `ss03`: GPOS Width Telemetry Scorer
    fea.append("feature ss03 {")
    fea.append("  pos badge.blunder <0 0 3000 0>;")
    fea.append("  pos badge.mistake <0 0 250 0>;")
    fea.append("  pos badge.inacc <0 0 250 0>;")
    fea.append("  pos badge.great <0 0 10 0>;")
    fea.append("  pos badge.brilliant <0 0 10 0>;")
    fea.append("  pos badge.mate <0 0 10 0>;")
    fea.append("  pos badge.book <0 0 1 0>;")
    fea.append("} ss03;")
    fea.append("")

    fea_src = "\n".join(fea)
    (DIST / "BlunderMono.fea").write_text(fea_src)
    print(f"Compiling OpenType GSUB/GPOS/GDEF ({len(fea)} lines)...")
    addOpenTypeFeaturesFromString(font, fea_src)

    # COLRv0 & CPAL v1
    colr = newTable("COLR")
    colr.version = 0
    colr.ColorLayers = {}
    for colr_g, layers in colr_layers.items():
        recs = []
        for layer_g, color_idx in layers:
            rec = otTables.LayerRecord()
            rec.name = layer_g
            rec.colorID = color_idx
            recs.append(rec)
        colr.ColorLayers[colr_g] = recs
    font["COLR"] = colr

    cpal = newTable("CPAL")
    cpal.version = 1
    cpal.numPaletteEntries = len(palettes[0])
    cpal.palettes = [[Color(b, g, r, a) for (b, g, r, a) in pal] for pal in palettes]
    cpal.paletteTypes = [0x0001, 0x0002]
    cpal.paletteLabels = [0xFFFF, 0xFFFF]
    cpal.paletteEntryLabels = [0xFFFF] * len(palettes[0])
    font["CPAL"] = cpal

    name_tbl = font["name"]
    name_updates = {
        0: "Blunder Mono — IBM Plex Mono + DejaVu Sans figurines (SIL OFL / Bitstream)",
        1: "Blunder Mono",
        2: "Regular",
        3: "BlunderMono-Regular-2.0",
        4: "Blunder Mono",
        5: "Version 2.000",
        6: "BlunderMono-Regular",
        16: "Blunder Mono",
        17: "Regular",
    }
    for nid, val in name_updates.items():
        name_tbl.setName(val, nid, 3, 1, 0x0409)
        name_tbl.setName(val, nid, 1, 0, 0)

    ttf_path = DIST / "BlunderMono.ttf"
    woff2_path = DIST / "BlunderMono.woff2"
    font.save(str(ttf_path))

    woff_font = TTFont(str(ttf_path))
    woff_font.flavor = "woff2"
    woff_font.save(str(woff2_path))

    print(
        f"Built {ttf_path} ({ttf_path.stat().st_size / 1024:.1f} KB) "
        f"and {woff2_path} ({woff2_path.stat().st_size / 1024:.1f} KB)"
    )
    return ttf_path, woff2_path


if __name__ == "__main__":
    build_font()

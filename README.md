# Blunder Mono

A chess game-review analyzer compiled into a **62.5 KB `.woff2` OpenType font**. Paste any Chess.com or Lichess PGN into a plain `<textarea>`, Apple Notes, Figma, or VS Code—blunders, opening mistakes, tactical sacrifices, and GM book moves highlight live with **zero JavaScript and zero chess engine at runtime**.

- **Live playground**: https://blunder-mono.vercel.app
- **Download**: [`dist/BlunderMono.woff2`](dist/BlunderMono.woff2) (62.5 KB) · [`dist/BlunderMono.ttf`](dist/BlunderMono.ttf) (270.6 KB)

![Blunder Mono in Chrome](eval/chrome_dark.png)

## What it does (100% pure OpenType `GSUB` + `COLRv0` + `GPOS`)

- **PGN Shielding & Typography**: Headers (`[Event ...]`, `[White ...]`, `[Link "..."]`) and clock comments (`{[%clk 0:09:58]}`) softly dim and are protected from false move matching. Move numbers (`1.`, `12...`) recede cleanly so moves stand out.
- **Verified GM Opening Book + Stockfish-18 Opening Tree (Plies 1–6)**: Mined from 38,285 GM games (Carlsen, Nakamura, Caruana, Kasparov, Fischer, Anand, Karpov, Kramnik) and filtered/graded across 203 positions (479 Stockfish-verified book edges + 2,636 Stockfish-graded opening mistakes & blunders like `1. f3?`, `1. g4??`, `2. Ke2?`, `3. Nh3?!`, Scholar's Mate, Damiano).
- **Universal Tactical Lookahead Engine (`IgnoreBaseGlyphs`, Moves 1–200)**:
  - **Blunder (`??`)**: Hanging quiet pieces (`Q/R/B/N` moved to square `S`, immediately captured on `S` without equal recapture or captured by a lower-value piece), bad pawn trades (`dxe4 Bxe4 Nxe4`), and unforced non-King moves that allow Mate-in-1.
  - **Brilliant (`!!`)**: Tactical sacrifices immediately followed by checkmate (`Qb8+!! Nxb8 Rd8#`, `Re8+!! Qxe8 Qxg7#`), rook/minor sacrifices into check (`Rb7!! Rxb7 Qc1+`), and underpromotions (`=N`/`=R`/`=B`).
  - **Great (`!`)**: Punishing a flagged blunder (`5... Nxe4!`), unrecaptured checking captures (`12... Qxg3+!`), and queen promotions (`=Q`).
  - **Checkmate (`♛`)**: Any `...#` move gets a crisp emerald checkmate crown badge.
- **OpenType Features**:
  - `calt` (default): Full Chess.com-style colored moves + inline `COLRv0` vector pill badges (native Light & Dark `CPAL` palettes via `font-palette`).
  - `ss01`: **Blunders Focus** — dims ordinary and book moves so blunders and tactics leap out.
  - `ss02`: **Ink Only** — colored SemiBold moves without inline pill badges.
  - `ss03`: **`GPOS` Width Telemetry** — encodes Blunder / Mistake / Great / Book counts directly in advance-width deltas (`width(ss03=1) - width(ss03=0)`), letting the playground display live game totals with zero JS PGN parsing.

## Honest Benchmark vs. Stockfish 18

Evaluated by shaping **76 real games (4,729 plies)**—36 Chess.com games (~450–600 Elo) + 40 Carlsen/Nakamura games—directly through the compiled `BlunderMono.ttf` binary via `uharfbuzz` against Stockfish 18 (depth 12):

| Signal | Chess.com Games (36 games, 1,643 plies) | GM Games (40 games, 3,086 plies) |
|---|---|---|
| **Blunder (`??`) precision** (SF blunder/mistake or `≥100 cp` loss) | **92.0%** (`23/25`) | **66.7%** (`2/3`, 0.03% FPR) |
| **Any-Error (`??` / `?` / `?!`) precision** | **94.1%** (`32/34`) | **75.0%** (`3/4`) |
| **Great / Brilliant / Mate (`!` / `!!` / `♛`) precision** | **94.3%** (`66/70`) | **92.5%** (`37/40`) |
| **GM Opening Book precision** | **96.3%** (`104/108`) | **100.0%** (`199/199`) |
| **`GPOS ss03` telemetry exact match** | **76 / 76 games (100%)** | — |

**Honest limitations**: Pure OpenType `GSUB` has no 64-square board memory. It catches hanging pieces, bad pawn trades, mate-in-1 blunders, tactical sacrifices into check/mate, and 203 Stockfish-18 opening positions in `<1 ms` with zero engine, while leaving quiet positional mistakes and multi-move forks to Stockfish.

## Quick Start

```bash
# Install on macOS (try live in Apple Notes, TextEdit, VS Code)
open dist/BlunderMono.ttf

# Run the local playground
python3 -m http.server 8944
# Open http://127.0.0.1:8944/playground/
```

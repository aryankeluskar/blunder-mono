# Blunder Mono

Blunder Mono: a chess game analyzer compiled to a **64.4 KB `.woff2`** font (**281.8 KB `.ttf`**). Paste any Chess.com or Lichess PGN into a textarea, Apple Notes, Figma, or VS Code. Piece letters become Staunton figurines; blunders, mistakes, sacrifices, and GM book moves highlight live. No JavaScript. No engine at runtime.

- **Live playground**: https://blunder-mono.vercel.app
- **Download**: [`dist/BlunderMono.woff2`](dist/BlunderMono.woff2) (64.4 KB) · [`dist/BlunderMono.ttf`](dist/BlunderMono.ttf) (281.8 KB)

![Blunder Mono in Chrome](eval/chrome_hero.png)

## How it works (`GSUB` + `COLRv0` + `GPOS`)

- **Staunton figurines & PGN safety**: Piece letters (`K`, `Q`, `R`, `B`, `N`) swap to solid Staunton figurines (`♚ ♛ ♜ ♝ ♞`) and `x` swaps to `×`. PGN headers (`[Event ...]`) and clock tags (`{[%clk 0:09:58]}`) dim and are ignored by the move rules.
- **GM opening book + Stockfish 18 grading (plies 1–6)**: Mined from 38,285 grandmaster games (Carlsen, Nakamura, Caruana, Kasparov, Fischer, Anand, Karpov, Kramnik) and graded across 203 opening positions: 479 book moves (`<70 cp` loss) and 2,636 opening mistakes and blunders (`1. f3?`, `1. g4??`, `2. Ke2?`, `3. Nh3?!`, Scholar's Mate, Damiano).
- **Tactical lookahead (moves 1–200, `IgnoreBaseGlyphs`)**:
  - **Blunder (`??`)**: Hanging pieces captured on the next turn without equal recapture, bad pawn trades (`4. Bd3 dxe4 5. Bxe4 Nxe4`), and unforced moves that allow mate in 1.
  - **Brilliant (`!!`)**: Sacrifices followed right away by checkmate (`16. Qb8+ Nxb8 17. Rd8#`, `25. Re8+ Qxe8 26. Qxg7#`), rook or minor-piece sacrifices into check, and underpromotions (`=N`/`=R`/`=B`).
  - **Great (`!`)**: Moves that punish a flagged blunder (`5... Nxe4!`), unrecaptured checking captures (`12... Qxg3+!`), and queen promotions (`=Q`).
  - **Checkmate (`♛`)**: Any `...#` move gets a green checkmate seal.
- **OpenType features**:
  - `calt` (default): Figurines, `COLRv0` highlight washes, underlines, and badges with Light and Dark `CPAL` palettes (`font-palette`).
  - `ss01` (**Focus**): Dims normal and book moves so errors and tactics stand out.
  - `ss02`: Hides move badges and keeps colored ink and underlines.
  - `ss03` (**`GPOS` width counter**): Encodes blunder, mistake, great, and book totals in text advance width (`ss03` on vs off), so the playground counts moves without parsing PGN in JavaScript.

## Benchmark vs. Stockfish 18

I tested `BlunderMono.ttf` directly with HarfBuzz against Stockfish 18 (depth 12) on **76 real games (4,729 plies)**: 36 Chess.com games (~450–600 Elo) and 40 Carlsen and Nakamura games.

| Signal | Chess.com (36 games, 1,643 plies) | GM (40 games, 3,086 plies) |
|---|---|---|
| **Blunder (`??`) precision** (SF blunder/mistake or `≥100 cp` loss) | **92.0%** (`23/25`) | **66.7%** (`2/3`, 0.03% FPR) |
| **Any-Error (`??` / `?` / `?!`) precision** | **94.1%** (`32/34`) | **75.0%** (`3/4`) |
| **Great / Brilliant / Mate (`!` / `!!` / `♛`) precision** | **94.3%** (`66/70`) | **92.5%** (`37/40`) |
| **GM opening book precision** | **96.3%** (`104/108`) | **100.0%** (`199/199`) |
| **`GPOS ss03` width counter exact match** | **76 / 76 games (100%)** | — |

## Honest limits

Pure OpenType `GSUB` has no 64-square board memory. It catches hanging pieces, bad pawn trades, mate-in-1 blunders, sacrifices into check or mate, and 203 Stockfish 18 opening positions in under 1 ms with no engine. Quiet positional mistakes and multi-move forks still need Stockfish. Copy and paste always returns untouched ASCII PGN.

## Quick start

```bash
# Install on macOS (try in Apple Notes, TextEdit, or VS Code)
open dist/BlunderMono.ttf

# Run the playground locally
python3 -m http.server 8944
# Open http://127.0.0.1:8944/playground/
```

#!/usr/bin/env python3
"""Fetch real GitHub contributions and generate Dark/Light animated SVGs.

Zero external dependencies (Python 3 stdlib only) so GitHub Actions can refresh
assets/graph-dark.svg and assets/graph-light.svg daily without installing packages.
"""
from __future__ import annotations

import datetime as dt
import math
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Dict, List, Tuple

USERNAME = os.environ.get("GITHUB_USERNAME", "mehdi99-jpg")
WORD = os.environ.get("GRAPH_WORD", "ELMEHDI").upper()

# Clean 5-row uppercase pixel alphabet
FONT_5X5: Dict[str, List[str]] = {
    "A": [".##.", "#..#", "####", "#..#", "#..#"],
    "B": ["###.", "#..#", "###.", "#..#", "###."],
    "C": [".###", "#...", "#...", "#...", ".###"],
    "D": ["###.", "#..#", "#..#", "#..#", "###."],
    "E": ["####", "#...", "###.", "#...", "####"],
    "F": ["####", "#...", "###.", "#...", "#..."],
    "G": [".###", "#...", "#.##", "#..#", ".###"],
    "H": ["#..#", "#..#", "####", "#..#", "#..#"],
    "I": ["###", ".#.", ".#.", ".#.", "###"],
    "J": ["..##", "...#", "...#", "#..#", ".##."],
    "K": ["#..#", "#.#.", "##..", "#.#.", "#..#"],
    "L": ["#..", "#..", "#..", "#..", "###"],
    "M": ["#...#", "##.##", "#.#.#", "#...#", "#...#"],
    "N": ["#..#", "##.#", "#.##", "#..#", "#..#"],
    "O": [".##.", "#..#", "#..#", "#..#", ".##."],
    "P": ["###.", "#..#", "###.", "#...", "#..."],
    "Q": [".##.", "#..#", "#..#", "#.##", ".###"],
    "R": ["###.", "#..#", "###.", "#.#.", "#..#"],
    "S": [".###", "#...", ".##.", "...#", "###."],
    "T": ["###", ".#.", ".#.", ".#.", ".#."],
    "U": ["#..#", "#..#", "#..#", "#..#", ".##."],
    "V": ["#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#.#.#", "##.##", "#...#"],
    "X": ["#..#", ".##.", ".##.", ".##.", "#..#"],
    "Y": ["#...#", ".#.#.", "..#..", "..#..", "..#.."],
    "Z": ["####", "..#.", ".#..", "#...", "####"],
    " ": ["..", "..", "..", "..", ".."],
}

THEMES = {
    "dark": {
        "card": "#131922",
        "border": "#263040",
        "ink": "#F0F6FC",
        "muted": "#A3B1C2",
        "levels": ["#1B222C", "#0E444D", "#0E7490", "#06B6D4", "#22D3EE"],
        "morph_fill": "#22D3EE",
        "morph_glow": "#67E8F9",
    },
    "light": {
        "card": "#F8FAFC",
        "border": "#CBD5E1",
        "ink": "#0F172A",
        "muted": "#475569",
        "levels": ["#E2E8F0", "#BAE6FD", "#38BDF8", "#0284C7", "#0369A1"],
        "morph_fill": "#0284C7",
        "morph_glow": "#0369A1",
    },
}


def fetch_contributions(username: str) -> Tuple[List[Tuple[dt.date, int]], int]:
    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "github-profile-graph-bot/1.0",
            "Accept": "text/html",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", errors="replace")

    # Match <td ... data-date="YYYY-MM-DD" ... data-level="N"> regardless of attribute order
    cells: Dict[dt.date, int] = {}
    for tag in re.findall(r"<td\b[^>]*data-date=[^>]*>", html):
        dm = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', tag)
        lm = re.search(r'data-level="(\d)"', tag)
        if dm and lm:
            d = dt.date.fromisoformat(dm.group(1))
            cells[d] = max(0, min(4, int(lm.group(1))))

    if not cells:
        raise RuntimeError("Could not parse contribution cells from GitHub HTML.")

    sorted_cells = sorted(cells.items(), key=lambda x: x[0])

    total_m = re.search(r"(\d[\d,]*)\s+contributions?", html, flags=re.IGNORECASE)
    total = int(total_m.group(1).replace(",", "")) if total_m else sum(1 for _, lv in sorted_cells if lv > 0)
    return sorted_cells, total


def build_grid(cells: List[Tuple[dt.date, int]]) -> Tuple[List[Dict], int]:
    first_date = cells[0][0]
    # GitHub calendar weeks start on Sunday (Python weekday(): Mon=0..Sun=6 -> Sunday offset = (wd + 1) % 7)
    first_sun = first_date - dt.timedelta(days=(first_date.weekday() + 1) % 7)

    grid: List[Dict] = []
    max_col = 0
    for d, level in cells:
        delta = (d - first_sun).days
        col = delta // 7
        row = delta % 7
        max_col = max(max_col, col)
        grid.append({"date": d, "col": col, "row": row, "level": level})
    return grid, max_col + 1


def word_targets(word: str, total_cols: int) -> List[Tuple[int, int]]:
    rows = [""] * 5
    for idx, ch in enumerate(word):
        glyph = FONT_5X5.get(ch, FONT_5X5[" "])
        for r in range(5):
            if idx > 0:
                rows[r] += "."
            rows[r] += glyph[r]

    word_w = len(rows[0])
    col_offset = max(1, (total_cols - word_w) // 2)
    row_offset = 1  # Centered vertically in 7 rows (rows 1..5)

    pts: List[Tuple[int, int]] = []
    for r in range(5):
        for c, ch in enumerate(rows[r]):
            if ch == "#":
                pts.append((col_offset + c, row_offset + r))
    return pts


def assign_morph(grid: List[Dict], targets: List[Tuple[int, int]]) -> Dict[int, Tuple[int, int, bool]]:
    """Map grid indices -> (target_col, target_row, woke_from_dormant).

    Uses real active contribution cells first, matching each to its closest
    available letter pixel for crisp, organic motion.
    """
    active_idxs = sorted(
        [i for i, cell in enumerate(grid) if cell["level"] > 0],
        key=lambda i: (-grid[i]["level"], grid[i]["col"], grid[i]["row"]),
    )
    dormant_idxs = [i for i, cell in enumerate(grid) if cell["level"] == 0]

    remaining_targets = list(targets)
    mapping: Dict[int, Tuple[int, int, bool]] = {}

    def dist2(cell: Dict, t: Tuple[int, int]) -> float:
        dc = cell["col"] - t[0]
        dr = cell["row"] - t[1]
        return dc * dc + dr * dr * 1.4

    # 1. Assign real active cells to closest letter pixels
    chosen_active = active_idxs[: len(remaining_targets)]
    for idx in chosen_active:
        cell = grid[idx]
        best_pos = min(range(len(remaining_targets)), key=lambda k: dist2(cell, remaining_targets[k]))
        tc, tr = remaining_targets.pop(best_pos)
        mapping[idx] = (tc, tr, False)

    # 2. If more letter pixels remain, wake closest dormant cells smoothly
    available_dormant = set(dormant_idxs)
    for tc, tr in remaining_targets:
        if not available_dormant:
            break
        best_idx = min(available_dormant, key=lambda i: dist2(grid[i], (tc, tr)))
        available_dormant.remove(best_idx)
        mapping[best_idx] = (tc, tr, True)

    return mapping


def render_svg(
    grid: List[Dict],
    total_cols: int,
    total_contribs: int,
    mapping: Dict[int, Tuple[int, int, bool]],
    mode: str,
) -> str:
    t = THEMES[mode]
    cell_size = 13
    gap = 4
    step = cell_size + gap  # 17px
    pad_x = 34
    top_y = 56
    grid_w = total_cols * step - gap
    grid_h = 7 * step - gap
    W = pad_x * 2 + grid_w
    H = top_y + grid_h + 44

    # Legend on top-right
    legend_x = W - pad_x - (5 * 14 + 62)
    legend_y = 22
    legend_cells = []
    for lv in range(5):
        lx = legend_x + 34 + lv * 14
        legend_cells.append(
            f'<rect x="{lx}" y="{legend_y}" width="10" height="10" rx="2.5" fill="{t["levels"][lv]}"/>'
        )

    # Build grid rects
    static_rects: List[str] = []
    moving_rects: List[str] = []
    min_tc = min((v[0] for v in mapping.values()), default=0)
    max_tc = max((v[0] for v in mapping.values()), default=1)
    span_tc = max(1, max_tc - min_tc)

    for idx, cell in enumerate(grid):
        x = pad_x + cell["col"] * step
        y = top_y + cell["row"] * step
        base_fill = t["levels"][cell["level"]]

        if idx in mapping:
            tc, tr, woke = mapping[idx]
            dx = (tc - cell["col"]) * step
            dy = (tr - cell["row"]) * step
            # Subtle left-to-right wave delay (0..360ms)
            delay_ms = int(round(((tc - min_tc) / span_tc) * 340))
            cls = "wake" if woke else "morph"
            moving_rects.append(
                f'<rect class="{cls}" x="{x}" y="{y}" width="{cell_size}" height="{cell_size}" rx="3" '
                f'fill="{base_fill}" style="--dx:{dx}px;--dy:{dy}px;animation-delay:{delay_ms}ms"/>'
            )
        else:
            # Subtle dim on non-target squares during the morph window
            cls = "dim-active" if cell["level"] > 0 else "dim-bg"
            static_rects.append(
                f'<rect class="{cls}" x="{x}" y="{y}" width="{cell_size}" height="{cell_size}" rx="3" fill="{base_fill}"/>'
            )

    mono_font = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"
    total_str = f"{total_contribs:,}"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="{total_str} GitHub contributions by @{USERNAME}, animating into {WORD}">
<style>
  .txt {{ font-family: {mono_font}; }}
  .morph {{
    animation: morphCell 11s cubic-bezier(.42, 0, .18, 1) infinite;
  }}
  .wake {{
    animation: wakeCell 11s cubic-bezier(.42, 0, .18, 1) infinite;
  }}
  .dim-active {{
    animation: dimActive 11s ease-in-out infinite;
  }}
  .dim-bg {{
    animation: dimBg 11s ease-in-out infinite;
  }}
  @keyframes morphCell {{
    0%, 24%   {{ transform: translate(0px, 0px); }}
    40%, 72%  {{ transform: translate(var(--dx), var(--dy)); fill: {t['morph_fill']}; }}
    56%       {{ transform: translate(var(--dx), var(--dy)); fill: {t['morph_glow']}; }}
    88%, 100% {{ transform: translate(0px, 0px); }}
  }}
  @keyframes wakeCell {{
    0%, 24%   {{ transform: translate(0px, 0px); opacity: 1; }}
    40%, 72%  {{ transform: translate(var(--dx), var(--dy)); fill: {t['morph_fill']}; opacity: 1; }}
    56%       {{ transform: translate(var(--dx), var(--dy)); fill: {t['morph_glow']}; opacity: 1; }}
    88%, 100% {{ transform: translate(0px, 0px); opacity: 1; }}
  }}
  @keyframes dimActive {{
    0%, 24%   {{ opacity: 1; }}
    38%, 74%  {{ opacity: 0.14; }}
    88%, 100% {{ opacity: 1; }}
  }}
  @keyframes dimBg {{
    0%, 24%   {{ opacity: 1; }}
    38%, 74%  {{ opacity: 0.32; }}
    88%, 100% {{ opacity: 1; }}
  }}
  @media (prefers-reduced-motion: reduce) {{
    * {{ animation: none !important; }}
  }}
</style>

<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="16" fill="{t['card']}" stroke="{t['border']}" stroke-width="1.3"/>

<!-- Header -->
<circle cx="{pad_x+5}" cy="27" r="4" fill="{t['morph_fill']}"/>
<text class="txt" x="{pad_x+17}" y="31" font-size="12.5" font-weight="600" fill="{t['ink']}">{total_str} contributions</text>
<text class="txt" x="{pad_x+17 + len(total_str)*7.6 + 112:.0f}" y="31" font-size="11.5" fill="{t['muted']}">in the last year  ·  @{USERNAME}</text>

<!-- Legend -->
<text class="txt" x="{legend_x}" y="31" font-size="11" fill="{t['muted']}">Less</text>
{"".join(legend_cells)}
<text class="txt" x="{legend_x + 34 + 5*14 + 6}" y="31" font-size="11" fill="{t['muted']}">More</text>

<!-- Static grid cells first, moving cells layered on top -->
{"".join(static_rects)}
{"".join(moving_rects)}

<!-- Subtle Footer -->
<text class="txt" x="{pad_x}" y="{H - 16}" font-size="10.5" fill="{t['muted']}">live github activity  ↔  {WORD}</text>
<text class="txt" x="{W - pad_x}" y="{H - 16}" font-size="10.5" fill="{t['muted']}" text-anchor="end">auto-updated daily via GitHub Actions</text>
</svg>
'''


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    assets_dir = repo_root / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    cells, total = fetch_contributions(USERNAME)
    grid, total_cols = build_grid(cells)
    targets = word_targets(WORD, total_cols)
    mapping = assign_morph(grid, targets)

    for mode in ("dark", "light"):
        svg = render_svg(grid, total_cols, total, mapping, mode)
        out = assets_dir / f"graph-{mode}.svg"
        out.write_text(svg, encoding="utf-8", newline="\n")
        print(f"Wrote {out.name} ({len(svg):,} bytes) — {total} contributions, {len(mapping)}/{len(targets)} morph cells")

    return 0


if __name__ == "__main__":
    sys.exit(main())

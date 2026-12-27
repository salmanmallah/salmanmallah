#!/usr/bin/env python3
"""Generate static SVG cards for GitHub Streak Stats and Most Used Languages.

Uses only the Python standard library and the official GitHub GraphQL API
via GITHUB_TOKEN / GH_TOKEN so no third-party public stats host is required.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "salmanmallah")
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
EXCLUDED_LANGS = {"Jupyter Notebook", "Roff"}
TOP_LANGS_COUNT = 8
ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets"

GRAPHQL_URL = "https://api.github.com/graphql"


def graphql(query: str, variables: dict) -> dict:
    if not TOKEN:
        raise RuntimeError("GITHUB_TOKEN or GH_TOKEN environment variable is required.")
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "salmanmallah-profile-stats-generator",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {body}") from exc
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors']}")
    return data["data"]


def fetch_contribution_days(username: str) -> tuple[list[tuple[dt.date, int]], dt.date]:
    meta_q = """
    query($login: String!) {
      user(login: $login) {
        createdAt
      }
    }
    """
    meta = graphql(meta_q, {"login": username})
    created_str = meta["user"]["createdAt"]
    created_date = dt.datetime.fromisoformat(created_str.replace("Z", "+00:00")).date()
    today = dt.datetime.now(dt.timezone.utc).date()

    year_q = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    day_counts: dict[dt.date, int] = {}
    for year in range(created_date.year, today.year + 1):
        start_dt = dt.datetime(year, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc)
        end_dt = min(
            dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc),
            dt.datetime(today.year, today.month, today.day, 23, 59, 59, tzinfo=dt.timezone.utc),
        )
        res = graphql(
            year_q,
            {
                "login": username,
                "from": start_dt.isoformat().replace("+00:00", "Z"),
                "to": end_dt.isoformat().replace("+00:00", "Z"),
            },
        )
        weeks = res["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
        for week in weeks:
            for d in week["contributionDays"]:
                d_date = dt.date.fromisoformat(d["date"])
                if created_date <= d_date <= today:
                    day_counts[d_date] = d["contributionCount"]

    ordered = sorted(day_counts.items(), key=lambda x: x[0])
    return ordered, today


def fmt_date(d: dt.date, current_year: int) -> str:
    if d.year == current_year:
        return f"{d.day} {d.strftime('%b')}"
    return f"{d.day} {d.strftime('%b %Y')}"


def fmt_range(start: dt.date | None, end: dt.date | None, current_year: int) -> str:
    if not start or not end:
        return "No streak yet"
    if start == end:
        return fmt_date(start, current_year)
    return f"{fmt_date(start, current_year)} - {fmt_date(end, current_year)}"


def compute_streaks(days: list[tuple[dt.date, int]], today: dt.date) -> dict:
    total = sum(c for _, c in days)
    first_contrib = next((d for d, c in days if c > 0), days[0][0] if days else today)

    longest_len = 0
    longest_start: dt.date | None = None
    longest_end: dt.date | None = None

    run_len = 0
    run_start: dt.date | None = None
    prev_date: dt.date | None = None

    for d, c in days:
        if c > 0:
            if run_len == 0 or (prev_date and (d - prev_date).days != 1):
                run_len = 1
                run_start = d
            else:
                run_len += 1
            if run_len > longest_len:
                longest_len = run_len
                longest_start = run_start
                longest_end = d
        else:
            run_len = 0
            run_start = None
        prev_date = d

    # Current streak: ends today if today > 0, else ends yesterday if yesterday > 0
    counts = dict(days)
    anchor = today if counts.get(today, 0) > 0 else (today - dt.timedelta(days=1))
    curr_len = 0
    curr_end: dt.date | None = None
    curr_start: dt.date | None = None

    if counts.get(anchor, 0) > 0:
        curr_end = anchor
        cursor = anchor
        while counts.get(cursor, 0) > 0:
            curr_len += 1
            curr_start = cursor
            cursor -= dt.timedelta(days=1)

    return {
        "total": total,
        "total_range": f"{fmt_date(first_contrib, today.year)} - Present",
        "current": curr_len,
        "current_range": fmt_range(curr_start, curr_end, today.year),
        "longest": longest_len,
        "longest_range": fmt_range(longest_start, longest_end, today.year),
    }


def render_streak_svg(stats: dict) -> str:
    total_val = f"{stats['total']:,}"
    curr_val = f"{stats['current']:,}"
    long_val = f"{stats['longest']:,}"
    total_range = html.escape(stats["total_range"])
    curr_range = html.escape(stats["current_range"])
    long_range = html.escape(stats["longest_range"])

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="495" height="195" viewBox="0 0 495 195" fill="none" role="img" aria-label="GitHub Streak Stats for {html.escape(USERNAME)}">
  <defs>
    <linearGradient id="sunset-bg" x1="0" y1="0" x2="495" y2="195" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#8A2387"/>
      <stop offset="52%" stop-color="#E94057"/>
      <stop offset="100%" stop-color="#F27121"/>
    </linearGradient>
    <linearGradient id="ring-grad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#FFF5D6"/>
      <stop offset="100%" stop-color="#FFD166"/>
    </linearGradient>
  </defs>

  <rect x="0.5" y="0.5" width="494" height="194" rx="10" fill="url(#sunset-bg)" stroke="#FFFFFF" stroke-opacity="0.2"/>

  <!-- Dividers -->
  <line x1="165" y1="28" x2="165" y2="167" stroke="#FFFFFF" stroke-opacity="0.32" stroke-width="1"/>
  <line x1="330" y1="28" x2="330" y2="167" stroke="#FFFFFF" stroke-opacity="0.32" stroke-width="1"/>

  <!-- Column 1: Total Contributions -->
  <g font-family="'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif" text-anchor="middle">
    <text x="82.5" y="76" fill="#FFFFFF" font-size="28" font-weight="700">{total_val}</text>
    <text x="82.5" y="108" fill="#FFF4E6" font-size="14" font-weight="600">Total Contributions</text>
    <text x="82.5" y="132" fill="#FFE6CC" font-size="11.5" font-weight="400">{total_range}</text>
  </g>

  <!-- Column 2: Current Streak -->
  <g font-family="'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif" text-anchor="middle">
    <circle cx="247.5" cy="71" r="39" fill="none" stroke="url(#ring-grad)" stroke-width="4.5"/>
    <!-- Flame badge -->
    <circle cx="247.5" cy="31" r="12" fill="#C9326A"/>
    <path d="M247.5 22.5 C249.5 26 253 28 253 32 C253 35.1 250.5 37.5 247.5 37.5 C244.5 37.5 242 35.1 242 32 C242 29.5 243.4 27.6 244.8 26.2 C244.6 27.7 245.5 28.6 246.3 28.6 C246 26.4 246.6 24.2 247.5 22.5 Z" fill="#FFD166"/>
    <text x="247.5" y="80" fill="#FFFFFF" font-size="28" font-weight="700">{curr_val}</text>
    <text x="247.5" y="132" fill="#FFFFFF" font-size="14" font-weight="700">Current Streak</text>
    <text x="247.5" y="155" fill="#FFE6CC" font-size="11.5" font-weight="400">{curr_range}</text>
  </g>

  <!-- Column 3: Longest Streak -->
  <g font-family="'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif" text-anchor="middle">
    <text x="412.5" y="76" fill="#FFFFFF" font-size="28" font-weight="700">{long_val}</text>
    <text x="412.5" y="108" fill="#FFF4E6" font-size="14" font-weight="600">Longest Streak</text>
    <text x="412.5" y="132" fill="#FFE6CC" font-size="11.5" font-weight="400">{long_range}</text>
  </g>
</svg>
"""


def fetch_top_languages(username: str) -> list[tuple[str, float, str]]:
    repo_q = """
    query($login: String!, $cursor: String) {
      user(login: $login) {
        repositories(ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false, first: 100, after: $cursor) {
          pageInfo {
            hasNextPage
            endCursor
          }
          nodes {
            languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node {
                  name
                  color
                }
              }
            }
          }
        }
      }
    }
    """
    totals: dict[str, int] = {}
    colors: dict[str, str] = {}
    cursor = None

    while True:
        res = graphql(repo_q, {"login": username, "cursor": cursor})
        repos = res["user"]["repositories"]
        for node in repos["nodes"]:
            for edge in node["languages"]["edges"]:
                name = edge["node"]["name"]
                if name in EXCLUDED_LANGS:
                    continue
                totals[name] = totals.get(name, 0) + edge["size"]
                if edge["node"]["color"]:
                    colors[name] = edge["node"]["color"]
        if not repos["pageInfo"]["hasNextPage"]:
            break
        cursor = repos["pageInfo"]["endCursor"]

    sorted_langs = sorted(totals.items(), key=lambda x: x[1], reverse=True)[:TOP_LANGS_COUNT]
    grand_total = sum(size for _, size in sorted_langs) or 1
    return [
        (name, (size / grand_total) * 100.0, colors.get(name, "#858585"))
        for name, size in sorted_langs
    ]


def render_top_langs_svg(langs: list[tuple[str, float, str]]) -> str:
    width = 495
    pad_x = 25
    bar_w = width - (pad_x * 2)
    rows = (len(langs) + 1) // 2
    height = 98 + rows * 25 + 14

    bar_segments = []
    x_cursor = 0.0
    for idx, (name, pct, color) in enumerate(langs):
        seg_w = bar_w * (pct / 100.0)
        if idx == len(langs) - 1:
            seg_w = max(0.0, bar_w - x_cursor)
        bar_segments.append(
            f'      <rect x="{x_cursor:.2f}" y="0" width="{seg_w:.2f}" height="10" fill="{html.escape(color)}">'
            f"<title>{html.escape(name)}: {pct:.2f}%</title></rect>"
        )
        x_cursor += seg_w

    legend_items = []
    col_width = bar_w / 2
    for idx, (name, pct, color) in enumerate(langs):
        col = idx % 2
        row = idx // 2
        cx = pad_x + col * col_width
        cy = 96 + row * 25
        legend_items.append(
            f'    <g transform="translate({cx:.1f}, {cy})">'
            f'<circle cx="5" cy="-4" r="5" fill="{html.escape(color)}"/>'
            f'<text x="16" y="0" fill="#E6EDF3" font-size="12.5" font-weight="500">{html.escape(name)}</text>'
            f'<text x="{col_width - 18:.1f}" y="0" text-anchor="end" fill="#9DA7B3" font-size="12" font-weight="500">{pct:.2f}%</text>'
            f"</g>"
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" role="img" aria-label="Most Used Languages for {html.escape(USERNAME)}">
  <defs>
    <clipPath id="bar-clip">
      <rect x="0" y="0" width="{bar_w}" height="10" rx="5"/>
    </clipPath>
  </defs>

  <rect x="0" y="0" width="{width}" height="{height}" rx="8" fill="#1F222E"/>

  <g font-family="'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif">
    <text x="{pad_x}" y="34" fill="#4E96FF" font-size="18" font-weight="700">Most Used Languages</text>
    <text x="{width - pad_x}" y="33" text-anchor="end" fill="#F8D866" font-size="11.5" font-weight="600">Top {len(langs)}</text>

    <!-- Stacked Language Progress Bar -->
    <g transform="translate({pad_x}, 52)" clip-path="url(#bar-clip)">
      <rect x="0" y="0" width="{bar_w}" height="10" fill="#2D3244"/>
{chr(10).join(bar_segments)}
    </g>

    <!-- 2-Column Compact Legend -->
{chr(10).join(legend_items)}
  </g>
</svg>
"""


def main() -> int:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    days, today = fetch_contribution_days(USERNAME)
    streak_stats = compute_streaks(days, today)
    langs = fetch_top_languages(USERNAME)

    streak_path = ASSETS_DIR / "streak.svg"
    langs_path = ASSETS_DIR / "top-langs.svg"

    streak_path.write_text(render_streak_svg(streak_stats), encoding="utf-8")
    langs_path.write_text(render_top_langs_svg(langs), encoding="utf-8")

    print(
        f"Generated {streak_path.name}: total={streak_stats['total']}, "
        f"current={streak_stats['current']}, longest={streak_stats['longest']}"
    )
    print(f"Generated {langs_path.name}: " + ", ".join(f"{n} {p:.1f}%" for n, p, _ in langs))
    return 0


if __name__ == "__main__":
    sys.exit(main())

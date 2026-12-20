#!/usr/bin/env python3
"""Generate a branded contribution-heatmap SVG for the profile README.

Reads GH_TOKEN (or GITHUB_TOKEN) and writes assets/contributions.svg.
Runs locally or inside GitHub Actions (.github/workflows/update-heatmap.yml).
"""
import datetime as dt
import json
import os
import pathlib
import sys
import urllib.request

TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
LOGIN = "engmohammeda"
OUT = pathlib.Path(__file__).resolve().parents[2] / "assets" / "contributions.svg"

TODAY = dt.date.today()
FROM = TODAY - dt.timedelta(days=364)
TO = TODAY

# Brand palette (matches README design system)
BG = "#0D1117"
CELL_EMPTY = "#161B22"
RAMP = ["#36BCF733", "#36BCF766", "#36BCF799", "#36BCF7"]  # 4 levels
TEXT_DIM = "#8FA3B0"
TEXT_MAIN = "#E6F1FA"
ACCENT = "#5EEAD4"

CELL, GAP, PAD_L, PAD_T, PAD_R, PAD_B = 12, 3, 46, 58, 16, 34
COL_W = CELL + GAP
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fetch_calendar():
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }
    """
    body = json.dumps({
        "query": query,
        "variables": {
            "login": LOGIN,
            "from": f"{FROM.isoformat()}T00:00:00Z",
            "to": f"{TO.isoformat()}T23:59:59Z",
        },
    }).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={
            "Authorization": f"bearer {TOKEN}",
            "User-Agent": "heatmap-generator",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    if "errors" in data:
        print("GraphQL errors:", data["errors"], file=sys.stderr)
        sys.exit(1)
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    counts = {}
    for week in cal["weeks"]:
        for day in week["contributionDays"]:
            counts[day["date"]] = day["contributionCount"]
    return counts, cal["totalContributions"]


def level(n):
    if n <= 0:
        return 0
    if n <= 2:
        return 1
    if n <= 5:
        return 2
    if n <= 9:
        return 3
    return 4


def build_svg(counts, total):
    # full day grid from first to last observed day
    dates = sorted(counts)
    if not dates:
        sys.exit("no contribution data")
    d0, d1 = dt.date.fromisoformat(dates[0]), dt.date.fromisoformat(dates[-1])
    days = []
    d = d0
    while d <= d1:
        days.append(d)
        d += dt.timedelta(days=1)

    n_cols = (len(days) + 6) // 7
    first_sunday = d0 - dt.timedelta(days=(d0.weekday() + 1) % 7)
    n_cols = ((d1 - first_sunday).days // 7) + 1
    width = PAD_L + n_cols * COL_W - GAP + PAD_R
    height = PAD_T + 7 * COL_W - GAP + PAD_B

    cells = []
    month_labels = []
    seen_months = set()
    last_label_x = -10_000
    for i, day in enumerate(days):
        col, row = ((day - first_sunday).days // 7), (day.weekday() + 1) % 7  # Sunday-first grid
        x = PAD_L + col * COL_W
        y = PAD_T + row * COL_W
        c = counts.get(day.isoformat(), 0)
        color = CELL_EMPTY if c == 0 else RAMP[level(c) - 1]
        cells.append(f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2.5" fill="{color}"/>')
        key = (day.year, day.month)
        if key not in seen_months:
            if day.day == 1 or i < 7:
                if not month_labels or x - last_label_x >= 4 * COL_W:
                    seen_months.add(key)
                    last_label_x = x
                    month_labels.append(
                        f'<text x="{x}" y="{PAD_T - 12}" font-size="11" fill="{TEXT_DIM}">{MONTHS[day.month - 1]}</text>'
                    )

    day_labels = ""
    for row, label in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        y = PAD_T + row * COL_W + CELL - 2
        day_labels += f'<text x="{PAD_L - 8}" y="{y}" font-size="10" fill="{TEXT_DIM}" text-anchor="end">{label}</text>'

    # legend
    legend_y = height - 14
    legend_x = width - PAD_R - 130
    legend = [f'<text x="{legend_x - 8}" y="{legend_y}" font-size="11" fill="{TEXT_DIM}" text-anchor="end">Less</text>']
    for i, color in enumerate([CELL_EMPTY] + RAMP):
        legend.append(
            f'<rect x="{legend_x + i * (CELL + 3)}" y="{legend_y - 10}" width="{CELL}" height="{CELL}" rx="2.5" fill="{color}"/>'
        )
    legend.append(
        f'<text x="{legend_x + 5 * (CELL + 3) + 4}" y="{legend_y}" font-size="11" fill="{TEXT_DIM}">More</text>'
    )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Contribution activity — last 12 months">
  <rect width="{width}" height="{height}" rx="10" fill="{BG}"/>
  <text x="{PAD_L}" y="24" font-family="'SF Mono', Menlo, Consolas, monospace" font-size="12" fill="{ACCENT}" letter-spacing="2">CONTRIBUTION ACTIVITY · LAST 12 MONTHS</text>
  <text x="{width - PAD_R}" y="24" font-family="'SF Mono', Menlo, Consolas, monospace" font-size="12" fill="{TEXT_MAIN}" text-anchor="end">{total:,} contributions</text>
  {chr(10).join(month_labels)}
  {day_labels}
  {chr(10).join(cells)}
  {chr(10).join(legend)}
</svg>
"""
    return svg


def main():
    if not TOKEN:
        sys.exit("GH_TOKEN / GITHUB_TOKEN not set")
    counts, total = fetch_calendar()
    svg = build_svg(counts, total)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    previous = OUT.read_text(encoding="utf-8") if OUT.exists() else None
    if previous == svg:
        print("heatmap unchanged")
        return
    OUT.write_text(svg, encoding="utf-8")
    print(f"wrote {OUT} ({total} contributions)")


if __name__ == "__main__":
    main()

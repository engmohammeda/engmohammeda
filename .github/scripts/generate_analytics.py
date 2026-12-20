#!/usr/bin/env python3
"""Generate dual-theme (dark & light) telemetry and contribution heatmap SVGs.

Reads STATS_TOKEN (recommended for including private contributions & repos) or
GH_TOKEN / GITHUB_TOKEN. When running inside GitHub Actions without STATS_TOKEN,
the script preserves the existing committed full snapshot rather than downgrading
numbers to public-only counts.
"""
import datetime as dt
import json
import os
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"
LOGIN = os.environ.get("GITHUB_PROFILE_LOGIN", "engmohammeda")

EXCLUDED_LANGS = {"HTML", "CSS", "Shell", "Makefile", "CMake", "PLpgSQL"}
LANG_COLORS = {
    "Kotlin": "#A97BFF",
    "JavaScript": "#F5B82E",
    "TypeScript": "#3B82F6",
    "Python": "#2DD4BF",
    "C#": "#34D399",
    "C++": "#F472B6",
    "C": "#94A3B8",
}

PALETTES = {
    "dark": {
        "svg_bg": "#0D1117",
        "svg_card": "#11161F",
        "svg_border": "#242C3A",
        "svg_text": "#F4F6FA",
        "svg_muted": "#6C798F",
        "svg_gold": "#F5B82E",
        "svg_emerald": "#2DD4BF",
        "svg_cell_empty": "#171C26",
        "svg_ramp": ["#3B3318", "#735A1B", "#B58922", "#F5B82E"],
    },
    "light": {
        "svg_bg": "#FFFFFF",
        "svg_card": "#F8FAFC",
        "svg_border": "#DCE2EC",
        "svg_text": "#0F172A",
        "svg_muted": "#64748B",
        "svg_gold": "#B87A00",
        "svg_emerald": "#0F766E",
        "svg_cell_empty": "#EDF0F5",
        "svg_ramp": ["#F5E6B8", "#E9C86B", "#D19E1D", "#9E6A00"],
    },
}


def graphql(token, query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "engmohammeda-profile-telemetry",
        },
    )
    with urllib.request.urlopen(req, timeout=25) as r:
        data = json.loads(r.read().decode())
    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")
    return data["data"]


def fetch_stats(token):
    today = dt.date.today()
    frm = today - dt.timedelta(days=364)
    q = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
          totalCount
          nodes {
            isPrivate
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges { size node { name } }
            }
          }
        }
        allPublicRepos: repositories(privacy: PUBLIC) {
          totalCount
        }
        contributionsCollection(from: $from, to: $to) {
          totalPullRequestContributions
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount weekday } }
          }
        }
      }
    }
    """
    res = graphql(
        token,
        q,
        {
            "login": LOGIN,
            "from": f"{frm.isoformat()}T00:00:00Z",
            "to": f"{today.isoformat()}T23:59:59Z",
        },
    )
    user = res["user"]
    cal = user["contributionsCollection"]["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    peak = max(days, key=lambda d: d["contributionCount"]) if days else {"count": 0, "date": today.isoformat()}
    longest = cur = 0
    for d in days:
        if d["contributionCount"] > 0:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0

    lang_bytes = {}
    priv_cnt = 0
    for r in user["repositories"]["nodes"]:
        if r["isPrivate"]:
            priv_cnt += 1
        for e in r["languages"]["edges"]:
            n = e["node"]["name"]
            lang_bytes[n] = lang_bytes.get(n, 0) + e["size"]

    pub_total = user["allPublicRepos"]["totalCount"]
    non_fork_total = user["repositories"]["totalCount"]
    return {
        "total_contributions": cal["totalContributions"],
        "total_prs": user["contributionsCollection"]["totalPullRequestContributions"],
        "total_repos_owned": non_fork_total,
        "public_repos": pub_total,
        "private_repos": priv_cnt,
        "active_days": active_days,
        "longest_streak": longest,
        "peak_count": peak["contributionCount"],
        "peak_date": peak["date"],
        "weeks": cal["weeks"],
        "lang_bytes": lang_bytes,
        "date_str": today.isoformat(),
    }


def render_telemetry(stats, mode):
    p = PALETTES[mode]
    lb = {k: v for k, v in stats["lang_bytes"].items() if k not in EXCLUDED_LANGS}
    total_b = sum(lb.values()) or 1
    ordered = sorted(lb.items(), key=lambda x: -x[1])[:6]

    bar_x, bar_y, bar_w, bar_h = 626, 98, 526, 18
    rects, cx = [], bar_x
    for idx, (name, sz) in enumerate(ordered):
        pct = sz / total_b
        seg_w = max(6, round(bar_w * pct))
        if idx == len(ordered) - 1:
            seg_w = max(4, bar_x + bar_w - cx)
        col = LANG_COLORS.get(name, p["svg_emerald"])
        rects.append(f'<rect x="{cx}" y="{bar_y}" width="{seg_w}" height="{bar_h}" fill="{col}"/>')
        cx += seg_w

    legend = []
    for idx, (name, sz) in enumerate(ordered):
        pct = sz * 100 / total_b
        col = LANG_COLORS.get(name, p["svg_emerald"])
        lx = 626 + (idx % 2) * 268
        ly = 148 + (idx // 2) * 42
        legend.append(
            f'<circle cx="{lx + 7}" cy="{ly - 5}" r="5.5" fill="{col}"/>'
            f'<text x="{lx + 22}" y="{ly}" font-size="14" font-weight="600" fill="{p["svg_text"]}">{name}</text>'
            f'<text x="{lx + 236}" y="{ly}" font-size="13" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" fill="{p["svg_muted"]}" text-anchor="end">{pct:.1f}%</text>'
        )

    total_all = stats["public_repos"] + stats["private_repos"]
    repo_label = (
        f'REPOS ({stats["public_repos"]} PUBLIC · {stats["private_repos"]} PRIVATE)'
        if stats["private_repos"]
        else "PUBLIC REPOSITORIES"
    )
    contrib_label = (
        "TOTAL CONTRIBUTIONS (PUB + PRIV)"
        if stats["private_repos"]
        else "PUBLIC CONTRIBUTIONS (12M)"
    )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="290" viewBox="0 0 1200 290" role="img" aria-label="GitHub engineering telemetry and core programming languages">
  <defs>
    <clipPath id="barClip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="9"/></clipPath>
  </defs>
  <rect width="1200" height="290" rx="16" fill="{p["svg_bg"]}"/>

  <rect x="1" y="1" width="576" height="288" rx="14" fill="{p["svg_card"]}" stroke="{p["svg_border"]}" stroke-width="1.5"/>
  <text x="34" y="42" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="12" font-weight="700" letter-spacing="1.6" fill="{p["svg_gold"]}">ENGINEERING TELEMETRY · 12 MONTHS</text>
  <text x="544" y="42" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}" text-anchor="end">UPDATED {stats["date_str"]}</text>
  <line x1="34" y1="58" x2="544" y2="58" stroke="{p["svg_border"]}" stroke-width="1"/>

  <g font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif">
    <text x="34" y="114" font-size="40" font-weight="700" fill="{p["svg_gold"]}">{stats["total_contributions"]}</text>
    <text x="34" y="138" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}">{contrib_label}</text>

    <text x="308" y="114" font-size="40" font-weight="700" fill="{p["svg_text"]}">{total_all}</text>
    <text x="308" y="138" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}">{repo_label}</text>

    <line x1="34" y1="164" x2="544" y2="164" stroke="{p["svg_border"]}" stroke-width="1" stroke-dasharray="3 4"/>

    <text x="34" y="218" font-size="34" font-weight="700" fill="{p["svg_emerald"]}">{stats["peak_count"]}</text>
    <text x="34" y="242" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}">PEAK DAY ({stats["peak_date"]})</text>

    <text x="308" y="218" font-size="34" font-weight="700" fill="{p["svg_text"]}">{stats["longest_streak"]}d</text>
    <text x="308" y="242" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}">LONGEST STREAK · {stats["active_days"]} ACTIVE DAYS</text>
  </g>

  <rect x="594" y="1" width="605" height="288" rx="14" fill="{p["svg_card"]}" stroke="{p["svg_border"]}" stroke-width="1.5"/>
  <text x="626" y="42" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="12" font-weight="700" letter-spacing="1.6" fill="{p["svg_emerald"]}">CORE PROGRAMMING LANGUAGES</text>
  <text x="1166" y="42" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}" text-anchor="end">{stats["total_repos_owned"]} NON-FORK REPOS</text>
  <line x1="626" y1="58" x2="1166" y2="58" stroke="{p["svg_border"]}" stroke-width="1"/>

  <g clip-path="url(#barClip)">
    {"".join(rects)}
  </g>

  <g font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif">
    {"".join(legend)}
  </g>
  <text x="626" y="264" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="10.5" fill="{p["svg_muted"]}">Excludes HTML/CSS markup &amp; build scripts · weighted by bytes across non-fork repos</text>
</svg>
'''


def render_heatmap(stats, mode):
    p = PALETTES[mode]
    weeks = stats["weeks"]
    n_weeks = len(weeks)
    cell, gap = 16, 4
    col_w = cell + gap
    grid_w = n_weeks * col_w - gap
    pad_l = (1200 - grid_w) // 2 + 16
    pad_t = 76
    h = pad_t + 7 * col_w + 46

    months_lbl = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    all_nz = sorted(d["contributionCount"] for w in weeks for d in w["contributionDays"] if d["contributionCount"] > 0)

    def level(cnt):
        if cnt <= 0:
            return p["svg_cell_empty"]
        if not all_nz:
            return p["svg_ramp"][0]
        q1 = all_nz[int(len(all_nz) * 0.25)]
        q2 = all_nz[int(len(all_nz) * 0.50)]
        q3 = all_nz[int(len(all_nz) * 0.78)]
        if cnt <= q1:
            return p["svg_ramp"][0]
        if cnt <= q2:
            return p["svg_ramp"][1]
        if cnt <= q3:
            return p["svg_ramp"][2]
        return p["svg_ramp"][3]

    cells, mlabels, seen_m = [], [], None
    for wi, w in enumerate(weeks):
        x = pad_l + wi * col_w
        if w["contributionDays"]:
            first_d = dt.date.fromisoformat(w["contributionDays"][0]["date"])
            if first_d.month != seen_m and (wi == 0 or first_d.day <= 7):
                seen_m = first_d.month
                if wi > 0 or first_d.day <= 14:
                    mlabels.append(f'<text x="{x}" y="{pad_t - 12}" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}">{months_lbl[first_d.month - 1]}</text>')
        for day in w["contributionDays"]:
            y = pad_t + day["weekday"] * col_w
            cnt = day["contributionCount"]
            cells.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3.5" fill="{level(cnt)}"><title>{day["date"]}: {cnt}</title></rect>')

    day_labels = "".join(
        f'<text x="{pad_l - 12}" y="{pad_t + r * col_w + 12}" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}" text-anchor="end">{lbl}</text>'
        for r, lbl in [(1, "Mon"), (3, "Wed"), (5, "Fri")]
    )

    lx = pad_l + grid_w - 135
    ly = pad_t + 7 * col_w + 14
    legend = [f'<text x="{lx - 10}" y="{ly + 11}" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}" text-anchor="end">Less</text>']
    for i, c in enumerate([p["svg_cell_empty"]] + p["svg_ramp"]):
        legend.append(f'<rect x="{lx + i * 19}" y="{ly}" width="14" height="14" rx="3" fill="{c}"/>')
    legend.append(f'<text x="{lx + 100}" y="{ly + 11}" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}">More</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{h}" viewBox="0 0 1200 {h}" role="img" aria-label="Contribution heatmap — last 12 months">
  <rect x="1" y="1" width="1198" height="{h - 2}" rx="14" fill="{p["svg_card"]}" stroke="{p["svg_border"]}" stroke-width="1.5"/>
  <text x="34" y="38" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="12" font-weight="700" letter-spacing="1.6" fill="{p["svg_gold"]}">CONTRIBUTION ACTIVITY · LAST 52 WEEKS</text>
  <text x="1166" y="38" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif" font-size="14" font-weight="700" fill="{p["svg_text"]}" text-anchor="end">{stats["total_contributions"]} contributions</text>
  {"".join(mlabels)}
  {day_labels}
  {"".join(cells)}
  <text x="{pad_l}" y="{ly + 11}" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="11" fill="{p["svg_muted"]}">{stats["active_days"]} active days · {stats["longest_streak"]}-day best streak · {stats["total_prs"]} pull requests</text>
  {"".join(legend)}
</svg>
'''


def main():
    stats_token = os.environ.get("STATS_TOKEN", "").strip()
    fallback_token = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()

    if os.environ.get("GITHUB_ACTIONS") == "true" and not stats_token and "--force-public" not in sys.argv:
        print("STATS_TOKEN secret not set; skipping overwrite to preserve public+private telemetry snapshot.")
        return

    token = stats_token or fallback_token
    if not token:
        print("No token found (set STATS_TOKEN or GH_TOKEN).", file=sys.stderr)
        sys.exit(1)

    stats = fetch_stats(token)
    ASSETS.mkdir(parents=True, exist_ok=True)
    for mode in ("dark", "light"):
        (ASSETS / f"telemetry-{mode}.svg").write_text(render_telemetry(stats, mode), encoding="utf-8")
        (ASSETS / f"contributions-{mode}.svg").write_text(render_heatmap(stats, mode), encoding="utf-8")
    print(f"Updated dual-theme SVGs: {stats['total_contributions']} contributions, {stats['total_repos_owned']} non-fork repos.")


if __name__ == "__main__":
    main()

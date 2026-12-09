"""Advanced contribution-activity card (SVG) for a GitHub profile README.

Shows: total, current streak, longest streak, busiest day, active days,
best weekday, a 31-day line chart and a one-year heatmap.

Usage:
  GITHUB_TOKEN=... python scripts/generate_activity.py USERNAME OUTPUT.svg
  python generate_activity.py --mock OUTPUT.svg          (offline preview)
"""
import json
import math
import os
import random
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from xml.sax.saxutils import escape

DAYS = 365          # window used for stats and heatmap
CHART_DAYS = 31     # window used for the line chart

# ---- colours (change LINE / HEAT to restyle) --------------------------------
BG, PANEL, GRID, TEXT, MUTED = "#0f2027", "#152d37", "#2c5364", "#E8F6F3", "#7fa3ad"
LINE = "#3EC1D3"
HEAT = ["#1b3a46", "#1f6f7d", "#2a9cae", "#3EC1D3", "#9be7f0"]  # level 0..4

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


# ---- data -------------------------------------------------------------------
def _query(login, token, start, end):
    body = json.dumps({
        "query": QUERY,
        "variables": {"login": login, "from": start, "to": end},
    }).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql", data=body,
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "activity-graph"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch(login, tokens):
    """Fetch the last DAYS days of contributions. Tries each token in order."""
    now = datetime.now(timezone.utc)
    today = now.date()
    start_day = today - timedelta(days=DAYS - 1)
    start = f"{start_day}T00:00:00Z"
    end = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    data, last_error = None, "no token available"
    for token in tokens:
        try:
            data = _query(login, token, start, end)
        except urllib.error.HTTPError as e:      # 401/403: bad or expired token
            last_error = f"HTTP {e.code} {e.reason}"
            continue
        if data.get("errors") or not (data.get("data") or {}).get("user"):
            last_error = str(data.get("errors", "user not found"))
            data = None
            continue
        break
    if data is None:
        raise SystemExit(f"GitHub API error: {last_error}")
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    counts = {}
    for w in cal["weeks"]:
        for d in w["contributionDays"]:
            counts[d["date"]] = d["contributionCount"]
    return [(start_day + timedelta(days=i), counts.get(str(start_day + timedelta(days=i)), 0))
            for i in range(DAYS)]


def mock():
    random.seed(21)
    start = date.today() - timedelta(days=DAYS - 1)
    out = []
    for i in range(DAYS):
        d = start + timedelta(days=i)
        base = 0.15 if i < 250 else 0.75          # quiet first, busy lately
        v = max(0, int(random.gauss(3, 3))) if random.random() < base else 0
        if i == 300:
            v = 22
        out.append((d, v))
    return out


# ---- stats ------------------------------------------------------------------
def compute_stats(series):
    total = sum(v for _, v in series)
    active = sum(1 for _, v in series if v > 0)

    # longest streak
    best_len, best_start, best_end = 0, None, None
    run_len, run_start = 0, None
    for d, v in series:
        if v > 0:
            if run_len == 0:
                run_start = d
            run_len += 1
            if run_len >= best_len:
                best_len, best_start, best_end = run_len, run_start, d
        else:
            run_len = 0

    # current streak (if today is empty, count back from yesterday)
    idx = len(series) - 1
    if series[idx][1] == 0 and idx > 0:
        idx -= 1
    cur_len, cur_start = 0, None
    while idx >= 0 and series[idx][1] > 0:
        cur_len += 1
        cur_start = series[idx][0]
        idx -= 1

    # busiest day (latest wins a tie)
    bd, bv = max(series, key=lambda x: (x[1], x[0]))
    # best weekday
    wk = [0] * 7
    for d, v in series:
        wk[d.weekday()] += v
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    best_wd = names[max(range(7), key=lambda i: wk[i])] if total else "-"

    return {
        "total": total, "active": active, "avg": total / len(series),
        "longest": (best_len, best_start, best_end),
        "current": (cur_len, cur_start),
        "busiest": (bv, bd) if bv > 0 else (0, None),
        "best_weekday": best_wd,
    }


def fmt(d):
    return f"{d.strftime('%b')} {d.day}" if d else "-"


def fmt_y(d):
    return f"{d.strftime('%b')} {d.day}, {d.year}" if d else "-"


# ---- drawing helpers --------------------------------------------------------
def nice_max(v):
    if v <= 4:
        return 4
    mag = 10 ** int(math.log10(v / 4))
    for m in (1, 2, 5, 10):
        if m * mag * 4 >= v:
            return m * mag * 4
    return int(v)


def smooth_path(pts, lo, hi):
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else p2
        c1y = min(max(p1[1] + (p2[1] - p0[1]) / 6, lo), hi)
        c2y = min(max(p2[1] - (p3[1] - p1[1]) / 6, lo), hi)
        c1x = p1[0] + (p2[0] - p0[0]) / 6
        c2x = p2[0] - (p3[0] - p1[0]) / 6
        d += f" C{c1x:.1f},{c1y:.1f} {c2x:.1f},{c2y:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return d


def tile(x, y, w, h, label, value, sub):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{PANEL}" stroke="{GRID}" stroke-opacity="0.5"/>'
            f'<text x="{x + 14}" y="{y + 22}" fill="{MUTED}" font-size="11">{escape(label)}</text>'
            f'<text x="{x + 14}" y="{y + 50}" fill="{TEXT}" font-size="22" font-weight="700">{escape(str(value))}</text>'
            f'<text x="{x + 14}" y="{y + 68}" fill="{LINE}" font-size="11">{escape(sub)}</text>')


def line_chart(series, x0, y0, w, h):
    n = len(series)
    L, R, T, B = 40, 8, 34, 26
    pw, ph = w - L - R, h - T - B
    ymax = nice_max(max([v for _, v in series] + [1]))
    pts = []
    for i, (_, v) in enumerate(series):
        x = x0 + L + pw * i / max(n - 1, 1)
        y = y0 + T + ph * (1 - v / ymax)
        pts.append((x, min(max(y, y0 + T), y0 + T + ph)))
    top, bot = y0 + T, y0 + T + ph
    line = smooth_path(pts, top, bot)
    area = f"{line} L{pts[-1][0]:.1f},{bot} L{pts[0][0]:.1f},{bot} Z"
    out = [f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" rx="10" fill="{PANEL}" stroke="{GRID}" stroke-opacity="0.5"/>',
           f'<text x="{x0 + 16}" y="{y0 + 22}" fill="{TEXT}" font-size="13" font-weight="700">Last {n} days</text>']
    # legend
    lx = x0 + w - 16 - 112
    out.append(f'<line x1="{lx}" y1="{y0 + 18}" x2="{lx + 18}" y2="{y0 + 18}" stroke="{LINE}" stroke-width="2.5"/>'
               f'<text x="{lx + 25}" y="{y0 + 22}" fill="{MUTED}" font-size="11">Contributions</text>')
    for k in range(5):
        y = top + ph * (1 - k / 4)
        out.append(f'<line x1="{x0 + L}" y1="{y:.1f}" x2="{x0 + w - R}" y2="{y:.1f}" stroke="{GRID}" stroke-opacity="0.45" stroke-dasharray="3 4"/>')
        out.append(f'<text x="{x0 + L - 8}" y="{y + 4:.1f}" text-anchor="end" fill="{MUTED}" font-size="10">{ymax * k / 4:g}</text>')
    out.append(f'<path d="{area}" fill="url(#fill)"/>')
    out.append(f'<path d="{line}" fill="none" stroke="{LINE}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>')
    step = max(1, round(n / 8))
    for i in range(0, n, step):
        if pts[i][0] > x0 + w - R - 14:
            continue
        out.append(f'<text x="{pts[i][0]:.1f}" y="{y0 + h - 8}" text-anchor="middle" fill="{MUTED}" font-size="10">{fmt(series[i][0])}</text>')
    pi = max(range(n), key=lambda i: series[i][1])
    if series[pi][1] > 0:
        px, py = pts[pi]
        out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="{LINE}" stroke="{PANEL}" stroke-width="2"/>'
                   f'<text x="{px:.1f}" y="{max(py - 10, y0 + 30):.1f}" text-anchor="middle" fill="{TEXT}" font-size="11" font-weight="600">{series[pi][1]}</text>')
    return "".join(out)


def heatmap(series, x0, y0, w):
    cell, gap = 12, 3
    first = series[0][0]
    sunday = first - timedelta(days=(first.weekday() + 1) % 7)
    mx = max([v for _, v in series] + [1])
    L = 34
    out = [f'<text x="{x0 + 16}" y="{y0 + 22}" fill="{TEXT}" font-size="13" font-weight="700">Past year</text>']
    months_seen = set()
    for d, v in series:
        col = (d - sunday).days // 7
        row = (d.weekday() + 1) % 7
        cx = x0 + L + col * (cell + gap)
        cy = y0 + 40 + row * (cell + gap)
        lvl = 0 if v == 0 else min(4, max(1, math.ceil(v / mx * 4)))
        out.append(f'<rect x="{cx}" y="{cy}" width="{cell}" height="{cell}" rx="3" fill="{HEAT[lvl]}"><title>{v} contributions on {fmt_y(d)}</title></rect>')
        if d.day <= 7 and row == 0 and (d.year, d.month) not in months_seen:
            months_seen.add((d.year, d.month))
            out.append(f'<text x="{cx}" y="{y0 + 34}" fill="{MUTED}" font-size="10">{d.strftime("%b")}</text>')
    for r, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        out.append(f'<text x="{x0 + L - 8}" y="{y0 + 40 + r * (cell + gap) + 10}" text-anchor="end" fill="{MUTED}" font-size="9">{name}</text>')
    # legend
    ly = y0 + 40 + 7 * (cell + gap) + 12
    lx = x0 + w - 16 - 5 * 15 - 60
    out.append(f'<text x="{lx - 6}" y="{ly + 10}" text-anchor="end" fill="{MUTED}" font-size="10">Less</text>')
    for i, c in enumerate(HEAT):
        out.append(f'<rect x="{lx + i * 15}" y="{ly}" width="12" height="12" rx="3" fill="{c}"/>')
    out.append(f'<text x="{lx + 5 * 15 + 4}" y="{ly + 10}" fill="{MUTED}" font-size="10">More</text>')
    return "".join(out)


# ---- render -----------------------------------------------------------------
def render(login, series):
    s = compute_stats(series)
    W = 900
    pad = 20
    header_h = 64
    tiles_y = header_h
    tile_h, gap = 80, 12
    tile_w = (W - 2 * pad - 5 * gap) / 6
    chart_y = tiles_y + tile_h + 16
    chart_h = 200
    heat_y = chart_y + chart_h + 16
    heat_h = 40 + 7 * 15 + 44
    H = heat_y + heat_h + pad

    ln, ls, le = s["longest"]
    cl, cs = s["current"]
    bv, bd = s["busiest"]
    tiles = [
        ("Total contributions", f"{s['total']:,}", f"{s['avg']:.1f} per day"),
        ("Current streak", f"{cl} day{'s' if cl != 1 else ''}", f"since {fmt(cs)}" if cl else "no active streak"),
        ("Longest streak", f"{ln} day{'s' if ln != 1 else ''}", f"{fmt(ls)} - {fmt(le)}" if ln else "-"),
        ("Busiest day", f"{bv}", fmt_y(bd) if bd else "-"),
        ("Active days", f"{s['active']}", f"{s['active'] / len(series) * 100:.0f}% of the year"),
        ("Best weekday", s["best_weekday"], "most contributions"),
    ]
    tiles_svg = "".join(tile(round(pad + i * (tile_w + gap), 1), tiles_y, round(tile_w, 1), tile_h, *t)
                        for i, t in enumerate(tiles))

    first, last = series[0][0], series[-1][0]
    safe = escape(login)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Contribution activity of {safe}, {first} to {last}">
<defs>
<linearGradient id="fill" x1="0" y1="0" x2="0" y2="1">
<stop offset="0%" stop-color="{LINE}" stop-opacity="0.40"/>
<stop offset="100%" stop-color="{LINE}" stop-opacity="0.02"/>
</linearGradient>
</defs>
<style>text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}}</style>
<rect width="{W}" height="{H}" rx="16" fill="{BG}" stroke="{GRID}" stroke-opacity="0.6"/>
<text x="{pad}" y="34" fill="{TEXT}" font-size="19" font-weight="700">Contribution activity</text>
<text x="{pad}" y="52" fill="{MUTED}" font-size="11">@{safe} &#183; {fmt_y(first)} to {fmt_y(last)}</text>
{tiles_svg}
{line_chart(series[-CHART_DAYS:], pad, chart_y, W - 2 * pad, chart_h)}
<rect x="{pad}" y="{heat_y}" width="{W - 2 * pad}" height="{heat_h}" rx="10" fill="{PANEL}" stroke="{GRID}" stroke-opacity="0.5"/>
{heatmap(series, pad, heat_y, W - 2 * pad)}
</svg>
'''


def main():
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    if args[0] == "--mock":
        out, login, series = args[1], "MedChronicle", mock()
    else:
        login, out = args[0], args[1]
        tokens = [t for t in (os.environ.get("GH_STATS_TOKEN"), os.environ.get("GITHUB_TOKEN")) if t]
        if not tokens:
            raise SystemExit("No GITHUB_TOKEN (or GH_STATS_TOKEN) is set")
        series = fetch(login, tokens)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(render(login, series))
    print(f"Wrote {out} ({len(series)} days, {sum(v for _, v in series)} contributions)")


if __name__ == "__main__":
    main()

"""Usage: generate_activity.py USERNAME OUTPUT.svg  (needs GITHUB_TOKEN)."""
import json
import os
import sys
import urllib.request
from datetime import date

QUERY = """query($login: String!) { user(login: $login) { contributionsCollection {
  contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } } } } }"""


def fetch(user, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": user}}).encode(),
        headers={"Authorization": f"Bearer {token}", "User-Agent": "activity-graph"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        body = json.load(res)
    if body.get("errors") or not body["data"]["user"]:
        sys.exit(f"GitHub API error: {body.get('errors', 'user not found')}")
    return body["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def streaks(counts):
    longest = run = 0
    for c in counts:
        run = run + 1 if c else 0
        longest = max(longest, run)
    # An empty today does not break the current streak yet
    tail = counts if counts[-1] else counts[:-1]
    current = 0
    for c in reversed(tail):
        if not c:
            break
        current += 1
    return current, longest


def render(cal):
    weeks = [w["contributionDays"] for w in cal["weeks"]]
    days = [d for w in weeks for d in w]
    counts = [d["contributionCount"] for d in days]
    current, longest = streaks(counts)
    best = max(days, key=lambda d: d["contributionCount"])
    peak = max(max(counts), 1)

    def text(x, y, value, size=13, fill="#E8F6F3"):
        return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}">{value}</text>'

    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 850 380" font-family="Segoe UI, Ubuntu, sans-serif">',
           '<rect width="850" height="380" rx="8" fill="#0f2027"/>']

    stats = [("Total (past year)", cal["totalContributions"]),
             ("Current streak", f"{current} days"),
             ("Longest streak", f"{longest} days"),
             ("Busiest day", f'{best["contributionCount"]} on {best["date"]}' if best["contributionCount"] else "None yet")]
    for i, (label, value) in enumerate(stats):
        x = 30 + i * 205
        out += [text(x, 35, label, fill="#3EC1D3"), text(x, 62, value, 20)]

    out.append(text(30, 100, "Last 30 days", fill="#3EC1D3"))
    for i, d in enumerate(days[-30:]):
        h = round(d["contributionCount"] / peak * 90, 1)
        out.append(f'<rect x="{30 + i * 26.5}" y="{205 - h}" width="20" height="{max(h, 1)}" fill="#3EC1D3">'
                   f'<title>{d["date"]}: {d["contributionCount"]}</title></rect>')

    out.append(text(30, 240, "Past year", fill="#3EC1D3"))
    for x, week in enumerate(weeks):
        for d in week:
            row = date.fromisoformat(d["date"]).isoweekday() % 7  # Sunday first
            c = d["contributionCount"]
            opacity = 0.1 if not c else round(0.3 + 0.7 * c / peak, 2)
            out.append(f'<rect x="{30 + x * 15}" y="{255 + row * 15}" width="12" height="12" rx="2" '
                       f'fill="#3EC1D3" fill-opacity="{opacity}"/>')
    out.append("</svg>")
    return "\n".join(out)


def main():
    user, path = sys.argv[1], sys.argv[2]
    svg = render(fetch(user, os.environ["GITHUB_TOKEN"]))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)


if __name__ == "__main__":
    main()

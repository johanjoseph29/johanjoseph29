#!/usr/bin/env python3
"""Build a combined GitHub + LeetCode + Codeforces activity heatmap."""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import requests

GITHUB_USERNAME = os.getenv("GITHUB_USERNAME", "johanjoseph29")
LEETCODE_USERNAME = os.getenv("LEETCODE_USERNAME", "johan_j")
CODEFORCES_HANDLE = os.getenv("CODEFORCES_HANDLE", "johan_j")

OUTPUT = Path("assets/coding-activity.svg")
DAYS = 365
TODAY = datetime.now(timezone.utc).date()
START = TODAY - timedelta(days=DAYS - 1)

COLORS = {
    0: "#190d0d",
    1: "#651414",
    2: "#a51f1f",
    3: "#ff3838",
}


def get_json(url: str, *, params=None, json_body=None, headers=None):
    response = requests.get(url, params=params, headers=headers, timeout=30) if json_body is None else requests.post(
        url, json=json_body, headers=headers, timeout=30
    )
    response.raise_for_status()
    return response.json()


def fetch_github() -> dict[date, int]:
    url = f"https://github-contributions-api.jogruber.de/v4/{quote(GITHUB_USERNAME)}"
    data = get_json(url, params={"y": "last"})
    result = {}
    for item in data.get("contributions", []):
        day = date.fromisoformat(item["date"])
        if START <= day <= TODAY:
            result[day] = int(item.get("count", 0))
    return result


def fetch_leetcode() -> dict[date, int]:
    query = """
    query userCalendar($username: String!, $year: Int) {
      matchedUser(username: $username) {
        userCalendar(year: $year) {
          submissionCalendar
        }
      }
    }
    """
    headers = {
        "Content-Type": "application/json",
        "Referer": "https://leetcode.com/",
        "User-Agent": "Mozilla/5.0 coding-activity-heatmap",
    }

    result = defaultdict(int)
    for year in {START.year, TODAY.year}:
        payload = {
            "query": query,
            "variables": {"username": LEETCODE_USERNAME, "year": year},
        }
        data = get_json("https://leetcode.com/graphql", json_body=payload, headers=headers)
        matched = data.get("data", {}).get("matchedUser")
        if matched is None:
            raise RuntimeError(f"LeetCode user '{LEETCODE_USERNAME}' was not found.")
        calendar_string = matched.get("userCalendar", {}).get("submissionCalendar") or "{}"
        calendar = json.loads(calendar_string) if isinstance(calendar_string, str) else calendar_string

        for timestamp, count in calendar.items():
            day = datetime.fromtimestamp(int(timestamp), timezone.utc).date()
            if START <= day <= TODAY:
                result[day] += int(count)

    return dict(result)


def fetch_codeforces() -> dict[date, int]:
    # Codeforces returns newest submissions first. 10,000 is enough for most
    # accounts; if an account exceeds this, older activity may be truncated.
    data = get_json(
        "https://codeforces.com/api/user.status",
        params={"handle": CODEFORCES_HANDLE, "from": 1, "count": 10000},
        headers={"User-Agent": "coding-activity-heatmap"},
    )
    if data.get("status") != "OK":
        raise RuntimeError(f"Codeforces API error: {data.get('comment', 'unknown error')}")

    result = defaultdict(int)
    for submission in data.get("result", []):
        timestamp = submission.get("creationTimeSeconds")
        if timestamp is None:
            continue
        day = datetime.fromtimestamp(int(timestamp), timezone.utc).date()
        if day < START:
            # Results are sorted newest-first.
            break
        if day <= TODAY:
            result[day] += 1
    return dict(result)


def svg_text(x, y, value, size=10, fill="#b8a0a0", weight="normal"):
    safe = (str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}">{safe}</text>'


def build_svg(github, leetcode, codeforces):
    # One cell per day; shade is based on how many platforms were active,
    # not the raw submission total (which is not comparable across services).
    all_days = [START + timedelta(days=i) for i in range(DAYS)]
    first_sunday = START - timedelta(days=(START.weekday() + 1) % 7)
    weeks = ((TODAY - first_sunday).days // 7) + 1

    cell = 11
    gap = 4
    left = 38
    top = 62
    width = left + weeks * (cell + gap) + 18
    height = top + 7 * (cell + gap) + 45

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} {height}" role="img">',
        '<rect width="100%" height="100%" rx="12" fill="#090505"/>',
        svg_text(18, 25, "CODING ACTIVITY", 14, "#ff3838", "bold"),
        svg_text(18, 43, f"{GITHUB_USERNAME}  ·  {LEETCODE_USERNAME}  ·  {CODEFORCES_HANDLE}", 9, "#b8a0a0"),
    ]

    month_cursor = date(START.year, START.month, 1)
    while month_cursor <= TODAY:
        if month_cursor >= START:
            col = (month_cursor - first_sunday).days // 7
            parts.append(svg_text(left + col * (cell + gap), 56, month_cursor.strftime("%b"), 8, "#9a7777"))
        if month_cursor.month == 12:
            month_cursor = date(month_cursor.year + 1, 1, 1)
        else:
            month_cursor = date(month_cursor.year, month_cursor.month + 1, 1)

    weekdays = [(1, "Mon"), (3, "Wed"), (5, "Fri")]
    for row, label in weekdays:
        parts.append(svg_text(5, top + row * (cell + gap) + 9, label, 8, "#9a7777"))

    totals = {"GitHub": 0, "LeetCode": 0, "Codeforces": 0}
    active_days = 0
    for day in all_days:
        gh = int(github.get(day, 0))
        lc = int(leetcode.get(day, 0))
        cf = int(codeforces.get(day, 0))
        active = sum(value > 0 for value in (gh, lc, cf))
        totals["GitHub"] += gh
        totals["LeetCode"] += lc
        totals["Codeforces"] += cf
        active_days += active > 0

        col = (day - first_sunday).days // 7
        row = (day.weekday() + 1) % 7
        x = left + col * (cell + gap)
        y = top + row * (cell + gap)
        title = f"{day.isoformat()} | GitHub: {gh} | LeetCode: {lc} | Codeforces: {cf}"
        safe_title = title.replace("&", "&amp;").replace("<", "&lt;")
        parts.append(
            f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" '
            f'fill="{COLORS[active]}" stroke="#321515" stroke-width="0.4">'
            f'<title>{safe_title}</title></rect>'
        )

    legend_y = top + 7 * (cell + gap) + 22
    parts.append(svg_text(18, legend_y, f"Active days: {active_days}/{DAYS}", 9, "#f0dada", "bold"))
    parts.append(svg_text(18, legend_y + 15,
                          f"GitHub: {totals['GitHub']}  ·  LeetCode submissions: {totals['LeetCode']}  ·  Codeforces submissions: {totals['Codeforces']}",
                          8, "#b8a0a0"))

    legend_x = width - 130
    parts.append(svg_text(legend_x - 27, 25, "PLATFORMS ACTIVE", 7, "#9a7777"))
    for i in range(4):
        x = legend_x + i * 17
        parts.append(f'<rect x="{x}" y="32" width="11" height="11" rx="2" fill="{COLORS[i]}"/>')
    parts.append(svg_text(legend_x - 5, 55, "0     1     2     3", 7, "#9a7777"))

    parts.append("</svg>")
    return "\n".join(parts)


def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    print("Fetching GitHub activity...")
    github = fetch_github()
    print("Fetching LeetCode activity...")
    leetcode = fetch_leetcode()
    print("Fetching Codeforces activity...")
    codeforces = fetch_codeforces()

    svg = build_svg(github, leetcode, codeforces)
    OUTPUT.write_text(svg, encoding="utf-8")
    print(f"Created {OUTPUT}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Heatmap generation failed: {error}", file=sys.stderr)
        raise

#!/usr/bin/env python3
"""
Generate live, auto-updating Tokyo Night GitHub profile SVG cards and badges
using GitHub's GraphQL API (zero external third-party stat services, zero rate limits).

Outputs written under OUTPUT_DIR (default: ./dist):
  - profile-summary-card-output/tokyonight/0-profile-details.svg
  - profile-summary-card-output/tokyonight/1-repos-per-language.svg
  - profile-summary-card-output/tokyonight/3-stats.svg
  - profile-summary-card-output/tokyonight/4-productive-time.svg
  - profile-summary-card-output/tokyonight/5-streak-card.svg
  - badges/stars.svg
  - badges/repos.svg
  - badges/contributions.svg
  - badges/streak.svg
  - badges/followers.svg
  - data/stats.json
"""

from __future__ import annotations

import html
import json
import math
import os
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME") or os.environ.get("GITHUB_REPOSITORY_OWNER") or "Mahbub0001"
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", "dist"))
UTC_OFFSET_HOURS = int(os.environ.get("UTC_OFFSET_HOURS", "6"))
TZ = timezone(timedelta(hours=UTC_OFFSET_HOURS))
TZ_LABEL = f"UTC{'+' if UTC_OFFSET_HOURS >= 0 else ''}{UTC_OFFSET_HOURS}"
PROFILE_SUBTITLE = os.environ.get("PROFILE_ROLE_LINE", "EdTE @ UFTB  ·  AI & Backend Engineer")

# Tokyo Night palette
BG = "#16161e"
CARD_BG = "#1a1b26"
CARD_BG_ALT = "#1f2335"
BORDER = "#2f3549"
TITLE = "#7aa2f7"
PURPLE = "#bb9af7"
CYAN = "#7dcfff"
GREEN = "#9ece6a"
AMBER = "#e0af68"
ORANGE = "#ff9e64"
PINK = "#f7768e"
TEXT = "#c0caf5"
SUBTEXT = "#a9b1d6"
MUTED = "#565f89"
TRACK = "#24283b"

FONT_SANS = "'Segoe UI', -apple-system, BlinkMacSystemFont, Ubuntu, Helvetica, Arial, sans-serif"
FONT_MONO = "'JetBrains Mono', 'Fira Code', 'Cascadia Code', ui-monospace, SFMono-Regular, Menlo, monospace"

DEFAULT_LANG_COLORS = {
    "Python": "#3572A5",
    "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6",
    "Jupyter Notebook": "#DA5B0B",
    "HTML": "#e34c26",
    "CSS": "#563d7c",
    "Kotlin": "#A97BFF",
    "Dart": "#00B4AB",
    "Shell": "#89e051",
    "Rust": "#dea584",
    "C": "#555555",
    "C++": "#f34b7d",
    "Java": "#b07219",
    "Go": "#00ADD8",
    "SQL": "#e38c00",
}

USER_CORE_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    bio
    location
    company
    websiteUrl
    createdAt
    followers { totalCount }
    following { totalCount }
    allPublicRepos: repositories(privacy: PUBLIC) { totalCount }
    ownPublicReposCount: repositories(privacy: PUBLIC, isFork: false) { totalCount }
    contributionsCollection {
      totalCommitContributions
      totalIssueContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      totalRepositoryContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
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

REPOS_PAGE_QUERY = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    repositories(
      first: 50
      after: $cursor
      privacy: PUBLIC
      isFork: false
      orderBy: { field: PUSHED_AT, direction: DESC }
    ) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        name
        stargazerCount
        forkCount
        isArchived
        primaryLanguage {
          name
          color
        }
        defaultBranchRef {
          target {
            ... on Commit {
              history(first: 100) {
                totalCount
                nodes {
                  committedDate
                  authoredDate
                  author {
                    name
                    email
                    user { login }
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
"""


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def fmt_num(n: int) -> str:
    return f"{n:,}"


def graphql_request(query: str, variables: dict, token: str) -> dict:
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{USERNAME}-profile-card-generator/1.0",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {detail}") from exc

    if body.get("errors"):
        raise RuntimeError(f"GitHub GraphQL errors: {body['errors']}")
    return body["data"]


def fetch_all_data(username: str, token: str) -> tuple[dict, list[dict]]:
    core = graphql_request(USER_CORE_QUERY, {"login": username}, token)["user"]
    if not core:
        raise RuntimeError(f"GitHub user '{username}' not found.")

    repos: list[dict] = []
    cursor: str | None = None
    while True:
        page = graphql_request(REPOS_PAGE_QUERY, {"login": username, "cursor": cursor}, token)["user"]["repositories"]
        repos.extend(page.get("nodes") or [])
        info = page.get("pageInfo") or {}
        if not info.get("hasNextPage"):
            break
        cursor = info.get("endCursor")
    return core, repos


def is_user_commit(commit: dict, username: str, display_name: str, known_emails: set[str]) -> bool:
    author = commit.get("author") or {}
    name = (author.get("name") or "").strip().lower()
    email = (author.get("email") or "").strip().lower()
    login = ((author.get("user") or {}).get("login") or "").strip().lower()

    if "bot" in login or "[bot]" in name or "github-actions" in name or "github-actions" in email:
        return False
    if login == username.lower():
        return True
    if email and email in known_emails:
        return True
    uname_low = username.lower()
    if uname_low in name:
        return True
    if display_name:
        tokens = [t.lower() for t in display_name.split() if len(t) >= 4]
        if len(tokens) >= 2 and tokens[0] in name and tokens[-1] in name:
            return True
    return False


def compute_metrics(core: dict, repos: list[dict], now_local: datetime) -> dict:
    username = core["login"]
    display_name = core.get("name") or username
    created_dt = datetime.fromisoformat(core["createdAt"].replace("Z", "+00:00")).astimezone(TZ)

    # Account age string
    total_months = (now_local.year - created_dt.year) * 12 + (now_local.month - created_dt.month)
    if now_local.day < created_dt.day:
        total_months -= 1
    total_months = max(0, total_months)
    yrs, mos = divmod(total_months, 12)
    if yrs > 0 and mos > 0:
        account_age = f"{yrs} yr{'s' if yrs != 1 else ''} {mos} mo{'s' if mos != 1 else ''}"
    elif yrs > 0:
        account_age = f"{yrs} yr{'s' if yrs != 1 else ''}"
    else:
        account_age = f"{mos} mo{'s' if mos != 1 else ''}"

    # Stars, forks, languages, default branch commit totals
    total_stars = sum(int(r.get("stargazerCount") or 0) for r in repos)
    total_forks = sum(int(r.get("forkCount") or 0) for r in repos)
    all_time_default_commits = 0

    lang_counts: Counter[str] = Counter()
    lang_colors: dict[str, str] = dict(DEFAULT_LANG_COLORS)
    for r in repos:
        pl = r.get("primaryLanguage")
        if pl and pl.get("name"):
            lname = pl["name"]
            lang_counts[lname] += 1
            if pl.get("color"):
                lang_colors[lname] = pl["color"]
        hist = ((r.get("defaultBranchRef") or {}).get("target") or {}).get("history") or {}
        all_time_default_commits += int(hist.get("totalCount") or 0)

    # First pass: collect verified emails tied to the user's GitHub login (handles typos like gamil.com)
    known_emails: set[str] = set()
    for r in repos:
        hist = ((r.get("defaultBranchRef") or {}).get("target") or {}).get("history") or {}
        for c in hist.get("nodes") or []:
            author = c.get("author") or {}
            login = ((author.get("user") or {}).get("login") or "").lower()
            email = (author.get("email") or "").strip().lower()
            if login == username.lower() and email and "noreply" not in email:
                known_emails.add(email)
    # Also catch same local-part email variants for this user (e.g., typo in domain)
    local_parts = {e.split("@", 1)[0] for e in known_emails if "@" in e}
    for r in repos:
        hist = ((r.get("defaultBranchRef") or {}).get("target") or {}).get("history") or {}
        for c in hist.get("nodes") or []:
            author = c.get("author") or {}
            email = (author.get("email") or "").strip().lower()
            name = (author.get("name") or "").strip().lower()
            if "@" in email and email.split("@", 1)[0] in local_parts and username.lower() in name:
                known_emails.add(email)

    # Second pass: compute real commit hour distribution (UTC+6), excluding profile repo bot commits
    hour_counts = [0] * 24
    sampled_commits = 0
    for r in repos:
        hist = ((r.get("defaultBranchRef") or {}).get("target") or {}).get("history") or {}
        for c in hist.get("nodes") or []:
            if not is_user_commit(c, username, display_name, known_emails):
                continue
            ts = c.get("authoredDate") or c.get("committedDate")
            if not ts:
                continue
            dt_local = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(TZ)
            hour_counts[dt_local.hour] += 1
            sampled_commits += 1

    # Contribution calendar metrics
    cc = core["contributionsCollection"]
    cal = cc["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    days.sort(key=lambda d: d["date"])

    total_contribs_1y = int(cal["totalContributions"])
    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    total_days = len(days)

    cal_start = days[0]["date"] if days else ""
    cal_end = days[-1]["date"] if days else ""

    # Monthly aggregation (last 12 months)
    monthly_totals: dict[str, int] = defaultdict(int)
    for d in days:
        ym = d["date"][:7]
        monthly_totals[ym] += int(d["contributionCount"])
    months_sorted = sorted(monthly_totals.items())[-12:]

    # Longest streak & exact dates
    longest_len = 0
    longest_start = longest_end = None
    run_len = 0
    run_start = None
    for d in days:
        if d["contributionCount"] > 0:
            if run_len == 0:
                run_start = d["date"]
            run_len += 1
            if run_len > longest_len:
                longest_len = run_len
                longest_start = run_start
                longest_end = d["date"]
        else:
            run_len = 0
            run_start = None

    # Current streak (if today has 0 commits yet, keep yesterday's active streak alive)
    current_len = 0
    current_end = None
    current_start = None
    for i in range(len(days) - 1, -1, -1):
        d = days[i]
        if d["contributionCount"] > 0:
            if current_len == 0:
                current_end = d["date"]
            current_start = d["date"]
            current_len += 1
        elif i == len(days) - 1:
            continue
        else:
            break

    # Productive time windows
    windows = [
        ("Morning", "06–12", sum(hour_counts[6:12]), TITLE),
        ("Afternoon", "12–18", sum(hour_counts[12:18]), CYAN),
        ("Evening", "18–24", sum(hour_counts[18:24]), PURPLE),
        ("Night", "00–06", sum(hour_counts[0:6]), PINK),
    ]
    peak_hour = max(range(24), key=lambda h: hour_counts[h]) if sampled_commits > 0 else 0
    peak_window = max(windows, key=lambda w: w[2])[0] if sampled_commits > 0 else "N/A"

    # Location title case cleanup (keeps Dhaka, Bangladesh crisp)
    raw_loc = (core.get("location") or "Bangladesh").strip()
    loc_display = ", ".join(part.strip().title() for part in raw_loc.split(",")) if raw_loc.islower() else raw_loc

    # Top languages by repo (top 5 + Other)
    lang_items = lang_counts.most_common()
    top_langs = []
    if len(lang_items) <= 6:
        for name, count in lang_items:
            top_langs.append({"name": name, "count": count, "color": lang_colors.get(name, MUTED)})
    else:
        for name, count in lang_items[:5]:
            top_langs.append({"name": name, "count": count, "color": lang_colors.get(name, MUTED)})
        other_count = sum(count for _, count in lang_items[5:])
        top_langs.append({"name": "Other", "count": other_count, "color": "#565f89"})

    total_lang_repos = sum(x["count"] for x in top_langs) or 1

    return {
        "username": username,
        "name": display_name,
        "location": loc_display,
        "created_date": created_dt.strftime("%b %Y"),
        "account_age": account_age,
        "followers": int(core["followers"]["totalCount"]),
        "following": int(core["following"]["totalCount"]),
        "all_public_repos": int(core["allPublicRepos"]["totalCount"]),
        "own_public_repos": int(core["ownPublicReposCount"]["totalCount"]),
        "total_stars": total_stars,
        "total_forks": total_forks,
        "all_time_default_commits": all_time_default_commits,
        "total_contribs_1y": total_contribs_1y,
        "commit_contribs_1y": int(cc["totalCommitContributions"]),
        "pr_contribs_1y": int(cc["totalPullRequestContributions"]),
        "issue_contribs_1y": int(cc["totalIssueContributions"]),
        "review_contribs_1y": int(cc["totalPullRequestReviewContributions"]),
        "repo_contribs_1y": int(cc["totalRepositoryContributions"]),
        "restricted_contribs_1y": int(cc["restrictedContributionsCount"]),
        "active_days": active_days,
        "total_days": total_days,
        "cal_start": cal_start,
        "cal_end": cal_end,
        "monthly": months_sorted,
        "longest_streak": longest_len,
        "longest_start": longest_start,
        "longest_end": longest_end,
        "current_streak": current_len,
        "current_start": current_start,
        "current_end": current_end,
        "hour_counts": hour_counts,
        "sampled_commits": sampled_commits,
        "windows": windows,
        "peak_hour": peak_hour,
        "peak_window": peak_window,
        "top_langs": top_langs,
        "total_lang_repos": total_lang_repos,
        "updated_at_iso": now_local.isoformat(timespec="seconds"),
        "updated_label": f"{now_local.strftime('%d %b %Y · %H:%M')} {TZ_LABEL}",
    }


def fmt_date_short(date_str: str | None) -> str:
    if not date_str:
        return "—"
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return dt.strftime("%b %d")


def fmt_date_full(date_str: str | None) -> str:
    if not date_str:
        return "—"
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return dt.strftime("%b %d, %Y")


def card_frame(width: int, height: int, title: str, subtitle: str = "", extra_defs: str = "") -> tuple[str, str]:
    sub_svg = ""
    if subtitle:
        sub_svg = (
            f'<text x="{width - 20}" y="30" text-anchor="end" fill="{MUTED}" '
            f'font-size="10.5" font-family="{FONT_MONO}">{esc(subtitle)}</text>'
        )
    header = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">
  <title>{esc(title)}</title>
  <defs>
    <linearGradient id="topAccent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{TITLE}"/>
      <stop offset="50%" stop-color="{PURPLE}"/>
      <stop offset="100%" stop-color="{CYAN}"/>
    </linearGradient>
    <linearGradient id="areaFill" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{PURPLE}" stop-opacity="0.50"/>
      <stop offset="100%" stop-color="{PURPLE}" stop-opacity="0.03"/>
    </linearGradient>
    <linearGradient id="cardBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{CARD_BG}"/>
      <stop offset="100%" stop-color="{BG}"/>
    </linearGradient>
    {extra_defs}
  </defs>
  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="10" fill="url(#cardBg)" stroke="{BORDER}" stroke-width="1.2"/>
  <rect x="1" y="1" width="{width - 2}" height="3" rx="1.5" fill="url(#topAccent)"/>
  <text x="20" y="30" fill="{TITLE}" font-size="14.5" font-weight="700" font-family="{FONT_SANS}">{esc(title)}</text>
  {sub_svg}
  <line x1="20" y1="41" x2="{width - 20}" y2="41" stroke="{BORDER}" stroke-width="1"/>"""
    return header, "</svg>"


def svg_icon_star(x: float, y: float, color: str = AMBER) -> str:
    return (
        f'<g transform="translate({x},{y}) scale(0.75)">'
        f'<path fill="{color}" d="M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z"/>'
        f"</g>"
    )


def svg_icon_repo(x: float, y: float, color: str = CYAN) -> str:
    return (
        f'<g transform="translate({x},{y}) scale(0.75)">'
        f'<path fill="{color}" d="M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1v6.708A2.486 2.486 0 0 1 4.5 9h8Z"/>'
        f"</g>"
    )


def svg_icon_clock(x: float, y: float, color: str = PURPLE) -> str:
    return (
        f'<g transform="translate({x},{y}) scale(0.75)">'
        f'<path fill="{color}" d="M8 0a8 8 0 1 1 0 16A8 8 0 0 1 8 0ZM1.5 8a6.5 6.5 0 1 0 13 0 6.5 6.5 0 0 0-13 0Zm7-3.25v2.992l2.028.812a.75.75 0 0 1-.557 1.392l-2.5-1A.751.751 0 0 1 7 8.25v-3.5a.75.75 0 0 1 1.5 0Z"/>'
        f"</g>"
    )


def svg_icon_pin(x: float, y: float, color: str = PINK) -> str:
    return (
        f'<g transform="translate({x},{y}) scale(0.75)">'
        f'<path fill="{color}" d="m12.596 11.596-3.535 3.536a1.5 1.5 0 0 1-2.122 0l-3.535-3.536a6.5 6.5 0 1 1 9.192-9.193 6.5 6.5 0 0 1 0 9.193Zm-1.06-8.132v-.001a5 5 0 1 0-7.072 7.072L8 14.07l3.536-3.534a5 5 0 0 0 0-7.072ZM8 9a2 2 0 1 1-.001-3.999A2 2 0 0 1 8 9Z"/>'
        f"</g>"
    )


def svg_icon_briefcase(x: float, y: float, color: str = GREEN) -> str:
    return (
        f'<g transform="translate({x},{y}) scale(0.75)">'
        f'<path fill="{color}" d="M6.75 0h2.5C10.216 0 11 .784 11 1.75V3h3.25c.966 0 1.75.784 1.75 1.75v8.5A1.75 1.75 0 0 1 14.25 15H1.75A1.75 1.75 0 0 1 0 13.25v-8.5C0 3.784.784 3 1.75 3H5V1.75C5 .784 5.784 0 6.75 0ZM6.5 3h3V1.75a.25.25 0 0 0-.25-.25h-2.5a.25.25 0 0 0-.25.25ZM1.75 4.5a.25.25 0 0 0-.25.25v2.75h13V4.75a.25.25 0 0 0-.25-.25Zm-.25 4.5v4.25c0 .138.112.25.25.25h12.5a.25.25 0 0 0 .25-.25V9Z"/>'
        f"</g>"
    )


def svg_icon_commit(x: float, y: float, color: str = CYAN) -> str:
    return (
        f'<g transform="translate({x},{y}) scale(0.75)">'
        f'<path fill="{color}" d="M11.93 8.5a4.002 4.002 0 0 1-7.86 0H.75a.75.75 0 0 1 0-1.5h3.32a4.002 4.002 0 0 1 7.86 0h3.32a.75.75 0 0 1 0 1.5Zm-1.43-.75a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Z"/>'
        f"</g>"
    )


def svg_icon_pr(x: float, y: float, color: str = PURPLE) -> str:
    return (
        f'<g transform="translate({x},{y}) scale(0.75)">'
        f'<path fill="{color}" d="M1.5 3.25a2.25 2.25 0 1 1 3 2.122v5.256a2.251 2.251 0 1 1-1.5 0V5.372A2.25 2.25 0 0 1 1.5 3.25Zm5.677-.177L9.573.677A.25.25 0 0 1 10 .854V2.5h1A2.5 2.5 0 0 1 13.5 5v5.628a2.251 2.251 0 1 1-1.5 0V5a1 1 0 0 0-1-1h-1v1.646a.25.25 0 0 1-.427.177L7.177 3.427a.25.25 0 0 1 0-.354ZM3.75 2.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm0 9.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm8.25.75a.75.75 0 1 0 1.5 0 .75.75 0 0 0-1.5 0Z"/>'
        f"</g>"
    )


def svg_icon_calendar(x: float, y: float, color: str = GREEN) -> str:
    return (
        f'<g transform="translate({x},{y}) scale(0.75)">'
        f'<path fill="{color}" d="M4.75 0a.75.75 0 0 1 .75.75V2h5V.75a.75.75 0 0 1 1.5 0V2h1.25c.966 0 1.75.784 1.75 1.75v10.5A1.75 1.75 0 0 1 13.25 16H2.75A1.75 1.75 0 0 1 1 14.25V3.75C1 2.784 1.784 2 2.75 2H4V.75A.75.75 0 0 1 4.75 0ZM2.5 7.5v6.75c0 .138.112.25.25.25h10.5a.25.25 0 0 0 .25-.25V7.5Zm10.75-4H2.75a.25.25 0 0 0-.25.25V6h11V3.75a.25.25 0 0 0-.25-.25Z"/>'
        f"</g>"
    )


def svg_icon_people(x: float, y: float, color: str = PINK) -> str:
    return (
        f'<g transform="translate({x},{y}) scale(0.75)">'
        f'<path fill="{color}" d="M2 5.5a3.5 3.5 0 1 1 5.898 2.549 5.508 5.508 0 0 1 3.034 4.084.75.75 0 1 1-1.482.235 4 4 0 0 0-7.9 0 .75.75 0 0 1-1.482-.236A5.507 5.507 0 0 1 3.102 8.05 3.493 3.493 0 0 1 2 5.5ZM11 4a3.001 3.001 0 0 1 2.22 5.018 5.01 5.01 0 0 1 2.56 3.012.749.749 0 0 1-.885.954.752.752 0 0 1-.549-.514 3.507 3.507 0 0 0-2.522-2.372.75.75 0 0 1-.574-.73v-.352a.75.75 0 0 1 .416-.672A1.5 1.5 0 0 0 11 5.5.75.75 0 0 1 11 4Zm-5.5-.5a2 2 0 1 0-.001 3.999A2 2 0 0 0 5.5 3.5Z"/>'
        f"</g>"
    )


def build_profile_details_svg(m: dict) -> str:
    w, h = 495, 205
    title = f"{m['username']}  ·  {m['name']}"
    head, tail = card_frame(w, h, title)

    rows = [
        (svg_icon_star(22, 57, AMBER), f"{fmt_num(m['total_contribs_1y'])} Contributions (1 yr)"),
        (svg_icon_repo(22, 81, CYAN), f"{m['own_public_repos']} Own Repos ({m['all_public_repos']} Total)"),
        (svg_icon_clock(22, 105, PURPLE), f"Joined {m['created_date']} ({m['account_age']})"),
        (svg_icon_pin(22, 129, PINK), m["location"]),
        (svg_icon_briefcase(22, 153, GREEN), PROFILE_SUBTITLE),
    ]
    rows_svg = "\n".join(
        f'  {icon}\n  <text x="41" y="{67 + i * 24}" fill="{SUBTEXT}" font-size="11.3" font-family="{FONT_SANS}">{esc(label)}</text>'
        for i, (icon, label) in enumerate(rows)
    )

    # Real 12-month area chart on the right
    cx0, cy0, cw, ch = 266, 66, 207, 94
    monthly = m["monthly"]
    vals = [v for _, v in monthly] or [0]
    max_val = max(max(vals), 1)
    step_x = cw / max(len(monthly) - 1, 1)

    pts = []
    for i, (ym, val) in enumerate(monthly):
        px = cx0 + i * step_x
        py = cy0 + ch - (val / max_val) * (ch - 20)
        pts.append((px, py, ym, val))

    line_d = "M " + " L ".join(f"{px:.1f},{py:.1f}" for px, py, _, _ in pts)
    area_d = f"M {pts[0][0]:.1f},{cy0 + ch:.1f} L " + " L ".join(f"{px:.1f},{py:.1f}" for px, py, _, _ in pts) + f" L {pts[-1][0]:.1f},{cy0 + ch:.1f} Z"

    # Subtle horizontal grid lines
    grid_svg = []
    for frac in (0.0, 0.5, 1.0):
        gy = cy0 + ch - frac * (ch - 20)
        gval = int(round(max_val * frac))
        grid_svg.append(
            f'<line x1="{cx0}" y1="{gy:.1f}" x2="{cx0 + cw}" y2="{gy:.1f}" stroke="{BORDER}" stroke-width="0.7" stroke-dasharray="2,3"/>'
        )
        grid_svg.append(
            f'<text x="{cx0 - 4}" y="{gy + 3:.1f}" text-anchor="end" fill="{MUTED}" font-size="8.2" font-family="{FONT_MONO}">{gval}</text>'
        )

    # Month labels (every 3rd + last)
    labels_svg = []
    for i, (px, py, ym, val) in enumerate(pts):
        if i % 3 == 0 or i == len(pts) - 1:
            mon = datetime.strptime(ym, "%Y-%m").strftime("%b")
            labels_svg.append(
                f'<text x="{px:.1f}" y="{cy0 + ch + 12}" text-anchor="middle" fill="{MUTED}" font-size="8.2" font-family="{FONT_MONO}">{mon}</text>'
            )

    peak_idx = max(range(len(pts)), key=lambda i: pts[i][3])
    ppx, ppy, pym, pval = pts[peak_idx]
    last_x, last_y, _, _ = pts[-1]

    chart_svg = f"""
  <text x="{cx0 + cw}" y="58" text-anchor="end" fill="{MUTED}" font-size="9.5" font-family="{FONT_MONO}">contributions / month (1 yr)</text>
  {"".join(grid_svg)}
  <path d="{area_d}" fill="url(#areaFill)"/>
  <path d="{line_d}" fill="none" stroke="{PURPLE}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
  <circle cx="{ppx:.1f}" cy="{ppy:.1f}" r="3.6" fill="{CYAN}" stroke="{CARD_BG}" stroke-width="1.3"/>
  <text x="{min(max(ppx, cx0 + 24), cx0 + cw - 20):.1f}" y="{ppy - 8:.1f}" text-anchor="middle" fill="{CYAN}" font-size="8.8" font-weight="700" font-family="{FONT_MONO}">{pval}</text>
  <circle cx="{last_x:.1f}" cy="{last_y:.1f}" r="2.8" fill="{GREEN}"/>
  {"".join(labels_svg)}
  <line x1="20" y1="178" x2="{w - 20}" y2="178" stroke="{BORDER}" stroke-width="0.7" opacity="0.6"/>
  <text x="22" y="193" fill="{MUTED}" font-size="8.9" font-family="{FONT_MONO}">Auto-synced via GitHub Actions</text>
  <text x="{w - 20}" y="193" text-anchor="end" fill="{MUTED}" font-size="8.9" font-family="{FONT_MONO}">Updated {esc(m['updated_label'])}</text>"""

    return f"{head}\n{rows_svg}\n{chart_svg}\n{tail}\n"


def build_productive_time_svg(m: dict) -> str:
    w, h = 495, 205
    subtitle = f"{m['sampled_commits']} commits sampled"
    head, tail = card_frame(w, h, f"Productive Time ({TZ_LABEL})", subtitle)

    total = m["sampled_commits"] or 1
    bar_x = 152
    bar_max_w = 240
    bars_svg = []
    for i, (label, hours_rng, count, color) in enumerate(m["windows"]):
        y = 57 + i * 24
        pct = (count / total) * 100.0
        bw = max(2.0 if count > 0 else 0.0, (count / total) * bar_max_w)
        bars_svg.append(
            f'  <text x="22" y="{y + 10}" fill="{SUBTEXT}" font-size="11.2" font-weight="600" font-family="{FONT_SANS}">{label}</text>\n'
            f'  <text x="90" y="{y + 10}" fill="{MUTED}" font-size="9.5" font-family="{FONT_MONO}">({hours_rng})</text>\n'
            f'  <rect x="{bar_x}" y="{y + 1}" width="{bar_max_w}" height="11" rx="5.5" fill="{TRACK}"/>\n'
            f'  <rect x="{bar_x}" y="{y + 1}" width="{bw:.1f}" height="11" rx="5.5" fill="{color}"/>\n'
            f'  <text x="{bar_x + bar_max_w + 10}" y="{y + 10}" fill="{TEXT}" font-size="10.2" font-family="{FONT_MONO}">{pct:4.1f}% <tspan fill="{MUTED}">({count})</tspan></text>'
        )

    # 24-hour mini sparkline bar chart
    hc = m["hour_counts"]
    hmax = max(max(hc), 1)
    hx0, hy0, hw, hh = 22, 152, 451, 22
    slot = hw / 24.0
    spark_bars = []
    for hr in range(24):
        c = hc[hr]
        bh = max(1.5, (c / hmax) * hh) if c > 0 else 1.5
        if 6 <= hr < 12:
            col = TITLE
        elif 12 <= hr < 18:
            col = CYAN
        elif 18 <= hr < 24:
            col = PURPLE
        else:
            col = PINK
        opacity = "1.0" if hr == m["peak_hour"] else ("0.78" if c > 0 else "0.22")
        bx = hx0 + hr * slot + 1.5
        by = hy0 + (hh - bh)
        spark_bars.append(
            f'<rect x="{bx:.1f}" y="{by:.1f}" width="{slot - 3:.1f}" height="{bh:.1f}" rx="1.5" fill="{col}" opacity="{opacity}"/>'
        )

    footer = (
        f'  <line x1="20" y1="178" x2="{w - 20}" y2="178" stroke="{BORDER}" stroke-width="0.7" opacity="0.6"/>\n'
        f'  <text x="22" y="193" fill="{GREEN}" font-size="9.0" font-weight="600" font-family="{FONT_MONO}">Peak: {esc(m["peak_window"])} · {m["peak_hour"]:02d}:00 {TZ_LABEL}</text>\n'
        f'  <text x="{w - 20}" y="193" text-anchor="end" fill="{MUTED}" font-size="8.9" font-family="{FONT_MONO}">Updated {esc(m["updated_label"])}</text>'
    )

    return f"{head}\n" + "\n".join(bars_svg) + "\n  " + "".join(spark_bars) + f"\n{footer}\n{tail}\n"


def build_languages_svg(m: dict) -> str:
    w, h = 495, 205
    total = m["total_lang_repos"]
    unclassified = max(0, m["own_public_repos"] - total)
    sub = f"{total} coded · {m['own_public_repos']} own" if unclassified > 0 else f"{total} own repos"
    head, tail = card_frame(w, h, "Top Languages by Repo", sub)

    # Legend on left
    legend_svg = []
    for i, item in enumerate(m["top_langs"]):
        y = 60 + i * 19.5
        pct = (item["count"] / total) * 100.0
        name = item["name"]
        if len(name) > 16:
            name = name[:15] + "…"
        legend_svg.append(
            f'  <rect x="22" y="{y - 8}" width="10" height="10" rx="2.5" fill="{item["color"]}"/>\n'
            f'  <text x="38" y="{y + 0.5}" fill="{SUBTEXT}" font-size="11.2" font-family="{FONT_SANS}">{esc(name)}</text>\n'
            f'  <text x="235" y="{y + 0.5}" text-anchor="end" fill="{TEXT}" font-size="10.2" font-family="{FONT_MONO}">{item["count"]} <tspan fill="{MUTED}">({pct:4.1f}%)</tspan></text>'
        )

    # Donut chart on right
    cx, cy, r = 368, 108, 49
    circum = 2 * math.pi * r
    stroke_w = 19
    offset = 0.0
    slices = [f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{TRACK}" stroke-width="{stroke_w}"/>']
    for item in m["top_langs"]:
        seg = (item["count"] / total) * circum
        gap = 1.6 if len(m["top_langs"]) > 1 else 0.0
        vis = max(0.5, seg - gap)
        slices.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{item["color"]}" '
            f'stroke-width="{stroke_w}" stroke-dasharray="{vis:.2f} {circum:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {cx} {cy})"/>'
        )
        offset += seg

    donut_center = (
        f'<text x="{cx}" y="{cy - 1}" text-anchor="middle" fill="{TEXT}" font-size="22" font-weight="800" font-family="{FONT_MONO}">{total}</text>\n'
        f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" fill="{MUTED}" font-size="8.8" font-weight="600" letter-spacing="1.2" font-family="{FONT_MONO}">REPOS</text>'
    )

    footer = (
        f'  <line x1="20" y1="178" x2="{w - 20}" y2="178" stroke="{BORDER}" stroke-width="0.7" opacity="0.6"/>\n'
        f'  <text x="22" y="193" fill="{MUTED}" font-size="8.9" font-family="{FONT_MONO}">Primary language · forks excluded</text>\n'
        f'  <text x="{w - 20}" y="193" text-anchor="end" fill="{MUTED}" font-size="8.9" font-family="{FONT_MONO}">Updated {esc(m["updated_label"])}</text>'
    )

    return f"{head}\n" + "\n".join(legend_svg) + "\n  " + "".join(slices) + f"\n  {donut_center}\n{footer}\n{tail}\n"


def build_stats_svg(m: dict) -> str:
    w, h = 495, 205
    head, tail = card_frame(w, h, "GitHub Stats", "Live GraphQL")

    rows = [
        (svg_icon_star(22, 57, AMBER), "Total Stars", fmt_num(m["total_stars"]), AMBER),
        (svg_icon_commit(22, 81, CYAN), "Commits (1 yr)", f"{fmt_num(m['commit_contribs_1y'])}", CYAN),
        (svg_icon_repo(22, 105, TITLE), "All-Time Commits", fmt_num(m["all_time_default_commits"]), TITLE),
        (svg_icon_pr(22, 129, PURPLE), "Pull Requests (1 yr)", fmt_num(m["pr_contribs_1y"]), PURPLE),
        (svg_icon_calendar(22, 153, GREEN), "Active Days (1 yr)", f"{m['active_days']} / {m['total_days']}", GREEN),
    ]
    rows_svg = "\n".join(
        f'  {icon}\n'
        f'  <text x="41" y="{67 + i * 24}" fill="{SUBTEXT}" font-size="11.3" font-family="{FONT_SANS}">{esc(label)}</text>\n'
        f'  <text x="255" y="{67 + i * 24}" text-anchor="end" fill="{col}" font-size="12" font-weight="700" font-family="{FONT_MONO}">{esc(val)}</text>'
        for i, (icon, label, val, col) in enumerate(rows)
    )

    # Progress ring toward next 250/500 milestone on the right with Octocat center
    cx, cy, r = 378, 107, 46
    circum = 2 * math.pi * r
    c1y = m["total_contribs_1y"]
    milestone = ((c1y // 500) + 1) * 500 if c1y >= 500 else 500
    frac = min(1.0, c1y / max(milestone, 1))
    dash = circum * frac

    ring_svg = f"""
  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{TRACK}" stroke-width="7.5"/>
  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="url(#topAccent)" stroke-width="7.5" stroke-linecap="round"
          stroke-dasharray="{dash:.2f} {circum:.2f}" transform="rotate(-90 {cx} {cy})"/>
  <g transform="translate({cx - 18}, {cy - 22}) scale(0.514)">
    <path fill="{PURPLE}" d="M35 0C15.67 0 0 15.67 0 35c0 15.47 10.02 28.58 23.93 33.2 1.75.32 2.39-.76 2.39-1.69v-5.91c-9.74 2.12-11.79-4.69-11.79-4.69-1.59-4.05-3.89-5.13-3.89-5.13-3.18-2.17.24-2.13.24-2.13 3.51.25 5.36 3.61 5.36 3.61 3.12 5.35 8.19 3.8 10.18 2.91.32-2.26 1.22-3.8 2.22-4.68-7.77-.88-15.94-3.89-15.94-17.3 0-3.82 1.36-6.94 3.6-9.39-.36-.88-1.56-4.44.34-9.26 0 0 2.94-.94 9.63 3.59a33.5 33.5 0 0 1 17.52 0c6.68-4.53 9.61-3.59 9.61-3.59 1.91 4.82.71 8.38.35 9.26 2.25 2.45 3.59 5.57 3.59 9.39 0 13.45-8.18 16.41-15.98 17.27 1.26 1.08 2.38 3.22 2.38 6.49v9.62c0 .94.63 2.03 2.41 1.68C59.99 63.56 70 50.46 70 35c0-19.33-15.67-35-35-35z"/>
  </g>
  <text x="{cx}" y="{cy + 26}" text-anchor="middle" fill="{TEXT}" font-size="10.2" font-weight="700" font-family="{FONT_MONO}">{fmt_num(c1y)} / {fmt_num(milestone)}</text>
  <text x="{cx}" y="{cy + 62}" text-anchor="middle" fill="{MUTED}" font-size="9" font-family="{FONT_MONO}">1-yr contribution goal</text>"""

    footer = (
        f'  <line x1="20" y1="178" x2="{w - 20}" y2="178" stroke="{BORDER}" stroke-width="0.7" opacity="0.6"/>\n'
        f'  <text x="22" y="193" fill="{MUTED}" font-size="8.9" font-family="{FONT_MONO}">Followers: {m["followers"]} · Forks: {m["total_forks"]} · New (1y): {m["repo_contribs_1y"]}</text>\n'
        f'  <text x="{w - 20}" y="193" text-anchor="end" fill="{MUTED}" font-size="8.9" font-family="{FONT_MONO}">Updated {esc(m["updated_label"])}</text>'
    )

    return f"{head}\n{rows_svg}\n{ring_svg}\n{footer}\n{tail}\n"


def build_streak_svg(m: dict) -> str:
    w, h = 1000, 158
    head = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GitHub Contribution Streak for {esc(m['username'])}">
  <title>GitHub Contribution Streak — {esc(m['name'])}</title>
  <defs>
    <linearGradient id="topAccent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{TITLE}"/>
      <stop offset="50%" stop-color="{PURPLE}"/>
      <stop offset="100%" stop-color="{AMBER}"/>
    </linearGradient>
    <linearGradient id="cardBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{CARD_BG}"/>
      <stop offset="100%" stop-color="{BG}"/>
    </linearGradient>
    <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{AMBER}"/>
      <stop offset="100%" stop-color="{PINK}"/>
    </linearGradient>
  </defs>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="10" fill="url(#cardBg)" stroke="{BORDER}" stroke-width="1.2"/>
  <rect x="1" y="1" width="{w - 2}" height="3" rx="1.5" fill="url(#topAccent)"/>"""

    c1_x, c2_x, c3_x = 166, 500, 834
    cal_range = f"{fmt_date_full(m['cal_start'])} – {fmt_date_full(m['cal_end'])}"
    cur_range = (
        f"{fmt_date_short(m['current_start'])} – {fmt_date_short(m['current_end'])}"
        if m["current_streak"] > 1
        else (fmt_date_full(m["current_end"]) if m["current_streak"] == 1 else "No active streak today")
    )
    long_range = (
        f"{fmt_date_short(m['longest_start'])} – {fmt_date_short(m['longest_end'])}"
        if m["longest_streak"] > 1
        else fmt_date_full(m["longest_end"])
    )

    body = f"""
  <!-- Dividers -->
  <line x1="333" y1="26" x2="333" y2="122" stroke="{BORDER}" stroke-width="1.1"/>
  <line x1="667" y1="26" x2="667" y2="122" stroke="{BORDER}" stroke-width="1.1"/>

  <!-- Column 1: Total Contributions (1 Year) -->
  <text x="{c1_x}" y="63" text-anchor="middle" fill="{TITLE}" font-size="34" font-weight="800" font-family="{FONT_MONO}">{fmt_num(m['total_contribs_1y'])}</text>
  <text x="{c1_x}" y="89" text-anchor="middle" fill="{TEXT}" font-size="13.5" font-weight="600" font-family="{FONT_SANS}">Total Contributions (1 yr)</text>
  <text x="{c1_x}" y="110" text-anchor="middle" fill="{MUTED}" font-size="10.8" font-family="{FONT_MONO}">{esc(cal_range)}</text>

  <!-- Column 2: Current Streak -->
  <circle cx="{c2_x}" cy="54" r="34" fill="none" stroke="{TRACK}" stroke-width="5"/>
  <circle cx="{c2_x}" cy="54" r="34" fill="none" stroke="url(#ringGrad)" stroke-width="5" stroke-dasharray="180 40" stroke-linecap="round" transform="rotate(-70 {c2_x} 54)"/>
  <!-- Flame mask + crisp flame icon -->
  <circle cx="{c2_x}" cy="20" r="10.5" fill="{CARD_BG}"/>
  <path d="M {c2_x} 10.5 C {c2_x - 2} 14.5 {c2_x - 6.5} 16.5 {c2_x - 6.5} 21 C {c2_x - 6.5} 24.8 {c2_x - 3.6} 27.5 {c2_x} 27.5 C {c2_x + 3.6} 27.5 {c2_x + 6.5} 24.8 {c2_x + 6.5} 21 C {c2_x + 6.5} 17.8 {c2_x + 4.4} 15.6 {c2_x + 3.2} 14.6 C {c2_x + 3.1} 16.4 {c2_x + 2.0} 17.4 {c2_x + 1.0} 17.5 C {c2_x + 2.2} 14.8 {c2_x + 1.2} 12.2 {c2_x} 10.5 Z" fill="{AMBER}"/>
  <text x="{c2_x}" y="64" text-anchor="middle" fill="{TEXT}" font-size="29" font-weight="800" font-family="{FONT_MONO}">{m['current_streak']}</text>
  <text x="{c2_x}" y="106" text-anchor="middle" fill="{AMBER}" font-size="13.5" font-weight="700" font-family="{FONT_SANS}">Current Streak</text>
  <text x="{c2_x}" y="123" text-anchor="middle" fill="{MUTED}" font-size="10.8" font-family="{FONT_MONO}">{esc(cur_range)}</text>

  <!-- Column 3: Longest Streak -->
  <text x="{c3_x}" y="63" text-anchor="middle" fill="{PURPLE}" font-size="34" font-weight="800" font-family="{FONT_MONO}">{m['longest_streak']}</text>
  <text x="{c3_x}" y="89" text-anchor="middle" fill="{TEXT}" font-size="13.5" font-weight="600" font-family="{FONT_SANS}">Longest Streak (1 yr)</text>
  <text x="{c3_x}" y="110" text-anchor="middle" fill="{MUTED}" font-size="10.8" font-family="{FONT_MONO}">{esc(long_range)}</text>

  <!-- Footer -->
  <line x1="22" y1="133" x2="{w - 22}" y2="133" stroke="{BORDER}" stroke-width="0.7" opacity="0.6"/>
  <text x="24" y="148" fill="{MUTED}" font-size="9.5" font-family="{FONT_MONO}">Zero external API rate limits · Powered by GitHub Actions GraphQL</text>
  <text x="{w - 24}" y="148" text-anchor="end" fill="{MUTED}" font-size="9.5" font-family="{FONT_MONO}">Auto-updated every 6h · {esc(m['updated_label'])}</text>"""

    return f"{head}\n{body}\n</svg>\n"


def build_badge_svg(label: str, value: str, value_color: str) -> str:
    # Approximate crisp monospace/sans width for flat-for-the-badge style (height=28)
    label_text = label.upper()
    value_text = value.upper()
    lw = int(len(label_text) * 7.6 + 22)
    vw = int(len(value_text) * 8.2 + 22)
    tw = lw + vw
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{tw}" height="28" viewBox="0 0 {tw} 28" role="img" aria-label="{esc(label)}: {esc(value)}">
  <title>{esc(label)}: {esc(value)}</title>
  <clipPath id="r"><rect width="{tw}" height="28" rx="5"/></clipPath>
  <g clip-path="url(#r)">
    <rect width="{lw}" height="28" fill="{CARD_BG_ALT}"/>
    <rect x="{lw}" width="{vw}" height="28" fill="{value_color}"/>
  </g>
  <rect x="0.5" y="0.5" width="{tw - 1}" height="27" rx="5" fill="none" stroke="{BORDER}" stroke-width="1"/>
  <g font-family="{FONT_SANS}" font-size="10.5" text-anchor="middle">
    <text x="{lw / 2:.1f}" y="17.8" fill="{TEXT}" font-weight="600" letter-spacing="0.8">{esc(label_text)}</text>
    <text x="{lw + vw / 2:.1f}" y="17.8" fill="#15161e" font-weight="800" letter-spacing="0.6">{esc(value_text)}</text>
  </g>
</svg>
"""


def write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        print("ERROR: GITHUB_TOKEN (or GH_TOKEN) environment variable is required.", file=sys.stderr)
        return 1

    now_local = datetime.now(TZ)
    print(f"Fetching live GitHub GraphQL metrics for {USERNAME}...")
    core, repos = fetch_all_data(USERNAME, token)
    metrics = compute_metrics(core, repos, now_local)

    cards_dir = OUTPUT_DIR / "profile-summary-card-output" / "tokyonight"
    badges_dir = OUTPUT_DIR / "badges"
    data_dir = OUTPUT_DIR / "data"

    write_file(cards_dir / "0-profile-details.svg", build_profile_details_svg(metrics))
    write_file(cards_dir / "1-repos-per-language.svg", build_languages_svg(metrics))
    write_file(cards_dir / "3-stats.svg", build_stats_svg(metrics))
    write_file(cards_dir / "4-productive-time.svg", build_productive_time_svg(metrics))
    write_file(cards_dir / "5-streak-card.svg", build_streak_svg(metrics))

    write_file(badges_dir / "stars.svg", build_badge_svg("Stars", fmt_num(metrics["total_stars"]), AMBER))
    write_file(badges_dir / "repos.svg", build_badge_svg("Public Repos", str(metrics["all_public_repos"]), CYAN))
    write_file(badges_dir / "contributions.svg", build_badge_svg("Contributions (1Y)", fmt_num(metrics["total_contribs_1y"]), PURPLE))
    write_file(
        badges_dir / "streak.svg",
        build_badge_svg("Streak", f"{metrics['current_streak']}d", GREEN),
    )
    write_file(badges_dir / "followers.svg", build_badge_svg("Followers", fmt_num(metrics["followers"]), PINK))

    write_file(data_dir / "stats.json", json.dumps(metrics, indent=2, ensure_ascii=False) + "\n")

    print(
        f"Generated cards for {metrics['username']}: "
        f"contribs_1y={metrics['total_contribs_1y']}, "
        f"own_repos={metrics['own_public_repos']}, "
        f"all_repos={metrics['all_public_repos']}, "
        f"stars={metrics['total_stars']}, "
        f"streak={metrics['current_streak']}d (longest {metrics['longest_streak']}d), "
        f"sampled_commits={metrics['sampled_commits']}, "
        f"peak={metrics['peak_window']} ({metrics['peak_hour']:02d}:00 {TZ_LABEL})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

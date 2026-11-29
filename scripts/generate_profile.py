#!/usr/bin/env python3
"""Regenerate the four GitHub profile SVG cards from LIVE GitHub data.

Every value shown is fetched from the GitHub API at generation time:
  - neofetch.svg : avatar image bytes, name, join date, languages, repos, stars,
                   followers, following, contributions, active days, streaks
  - projects.svg : pinned repositories (name, description, stars, language badge)
  - languages.svg: byte counts per language across all non-fork repositories
  - gitlog.svg   : contribution calendar heatmap, current streak, longest streak,
                   total contributions

The workflow runs this daily, so profile changes flow into the cards automatically.
"""

from __future__ import annotations

import base64
import datetime as dt
import html
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

LOGIN = "cy1ingachref"
ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"

MONO = "'SFMono-Regular','JetBrains Mono',Consolas,'Liberation Mono',Menlo,monospace"
SANS = "'Inter','Segoe UI',Helvetica,Arial,sans-serif"

BG = "#0d1117"
HEADER = "#161b22"
BORDER = "#30363d"
TEXT = "#c9d1d9"
MUTED = "#8b949e"
BLUE = "#58a6ff"
GREEN = "#3fb950"

# Github contribution heatmap palette
HEAT = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]

LANG_BADGE = {
    "Python": "Py", "Rust": "R", "HTML": "5", "Dart": "D",
    "TypeScript": "TS", "JavaScript": "JS", "Svelte": "Sv", "Go": "Go",
    "Shell": "Sh", "CSS": "#", "C++": "C+", "C": "C", "Vue": "Vu",
    "Ruby": "Rb", "Java": "J", "Kotlin": "Kt", "Swift": "Sw",
    "Jupyter Notebook": "Nb", "Dockerfile": "Dk", "Makefile": "Mk",
}


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def get_token() -> str | None:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        return tok
    try:
        return subprocess.check_output(
            ["gh", "auth", "token"], text=True, stderr=subprocess.DEVNULL
        ).strip() or None
    except Exception:
        return None


TOKEN = get_token()


def _headers(accept: str = "application/vnd.github+json") -> dict:
    h = {
        "Accept": accept,
        "User-Agent": "achref-profile-generator",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        h["Authorization"] = f"Bearer {TOKEN}"
    return h


def rest(path: str) -> dict | list:
    url = path if path.startswith("http") else f"{API}/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers=_headers())
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def graphql(query: str) -> dict:
    payload = json.dumps({"query": query}).encode()
    req = urllib.request.Request(
        f"{API}/graphql", data=payload, headers=_headers(), method="POST"
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.loads(r.read().decode())
    if "errors" in body:
        raise RuntimeError("GraphQL error: " + json.dumps(body["errors"])[:500])
    return body["data"]


def download_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "achref-profile-generator"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


# --------------------------------------------------------------------------- #
# Data collection
# --------------------------------------------------------------------------- #
def collect() -> dict:
    user = rest(f"users/{LOGIN}")
    repos = rest(f"users/{LOGIN}/repos?per_page=100&type=owner&sort=updated")

    gql = graphql(f"""
    {{
      user(login: "{LOGIN}") {{
        pinnedItems(first: 6, types: REPOSITORY) {{
          nodes {{ ... on Repository {{ name description stargazerCount url primaryLanguage {{ name color }} }} }}
        }}
        repositories(first: 100, ownerAffiliations: [OWNER], isFork: false, isLocked: false) {{
          nodes {{ languages(first: 15) {{ edges {{ size node {{ name color }} }} }} }}
        }}
        contributionsCollection {{
          totalCommitContributions
          totalIssueContributions
          totalPullRequestContributions
          contributionCalendar {{
            totalContributions
            weeks {{ contributionDays {{ date contributionCount }} }}
          }}
        }}
      }}
    }}
    """)

    u = gql["user"]
    pinned = [n for n in u["pinnedItems"]["nodes"] if n]
    if not pinned:  # fallback: highest-starred own repos
        own = sorted(
            [r for r in repos if not r["fork"]],
            key=lambda r: (-r["stargazers_count"], r["name"]),
        )[:6]
        pinned = [
            {
                "name": r["name"],
                "description": r["description"],
                "stargazerCount": r["stargazers_count"],
                "url": r["html_url"],
                "primaryLanguage": {"name": r["language"], "color": None},
            }
            for r in own
        ]

    # language byte totals across non-fork repos
    totals: dict[str, dict] = {}
    for repo in u["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            node = edge["node"]
            entry = totals.setdefault(
                node["name"], {"bytes": 0, "color": node["color"] or "#8b949e"}
            )
            entry["bytes"] += edge["size"]
    langs = sorted(totals.items(), key=lambda kv: -kv[1]["bytes"])[:6]
    grand = sum(v["bytes"] for _, v in langs)

    cal = u["contributionsCollection"]["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    counts = [d["contributionCount"] for d in days]

    current = 0
    for c in reversed(counts):
        if c > 0:
            current += 1
        else:
            break
    longest = run = 0
    for c in counts:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)

    own_repos = [r for r in repos if not r["fork"]]
    stars = sum(r["stargazers_count"] for r in own_repos)

    avatar_url = user["avatar_url"]
    avatar_b64 = base64.b64encode(download_bytes(avatar_url)).decode()
    mime = "image/png"
    raw = download_bytes(avatar_url)
    if raw[:2] == b"\xff\xd8":
        mime = "image/jpeg"
    elif raw[:4] == b"RIFF":
        mime = "image/webp"

    created = dt.datetime.strptime(user["created_at"], "%Y-%m-%dT%H:%M:%SZ").date()
    years_months = (dt.date.today() - created).days / 30.44
    years = int(years_months // 12)
    months = int(years_months % 12)
    uptime = f"{years} years, {months} months on GitHub"

    return {
        "user": user,
        "pinned": pinned,
        "langs": [(n, v["bytes"] / grand * 100, v["color"]) for n, v in langs],
        "days": days,
        "counts": counts,
        "stars": stars,
        "repos": user["public_repos"],
        "followers": user["followers"],
        "following": user["following"],
        "contributions": cal["totalContributions"],
        "active_days": sum(1 for c in counts if c > 0),
        "current_streak": current,
        "longest_streak": longest,
        "commits": u["contributionsCollection"]["totalCommitContributions"],
        "avatar": f"data:{mime};base64,{avatar_b64}",
        "uptime": uptime,
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
    }


# --------------------------------------------------------------------------- #
# SVG helpers
# --------------------------------------------------------------------------- #
def esc(s) -> str:
    return html.escape(str(s or ""), quote=False)


def trunc(s: str, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def badge_label(lang: str | None) -> str:
    return LANG_BADGE.get(lang or "", (lang or "?")[:2].upper())


def badge_text_color(hex_color: str) -> str:
    try:
        r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
        return "#1b1f24" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#ffffff"
    except Exception:
        return "#ffffff"


def header_block(title: str, cursor_x: int) -> str:
    return (
        f'<rect x="0" y="0" width="860" height="30" fill="{HEADER}"/>'
        f'<circle cx="20" cy="15" r="5.5" fill="#ff5f56"/>'
        f'<circle cx="38" cy="15" r="5.5" fill="#ffbd2e"/>'
        f'<circle cx="56" cy="15" r="5.5" fill="#27c93f"/>'
        f'<text x="36" y="62" font-family="{MONO}" font-size="13" font-weight="bold" fill="{TEXT}">'
        f'<tspan fill="{GREEN}">$</tspan> {esc(title)}</text>'
        f'<rect x="{cursor_x}" y="50" width="9" height="16" fill="{GREEN}"/>'
    )


def frame(width: int, height: int, ident: str, inner: str, stroke: bool = True) -> str:
    edge = (
        f'<rect x="1" y="1" width="{width-2}" height="{height-2}" rx="14" fill="none" '
        f'stroke="#1f6feb" stroke-opacity=".55" stroke-width="1.5"/>'
        if stroke
        else ""
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<defs><clipPath id="{ident}"><rect width="{width}" height="{height}" rx="14"/></clipPath></defs>'
        f'<g clip-path="url(#{ident})"><rect width="{width}" height="{height}" fill="{BG}"/>'
        f'{inner}{edge}</g></svg>'
    )


def footer(width: int, height: int) -> str:
    return (
        f'<text x="{width-22}" y="{height-13}" text-anchor="end" font-family="{MONO}" '
        f'font-size="10" fill="#484f58">synced from GitHub API</text>'
    )


# --------------------------------------------------------------------------- #
# Card renderers
# --------------------------------------------------------------------------- #
def render_neofetch(d: dict) -> str:
    u = d["user"]
    W, H = 860, 553
    p = []
    # terminal prompt
    p.append(
        f'<text x="26" y="38" font-family="{MONO}" font-size="13" xml:space="preserve">'
        f'<tspan fill="{BLUE}" font-weight="bold">{LOGIN}@github</tspan>'
        f'<tspan fill="{TEXT}">:</tspan><tspan fill="{BLUE}">~</tspan>'
        f'<tspan fill="{TEXT}">$ neofetch</tspan></text>'
    )
    # avatar, circular, embedded base64 so it follows the live pfp
    ax, ay, size = 104, 100, 216
    p.append(
        f'<defs><clipPath id="pfp"><circle cx="{ax+size/2}" cy="{ay+size/2}" r="{size/2}"/></clipPath></defs>'
        f'<circle cx="{ax+size/2}" cy="{ay+size/2}" r="{size/2+2}" fill="none" stroke="{GREEN}" stroke-width="2"/>'
        f'<image href="{d["avatar"]}" xlink:href="{d["avatar"]}" x="{ax}" y="{ay}" '
        f'width="{size}" height="{size}" clip-path="url(#pfp)" preserveAspectRatio="xMidYMid slice"/>'
    )
    p.append(
        f'<text x="{ax+size/2}" y="{ay+size+30}" text-anchor="middle" font-family="{MONO}" '
        f'font-size="11" fill="{MUTED}">~/avatar.png</text>'
    )

    X = 394.9
    def line(y, key, value, dots=28):
        return (
            f'<text x="{X}" y="{y}" font-family="{MONO}" font-size="13" xml:space="preserve">'
            f'<tspan fill="{BLUE}">. </tspan><tspan fill="{BLUE}">{key}:</tspan>'
            f'<tspan fill="#6e7681"> {"." * dots} </tspan>'
            f'<tspan fill="{TEXT}">{esc(value)}</tspan></text>'
        )

    def heading(y, label, dashes):
        return (
            f'<text x="{X}" y="{y}" font-family="{MONO}" font-size="13" xml:space="preserve">'
            f'<tspan fill="{BLUE}">- </tspan><tspan fill="{BLUE}" font-weight="bold">{label}</tspan>'
            f'<tspan fill="#6e7681"> {"─" * dashes}</tspan></text>'
        )

    p.append(
        f'<text x="{X}" y="81.2" font-family="{MONO}" font-size="13" xml:space="preserve">'
        f'<tspan fill="{BLUE}" font-weight="bold">{LOGIN}@github</tspan>'
        f'<tspan fill="#6e7681"> {"─" * 36}</tspan></text>'
    )
    p.append(line(100.4, "Name", u["name"] or LOGIN, 31))
    p.append(line(119.6, "Role", "Full-stack / security engineer", 15))
    p.append(line(138.8, "Uptime", d["uptime"], 18))
    p.append(line(158.0, "Languages", ", ".join(n for n, _, _ in d["langs"][:4]), 14))
    p.append(heading(196.4, "Contact", 42))
    p.append(line(215.6, "GitHub", f"github.com/{LOGIN}", 22))
    p.append(heading(254.0, "GitHub Stats", 36))
    p.append(
        f'<text x="{X}" y="273.2" font-family="{MONO}" font-size="13" xml:space="preserve">'
        f'<tspan fill="{BLUE}">. </tspan><tspan fill="{BLUE}">Repos:</tspan>'
        f'<tspan fill="#6e7681"> {"." * 15} </tspan><tspan fill="{TEXT}">{d["repos"]}</tspan>'
        f'<tspan fill="#6e7681"> | </tspan><tspan fill="{BLUE}">Stars:</tspan>'
        f'<tspan fill="#6e7681"> {"." * 16} </tspan><tspan fill="{TEXT}">{d["stars"]}</tspan></text>'
    )
    p.append(
        f'<text x="{X}" y="292.4" font-family="{MONO}" font-size="13" xml:space="preserve">'
        f'<tspan fill="{BLUE}">. </tspan><tspan fill="{BLUE}">Followers:</tspan>'
        f'<tspan fill="#6e7681"> {"." * 12} </tspan><tspan fill="{TEXT}">{d["followers"]}</tspan>'
        f'<tspan fill="#6e7681"> | </tspan><tspan fill="{BLUE}">Following:</tspan>'
        f'<tspan fill="#6e7681"> {"." * 13} </tspan><tspan fill="{TEXT}">{d["following"]}</tspan></text>'
    )
    p.append(
        f'<text x="{X}" y="311.6" font-family="{MONO}" font-size="13" xml:space="preserve">'
        f'<tspan fill="{BLUE}">. </tspan><tspan fill="{BLUE}">Contributions:</tspan>'
        f'<tspan fill="#6e7681"> {"." * 4} </tspan><tspan fill="{TEXT}">{d["contributions"]:,}</tspan>'
        f'<tspan fill="#6e7681"> | </tspan><tspan fill="{BLUE}">Active days:</tspan>'
        f'<tspan fill="#6e7681"> {"." * 10} </tspan><tspan fill="{TEXT}">{d["active_days"]}</tspan></text>'
    )
    p.append(
        f'<text x="{X}" y="330.8" font-family="{MONO}" font-size="13" xml:space="preserve">'
        f'<tspan fill="{BLUE}">. </tspan><tspan fill="{BLUE}">Streak:</tspan>'
        f'<tspan fill="#6e7681"> {"." * 13} </tspan><tspan fill="{TEXT}">{d["current_streak"]}d</tspan>'
        f'<tspan fill="#6e7681"> | </tspan><tspan fill="{BLUE}">Best streak:</tspan>'
        f'<tspan fill="#6e7681"> {"." * 9} </tspan><tspan fill="{TEXT}">{d["longest_streak"]}d</tspan></text>'
    )
    # prompt at bottom
    p.append(
        f'<text x="26" y="529" font-family="{MONO}" font-size="13" xml:space="preserve">'
        f'<tspan fill="{BLUE}" font-weight="bold">{LOGIN}@github</tspan>'
        f'<tspan fill="{TEXT}">:</tspan><tspan fill="{BLUE}">~</tspan><tspan fill="{TEXT}">$</tspan></text>'
    )
    p.append('<rect x="212.5" y="516" width="8" height="17" fill="#58a6ff"/>')
    p.append(footer(W, H))
    # wrap in the frame built at the start
    prefix = frame(W, H, "neo", "", stroke=False)
    inner = "".join(p)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
        f'<defs><clipPath id="neo"><rect width="{W}" height="{H}" rx="12"/></clipPath></defs>'
        f'<g clip-path="url(#neo)"><rect x="1" y="1" width="{W-2}" height="{H-2}" rx="12" '
        f'fill="{BG}" stroke="#1f6feb" stroke-opacity=".8" stroke-width="1.5"/>'
        f'{inner}</g></svg>'
    )


def render_projects(d: dict) -> str:
    rows = d["pinned"][:6]
    W = 860
    top = 90
    row_h = 45
    H = top + row_h * len(rows) + 40
    p = [header_block("ls ~/projects", 156)]
    for i, repo in enumerate(rows):
        y = top + i * row_h
        cy = y + 31
        lang = (repo.get("primaryLanguage") or {}).get("name")
        color = (repo.get("primaryLanguage") or {}).get("color") or "#8b949e"
        p.append(
            f'<text x="36" y="{cy}" font-family="{MONO}" font-size="12" fill="{GREEN}">drwx</text>'
        )
        p.append(
            f'<rect x="96" y="{y+16}" width="22" height="22" rx="4" fill="{color}"/>'
            f'<text x="107" y="{y+31}" text-anchor="middle" font-family="{SANS}" font-size="11" '
            f'font-weight="800" fill="{badge_text_color(color)}">{esc(badge_label(lang))}</text>'
        )
        p.append(
            f'<text x="126" y="{cy}" font-family="{MONO}" font-size="14" font-weight="bold" '
            f'fill="{BLUE}">{esc(repo["name"])}/</text>'
        )
        p.append(
            f'<text x="350" y="{cy}" font-family="{SANS}" font-size="12.5" fill="{MUTED}">'
            f'{esc(trunc(repo.get("description") or "—", 44))}</text>'
        )
        p.append(
            f'<text x="824" y="{cy}" text-anchor="end" font-family="{MONO}" font-size="13" '
            f'font-weight="bold" fill="{GREEN}">★ {repo["stargazerCount"]}</text>'
        )
        if i < len(rows) - 1:
            p.append(
                f'<line x1="36" x2="824" y1="{y+38}" y2="{y+38}" stroke="{BORDER}"/>'
            )
    p.append(footer(W, H))
    return frame(W, H, "proj", "".join(p))


def render_languages(d: dict) -> str:
    rows = d["langs"][:6]
    W = 860
    top = 89
    row_h = 36
    H = top + row_h * len(rows) + 45
    p = [header_block("cat languages.txt", 192)]
    for i, (name, pct, color) in enumerate(rows):
        y = top + i * row_h
        cy = y + 16
        p.append(
            f'<rect x="36" y="{y}" width="22" height="22" rx="4" fill="{color}"/>'
            f'<text x="47" y="{cy}" text-anchor="middle" font-family="{SANS}" font-size="10" '
            f'font-weight="800" fill="{badge_text_color(color)}">{esc(badge_label(name))}</text>'
        )
        p.append(
            f'<text x="68" y="{cy}" font-family="{SANS}" font-size="14" font-weight="700" '
            f'fill="#f0f6fc">{esc(name)}</text>'
        )
        p.append(f'<rect x="262" y="{y+5}" width="526" height="12" rx="6" fill="#3d444d"/>')
        p.append(
            f'<rect x="262" y="{y+5}" width="{526*pct/100:.1f}" height="12" rx="6" fill="{color}"/>'
        )
        p.append(
            f'<text x="824" y="{cy}" text-anchor="end" font-family="{SANS}" font-size="12" '
            f'font-weight="700" fill="{MUTED}">{pct:.1f}%</text>'
        )
    p.append(footer(W, H))
    return frame(W, H, "lang", "".join(p))


def render_gitlog(d: dict) -> str:
    W, H = 860, 292
    p = [header_block("git log --since=26.weeks", 247)]
    # last 26 weeks of contributions, 7 rows
    days = d["days"][-182:]
    cell, gap = 12, 3
    for i, day in enumerate(days):
        col, row = divmod(i, 7)
        x = 36 + col * (cell + gap)
        y = 100 + row * (cell + gap)
        c = day["contributionCount"]
        level = 0 if c == 0 else 1 if c <= 2 else 2 if c <= 5 else 3 if c <= 9 else 4
        p.append(
            f'<rect x="{x:.1f}" y="{y}" width="{cell}" height="{cell}" rx="3" fill="{HEAT[level]}"/>'
        )
    # legend
    for i, color in enumerate(HEAT):
        p.append(
            f'<rect x="{36+i*15}" y="206" width="12" height="12" rx="3" fill="{color}"/>'
        )
    p.append(
        f'<text x="36" y="238" font-family="{MONO}" font-size="11" fill="{MUTED}">'
        f'Less</text><text x="102" y="238" font-family="{MONO}" font-size="11" fill="{MUTED}">More</text>'
    )

    def stat(y, label, value, color="#f0f6fc"):
        return (
            f'<text x="520" y="{y}" font-family="{MONO}" font-size="12" fill="{MUTED}">{label}</text>'
            f'<text x="520" y="{y+26}" font-family="{MONO}" font-size="24" font-weight="bold" '
            f'fill="{color}">{esc(value)}</text>'
        )

    p.append(stat(107, "STREAK", f"{d['current_streak']} days", GREEN))
    p.append(stat(162, "LONGEST", f"{d['longest_streak']} days", BLUE))
    p.append(stat(217, f"COMMITS THIS YEAR ({d['generated'][:4]})", f"{d['contributions']:,} contributions"))
    p.append(footer(W, H))
    return frame(W, H, "log", "".join(p))


# --------------------------------------------------------------------------- #
# README
# --------------------------------------------------------------------------- #
def render_readme(d: dict) -> str:
    """Inject the four cards into the existing README between markers.

    Everything outside the PROFILE CARDS markers is preserved verbatim, so
    the intro, project table, Stack, About, Connect and ASCII art survive.
    """
    cards = f"""<p align="center">
  <img src="./neofetch.svg" alt="neofetch: {esc(d['user']['name'] or LOGIN)}, full-stack & security engineer" width="100%">
</p>

<p align="center">
  <img src="./projects.svg" alt="ls ~/projects — pinned GitHub repositories" width="100%">
</p>

<p align="center">
  <a href="https://github.com/{LOGIN}?tab=repositories">all repositories</a> ·
  <a href="https://github.com/{LOGIN}?tab=stars">starred</a> ·
  <a href="https://github.com/{LOGIN}">profile</a>
</p>

<p align="center">
  <img src="./languages.svg" alt="cat languages.txt — languages by bytes across repositories" width="100%">
</p>

<p align="center">
  <img src="./gitlog.svg" alt="git log — contribution streaks and commits" width="100%">
</p>"""

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    start = "<!-- PROFILE CARDS:START -->"
    end = "<!-- PROFILE CARDS:END -->"
    if start in readme and end in readme:
        before, rest = readme.split(start, 1)
        _, after = rest.split(end, 1)
        readme = before + start + "\n" + cards + "\n" + end + after
    readme = __import__("re").sub(
        r"Last generated: \S+", f"Last generated: {d['generated']}", readme
    )
    return readme


# --------------------------------------------------------------------------- #
def main() -> int:
    if not TOKEN:
        print("warning: no GitHub token found; unauthenticated limits apply", file=sys.stderr)
    d = collect()
    outputs = {
        "neofetch.svg": render_neofetch(d),
        "projects.svg": render_projects(d),
        "languages.svg": render_languages(d),
        "gitlog.svg": render_gitlog(d),
        "README.md": render_readme(d),
    }
    for name, content in outputs.items():
        (ROOT / name).write_text(content, encoding="utf-8")
        print(f"wrote {name} ({len(content):,} bytes)")
    print(
        f"data: repos={d['repos']} stars={d['stars']} followers={d['followers']} "
        f"contributions={d['contributions']} streak={d['current_streak']}d "
        f"best={d['longest_streak']}d langs={[n for n,_,_ in d['langs'][:4]]}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""
Red-room GitHub profile generator.

Reads profile.json, pulls your real numbers from the GitHub GraphQL API and
writes dark + light SVG cards into assets/ plus a fresh README.md.

  python scripts/generate.py            # real data (needs GITHUB_TOKEN)
  python scripts/generate.py --demo     # fake numbers, no network (preview only)

Edit profile.json, never README.md (it is regenerated).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import io
import json
import math
import os
import random
import textwrap
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
W = 830
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"

THEMES = {
    "dark": dict(
        bg="#0b0b0c", border="#2b1416", fg="#f2eeee", muted="#8d8587",
        chip="#141011", accent="#ff2d2d", accent2="#8f1a1c", glow=True,
        ramp=["#1b1415", "#5c1416", "#a31a1c", "#e12527", "#ff5555"],
        langs=["#ff3030", "#c42424", "#8a1a1a", "#d9d4d4", "#8a8586", "#4a4446"],
    ),
    "light": dict(
        bg="#fbf8f6", border="#e6d5d1", fg="#1b1516", muted="#756b6d",
        chip="#f3ece9", accent="#d4161a", accent2="#e8a39f", glow=False,
        ramp=["#eee5e1", "#f5b9b4", "#e8706a", "#c92a2a", "#7b0d10"],
        langs=["#d4161a", "#e5736d", "#f2b6b1", "#2a2425", "#8a8081", "#cfc4c1"],
    ),
}

# 5x7 pixel font
_F = """
A .###. #...# #...# ##### #...# #...# #...#
B ####. #...# #...# ####. #...# #...# ####.
C .#### #.... #.... #.... #.... #.... .####
D ####. #...# #...# #...# #...# #...# ####.
E ##### #.... #.... ####. #.... #.... #####
F ##### #.... #.... ####. #.... #.... #....
G .#### #.... #.... #..## #...# #...# .###.
H #...# #...# #...# ##### #...# #...# #...#
I ##### ..#.. ..#.. ..#.. ..#.. ..#.. #####
J ..### ...#. ...#. ...#. ...#. #..#. .##..
K #...# #..#. #.#.. ##... #.#.. #..#. #...#
L #.... #.... #.... #.... #.... #.... #####
M #...# ##.## #.#.# #.#.# #...# #...# #...#
N #...# ##..# #.#.# #..## #...# #...# #...#
O .###. #...# #...# #...# #...# #...# .###.
P ####. #...# #...# ####. #.... #.... #....
Q .###. #...# #...# #...# #.#.# #..#. .##.#
R ####. #...# #...# ####. #.#.. #..#. #...#
S .#### #.... #.... .###. ....# ....# ####.
T ##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..
U #...# #...# #...# #...# #...# #...# .###.
V #...# #...# #...# #...# #...# .#.#. ..#..
W #...# #...# #...# #.#.# #.#.# ##.## #...#
X #...# #...# .#.#. ..#.. .#.#. #...# #...#
Y #...# #...# .#.#. ..#.. ..#.. ..#.. ..#..
Z ##### ....# ...#. ..#.. .#... #.... #####
0 .###. #...# #..## #.#.# ##..# #...# .###.
1 ..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.
2 .###. #...# ....# ...#. ..#.. .#... #####
3 ####. ....# ....# .###. ....# ....# ####.
4 ...#. ..##. .#.#. #..#. ##### ...#. ...#.
5 ##### #.... ####. ....# ....# #...# .###.
6 .###. #.... #.... ####. #...# #...# .###.
7 ##### ....# ...#. ..#.. .#... .#... .#...
8 .###. #...# #...# .###. #...# #...# .###.
9 .###. #...# #...# .#### ....# ....# .###.
- ..... ..... ..... ##### ..... ..... .....
_ ..... ..... ..... ..... ..... ..... #####
. ..... ..... ..... ..... ..... .##.. .##..
"""
FONT = {line[0]: line[2:].split() for line in _F.strip().splitlines()}


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def fmt(n) -> str:
    return f"{int(n):,}"


# --------------------------------------------------------------------------- data

QUERY = """
query($login:String!){
  user(login:$login){
    login
    name
    followers{totalCount}
    repositories(ownerAffiliations:OWNER, privacy:PUBLIC, isFork:false, first:100, orderBy:{field:PUSHED_AT,direction:DESC}){
      totalCount
      nodes{
        name description url stargazerCount
        primaryLanguage{name}
        languages(first:8, orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}
      }
    }
    pinnedItems(first:6, types:REPOSITORY){nodes{... on Repository{name}}}
    contributionsCollection{
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar{
        totalContributions
        weeks{contributionDays{date contributionCount}}
      }
    }
  }
}
"""


def fetch_real(login: str, token: str) -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "profile-generator",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        payload = json.load(r)
    if payload.get("errors") or not (payload.get("data") or {}).get("user"):
        raise SystemExit(f"GitHub API error: {payload.get('errors')}")
    u = payload["data"]["user"]
    cc = u["contributionsCollection"]
    repos = u["repositories"]["nodes"]
    langs: dict[str, int] = {}
    for r in repos:
        for e in r["languages"]["edges"]:
            langs[e["node"]["name"]] = langs.get(e["node"]["name"], 0) + e["size"]
    weeks = [
        [(d["date"], d["contributionCount"]) for d in w["contributionDays"]]
        for w in cc["contributionCalendar"]["weeks"]
    ]
    return dict(
        commits=cc["totalCommitContributions"],
        prs=cc["totalPullRequestContributions"],
        issues=cc["totalIssueContributions"],
        stars=sum(r["stargazerCount"] for r in repos),
        repos=u["repositories"]["totalCount"],
        langs=sorted(langs.items(), key=lambda kv: -kv[1]),
        weeks=weeks,
        total=cc["contributionCalendar"]["totalContributions"],
        repo_list=[
            dict(name=r["name"], desc=r["description"] or "", url=r["url"],
                 stars=r["stargazerCount"],
                 lang=(r["primaryLanguage"] or {}).get("name", ""))
            for r in repos
        ],
        pinned=[n["name"] for n in u["pinnedItems"]["nodes"] if n],
        demo=False,
    )


def fake_data() -> dict:
    rnd = random.Random(2026)
    today = dt.date.today()
    start = today - dt.timedelta(days=364)
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # back to Sunday
    weeks, d = [], start
    while d <= today:
        wk = []
        for _ in range(7):
            if d <= today:
                busy = rnd.random() < 0.55
                wk.append((d.isoformat(), rnd.choice([1, 2, 3, 5, 8, 12]) if busy else 0))
            d += dt.timedelta(days=1)
        weeks.append(wk)
    total = sum(c for w in weeks for _, c in w)
    return dict(
        commits=1878, prs=64, issues=23, stars=312, repos=24,
        langs=[("Python", 52), ("JavaScript", 24), ("HTML", 12), ("TypeScript", 7), ("CSS", 3), ("Java", 2)],
        weeks=weeks, total=total, repo_list=[], pinned=[], demo=True,
    )


def streaks(weeks) -> tuple[int, int]:
    counts = [c for w in weeks for _, c in w]
    longest = run = 0
    for c in counts:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    i = len(counts) - 1
    if i >= 0 and counts[i] == 0:  # today not committed yet: don't break the streak
        i -= 1
    cur = 0
    while i >= 0 and counts[i] > 0:
        cur += 1
        i -= 1
    return cur, longest


def pick_projects(cfg: dict, data: dict) -> list[dict]:
    by = {r["name"].lower(): r for r in data["repo_list"]}
    want = cfg.get("projects") or [{"repo": n} for n in data["pinned"]] \
        or [{"repo": r["name"]} for r in data["repo_list"][:4]]
    out = []
    for p in want[:4]:
        p = {"repo": p} if isinstance(p, str) else p
        r = by.get(p["repo"].lower(), {})
        out.append(dict(
            name=p["repo"],
            url=f"https://github.com/{cfg['username']}/{p['repo']}",
            desc=p.get("desc") or r.get("desc") or "",
            lang=r.get("lang") or p.get("lang") or "",
            stars=r.get("stars", 0),
        ))
    return out


# --------------------------------------------------------------------------- portrait

def load_avatar(cfg: dict, demo: bool):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("Pillow missing: skipping portrait")
        return None
    src = cfg.get("avatar", "")
    img = None
    if src == "auto":
        try:
            req = urllib.request.Request(
                f"https://github.com/{cfg['username']}.png?size=256",
                headers={"User-Agent": "profile-generator"})
            with urllib.request.urlopen(req, timeout=20) as r:
                img = Image.open(io.BytesIO(r.read()))
        except Exception as e:  # noqa: BLE001
            print("avatar fetch failed:", e)
    elif src and (ROOT / src).exists():
        img = Image.open(ROOT / src)
    if img is None and demo:  # synthetic silhouette for previews
        img = Image.new("L", (256, 256), 20)
        dr = ImageDraw.Draw(img)
        dr.ellipse((70, 40, 186, 176), fill=200)
        dr.ellipse((95, 90, 125, 110), fill=60)
        dr.ellipse((135, 90, 165, 110), fill=60)
        dr.pieslice((20, 170, 236, 400), 180, 360, fill=150)
    return img


def pixelate(img, n: int = 30):
    from PIL import Image, ImageOps
    img = img.convert("L")
    w, h = img.size
    s = min(w, h)
    img = img.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
    img = ImageOps.autocontrast(img.resize((n, n), Image.LANCZOS), cutoff=3)
    px = img.load()
    rows = []
    for y in range(n):
        row = []
        for x in range(n):
            v = px[x, y] / 255
            a = ((v - 0.15) / 0.85) ** 1.3 if v > 0.15 else 0
            d = math.hypot(x - n / 2 + .5, y - n / 2 + .5) / (n / 2)
            a *= 1 if d < 0.75 else max(0, 1 - (d - 0.75) / 0.25)
            row.append(a)
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- svg helpers

def css() -> str:
    return (
        f"text{{font-family:{MONO}}}"
        ".r{animation:pop .5s cubic-bezier(.2,.8,.2,1) both;transform-box:fill-box;transform-origin:center}"
        ".u{animation:rise .6s ease-out both}"
        ".b{animation:blink 1.1s steps(1) infinite}"
        "@keyframes pop{from{opacity:0;transform:scale(.2)}to{opacity:1;transform:scale(1)}}"
        "@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}"
        "@keyframes blink{50%{opacity:0}}"
        "@media (prefers-reduced-motion:reduce){.r,.u,.b{animation:none}}"
    )


def svg_open(w, h, t, title) -> str:
    glow = ""
    if t["glow"]:
        glow = ('<filter id="g" x="-20%" y="-20%" width="140%" height="140%">'
                '<feGaussianBlur stdDeviation="3" result="b"/>'
                '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img">'
            f'<title>{esc(title)}</title><defs>{glow}</defs><style>{css()}</style>'
            f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="12" fill="{t["bg"]}" stroke="{t["border"]}"/>')


def titlebar(t, name, cmd, y=34, x=30) -> str:
    return (f'<rect x="{x}" y="{y-9}" width="9" height="9" fill="{t["accent"]}"/>'
            f'<text x="{x+18}" y="{y}" font-size="13" font-weight="700" fill="{t["fg"]}">{esc(name)}</text>'
            f'<text x="{x+18+len(name)*7.9+12:.0f}" y="{y}" font-size="12" fill="{t["muted"]}">{esc(cmd)}</text>')


def ellipsize(s: str, n: int) -> str:
    return s if len(s) <= n else s[: max(1, n - 1)].rstrip() + "…"


# --------------------------------------------------------------------------- cards

def card_header(cfg, t, portrait) -> str:
    H = 300
    o = [svg_open(W, H, t, f"{cfg['name']} - {cfg['tagline']}")]
    x0 = 40
    if portrait:
        n, size, py = len(portrait), 240, 30
        cs = size / n
        for r, row in enumerate(portrait):
            cells = "".join(
                f'<rect x="{34 + c*cs:.1f}" y="{py + r*cs:.1f}" width="{cs-.8:.1f}" height="{cs-.8:.1f}" '
                f'fill="{t["accent"]}" fill-opacity="{a:.2f}"/>'
                for c, a in enumerate(row) if a >= 0.06)
            if cells:
                o.append(f'<g class="u" style="animation-delay:{r*0.035:.2f}s">{cells}</g>')
        x0 = 34 + size + 46

    text = cfg["name"].upper()
    cells_w = sum(3 if ch == " " else 5 for ch in text) + (len(text) - 1)
    cell = max(5, min(14, (W - 30 - x0) // max(cells_w, 1)))
    block = cell * 7 + 24 + 18 + 12 + 16
    y = (H - block) // 2
    name = []
    cx = x0
    for ci, ch in enumerate(text):
        if ch == " ":
            cx += 4 * cell
            continue
        rows = FONT.get(ch)
        if not rows:
            continue
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                if v == "#":
                    d = round(0.1 + ci * 0.12 + (c + r) * 0.02, 2)
                    name.append(
                        f'<rect class="r" style="animation-delay:{d}s" x="{cx + c*cell}" y="{y + r*cell}" '
                        f'width="{cell-2}" height="{cell-2}" fill="{t["accent"]}" fill-opacity="{1 - r*0.05:.2f}"/>')
        cx += 6 * cell
    gattr = ' filter="url(#g)"' if t["glow"] else ""
    o.append(f'<g{gattr}>{"".join(name)}</g>')

    ty = y + cell * 7 + 34
    size = min(15, (W - 30 - x0) / (max(len(cfg["tagline"]), 1) * 0.6))
    o.append(f'<text class="u" style="animation-delay:.9s" x="{x0}" y="{ty}" font-size="{size:.1f}" '
             f'font-weight="700" fill="{t["fg"]}">{esc(cfg["tagline"])}</text>')
    line = "  ·  ".join(s for s in (cfg.get("location"), cfg.get("status")) if s)
    o.append(f'<rect x="{x0}" y="{ty+14}" width="7" height="7" fill="{t["accent"]}"/>'
             f'<text class="u" style="animation-delay:1.05s" x="{x0+16}" y="{ty+21}" font-size="12" '
             f'fill="{t["muted"]}">{esc(line)}</text>')
    cur_x = x0 + 16 + len(line) * 7.2 + 8
    o.append(f'<rect class="b" x="{cur_x:.0f}" y="{ty+11}" width="8" height="13" fill="{t["accent"]}"/>')
    o.append("</svg>")
    return "".join(o)


def card_about(cfg, t) -> str:
    items = cfg["about"]
    rh = 36
    H = 64 + len(items) * rh + 14
    o = [svg_open(W, H, t, "about")]
    o.append(titlebar(t, "about", "git log --graph"))
    top = 64
    if len(items) > 1:
        o.append(f'<line x1="40" y1="{top}" x2="40" y2="{top+(len(items)-1)*rh}" stroke="{t["accent2"]}" stroke-width="2"/>')
    for i, it in enumerate(items):
        y = top + i * rh
        h = hashlib.sha1(it["msg"].encode()).hexdigest()[:7]
        g = [
            f'<circle cx="40" cy="{y}" r="5" fill="{t["accent"] if i == 0 else t["bg"]}" stroke="{t["accent"]}" stroke-width="2"/>',
            f'<text x="62" y="{y+4}" font-size="12" fill="{t["accent"]}">{h}</text>',
        ]
        mx = 62 + 7 * 7.2 + 12
        if i == 0:
            g.append(f'<text x="{mx:.0f}" y="{y+4}" font-size="12" font-weight="700" fill="{t["accent"]}">(HEAD -&gt; main)</text>')
            mx += 14 * 7.2 + 10
        room = int((W - 30 - 110 - mx) / 7.2)
        g.append(f'<text x="{mx:.0f}" y="{y+4}" font-size="12" fill="{t["fg"]}">{esc(ellipsize(it["msg"], room))}</text>')
        g.append(f'<text x="{W-30}" y="{y+4}" font-size="11" text-anchor="end" fill="{t["muted"]}">{esc(it.get("when", ""))}</text>')
        o.append(f'<g class="u" style="animation-delay:{0.1 + i*0.12:.2f}s">{"".join(g)}</g>')
    o.append("</svg>")
    return "".join(o)


def card_stack(cfg, t) -> str:
    items = cfg["stack"]
    cols, gap, ch = 8, 10, 46
    cw = (W - 60 - (cols - 1) * gap) / cols
    rows = math.ceil(len(items) / cols)
    H = 60 + rows * (ch + gap) + 6
    o = [svg_open(W, H, t, "stack")]
    o.append(titlebar(t, "stack", f"ls ~/stack | wc -l   {len(items)}"))
    for i, name in enumerate(items):
        x = 30 + (i % cols) * (cw + gap)
        y = 56 + (i // cols) * (ch + gap)
        fs = 12 if len(name) <= 9 else 10.5
        o.append(
            f'<g class="u" style="animation-delay:{0.05*i:.2f}s">'
            f'<rect x="{x:.1f}" y="{y}" width="{cw:.1f}" height="{ch}" rx="8" fill="{t["chip"]}" stroke="{t["border"]}"/>'
            f'<rect x="{x+8:.1f}" y="{y+8}" width="5" height="5" fill="{t["accent"]}"/>'
            f'<text x="{x+cw/2:.1f}" y="{y+ch/2+7}" font-size="{fs}" font-weight="700" text-anchor="middle" fill="{t["fg"]}">{esc(name)}</text>'
            f'</g>')
    o.append("</svg>")
    return "".join(o)


def waffle_assign(langs) -> list[tuple[str, int]]:
    """top 5 languages + other -> exactly 100 cells (largest remainder)."""
    langs = [(n, v) for n, v in langs if v > 0]
    top, rest = langs[:5], sum(v for _, v in langs[5:])
    if rest:
        top.append(("Other", rest))
    total = sum(v for _, v in top) or 1
    raw = [(n, v * 100 / total) for n, v in top]
    cells = [(n, int(p)) for n, p in raw]
    short = 100 - sum(c for _, c in cells)
    order = sorted(range(len(raw)), key=lambda i: -(raw[i][1] - int(raw[i][1])))
    for i in order[:short]:
        cells[i] = (cells[i][0], cells[i][1] + 1)
    return cells


def card_stats(data, t) -> str:
    H = 290
    o = [svg_open(W, H, t, "stats")]
    o.append(titlebar(t, "stats", "gh api graphql"))
    bars = [("commits", data["commits"]), ("PRs", data["prs"]), ("issues", data["issues"]),
            ("stars", data["stars"]), ("repos", data["repos"])]
    vmax = max(v for _, v in bars) or 1
    base, bw, bg_, rows_max = 228, 46, 28, 12
    for i, (label, v) in enumerate(bars):
        x = 40 + i * (bw + bg_)
        rows = 0 if v == 0 else max(1, round(rows_max * math.sqrt(v / vmax)))
        for r in range(rows):
            y = base - (r + 1) * 9
            op = 1 - 0.5 * (r / max(rows_max, 1))
            o.append(f'<rect class="r" style="animation-delay:{i*0.1 + r*0.035:.2f}s" x="{x}" y="{y}" width="{bw}" '
                     f'height="7" fill="{t["accent"]}" fill-opacity="{op:.2f}"/>')
        o.append(f'<text x="{x+bw/2}" y="{base-rows*9-8}" font-size="14" font-weight="700" text-anchor="middle" fill="{t["fg"]}">{fmt(v)}</text>')
        o.append(f'<text x="{x+bw/2}" y="{base+18}" font-size="11" text-anchor="middle" fill="{t["muted"]}">{label}</text>')
    o.append(f'<text x="40" y="{H-16}" font-size="10" fill="{t["muted"]}">commits / PRs / issues: last 12 months</text>')
    o.append(f'<line x1="440" y1="56" x2="440" y2="{H-24}" stroke="{t["border"]}"/>')

    o.append(f'<text x="480" y="72" font-size="12" fill="{t["muted"]}">languages</text>')
    cells = waffle_assign(data["langs"]) if data["langs"] else []
    seq = [i for i, (_, c) in enumerate(cells) for _ in range(c)]
    for k, li in enumerate(seq):
        x, y = 480 + (k % 10) * 16, 88 + (k // 10) * 16
        col = t["langs"][min(li, len(t["langs"]) - 1)]
        o.append(f'<rect class="r" style="animation-delay:{k*0.008:.2f}s" x="{x}" y="{y}" width="13" height="13" fill="{col}"/>')
    for i, (n, c) in enumerate(cells):
        y = 100 + i * 22
        col = t["langs"][min(i, len(t["langs"]) - 1)]
        o.append(f'<rect x="675" y="{y-9}" width="10" height="10" fill="{col}"/>'
                 f'<text x="693" y="{y}" font-size="12" fill="{t["fg"]}">{esc(ellipsize(n, 12))} {c}%</text>')
    o.append("</svg>")
    return "".join(o)


def card_streak(data, t) -> str:
    weeks = data["weeks"]
    cur, longest = streaks(weeks)
    H = 280
    o = [svg_open(W, H, t, "streak")]
    o.append(titlebar(t, "streak", "git log --since=1.year | wc -l"))
    for i, (num, label) in enumerate([(fmt(data["total"]), "contributions in the last year"),
                                      (f"{cur} days", "current streak"),
                                      (f"{longest} days", "longest streak")]):
        x = 30 + i * 260
        o.append(f'<text x="{x}" y="86" font-size="26" font-weight="700" fill="{t["accent"]}">{esc(num)}</text>'
                 f'<text x="{x}" y="104" font-size="11" fill="{t["muted"]}">{esc(label)}</text>')
    nz = sorted(c for w in weeks for _, c in w if c > 0)
    q = [nz[int(len(nz) * p)] for p in (0.25, 0.5, 0.75)] if nz else [1, 2, 3]

    def level(c):
        return 0 if c == 0 else 1 if c <= q[0] else 2 if c <= q[1] else 3 if c <= q[2] else 4

    pitch = min(14.0, (W - 90) / max(len(weeks), 1))
    cell = pitch - 3
    gx, gy = 58, 150
    for i, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        o.append(f'<text x="30" y="{gy + i*pitch + cell - 1:.0f}" font-size="9" fill="{t["muted"]}">{lab}</text>')
    last_m, last_x = None, -99
    for wi, wk in enumerate(weeks):
        x = gx + wi * pitch
        m = dt.date.fromisoformat(wk[0][0]).strftime("%b")
        if m != last_m and x - last_x > 34:
            o.append(f'<text x="{x:.0f}" y="{gy-8}" font-size="9" fill="{t["muted"]}">{m}</text>')
            last_x = x
        last_m = m
        rects = []
        for date, c in wk:
            dow = (dt.date.fromisoformat(date).weekday() + 1) % 7  # Sunday=0
            rects.append(f'<rect x="{x:.1f}" y="{gy + dow*pitch:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="2" fill="{t["ramp"][level(c)]}"/>')
        o.append(f'<g class="u" style="animation-delay:{wi*0.012:.3f}s">{"".join(rects)}</g>')
    ly = gy + 7 * pitch + 14
    o.append(f'<text x="{W-30-5*14-54}" y="{ly+8}" font-size="9" text-anchor="end" fill="{t["muted"]}">less</text>')
    for i, col in enumerate(t["ramp"]):
        o.append(f'<rect x="{W-30-5*14-46+i*14}" y="{ly}" width="11" height="11" rx="2" fill="{col}"/>')
    o.append(f'<text x="{W-30-4}" y="{ly+8}" font-size="9" text-anchor="end" fill="{t["muted"]}">more</text>')
    o.append("</svg>")
    return "".join(o)


def card_project(p, t) -> str:
    w, H = 410, 124
    o = [svg_open(w, H, t, p["name"])]
    o.append(f'<rect x="22" y="26" width="9" height="9" fill="{t["accent"]}"/>'
             f'<text x="40" y="35" font-size="14" font-weight="700" fill="{t["accent"]}">{esc(ellipsize(p["name"], 40))}</text>'
             f'<text x="{w-22}" y="35" font-size="10" text-anchor="end" fill="{t["muted"]}">public</text>')
    lines = textwrap.wrap(p["desc"], 52) or ["no description yet"]
    if len(lines) > 2:
        lines = [lines[0], ellipsize(" ".join(lines[1:]), 52)]
    for i, ln in enumerate(lines):
        o.append(f'<text x="22" y="{60+i*18}" font-size="11" fill="{t["fg"] if p["desc"] else t["muted"]}">{esc(ln)}</text>')
    if p["lang"]:
        o.append(f'<rect x="22" y="97" width="9" height="9" fill="{t["accent"]}"/>'
                 f'<text x="38" y="106" font-size="11" fill="{t["muted"]}">{esc(p["lang"])}</text>')
    o.append(f'<text x="{w-22}" y="106" font-size="11" text-anchor="end" fill="{t["muted"]}">★ {p["stars"]}</text>')
    o.append("</svg>")
    return "".join(o)


def card_social(label, t) -> str:
    w = int(len(label) * 7.8) + 46
    return (svg_open(w, 38, t, label)
            + f'<rect x="1" y="1" width="{w-2}" height="36" rx="8" fill="none" stroke="{t["accent"]}"/>'
            + f'<rect x="14" y="15" width="7" height="7" fill="{t["accent"]}"/>'
            + f'<text x="30" y="24" font-size="12" font-weight="700" fill="{t["fg"]}">{esc(label)}</text></svg>')


def card_footer(data, t) -> str:
    H = 92
    o = [svg_open(W, H, t, "footer")]
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    o.append(f'<text x="30" y="30" font-size="12" fill="{t["fg"]}"><tspan fill="{t["accent"]}">$</tspan> git push origin main</text>')
    o.append(f'<text x="30" y="54" font-size="11" fill="{t["muted"]}">Writing objects: 100%</text>')
    for i in range(40):
        o.append(f'<rect class="r" style="animation-delay:{0.5 + i*0.03:.2f}s" x="{190+i*12}" y="45" width="9" height="9" fill="{t["accent"]}"/>')
    note = "SAMPLE DATA (preview)" if data["demo"] else "live numbers from the GitHub API, refreshed daily"
    o.append(f'<text x="30" y="78" font-size="10" fill="{t["muted"]}">updated {now} UTC  ·  {note}</text>')
    o.append("</svg>")
    return "".join(o)


# --------------------------------------------------------------------------- build

def pic(name, alt, width="100%"):
    wattr = f' width="{width}"' if width else ""
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/dark/{name}.svg">'
            f'<img src="assets/light/{name}.svg" alt="{esc(alt)}"{wattr}></picture>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="fake numbers, no network")
    args = ap.parse_args()

    cfg = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
    if args.demo:
        data = fake_data()
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            raise SystemExit("Set GITHUB_TOKEN (or run with --demo)")
        data = fetch_real(cfg["username"], token)

    portrait = None
    if cfg.get("avatar") or args.demo:
        img = load_avatar(cfg, args.demo)
        if img is not None:
            portrait = pixelate(img)

    projects = pick_projects(cfg, data)
    socials = [(k, v) for k, v in cfg.get("socials", {}).items() if v]
    socials = [(k, ("mailto:" + v) if k == "email" and not v.startswith("mailto:") else v) for k, v in socials]

    for tname, t in THEMES.items():
        d = ROOT / "assets" / tname
        d.mkdir(parents=True, exist_ok=True)
        files = {
            "header": card_header(cfg, t, portrait),
            "about": card_about(cfg, t),
            "stack": card_stack(cfg, t),
            "stats": card_stats(data, t),
            "streak": card_streak(data, t),
            "footer": card_footer(data, t),
        }
        for i, p in enumerate(projects):
            files[f"project-{i+1}"] = card_project(p, t)
        for k, _ in socials:
            files[f"social-{k}"] = card_social(k, t)
        for n, svg in files.items():
            (d / f"{n}.svg").write_text(svg, encoding="utf-8")

    w = "48.5%"
    md = ["<!-- generated by scripts/generate.py: edit profile.json, not this file -->"]
    for n, alt in (("header", f"{cfg['name']} - {cfg['tagline']}"), ("about", "about"), ("stack", "tech stack"),
                   ("stats", "GitHub stats"), ("streak", "contribution streak")):
        md.append(f'<p align="center">\n  {pic(n, alt)}\n</p>\n')
    if projects:
        cards = "\n  ".join(f'<a href="{p["url"]}">{pic(f"project-{i+1}", p["name"], w)}</a>'
                            for i, p in enumerate(projects))
        md.append(f'<p align="center">\n  {cards}\n</p>\n')
    if socials:
        links = "\n  ".join(f'<a href="{esc(v)}">{pic("social-" + k, k, None)}</a>' for k, v in socials)
        md.append(f'<p align="center">\n  {links}\n</p>\n')
    md.append(f'<p align="center">\n  {pic("footer", "footer")}\n</p>\n')
    (ROOT / "README.md").write_text("\n".join(md), encoding="utf-8")
    print(f"done: {len(projects)} projects, {len(socials)} socials, demo={data['demo']}")


if __name__ == "__main__":
    main()

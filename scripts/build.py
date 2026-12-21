#!/usr/bin/env python3
"""HackerDLJ profile renderer.

Writes animated, GitHub-dark SVG cards into an output folder. Runs on a
schedule in GitHub Actions; with GITHUB_TOKEN set it pulls live data from
the GraphQL API, otherwise it falls back to the snapshot below.

    python scripts/build.py dist
"""
import base64, datetime as dt, hashlib, io, json, math, os, random, sys, urllib.request
from zoneinfo import ZoneInfo

# ─────────────────────────── config ───────────────────────────
LOGIN = "HackerDLJ"
NAME = "LUKE JEBASUNDAR D"
ROLE = "Developer"
LINE2 = "2nd year · Francis Xavier Engineering College"
AVATAR = "https://avatars.githubusercontent.com/u/205523419?v=4&s=128"
ABOUT = None  # built from live data below
LINKS = [("GitHub", "github", "https://github.com/HackerDLJ"), ("X", "x", "https://x.com/lukejebasundar"),
         ("LinkedIn", "in", "https://linkedin.com/in/lukejebasundar")]
RAW = f"https://raw.githubusercontent.com/{LOGIN}/{LOGIN}/output"

OUT = sys.argv[1] if len(sys.argv) > 1 else "dist"
NOW = dt.datetime.now(ZoneInfo("Asia/Kolkata"))
TODAY = NOW.date()
os.makedirs(OUT, exist_ok=True)

# ─────────────────────────── palette ───────────────────────────
BG, CARD, BORDER = "#0a0f0c", "#0b130e", "#1b2a20"
EMPTY, G1, G2, G3, G4 = "#14201a", "#0e4429", "#006d32", "#26a641", "#39d353"
LV = [EMPTY, G1, G2, G3, G4]
TEXT, MUTED, AMBER = "#e6edf3", "#7d8590", "#e3b341"
MONO = "ui-monospace,'JetBrains Mono',SFMono-Regular,Menlo,Consolas,monospace"


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def h01(*p):
    return int(hashlib.sha1("|".join(map(str, p)).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def sha(s):
    return hashlib.sha1(s.encode()).hexdigest()[:7]


HOLD = 8  # seconds a finished card rests before it dissolves and rebuilds
EASE = "0 0 1 1;.16 1 .3 1;0 0 1 1;.7 0 .84 0;0 0 1 1"  # hold · ease-out in · hold · ease-in out · hold


DISSOLVE = .45  # dissolve runs at about twice the speed of the build


def cycle(T):
    return T + HOLD + DISSOLVE * T + .6


def keys(b, d, T):
    """Six keyTimes: element builds at b, rests, then dissolves at the same
    offset in the out-phase, so cards come apart in the order they were built."""
    C = cycle(T)
    b = min(b, T - d)
    k = [0, b / C, (b + d) / C, (T + HOLD + DISSOLVE * b) / C, (T + HOLD + DISSOLVE * b + min(d, .3)) / C, 1]
    return ";".join(f"{x:.4f}" for x in k), C


def circ(on, C, ramp=.06):
    """opacity animation that is 1 inside the given (start, end) intervals of a
    C-second loop; intervals may wrap past C."""
    segs = []
    for a, b in on:
        a, b = a % C, b % C
        segs += [(a, b)] if a < b else [(a, C), (0, b)]
    segs.sort()
    pts = [(0.0, 1 if segs and segs[0][0] <= 0 else 0)]
    for a, b in segs:
        if a > 0:
            pts += [(a, 0), (min(a + ramp, b), 1)]
        if b < C:
            pts += [(b, 1), (min(b + ramp, C), 0)]
    pts.append((C, pts[-1][1]))
    clean = []
    for t, v in pts:
        t = max(t, clean[-1][0] if clean else 0)
        clean.append((t, v))
    kt = ";".join(f"{t / C:.4f}" for t, _ in clean)
    vals = ";".join(str(v) for _, v in clean)
    return f'<animate attributeName="opacity" values="{vals}" keyTimes="{kt}" dur="{C}s" repeatCount="indefinite"/>'


def window(t0, t1, T, extra=""):
    C = cycle(T)
    k = [0, t0 / C, (t0 + .06) / C, t1 / C, (t1 + .06) / C, 1]
    return (f'<animate attributeName="opacity" values="0;0;1;1;0;0" keyTimes="{";".join(f"{x:.4f}" for x in k)}" '
            f'dur="{C}s" repeatCount="indefinite"/>{extra}')


def reveal(b, T, d=.5, rise=6):
    """Eased fade + slide-up in, mirrored dissolve out, forever.
    Static renderers ignore SMIL and show the finished frame."""
    kt, C = keys(b, d, T)
    out = (f'<animate attributeName="opacity" values="0;0;1;1;0;0" keyTimes="{kt}" calcMode="spline" keySplines="{EASE}" '
           f'dur="{C}s" repeatCount="indefinite"/>')
    if rise:
        out += (f'<animateTransform attributeName="transform" type="translate" values="0 {rise};0 {rise};0 0;0 0;0 {-rise};0 {-rise}" '
                f'keyTimes="{kt}" calcMode="spline" keySplines="{EASE}" dur="{C}s" repeatCount="indefinite"/>')
    return out


def svg(w, h, body, label):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{esc(label)}">'
            f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="12" fill="{CARD}" stroke="{BORDER}"/>{body}</svg>')


def heading(title, sub, x=28, y=42):
    icon = "".join(f'<rect x="{x + c * 6}" y="{y - 14 + r * 6}" width="5" height="5" fill="{[G4, G3, G2][(r + c) % 3]}"/>'
                   for r in range(2) for c in range(3))
    return (icon + f'<text x="{x + 26}" y="{y - 3}" font-family="{MONO}" font-size="19" font-weight="700" fill="{TEXT}">{esc(title)}'
            f'<tspan dx="10" font-size="14" font-weight="400" fill="{MUTED}">{esc(sub)}</tspan></text>')


# ─────────────────────────── data ───────────────────────────
Q = """query($l:String!){user(login:$l){name bio location company followers{totalCount}
 pinnedItems(first:6,types:REPOSITORY){nodes{...on Repository{name description url stargazerCount forkCount primaryLanguage{name color}}}}
 repositories(ownerAffiliations:OWNER,isFork:false,first:100,orderBy:{field:PUSHED_AT,direction:DESC}){totalCount
  nodes{name description pushedAt stargazerCount isPrivate languages(first:8,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}}}
 contributionsCollection{totalCommitContributions totalPullRequestContributions totalIssueContributions restrictedContributionsCount
  contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"""


def fetch():
    tok = os.environ.get("GITHUB_TOKEN")
    if not tok:
        return None
    try:
        req = urllib.request.Request("https://api.github.com/graphql",
                                     data=json.dumps({"query": Q, "variables": {"l": LOGIN}}).encode(),
                                     headers={"Authorization": f"bearer {tok}", "User-Agent": "hackerdlj-profile"})
        u = json.load(urllib.request.urlopen(req, timeout=30))["data"]["user"]
    except Exception as e:
        print("live data unavailable, using snapshot:", e)
        return None
    cc = u["contributionsCollection"]
    repos = [r for r in u["repositories"]["nodes"] if not r["isPrivate"]]
    langs = {}
    for r in repos:
        for e in r["languages"]["edges"]:
            langs[e["node"]["name"]] = langs.get(e["node"]["name"], 0) + e["size"]
    days = [(d["date"], d["contributionCount"]) for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    return dict(
        bio=u["bio"] or "", location=u["location"] or "Anonymous", company=(u["company"] or "").lstrip("@"),
        days=days, total=cc["contributionCalendar"]["totalContributions"],
        commits=cc["totalCommitContributions"] + cc["restrictedContributionsCount"],
        prs=cc["totalPullRequestContributions"], issues=cc["totalIssueContributions"],
        stars=sum(r["stargazerCount"] for r in repos), repos=u["repositories"]["totalCount"],
        langs=langs,
        pinned=[dict(name=p["name"], desc=p["description"] or "", stars=p["stargazerCount"],
                     lang=(p["primaryLanguage"] or {}).get("name", ""), color=(p["primaryLanguage"] or {}).get("color") or MUTED)
                for p in u["pinnedItems"]["nodes"]],
        procs=[dict(name=r["name"], desc=r["description"] or "", pushed=r["pushedAt"][:10]) for r in repos[:6]],
    )


def snapshot():
    """Last known public numbers, used when the API isn't reachable."""
    rnd = random.Random(1435)
    start = TODAY - dt.timedelta(days=364)
    must_on = {dt.date(2026, 11, 30) + dt.timedelta(i) for i in range(5)} | {dt.date(2026, 12, 19), dt.date(2026, 12, 20)}
    must_off = {dt.date(2026, 11, 29), dt.date(2026, 12, 5), dt.date(2026, 12, 18), TODAY}
    days, run = [], 0
    for i in range(365):
        d = start + dt.timedelta(i)
        on = d in must_on or (d not in must_off and run < 3 and rnd.random() < .36)
        run = run + 1 if on else 0
        days.append([d, rnd.choice([1, 1, 2, 3, 4, 6, 9, 14]) if on else 0])
    s = sum(c for _, c in days)
    for x in days:
        x[1] = max(1, round(x[1] * 1435 / s)) if x[1] else 0
    days[[i for i, x in enumerate(days) if x[1]][-1]][1] += 1435 - sum(c for _, c in days)
    return dict(
        bio="May the Father of Understanding Guide Us ❤", location="Anonymous", company="DLJ Productions",
        days=[(d.isoformat(), c) for d, c in days], total=1435, commits=800, prs=32, issues=3, stars=88, repos=29,
        langs={"Python": 65, "TypeScript": 19, "JavaScript": 8, "Jupyter Notebook": 6, "HTML": 2},
        pinned=[
            dict(name="100-Hacking-Tools", desc="100 Hacking tools that is Legal to use", stars=44, lang="", color=MUTED),
            dict(name="100-AI-Tools-You-Can-t-Ignore", desc="100 AI Tools You Can't Ignore", stars=0, lang="", color=MUTED),
            dict(name="LULER", desc="LULER · Lunar Landing Site Navigator: 3D lunar landing-site planner on NASA data (Team JATABELS)", stars=2, lang="JavaScript", color="#f1e05a"),
            dict(name="Lonely-christmas", desc="Lonely Christmas by DLJ · live Python pixel-art scene in the browser", stars=0, lang="HTML", color="#e34c26"),
        ],
        procs=[dict(name="HackerDLJ", desc="this profile, rebuilt by Actions", pushed=TODAY.isoformat()),
               dict(name="Lonely-christmas", desc="live Python pixel-art scene", pushed="2026-12-14"),
               dict(name="LULER", desc="lunar landing-site planner", pushed="2026-12-05"),
               dict(name="100-AI-Tools-You-Can-t-Ignore", desc="curated AI tool list", pushed="2026-11-20"),
               dict(name="100-Hacking-Tools", desc="legal security tooling list", pushed="2026-10-02")],
    )


D = fetch() or snapshot()
DAYS = [(dt.date.fromisoformat(d), c) for d, c in D["days"]]


def streaks():
    best, best_rng, run, start = 0, None, 0, None
    for d, c in DAYS:
        if c:
            run, start = run + 1, start if run else d
            if run > best:
                best, best_rng = run, (start, d)
        else:
            run = 0
    i = len(DAYS) - 1
    if DAYS[i][1] == 0:
        i -= 1
    end, cur = (DAYS[i][0] if i >= 0 else None), 0
    while i >= 0 and DAYS[i][1]:
        cur, i = cur + 1, i - 1
    return cur, ((DAYS[i + 1][0], end) if cur else None), best, best_rng


CUR, CUR_RNG, LONG, LONG_RNG = streaks()
_top = [n for n, _ in sorted(D["langs"].items(), key=lambda x: -x[1])[:3]]
ABOUT = [(0, "HEAD -> main", D["bio"] or "Hello, world", "now"),
         (0, "", "Writing " + ", ".join(_top), str(TODAY.year)),
         (0, "", f"Working at {D['company'] or 'DLJ Productions'}", "work"),
         (0, "", "{total} contributions in the last year", "last 12 months")]
TOTAL = f'{D["total"]:,}'


def fmt(d, year=True):
    return d.strftime("%b ") + str(d.day) + (d.strftime(", %Y") if year else "")


def level(c, mx):
    if not c:
        return 0
    return 1 + min(3, int(4 * c / (mx + 1)))


MX = sorted(c for _, c in DAYS)[int(len(DAYS) * .97)] or 1


# ─────────────────────────── 5×7 font ───────────────────────────
FONT = {
    "L": "10000 10000 10000 10000 10000 10000 11111", "U": "10001 10001 10001 10001 10001 10001 01110",
    "K": "10001 10010 10100 11000 10100 10010 10001", "E": "11110 10000 10000 11100 10000 10000 11110",
    "J": "00111 00010 00010 00010 00010 10010 01100", "B": "11110 10001 10001 11110 10001 10001 11110",
    "A": "01110 10001 10001 11111 10001 10001 10001", "S": "01111 10000 10000 01110 00001 00001 11110",
    "N": "10001 11001 10101 10011 10001 10001 10001", "D": "11100 10010 10001 10001 10001 10010 11100",
    "R": "11110 10001 10001 11110 10100 10010 10001", "H": "10001 10001 10001 11111 10001 10001 10001",
    "C": "01111 10000 10000 10000 10000 10000 01111", " ": "00000 00000 00000 00000 00000 00000 00000",
}


# ─────────────────────────── hero ───────────────────────────
def avatar_grid(n=28):
    try:
        from PIL import Image
        raw = urllib.request.urlopen(urllib.request.Request(AVATAR, headers={"User-Agent": "x"}), timeout=20).read()
        im = Image.open(io.BytesIO(raw)).convert("L").resize((n, n), Image.LANCZOS)
        px = list(im.tobytes())
        lv = lambda v: 4 if v > 170 else 3 if v > 110 else 2 if v > 60 else 1 if v > 22 else 0
        return [[lv(px[r * n + c]) for c in range(n)] for r in range(n)]
    except Exception as e:  # fallback: a pixel "DLJ" ring
        print("avatar fallback:", e)
        g = []
        for r in range(n):
            row = []
            for c in range(n):
                d = math.hypot(r - n / 2 + .5, c - n / 2 + .5)
                row.append(4 if 9 < d < 12 else 0)
            g.append(row)
        return g


def hero():
    W, H, T = 1000, 326, 4.2
    o = []
    # pixel avatar: commits rain down column by column, then a scan line loops
    n, cs = 28, 10
    ax, ay = 30, 22
    grid = avatar_grid(n)
    mid = (n - 1) / 2
    maxd = math.hypot(mid, mid)
    dims = ["#0f1a13", "#111d15", "#0e1712"]
    for r in range(n):
        for c in range(n):
            dist = math.hypot(r - mid, c - mid) / maxd
            b = .2 + dist * 1.3
            kt, C = keys(b, .25, T)
            # backing grid dims a little as the wave passes, like a screen refreshing
            o.append(f'<rect x="{ax + c * cs}" y="{ay + r * cs}" width="{cs - 1.6}" height="{cs - 1.6}" rx="1.6" fill="{dims[int(h01("d", r, c) * 3)]}">'
                     f'<animate attributeName="opacity" values=".45;.45;1;1;.45;.45" keyTimes="{kt}" dur="{C}s" repeatCount="indefinite"/></rect>')
    for r in range(n):
        for c in range(n):
            lv = grid[r][c]
            if lv < 1:
                continue
            dist = math.hypot(r - mid, c - mid) / maxd
            b = .25 + dist * 1.3 + h01(r, c) * .22  # ragged wavefront
            kt, C = keys(b, .35, T)
            col = LV[lv]
            tw = ""
            if lv == 4 and h01("tw", r, c) > .86:  # a few pixels breathe while it rests
                tw = (f'<animate attributeName="fill" values="{G4};{G3};{G4}" dur="{2.5 + h01("td", r, c) * 3:.2f}s" '
                      f'begin="{h01("tb", r, c) * 3:.2f}s" repeatCount="indefinite"/>')
            o.append(f'<rect x="{ax + c * cs}" y="{ay + r * cs}" width="{cs - 1.6}" height="{cs - 1.6}" rx="1.6" fill="{col}">'
                     f'<animate attributeName="opacity" values="0;0;1;1;0;0" keyTimes="{kt}" calcMode="spline" keySplines="{EASE}" dur="{C}s" repeatCount="indefinite"/>'
                     f'{tw}</rect>')
    # right column
    x0 = 342
    o.append(f'<text x="{x0}" y="60" font-family="{MONO}" font-size="14" fill="{MUTED}">~/hackerdlj <tspan fill="{G4}">$</tspan> whoami{reveal(.25, T, .4, 0)}</text>')
    # name in dot matrix, letters land one by one
    cw = 6.35
    gx, gy = x0, 80
    C = cycle(T)
    O = T + HOLD  # the moment the hero starts coming apart
    widths = [4 if ch == ' ' else 6 for ch in NAME]
    offs = [sum(widths[:k]) for k in range(len(NAME))]
    for i in range(len(NAME)):
        for r in range(7):
            for c in range(widths[i]):
                o.append(f'<circle cx="{gx + (offs[i] + c) * cw + 2.2:.1f}" cy="{gy + r * cw + 2.2:.1f}" r="2.05" fill="#13201a"/>')
    for i, ch in enumerate(NAME):
        rows = FONT.get(ch, FONT[" "]).split()
        te = O + i * .12            # erased, left to right
        tn = te + .45               # noise rolls in behind the eraser (wraps into the next loop)
        tl = 1.05 + i * .13         # locks in, left to right
        frames = []
        for f in range(3):
            cells = "".join(f'<circle cx="{gx + (offs[i] + c) * cw + 2.2:.1f}" cy="{gy + r * cw + 2.2:.1f}" r="2.1" fill="{LV[1 + int(h01("c", i, r, c, f) * 4)]}"/>'
                            for r in range(7) for c in range(widths[i]) if h01("n", i, r, c, f) > .42)
            vals = ";".join("1" if k == f else "0" for k in range(3))
            frames.append(f'<g>{cells}<animate attributeName="opacity" values="{vals}" calcMode="discrete" dur=".24s" repeatCount="indefinite"/></g>')
        o.append(f'<g>{"".join(frames)}{circ([(tn, tl)], C)}</g>')
        lit = "".join(f'<circle cx="{gx + (offs[i] + c) * cw + 2.2:.1f}" cy="{gy + r * cw + 2.2:.1f}" r="2.15" fill="{[G3, G4, G4][int(h01(i, r, c) * 3)]}"/>'
                      for r, bits in enumerate(rows) for c, bit in enumerate(bits) if bit == "1")
        o.append(f'<g>{lit}{circ([(tl, te)], C)}</g>')
    lx = gx + sum(4 if ch == ' ' else 6 for ch in NAME) * cw - 46
    o.append('<g>' + f'<text x="{lx - 70}" y="143" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}">Less</text>'
             + "".join(f'<rect x="{lx - 64 + k * 13}" y="134" width="10" height="10" rx="2" fill="{LV[k]}"/>' for k in range(5))
             + f'<text x="{lx + 2}" y="143" font-family="{MONO}" font-size="11" fill="{MUTED}">More</text>' + reveal(2.6, T, .5, 0) + '</g>')
    o.append(f'<text x="{x0}" y="194" font-family="{MONO}" font-size="28" font-weight="700" fill="{TEXT}">{esc(ROLE)}{reveal(1.9, T)}</text>')
    pin = (f'<path d="M{x0 + 6} 232c-4-5-6-8-6-11a6 6 0 0 1 12 0c0 3-2 6-6 11z" fill="none" stroke="{G4}" stroke-width="1.6"/>'
           f'<circle cx="{x0 + 6}" cy="221" r="2" fill="{G4}"/>')
    o.append(f'<g>{pin}<text x="{x0 + 20}" y="228" font-family="{MONO}" font-size="16" fill="{MUTED}">{esc(D["location"])}</text>{reveal(2.2, T)}</g>')
    o.append(f'<text x="{x0}" y="262" font-family="{MONO}" font-size="15" fill="{G3}">@{LOGIN.lower()}{reveal(2.4, T)}</text>')
    return svg(W, H, "".join(o), f"{NAME} · {ROLE}")


# ─────────────────────────── about: git log --graph ───────────────────────────
def about():
    rows = ABOUT
    W, rh, top = 1000, 42, 132
    H = top + len(rows) * rh + 24
    CMD = "$ git log --graph --oneline --decorate"
    R0 = .4 + len(CMD) * .028 + .25  # rows start after the command is typed
    T = R0 + len(rows) * .38 + .7
    lane = lambda k: 56 + k * 26
    o = [f'<g>{heading("About", "git log --graph")}{reveal(.05, 1.5 + len(rows) * .38 + .7 + .4 + 45 * .028, .4, 0)}</g>',
         f'<rect x="24" y="64" width="{W - 48}" height="{H - 84}" rx="8" fill="#08100b" stroke="{BORDER}"/>',
         f'<text x="44" y="94" font-family="{MONO}" font-size="14" fill="{MUTED}" xml:space="preserve">'
         + "".join(f'<tspan>{esc(ch)}{reveal(.4 + j * .028, T, .04, 0)}</tspan>' for j, ch in enumerate(CMD)) + '</text>']
    ys = [top + i * rh for i in range(len(rows))]
    side = [i for i, r in enumerate(rows) if r[0] == 1]
    # edges
    edges = [(lane(0), ys[0], lane(0), ys[-1], G3)]
    if side:
        a, b = side[0], side[-1]
        merge_into = max(i for i in range(a) if rows[i][0] == 0) if any(rows[i][0] == 0 for i in range(a)) else 0
        fork_from = min(i for i in range(b + 1, len(rows)) if rows[i][0] == 0)
        edges.append((lane(1), ys[a], lane(1), ys[b], AMBER))
        edges.append(("c", ys[merge_into], ys[a], lane(0), lane(1)))
        edges.append(("c", ys[fork_from], ys[b], lane(0), lane(1)))
    for e in edges:
        if e[0] == "c":
            _, y0, y1, x0, x1 = e
            d = f"M{x0},{y0} C{x0},{(y0 + y1) / 2} {x1},{(y0 + y1) / 2} {x1},{y1}"
            L = abs(y1 - y0) + 30
            o.append(f'<path d="{d}" fill="none" stroke="{AMBER}" stroke-width="3" stroke-dasharray="{L}" stroke-dashoffset="0">'
                     f'<animate attributeName="stroke-dashoffset" values="{L};{L};0;0;{L};{L}" keyTimes="{keys(R0 + .2, .9, T)[0]}" calcMode="spline" keySplines="{EASE}" dur="{cycle(T)}s" repeatCount="indefinite"/></path>')
        else:
            x0, y0, x1, y1, col = e
            L = y1 - y0
            o.append(f'<line x1="{x0}" y1="{y0}" x2="{x1}" y2="{y1}" stroke="{col}" stroke-width="3" stroke-dasharray="{L}" stroke-dashoffset="0">'
                     f'<animate attributeName="stroke-dashoffset" values="{L};{L};0;0;{L};{L}" keyTimes="{keys(R0, len(rows) * .38, T)[0]}" calcMode="spline" keySplines="{EASE}" dur="{cycle(T)}s" repeatCount="indefinite"/></line>')
    for i, (ln, refs, msg, note) in enumerate(rows):
        msg = msg.format(total=TOTAL)
        y, x, b = ys[i], lane(ln), R0 + i * .38
        col = G4 if ln == 0 else AMBER
        o.append(f'<g>{reveal(b, T)}<rect x="{x - 7}" y="{y - 7}" width="14" height="14" rx="2" fill="{col}"/>'
                 f'<text x="{lane(1) + 26}" y="{y + 5}" font-family="{MONO}" font-size="15" fill="{TEXT}">'
                 f'<tspan fill="{G3}">{sha(msg)}</tspan> '
                 + (f'<tspan fill="{col}" font-weight="700">({esc(refs)})</tspan> ' if refs else "")
                 + f'{esc(msg)}</text>'
                 f'<text x="{W - 44}" y="{y + 5}" text-anchor="end" font-family="{MONO}" font-size="13" fill="{MUTED}">{esc(note)}</text></g>')
    return svg(W, H, "".join(o), "About: git log")


# ─────────────────────────── stats + languages ───────────────────────────
def stats():
    W, H, T = 490, 340, 3.2
    items = [("Commits", D["commits"]), ("PRs", D["prs"]), ("Issues", D["issues"]), ("Stars", D["stars"]), ("Repos", D["repos"])]
    mx = max(v for _, v in items) or 1
    base, cs = 268, 17
    o = [heading("Stats", "last 12 months")]
    o.append("".join(f'<rect x="{20 + k * 7}" y="{base + 6}" width="4" height="3" fill="{G1}"/>' for k in range(64)))
    for i, (lab, v) in enumerate(items):
        n = max(1, round(math.log10(v + 1) / math.log10(mx + 1) * 10)) if v else 0
        cx = 48 + i * 90
        for r in range(n):
            col = LV[min(4, 1 + r * 4 // 10)]
            b = .3 + i * .18 + r * .05
            for c in range(3):
                o.append(f'<rect x="{cx + c * cs}" y="{base - (r + 1) * cs}" width="{cs - 3}" height="{cs - 3}" rx="2" fill="{col}">{reveal(b, T, .45, 4)}</rect>')
        o.append(f'<text x="{cx + 24}" y="{base - n * cs - 12}" text-anchor="middle" font-family="{MONO}" font-size="20" font-weight="700" fill="{TEXT}">{v:,}{reveal(.3 + i * .18 + n * .05, T)}</text>'
                 f'<text x="{cx + 24}" y="{base + 32}" text-anchor="middle" font-family="{MONO}" font-size="14" fill="{MUTED}">{lab}</text>')
    o.append(f'<text x="{W / 2}" y="{H - 16}" text-anchor="middle" font-family="{MONO}" font-size="11" fill="{MUTED}">log scale</text>')
    return svg(W, H, "".join(o), "Stats")


def languages():
    W, H, T = 490, 340, 3.0
    tot = sum(D["langs"].values()) or 1
    top = sorted(D["langs"].items(), key=lambda x: -x[1])[:5]
    pct = [max(1, round(v * 100 / tot)) for _, v in top]
    cols = [G4, G3, G2, G1, "#9aa7a0"]
    cells = []
    for k, p in enumerate(pct):
        cells += [k] * p
    cells = (cells + [None] * 100)[:100]
    o = [heading("Languages", "by repository")]
    cs, x0, y0 = 22, 28, 70
    for idx in range(100):
        r, c = divmod(idx, 10)
        k = cells[idx]
        fill = cols[k] if k is not None else EMPTY
        o.append(f'<rect x="{x0 + c * cs}" y="{y0 + r * cs}" width="{cs - 4}" height="{cs - 4}" rx="2" fill="{fill}">{reveal(.2 + idx * .018, T, .45, 4)}</rect>')
    for k, ((name, _), p) in enumerate(zip(top, pct)):
        y = 90 + k * 34
        short = name if len(name) <= 13 else name[:11] + "."
        o.append(f'<g>{reveal(.4 + k * .15, T)}<rect x="270" y="{y - 12}" width="14" height="14" rx="2" fill="{cols[k]}"/>'
                 f'<text x="294" y="{y}" font-family="{MONO}" font-size="15" fill="{TEXT}">{esc(short)}</text>'
                 f'<text x="{W - 28}" y="{y}" text-anchor="end" font-family="{MONO}" font-size="15" font-weight="700" fill="{TEXT}">{p}%</text></g>')
    o.append(f'<text x="28" y="{H - 16}" font-family="{MONO}" font-size="11" fill="{MUTED}">1 square = 1%</text>')
    return svg(W, H, "".join(o), "Languages")


# ─────────────────────────── contributions ───────────────────────────
def contributions():
    W, H, T = 1000, 300, 3.5
    first = DAYS[0][0]
    off = (first.weekday() + 1) % 7  # GitHub weeks start on Sunday
    cells = [(divmod(i + off, 7), d, c) for i, (d, c) in enumerate(DAYS)]
    nweeks = cells[-1][0][0] + 1
    cs, x0, y0 = 13, 72, 92
    o = [heading("Contributions", "last 12 months")]
    seen = set()
    for (wk, wd), d, c in cells:
        if d.day <= 7 and wd == 0 and d.month not in seen:
            seen.add(d.month)
            o.append(f'<text x="{x0 + wk * cs}" y="{y0 - 10}" font-family="{MONO}" font-size="11" fill="{MUTED}">{d:%b}</text>')
    for r, lab in [(1, "Mon"), (3, "Wed"), (5, "Fri")]:
        o.append(f'<text x="{x0 - 8}" y="{y0 + r * cs + 9}" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}">{lab}</text>')
    lr = set()
    if LONG_RNG:
        lr = {LONG_RNG[0] + dt.timedelta(i) for i in range((LONG_RNG[1] - LONG_RNG[0]).days + 1)}
    for (wk, wd), d, c in cells:
        x, y = x0 + wk * cs, y0 + wd * cs
        lv = level(c, MX)
        b = .2 + (wk + wd) * .035
        o.append(f'<rect x="{x}" y="{y}" width="{cs - 3}" height="{cs - 3}" rx="2" fill="{LV[lv]}">{reveal(b, T, .5, 3)}<title>{d}: {c}</title></rect>')
        if d in lr:
            o.append(f'<rect x="{x - 1.5}" y="{y - 1.5}" width="{cs}" height="{cs}" rx="3" fill="none" stroke="{G4}" stroke-width="1.5"/>')
    gw = nweeks * cs
    by = y0 + 7 * cs + 22
    o.append(f'<rect x="{x0}" y="{by - 9}" width="10" height="10" rx="2" fill="none" stroke="{G4}" stroke-width="1.5"/>'
             f'<text x="{x0 + 16}" y="{by}" font-family="{MONO}" font-size="11" fill="{MUTED}">longest streak</text>'
             
             f'<text x="{x0 + gw - 102}" y="{by}" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}">Less</text>'
             + "".join(f'<rect x="{x0 + gw - 96 + k * 14}" y="{by - 9}" width="10" height="10" rx="2" fill="{LV[k]}"/>' for k in range(5))
             + f'<text x="{x0 + gw - 22}" y="{by}" font-family="{MONO}" font-size="11" fill="{MUTED}">More</text>'
             f'<text x="{x0}" y="{by + 32}" font-family="{MONO}" font-size="14" fill="{TEXT}">{TOTAL} contributions in the last year</text>')
    px = x0 + gw + 28
    o.append("".join(f'<rect x="{px - 14}" y="{70 + k * 9}" width="3" height="5" fill="{G1}"/>' for k in range(22)))
    blocks = [("Total contributions", TOTAL, f"{fmt(DAYS[0][0])} – Present", TEXT),
              ("Current streak", f"{CUR} day{'s' * (CUR != 1)}", f"{fmt(CUR_RNG[0], False)} – {fmt(CUR_RNG[1])}" if CUR_RNG else "start one today", TEXT),
              ("Longest streak", f"{LONG} day{'s' * (LONG != 1)}", f"{fmt(LONG_RNG[0], False)} – {fmt(LONG_RNG[1])}" if LONG_RNG else "", G4)]
    for k, (lab, big, sub, col) in enumerate(blocks):
        y = 82 + k * 70
        o.append(f'<g>{reveal(.6 + k * .25, T)}<text x="{px}" y="{y}" font-family="{MONO}" font-size="12" fill="{MUTED}">{lab}</text>'
                 f'<text x="{px}" y="{y + 28}" font-family="{MONO}" font-size="26" font-weight="700" fill="{col}">{esc(big)}</text>'
                 f'<text x="{px}" y="{y + 46}" font-family="{MONO}" font-size="11" fill="{MUTED}">{esc(sub)}</text></g>')
    return svg(W, H, "".join(o), "Contributions")


# ─────────────────────────── ps aux ───────────────────────────
def processes():
    procs = D["procs"][:6]
    W, rh, top = 1000, 32, 104
    H = top + len(procs) * rh + 34
    T = 2.5
    o = [heading("Processes", "ps aux --sort=-%cpu | grep dlj")]
    hx = [44, 120, 210, 380, 450, 530]
    for x, lab in zip(hx, ["PID", "USER", "%CPU", "STAT", "TIME", "COMMAND"]):
        o.append(f'<text x="{x}" y="{top - 22}" font-family="{MONO}" font-size="12" font-weight="700" fill="{G4}">{lab}</text>')
    o.append(f'<rect x="28" y="{top - 14}" width="{W - 56}" height="1" fill="{BORDER}"/>')
    for i, p in enumerate(procs):
        age = (TODAY - dt.date.fromisoformat(p["pushed"])).days
        cpu = max(3, round(99 * math.exp(-age / 25)))
        stat = "R+" if age <= 3 else "S" if age <= 30 else "I"
        y = top + i * rh + 8
        pid = 1000 + int(h01(p["name"]) * 8999)
        o.append(f'<g>{reveal(.3 + i * .2, T)}')
        o.append(f'<text x="{hx[0]}" y="{y}" font-family="{MONO}" font-size="13" fill="{MUTED}">{pid}</text>'
                 f'<text x="{hx[1]}" y="{y}" font-family="{MONO}" font-size="13" fill="{TEXT}">dlj</text>')
        lit = max(1, round(cpu / 10))
        for k in range(10):
            fill = LV[min(4, 1 + k * 4 // 10)] if k < lit else EMPTY
            anim = (f'<animate attributeName="opacity" values="1;.35;1" dur="{.6 + h01(i, k) * 1.4:.2f}s" repeatCount="indefinite"/>'
                    if k == lit - 1 and stat.startswith("R") else "")
            o.append(f'<rect x="{hx[2] + k * 11}" y="{y - 10}" width="9" height="11" rx="1" fill="{fill}">{anim}</rect>')
        o.append(f'<text x="{hx[2] + 116}" y="{y}" font-family="{MONO}" font-size="12" fill="{MUTED}">{cpu}</text>'
                 f'<text x="{hx[3]}" y="{y}" font-family="{MONO}" font-size="13" fill="{G4 if stat.startswith("R") else AMBER if stat == "S" else MUTED}">{stat}</text>'
                 f'<text x="{hx[4]}" y="{y}" font-family="{MONO}" font-size="13" fill="{MUTED}">{age}d</text>'
                 f'<text x="{hx[5]}" y="{y}" font-family="{MONO}" font-size="13" fill="{TEXT}">{esc(p["name"][:28])}'
                 f'<tspan fill="{MUTED}"> # {esc(p["desc"][:max(0, 44 - len(p["name"][:28]))])}</tspan></text></g>')
    o.append(f'<text x="{hx[0]}" y="{top + len(procs) * rh + 8}" font-family="{MONO}" font-size="13" fill="{G4}">$</text><rect x="{hx[0] + 14}" y="{top + len(procs) * rh - 4}" width="8" height="14" fill="{G4}"><animate attributeName="opacity" values="1;0;1" dur="1s" repeatCount="indefinite"/></rect>')
    return svg(W, H, "".join(o), "Processes")


# ─────────────────────────── project card ───────────────────────────
def wrap(s, n, lines=2):
    words, out, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1][:n - 3] + "..."
    return out


PT = 3.2  # shared timeline for the project header + cards, so the stagger lines up


def projects_head():
    W, H = 1000, 64
    o = [heading("Projects", "click a card to open it", y=40)]
    for k in range(22):
        sz = 4 + k * .35
        x = W - 30 - (21 - k) * 13 - sz
        o.append(f'<rect x="{x:.1f}" y="{32 - sz / 2:.1f}" width="{sz:.1f}" height="{sz:.1f}" rx="1" fill="{LV[min(4, 1 + k // 5)]}">{reveal(.2 + k * .06, PT, .3, 0)}</rect>')
    return svg(W, H, "".join(o), "Projects")


def project(p, idx=0):
    W, H, T = 490, 170, PT
    b0 = .35 + idx * .38
    name = p["name"] if len(p["name"]) <= 30 else p["name"][:28] + "…"
    o = [f'<g>{reveal(b0, T, .45, 0)}<path d="M30 26h12a3 3 0 0 1 3 3v20l-4-3-4 3h-7a3 3 0 0 1-3-3V29a3 3 0 0 1 3-3z" fill="none" stroke="{G4}" stroke-width="2"/>'
         f'<text x="56" y="44" font-family="{MONO}" font-size="18" font-weight="700" fill="{TEXT}">{esc(name)}</text></g>',
         f'<text x="56" y="64" font-family="{MONO}" font-size="11" fill="{MUTED}">github.com/{LOGIN.lower()}/{esc(p["name"][:40])}{reveal(b0 + .12, T, .45, 4)}</text>']
    for r in range(3):
        for c in range(3):
            on = h01(p["name"], r, min(c, 2 - c)) > .35
            o.append(f'<rect x="{W - 58 + c * 10}" y="{24 + r * 10}" width="8" height="8" rx="1" fill="{G4 if on else G1}">{reveal(b0 + .1 + (r * 3 + c) * .04, T, .25, 0)}</rect>')
    for k, line in enumerate(wrap(p["desc"] or "No description yet", 52)):
        o.append(f'<text x="28" y="{98 + k * 20}" font-family="{MONO}" font-size="13.5" fill="{TEXT}">{esc(line)}{reveal(b0 + .22 + k * .08, T, .45, 4)}</text>')
    foot = ""
    if p["lang"]:
        foot += (f'<rect x="28" y="{H - 30}" width="9" height="9" rx="1" fill="{p["color"]}"/>'
                 f'<text x="44" y="{H - 22}" font-family="{MONO}" font-size="12" fill="{MUTED}">{esc(p["lang"])}</text>')
    foot += f'<text x="{W - 28}" y="{H - 22}" text-anchor="end" font-family="{MONO}" font-size="12" fill="{MUTED}">★ {p["stars"]}</text>'
    o.append(f'<g>{foot}{reveal(b0 + .38, T, .45, 0)}</g>')
    return svg(W, H, "".join(o), p["name"])


# ─────────────────────────── link button ───────────────────────────
ICONS = {  # 7×7 pixel glyphs (original drawings)
    "github": "0000000 0010100 0100010 1000001 0100010 0010100 0000000",
    "x": "1000001 0100010 0010100 0001000 0010100 0100010 1000001",
    "in": "1000000 0000000 1011110 1010001 1010001 1010001 1010001",
    "yt": "0110000 0111000 0111100 0111110 0111100 0111000 0110000",
    "ig": "1111111 1000001 1011101 1010101 1011101 1000011 1111111",
}


def button(label, key, idx=0):
    W, H, T = 330, 66, 2.6
    b0 = .3 + idx * .35
    o = []
    for k, (dx, dy, col) in enumerate([(0, 0, G4), (1, 0, G3), (0, 1, G3), (1, 1, G4)]):
        o.append(f'<rect x="{22 + dx * 13}" y="{20 + dy * 13}" width="11" height="11" rx="2" fill="{col}">{reveal(b0 + k * .05, T, .3, 0)}</rect>')
    o.append(f'<text x="66" y="40" font-family="{MONO}" font-size="18" font-weight="700" fill="{TEXT}">{esc(label)}{reveal(b0 + .15, T, .4, 0)}</text>')
    arrow = [(0, 4), (1, 3), (2, 2), (3, 1), (4, 0), (2, 0), (3, 0), (4, 1), (4, 2)]
    for k, (dx, dy) in enumerate(arrow):
        o.append(f'<rect x="{W - 48 + dx * 4}" y="{23 + dy * 4}" width="3" height="3" fill="{G4}">{reveal(b0 + .25 + k * .04, T, .2, 0)}</rect>')
    return svg(W, H, "".join(o), label)


# ─────────────────────────── git push footer ───────────────────────────
def push():
    W, H, T = 1000, 150, 3.6
    cmd = "git push origin main"
    o = [f'<text x="28" y="42" font-family="{MONO}" font-size="15" fill="{TEXT}" xml:space="preserve">'
         f'<tspan fill="{G4}">$<animate attributeName="opacity" values="1;1" dur="1s"/></tspan> '
         + "".join(f'<tspan>{esc(ch)}{reveal(.25 + j * .035, T, .05, 0)}</tspan>' for j, ch in enumerate(cmd)) + "</text>"]
    n = 60
    for k in range(n):
        col = G1 if k < 18 else G2 if k < 32 else G3 if k < 46 else G4
        o.append(f'<rect x="{28 + k * 15.8:.1f}" y="62" width="12" height="12" rx="2" fill="{col}">{reveal(1.05 + k * .033, T, .25, 0)}</rect>')
    o.append(f'<text x="28" y="108" font-family="{MONO}" font-size="17" font-weight="700" fill="{G4}">Everything up-to-date{reveal(3.0, T, .45, 0)}</text>'
             f'<text x="{W - 28}" y="108" text-anchor="end" font-family="{MONO}" font-size="12" fill="{MUTED}">github.com/{LOGIN.lower()}{reveal(3.1, T, .45, 0)}</text>'
             f'<text x="28" y="{H - 16}" font-family="{MONO}" font-size="10" fill="{G1}">built {NOW:%d %b %Y · %H:%M} IST · self-hosted · Tirunelveli</text>')
    return svg(W, H, "".join(o), "git push")


# ─────────────────────────── write ───────────────────────────
files = {"hero": hero(), "about": about(), "stats": stats(), "languages": languages(),
         "contributions": contributions(), "push": push()}
files["projects"] = projects_head()
for i, p in enumerate(D["pinned"][:6]):
    files[f"project-{i + 1}"] = project(p, i)
for i, (label, key, _) in enumerate(LINKS):
    files[f"link-{key}"] = button(label, key, i)
for k, v in files.items():
    with open(os.path.join(OUT, f"{k}.svg"), "w") as f:
        f.write(v)


VER = hashlib.sha1(open(__file__, "rb").read()).hexdigest()[:8]


def img(name, w, alt, href=None):
    tag = f'<img src="{RAW}/{name}.svg?v={VER}" width="{w}" alt="{esc(alt)}" />'
    return f'<a href="{href}">{tag}</a>' if href else tag


pins = D["pinned"][:6]
rows = []
for i in range(0, len(pins), 2):
    rows.append("".join(img(f"project-{j + 1}", "49%", pins[j]["name"], f"https://github.com/{LOGIN}/{pins[j]['name']}")
                        for j in range(i, min(i + 2, len(pins)))))
readme = f"""<!-- Generated by scripts/build.py. Edit the config there, not this file. -->
<p align="center">
  {img("hero", "100%", f"{NAME} · {ROLE}")}
</p>

<p align="center">
  {img("about", "100%", "About")}
</p>

<p align="center">
  {img("stats", "49%", "Stats")}
  {img("languages", "49%", "Languages")}
</p>

<p align="center">
  {img("contributions", "100%", "Contributions")}
</p>

<p align="center">
  {img("projects", "100%", "Projects")}
</p>

<p align="center">
  {chr(10).join("  " + r for r in rows).strip()}
</p>

<p align="center">
  {(chr(10) + "  <br/>" + chr(10) + "  ").join(img("link-" + k, "36%", lab, url) for lab, k, url in LINKS)}
</p>

<p align="center">
  {img("push", "100%", "git push")}
</p>
"""
with open(os.path.join(OUT, "README.md"), "w") as f:
    f.write(readme)
print(f"wrote {len(files)} cards · {TOTAL} contributions · streak {CUR}/{LONG}")

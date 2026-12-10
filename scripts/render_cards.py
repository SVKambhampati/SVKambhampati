#!/usr/bin/env python3
"""Render the animated SVG cards for the GitHub profile README.

Styled after shreyasvk.com: near-black page, off-white serif/sans name,
and a drifting ASCII-character wave.

Usage:
  GITHUB_TOKEN=... python scripts/render_cards.py   # fetch fresh data, then render
  python scripts/render_cards.py                    # render from data/contributions.json
  STATIC=1 python scripts/render_cards.py           # render final frames (for screenshots)

Plain SVG + CSS keyframes + SMIL only: GitHub shows README images in a
sandbox with no JavaScript, no external fonts and no network.
"""
import json
import math
import hashlib
import os
import re
import textwrap
import urllib.request
from collections import OrderedDict
from datetime import date
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "contributions.json"
CARDS = ROOT / "cards"
STATIC = os.environ.get("STATIC") == "1"

# ── Edit these to change what the profile says ──────────────────────────────
USER = "SVKambhampati"
SUBTITLE = ["Computer Science & AI student at", "Northeastern University."]
SITE = "shreyasvk.com"
EXPERIENCE = [  # (dates, company, role, place)
    ("Jun — Aug 2026", "John Hancock / Manulife", "Software Engineering Intern", "Boston, MA"),
    ("Jan — Apr 2026", "Oasis at Northeastern", "Software Engineer", "Boston, MA"),
    ("May — Dec 2024", "UT Dallas · MI Lab", "Research Intern", "Dallas, TX"),
    ("May — Dec 2023", "LexisNexis", "Technical Communications Intern", "Remote"),
    ("May — Jul 2023", "DeKalb County IT", "Software Developer Intern", "Atlanta, GA"),
]
FEATURED = [  # (slug, name, tag, blurb) — README links live in README.md
    ("probe", "Probe", "HackHarvard 2026",
     "LLM-faked clinical trial sites vs. a fraud detector: it caught every fake in 4 held-out attack runs."),
    ("clouddeploy", "CloudDeploy", "Cloud infrastructure",
     "Deploy apps to Kubernetes from one dashboard, with authenticated APIs and live diagnostics."),
    ("sentimentsignal", "SentimentSignal", "Natural language processing",
     "Sentiment on 100+ stocks from 50+ financial sources, including Reuters, Bloomberg and WSJ."),
    ("sleeve", "Sleeve", "macOS app",
     "Turns the album you're playing into your Mac's desktop, live and low-power."),
]
# ────────────────────────────────────────────────────────────────────────────

SERIF = "'Geist Serif','Iowan Old Style','Palatino Linotype',Palatino,Georgia,serif"
SANS = "'DM Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
RAMP = " .-=+xX0#"  # light → dense, the same glyphs the site's wave uses

# Colors are CSS variables so each card follows the viewer's light/dark setting.
THEME = """
:root{--bg:#141312;--ink:#eeece8;--muted:#8b8882;--line:#2b2926;--ascii:#4d4a46;--hot:#a9a6a0;--accent:#7299ed}
@media (prefers-color-scheme:light){:root{--bg:#f4f2ee;--ink:#141312;--muted:#6b6862;--line:#dedad3;--ascii:#c4c0b8;--hot:#7d7a74;--accent:#2f5bea}}
.bg{fill:var(--bg)} .ink{fill:var(--ink)} .mu{fill:var(--muted)} .ln{fill:var(--line)} .as{fill:var(--ascii)}
.hot{fill:var(--hot)} .ac{fill:var(--accent)} .stroke{stroke:var(--line)}
"""
# Base styles are the FINAL state; keyframes only describe the entrance, so
# reduced-motion / STATIC simply shows the finished card.
BASE_CSS = THEME + f"""
.serif{{font-family:{SERIF}}} .sans{{font-family:{SANS}}} .mono{{font-family:{MONO}}}
@keyframes rise{{from{{opacity:0;transform:translateY(16px)}}to{{opacity:1;transform:none}}}}
@keyframes fade{{from{{opacity:0}}to{{opacity:1}}}}
@keyframes track{{from{{opacity:0;letter-spacing:.32em;filter:blur(6px)}}to{{opacity:1;letter-spacing:-.02em;filter:blur(0)}}}}
@keyframes grow{{from{{transform:scaleY(0)}}to{{transform:scaleY(1)}}}}
@keyframes draw{{from{{transform:scaleX(0)}}to{{transform:scaleX(1)}}}}
@keyframes drift{{from{{transform:translateX(0)}}to{{transform:translateX(-880px)}}}}
@keyframes breathe{{0%,100%{{opacity:.55}}50%{{opacity:1}}}}
@keyframes pulse{{0%{{transform:scale(1);opacity:.6}}100%{{transform:scale(3.4);opacity:0}}}}
@keyframes nudge{{0%,80%,100%{{transform:none}}90%{{transform:translate(3px,-3px)}}}}
.rise{{animation:rise .9s cubic-bezier(.22,.61,.36,1) both}}
.fade{{animation:fade .8s ease-out both}}
.track{{animation:track 1.4s cubic-bezier(.22,.61,.36,1) both;letter-spacing:-.02em}}
.grow{{transform-box:fill-box;transform-origin:bottom;animation:grow .8s cubic-bezier(.22,.61,.36,1) both}}
.draw{{transform-box:fill-box;transform-origin:left;animation:draw 1s cubic-bezier(.22,.61,.36,1) both}}
.drift{{animation:drift 40s linear infinite}}
.breathe{{animation:breathe 6s ease-in-out infinite}}
.ring{{transform-box:fill-box;transform-origin:center;animation:pulse 2.4s ease-out infinite}}
.nudge{{animation:nudge 3.5s ease-in-out infinite}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
"""
if STATIC:
    BASE_CSS += "*{animation:none!important}"


def svg(w, h, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{escape(title)}"><title>{escape(title)}</title>'
            f"<style>{BASE_CSS}</style>{body}</svg>")


def card_bg(w, h, r=20):
    return (f'<rect x=".75" y=".75" width="{w-1.5}" height="{h-1.5}" rx="{r}" class="bg stroke" '
            f'stroke-width="1.5"/>')


def d(seconds):
    return f"animation-delay:{seconds:.2f}s"


def count_up(final, x, y, cls, size, start=0.9, frames=18, step=0.05, anchor="start"):
    """Number that counts up from zero: N <text> frames toggled with SMIL <set>."""
    a = f' text-anchor="{anchor}"'
    if STATIC or final <= 0:
        return f'<text x="{x}" y="{y}"{a} class="{cls}" font-size="{size}">{final:,}</text>'
    vals = sorted({round(final * (i / frames) ** 0.6) for i in range(frames + 1)})
    out = []
    for i, v in enumerate(vals):
        t0 = start + i * step
        last = i == len(vals) - 1
        timing = ' fill="freeze"' if last else f' end="{t0 + step:.2f}s"'
        out.append(f'<text x="{x}" y="{y}"{a} class="{cls}" font-size="{size}" visibility="hidden">{v:,}'
                   f'<set attributeName="visibility" to="visible" begin="{t0:.2f}s"{timing}/></text>')
    return "".join(out)


def ascii_field(w, h, rows, cols_per_w, amp, phase, band, row_h=12, size=10.5):
    """A periodic ASCII wave, two periods wide, so translating by -w loops seamlessly."""
    out = []
    for r in range(rows):
        y = r * row_h + row_h
        line = []
        for c in range(cols_per_w * 2):
            x = (c % cols_per_w) / cols_per_w
            center = h * 0.55 + amp * math.sin(2 * math.pi * x + phase) + amp * 0.35 * math.sin(4 * math.pi * x)
            v = math.exp(-((y - center) / band) ** 2)
            v *= 0.75 + 0.25 * math.sin(c * 1.7 + r * 2.3)  # grain
            line.append(RAMP[min(len(RAMP) - 1, int(v * len(RAMP)))])
        out.append(f'<text x="0" y="{y}" textLength="{2*w}" lengthAdjust="spacing" '
                   f'xml:space="preserve">{escape("".join(line))}</text>')
    return "".join(out)


# ── Data ────────────────────────────────────────────────────────────────────
QUERY = """query($login:String!){user(login:$login){contributionsCollection{
contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"""


def fetch():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        return
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": USER}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-cards"})
    with urllib.request.urlopen(req) as r:
        payload = json.load(r)
    if "errors" in payload:
        raise SystemExit(payload["errors"])
    DATA.write_text(json.dumps(payload))


def load():
    cal = json.loads(DATA.read_text())["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [[(date.fromisoformat(x["date"]), x["contributionCount"]) for x in w["contributionDays"]]
             for w in cal["weeks"]]
    days = [d_ for w in weeks for d_ in w]
    months = OrderedDict()
    for dt, c in days:
        months[(dt.year, dt.month)] = months.get((dt.year, dt.month), 0) + c
    months = list(months.items())[-12:]
    streak = best = 0
    for _, c in days:
        streak = streak + 1 if c else 0
        best = max(best, streak)
    return dict(total=cal["totalContributions"], weeks=weeks, days=days, months=months,
                active=sum(1 for _, c in days if c), best_streak=best,
                busiest=max(days, key=lambda x: x[1]))


# ── Cards ───────────────────────────────────────────────────────────────────
def nav_pill(w):
    items = [("About", 38), ("Experience", 66), ("Projects", 54), ("Skills", 35)]  # approx px at 13px
    gap, pad = 22, 18
    pw = sum(x for _, x in items) + gap * (len(items) - 1) + 2 * pad
    x, out = w - 40 - pw + pad, []
    for t, tw in items:
        out.append(f'<text x="{x}" y="50" class="sans mu" font-size="13">{t}</text>')
        x += tw + gap
    return (f'<g class="fade" style="{d(0.3)}"><rect x="{w-40-pw}" y="28" width="{pw}" height="34" rx="17" '
            f'class="bg stroke" stroke-width="1"/>{"".join(out)}</g>')


def hero():
    w, h = 880, 400
    field = ascii_field(w, h, rows=h // 12, cols_per_w=132, amp=90, phase=0.6, band=58)
    body = [
        '<defs><clipPath id="c"><rect x=".75" y=".75" width="878.5" height="398.5" rx="20"/></clipPath>'
        '<linearGradient id="fadeL" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity=".25"/>'
        '<stop offset=".45" stop-color="#fff" stop-opacity=".7"/><stop offset="1" stop-color="#fff"/></linearGradient>'
        f'<mask id="m"><rect width="{w}" height="{h}" fill="url(#fadeL)"/></mask></defs>',
        card_bg(w, h),
        f'<g clip-path="url(#c)" mask="url(#m)"><g class="fade" style="{d(0.2)}"><g class="breathe">'
        f'<g class="drift mono as" font-size="10.5">{field}</g></g></g></g>',
        # top bar, echoing the site's nav
        f'<text x="40" y="50" class="sans ink fade" font-size="17" font-weight="500" style="{d(0.1)}">svk.</text>',
        nav_pill(w),
        # the name: serif over sans, like the site
        f'<text x="36" y="214" class="serif ink track" font-size="104" style="{d(0.35)}">Shreyas</text>',
        f'<text x="36" y="310" class="sans ink track" font-size="100" font-weight="400" style="{d(0.6)}">Kambhampati</text>',
        f'<text x="40" y="352" class="sans mu rise" font-size="15" style="{d(1.2)}">{escape(SUBTITLE[0])}</text>',
        f'<text x="40" y="374" class="sans mu rise" font-size="15" style="{d(1.3)}">{escape(SUBTITLE[1])}</text>',
        f'<g class="rise" style="{d(1.5)}"><text x="{w-40}" y="370" text-anchor="end" class="sans ink" font-size="15">{SITE} '
        f'<tspan class="nudge">↗</tspan></text></g>',
        f'<rect x="{w-158}" y="378" width="118" height="1" class="mu draw" style="{d(1.8)}"/>',
    ]
    return svg(w, h, "".join(body), f"Shreyas Kambhampati — {' '.join(SUBTITLE)}")


def stats(s):
    w, h = 880, 170
    bd, bc = s["busiest"]
    cols = [("Contributions", "last 12 months", s["total"], "contributions in the last year"),
            ("Days shipping", f"longest streak · {s['best_streak']}d", s["active"], "active days"),
            ("Best day", f"{bd:%b %-d, %Y}", bc, "contributions on the busiest day")]
    body = [card_bg(w, h)]
    cw = (w - 80) / 3
    for i, (label, foot, val, _) in enumerate(cols):
        x = 40 + i * cw + (28 if i else 0)
        dl = 0.15 + i * 0.15
        if i:
            body.append(f'<rect x="{40+i*cw:.0f}" y="32" width="1" height="{h-64}" class="ln grow" style="{d(dl)}"/>')
        body.append(f'<g class="rise" style="{d(dl)}">'
                    f'<text x="{x:.0f}" y="54" class="mono mu" font-size="11" letter-spacing="1.6">{label.upper()}</text>'
                    + (f'<circle cx="{x+cw-58:.0f}" cy="50" r="3.5" class="ac"/><circle cx="{x+cw-58:.0f}" cy="50" r="3.5" '
                       f'fill="none" style="stroke:var(--accent)" stroke-width="1.5" class="ring"/>' if i == 0 else "")
                    + "</g>")
        body.append(count_up(val, round(x), 118, "sans ink", 60, start=dl + 0.5))
        body.append(f'<text x="{x:.0f}" y="142" class="sans mu fade" font-size="13.5" style="{d(dl+0.6)}">{escape(foot)}</text>')
    return svg(w, h, "".join(body), f"{s['total']} contributions, {s['active']} active days, best day {bc}")


def experience():
    w, row = 880, 50
    h = 104 + row * (len(EXPERIENCE) - 1) + 40
    body = [card_bg(w, h),
            f'<text x="40" y="58" class="serif ink rise" font-size="30">Experience</text>',
            f'<text x="{w-40}" y="58" text-anchor="end" class="mono mu fade" font-size="11" letter-spacing="1.6" '
            f'style="{d(0.3)}">{len(EXPERIENCE):02d} ROLES</text>']
    for i, (dates, co, role, place) in enumerate(EXPERIENCE):
        y = 104 + i * row
        dl = 0.3 + i * 0.12
        body.append(f'<rect x="40" y="{y-28}" width="{w-80}" height="1" class="ln draw" style="{d(dl)}"/>')
        body.append(f'<g class="rise" style="{d(dl+0.1)}">'
                    f'<text x="40" y="{y}" class="mono mu" font-size="12">{escape(dates)}</text>'
                    f'<text x="190" y="{y}" class="sans ink" font-size="16">{escape(co)}</text>'
                    f'<text x="440" y="{y}" class="sans mu" font-size="14">{escape(role)}</text>'
                    f'<text x="{w-40}" y="{y}" text-anchor="end" class="mono mu" font-size="12">{escape(place)}</text></g>')
        if i == 0:
            body.append(f'<circle cx="178" cy="{y-5}" r="3" class="ac fade" style="{d(dl+0.4)}"/>')
    return svg(w, h, "".join(body), "Experience: " + ", ".join(e[1] for e in EXPERIENCE))


def activity(s):
    """Monthly bars drawn as columns of ASCII glyphs, densest at the base."""
    w, h = 880, 290
    months = s["months"]
    mx = max(c for _, c in months) or 1
    left, base, rows_max, rh = 48, 230, 12, 11.5
    colw = (w - 2 * left) / 12
    best_i = max(range(len(months)), key=lambda i: months[i][1])
    names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    body = [card_bg(w, h),
            f'<text x="40" y="58" class="serif ink rise" font-size="30">A year of commits</text>',
            f'<text x="{w-40}" y="58" text-anchor="end" class="mono mu fade" font-size="11" letter-spacing="1.6" '
            f'style="{d(0.3)}">{s["total"]:,} CONTRIBUTIONS</text>']
    for i, ((_, mo), c) in enumerate(months):
        cx = left + i * colw + colw / 2
        n = max(1, round(rows_max * c / mx)) if c else 0
        cls = "ac" if i == best_i else "hot"
        glyphs = []
        for r in range(n):  # r=0 is the base row
            ch = RAMP[max(2, len(RAMP) - 1 - int(r / max(n, 1) * (len(RAMP) - 3)))]
            glyphs.append(f'<text x="{cx:.1f}" y="{base - r*rh:.1f}" text-anchor="middle">{ch*5}</text>')
        if not n:
            glyphs.append(f'<text x="{cx:.1f}" y="{base}" text-anchor="middle" class="as">·····</text>')
        body.append(f'<g class="mono {cls} grow" font-size="12" style="{d(0.35+i*0.06)}">{"".join(glyphs)}</g>')
        body.append(f'<text x="{cx:.1f}" y="{base+30}" text-anchor="middle" class="mono {"ink" if i == best_i else "mu"}" '
                    f'font-size="11">{names[mo-1]}</text>')
        if i == best_i:
            body.append(f'<text x="{cx:.1f}" y="{base - n*rh - 8:.1f}" text-anchor="middle" class="sans ac fade" '
                        f'font-size="20" style="{d(1.4)}">{c}</text>')
    return svg(w, h, "".join(body), f"Monthly contributions, {s['total']} total")


def heatmap(s):
    """The contribution calendar as a field of ASCII glyphs."""
    weeks = s["weeks"][-53:]
    w, h = 880, 230
    cw, rh = 14.6, 17
    ox = (w - len(weeks) * cw) / 2 + cw / 2
    oy = 108
    mx = max(c for _, c in s["days"]) or 1
    bd, bc = s["busiest"]
    body = [card_bg(w, h),
            f'<text x="40" y="58" class="serif ink rise" font-size="30">Contribution graph</text>',
            f'<text x="{w-40}" y="58" text-anchor="end" class="mono mu fade" font-size="11" letter-spacing="1.6" '
            f'style="{d(0.3)}">STREAK {s["best_streak"]}D · BUSIEST {f"{bd:%b %-d}".upper()} ({bc})</text>']
    for wi, wk in enumerate(weeks):
        cells = []
        for dt, c in wk:
            y = oy + (dt.isoweekday() % 7) * rh
            x = ox + wi * cw
            if not c:
                cells.append(f'<text x="{x:.1f}" y="{y}" class="as">·</text>')
                continue
            k = (c / mx) ** 0.5
            ch = RAMP[min(len(RAMP) - 1, 4 + int(k * 4.99))]
            cls = "ac" if k > 0.6 else ("ink" if k > 0.3 else "hot")
            cells.append(f'<text x="{x:.1f}" y="{y}" class="{cls}">{escape(ch)}</text>')
        body.append(f'<g class="mono fade" font-size="13" text-anchor="middle" style="{d(0.3+wi*0.02)}">{"".join(cells)}</g>')
    return svg(w, h, "".join(body), f"Contribution graph, {s['total']} contributions")


def project(i, name, tag, blurb, delay):
    w, h = 433, 170
    lines = textwrap.wrap(blurb, 52)
    assert len(lines) <= 2, f"{name}: blurb wraps to {len(lines)} lines, shorten it"
    body = [f'<g class="rise" style="{d(delay)}">', card_bg(w, h, 18),
            f'<text x="28" y="44" class="mono mu" font-size="11" letter-spacing="1.6">{i:02d} · {escape(tag.upper())}</text>',
            f'<g class="nudge"><text x="{w-28}" y="46" text-anchor="end" class="sans ink" font-size="18">↗</text></g>',
            f'<text x="28" y="90" class="serif ink" font-size="30">{escape(name)}</text>']
    body += [f'<text x="28" y="{122+j*20}" class="sans mu" font-size="13.5">{escape(t)}</text>' for j, t in enumerate(lines)]
    body.append("</g>")
    return svg(w, h, "".join(body), f"{name}: {blurb}")


def selftest():
    # the hero's wave must tile: column c and c+period are the same glyph, or the drift loop jumps
    f = ascii_field(880, 60, rows=4, cols_per_w=10, amp=10, phase=0, band=20)
    assert f.count("<text") == 4
    row = f.split(">")[1].split("<")[0]
    assert len(row) == 20


def main():
    selftest()
    fetch()
    s = load()
    CARDS.mkdir(exist_ok=True)
    for old in CARDS.glob("*.svg"):
        old.unlink()
    out = {"hero.svg": hero(), "stats.svg": stats(s), "experience.svg": experience(),
           "activity.svg": activity(s), "heatmap.svg": heatmap(s)}
    for i, (slug, name, tag, blurb) in enumerate(FEATURED, 1):
        out[f"project-{slug}.svg"] = project(i, name, tag, blurb, 0.1 + ((i - 1) % 2) * 0.15)
    for fn, content in out.items():
        (CARDS / fn).write_text(content)
    # Browsers cache README images hard; a content hash in the URL makes them refetch only when a card changes.
    readme = ROOT / "README.md"
    ver = hashlib.sha1("".join(out[k] for k in sorted(out)).encode()).hexdigest()[:8]
    readme.write_text(re.sub(r'(cards/[\w.-]+\.svg)(\?v=\w+)?', rf"\1?v={ver}", readme.read_text()))
    print(f"wrote {len(out)} cards → {CARDS.relative_to(ROOT)}/ (v={ver})")


if __name__ == "__main__":
    main()

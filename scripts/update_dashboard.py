"""Build an accessible SVG from this account's public GitHub data.

No external dependencies. Only non-fork, non-archived public projects are
counted; profile repository and private data are explicitly excluded.
"""
import argparse
import calendar
import datetime as dt
import json
import os
from collections import Counter
from html import escape
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

USER = "virendrachaudhary29"
API = "https://api.github.com"
ROOT = Path(__file__).resolve().parents[1]


def api(path, **params):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "public-profile-dashboard"}
    if token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + token
    request = Request(API + path + ("?" + urlencode(params) if params else ""), headers=headers)
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def paginated(path, **params):
    page = 1
    while True:
        rows = api(path, per_page=100, page=page, **params)
        if not isinstance(rows, list):
            raise ValueError("Expected a GitHub list")
        yield from rows
        if len(rows) < 100:
            break
        page += 1


def months_for(today):
    end = today.year * 12 + today.month - 1
    return [(n // 12, n % 12 + 1) for n in range(end - 11, end + 1)]


def collect(today):
    year, month = months_for(today)[0]
    since = dt.date(year, month, 1).isoformat() + "T00:00:00Z"
    output = []
    for r in paginated(f"/users/{USER}/repos", type="owner", sort="full_name"):
        if (r["private"] or r["fork"] or r["archived"] or r["name"].lower() == USER.lower()):
            continue
        try:
            commits = [
                {"sha": c["sha"], "date": c["commit"]["author"]["date"]}
                for c in paginated(f'/repos/{r["full_name"]}/commits',
                    sha=r["default_branch"], author=USER, since=since)
                if (c.get("author") or {}).get("login", "").lower() == USER.lower()
            ]
        except HTTPError as e:
            if e.code != 409:  # Empty repositories are valid but have no commits.
                raise
            commits = []
        output.append({"name": r["name"], "language": r.get("language"), "commits": commits})
    return output


def summarize(rows, today):
    months = months_for(today)
    keys = {f"{y:04d}-{m:02d}": i for i, (y, m) in enumerate(months)}
    counts = [0] * 12
    all_commits = {}
    for r in rows:
        for c in r["commits"]:
            if c["date"][:7] in keys and c["date"][:10] <= today.isoformat():
                all_commits[c["sha"]] = c["date"]
    for d in all_commits.values():
        counts[keys[d[:7]]] += 1
    languages = Counter(r["language"] for r in rows if r["language"])
    return months, counts, len(all_commits), len({d[:10] for d in all_commits.values()}), languages


def render(rows, today):
    months, counts, total, active_days, langs = summarize(rows, today)
    # All labels are escaped before embedding in SVG.
    colors = ["#63E6BE", "#9AA8FF", "#FFC980", "#72B7FF", "#D4A6FF", "#F4A7A7"]
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="820" height="488" viewBox="0 0 820 488" role="img" aria-labelledby="title desc">',
        '<title id="title">Public engineering activity dashboard</title>',
        f'<desc id="desc">{total} attributed commits over 12 calendar months, {active_days} active UTC dates, {len(rows)} original public project repositories. Primary repository languages: {escape(", ".join(f"{k}: {v}" for k,v in langs.most_common()))}.</desc>',
        '<rect x="1" y="1" width="818" height="486" rx="17" fill="#0D1420" stroke="#314153"/>',
        '<style>text{font-family: "Segoe UI",Arial,sans-serif;fill:#DAE4F0}.mono{font-family:ui-monospace, "SFMono-Regular",Consolas,monospace;font-size:11px;letter-spacing:1px;fill:#83A1B8}.label{font-size:11px;fill:#A4B5C6}.value{font-family:ui-monospace,Consolas,monospace;font-size:29px;font-weight:700;fill:#E8F2FA}.section{font-size:16px;font-weight:600}.small{font-size:10px;fill:#92A6B9}</style>',
        '<circle cx="26" cy="28" r="4" fill="#63E6BE"/><text x="38" y="32" class="mono">PUBLIC GITHUB / ENGINEERING TELEMETRY</text>',
        f'<text x="792" y="32" text-anchor="end" class="small">SNAPSHOT • {today.strftime("%d %b %Y").upper()}</text>']
    for i, (number, label) in enumerate([(total, "Attributed commits"), (active_days, "Active days (UTC)"), (len(rows), "Public project repos")]):
        x=24+i*263
        out += [f'<rect x="{x}" y="49" width="246" height="82" rx="10" fill="#162233" stroke="#2D3E50"/>',
                f'<text x="{x+16}" y="85" class="value">{number:02d}</text>',
                f'<text x="{x+16}" y="112" class="label">{label}</text>']
    out += ['<rect x="24" y="148" width="772" height="198" rx="10" fill="#121D2A" stroke="#2D3E50"/>',
            '<text x="41" y="174" class="section">Monthly commit activity</text>',
            '<text x="779" y="174" text-anchor="end" class="small">Last 12 calendar months • current month partial</text>']
    max_count = max(counts or [0])
    unit = max(1, (max_count+3)//4)
    ceiling = unit*4
    top,bottom=192,304
    for i in range(5):
        value=unit*i; y=bottom-(bottom-top)*i/4
        out += [f'<line x1="57" y1="{y}" x2="778" y2="{y}" stroke="#2D3E50" stroke-dasharray="3 4"/>',
                f'<text x="49" y="{y+3}" text-anchor="end" class="small">{value}</text>']
    for i, ((year,month), value) in enumerate(zip(months,counts)):
        x=66+i*59.5; h=(bottom-top)*value/ceiling
        if value:
            out += [f'<rect x="{x:.1f}" y="{bottom-h:.2f}" width="34" height="{h:.2f}" rx="3" fill="{colors[0] if i==11 else colors[1]}"><title>{calendar.month_name[month]} {year}: {value} commits</title></rect>',
                    f'<text x="{x+17:.1f}" y="{bottom-h-5:.2f}" text-anchor="middle" class="small">{value}</text>']
        else:
            out.append(f'<rect x="{x:.1f}" y="{bottom-2}" width="34" height="2" rx="1" fill="#354659"><title>{calendar.month_name[month]} {year}: 0 commits</title></rect>')
        out.append(f'<text x="{x+17:.1f}" y="323" text-anchor="middle" class="small">{calendar.month_abbr[month]}</text>')
    out += ['<rect x="24" y="358" width="772" height="93" rx="10" fill="#121D2A" stroke="#2D3E50"/>',
            '<text x="41" y="382" class="section">Primary language distribution</text>',
            '<text x="779" y="382" text-anchor="end" class="small">Repository count, not lines of code</text>']
    ranks = sorted(langs.items(), key=lambda item: (-item[1], item[0]))
    if len(ranks)>5:
        ranks = ranks[:5]+[("Other", sum(v for _,v in ranks[5:]))]
    denom=sum(v for _,v in ranks)
    if denom:
        left=42
        for i,(lang,n) in enumerate(ranks):
            width=736*n/denom
            out.append(f'<rect x="{left:.2f}" y="394" width="{width:.2f}" height="13" rx="2" fill="{colors[i]}"><title>{escape(lang)}: {n}</title></rect>')
            left+=width
        for i,(lang,n) in enumerate(ranks):
            x=42+(i%3)*248; y=423+(i//3)*16
            label=escape(lang[:25])
            out += [f'<circle cx="{x+4}" cy="{y-3}" r="4" fill="{colors[i]}"/>',
                    f'<text x="{x+15}" y="{y}" class="small">{label}  ·  {n} ({n/denom:.0%})</text>']
    else:
        out.append('<text x="42" y="412" class="small">No detected primary languages.</text>')
    out += ['<text x="24" y="474" class="small">Source: GitHub REST • account-attributed default-branch commits • excludes forks, private, archived and profile repo.</text>', '</svg>']
    return "\n".join(out)+"\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, help="Optional previously verified public repository fixture")
    parser.add_argument("--date", type=dt.date.fromisoformat, default=dt.datetime.now(dt.timezone.utc).date())
    args = parser.parse_args()
    rows = json.loads(args.snapshot.read_text()) if args.snapshot else collect(args.date)
    svg = render(rows, args.date)
    target = ROOT / "assets" / "engineering-dashboard.svg"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(svg, encoding="utf-8")

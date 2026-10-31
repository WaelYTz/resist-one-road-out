"""Build the write-up PDF for the special-prize form from the Markdown sources, with no extra packages.

Parts: docs/METHODOLOGY.md (Best Documentation), discovery/FINDINGS.md (the clearly labelled Best Bias Discovery
section), docs/appendix_a.md (every leaderboard submission). Images referenced as ![caption](path) are embedded.
A small Markdown subset is converted here (headings, paragraphs, nested lists, tables, code, inline code,
bold/italic, links, images); a local Chromium browser (Edge or Chrome, headless) prints the HTML to PDF.
Usage: python docs/build_pdf.py [--out docs/writeup.pdf]
"""
from __future__ import annotations

import argparse
import base64
import html
import re
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARTS = [("Part I — Methodology (Best Documentation)", ROOT / "docs" / "METHODOLOGY.md"),
         ("Part II — Bias Discovery (Best Bias Discovery)", ROOT / "discovery" / "FINDINGS.md"),
         ("Appendix A — leaderboard submissions", ROOT / "docs" / "appendix_a.md"),
         ("Appendix B — reproducing every result", ROOT / "docs" / "REPRODUCE.md")]
# --doc: the Best Documentation entry on its own (docs/writeup_documentation.pdf): its own cover, Part I, Appendix A
# and Appendix B, at normal type size (zoom 1.0, body 10 pt) with page numbers.
# FINAL_PICKS: the two final leaderboard picks shown on that cover, as model names (e.g. "m19_step") or Zindi IDs.
# Empty = the two best scored models in subs/log.csv (as cover() does).
FINAL_PICKS: list[str] = ["m19_step", "m17_robust"]      # saved on Zindi 31 Oct (UxWKw4mX, 45zyMpgC)
DOC_PARTS = [("Part I — Methodology (Best Documentation)", ROOT / "docs" / "METHODOLOGY.md"),
             ("Appendix A — leaderboard submissions and feature ledger", ROOT / "docs" / "appendix_a.md"),
             ("Appendix B — reproducing every result", ROOT / "docs" / "REPRODUCE.md")]
BROWSERS = [Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            Path("/usr/bin/google-chrome"), Path("/usr/bin/chromium"), Path("/usr/bin/chromium-browser")]
CSS = """
@page { size: A4; margin: 16mm 15mm; }
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 9.6pt; line-height: 1.38; color: #111; }
h1 { font-size: 17pt; margin: 0 0 6pt; } h2 { font-size: 13pt; margin: 14pt 0 4pt; border-bottom: 1px solid #bbb; }
h3 { font-size: 11pt; margin: 10pt 0 3pt; } h4 { font-size: 10pt; margin: 8pt 0 2pt; }
.part { page-break-before: always; font-size: 15pt; color: #1d3c6e; border-bottom: 2px solid #1d3c6e; }
table { border-collapse: collapse; margin: 5pt 0; font-size: 8.6pt; page-break-inside: avoid; }
table.long { page-break-inside: auto; } tr { page-break-inside: avoid; } thead { display: table-header-group; }
h2, h3, h4 { page-break-after: avoid; break-after: avoid; }
th, td { border: 1px solid #999; padding: 2pt 5pt; vertical-align: top; } th { background: #eef1f6; }
table.wide th, table.wide td { padding: 2pt 3pt; white-space: nowrap; }
code { font-family: Consolas, monospace; font-size: 8.6pt; background: #f3f3f3; padding: 0 2px; }
pre { background: #f6f6f6; border: 1px solid #ddd; padding: 5pt; font-size: 8.2pt; white-space: pre-wrap; }
pre code { background: none; padding: 0; } ul, ol { margin: 2pt 0 4pt 0; padding-left: 16pt; } li { margin: 1pt 0; }
img { max-width: 100%; max-height: 120mm; display: block; margin: 6pt auto 2pt; }
.cap { text-align: center; font-size: 8.4pt; color: #444; margin-bottom: 6pt; }
.cover td { border: none; padding: 1pt 8pt 1pt 0; font-size: 10pt; }
.cover td:first-child { white-space: nowrap; color: #333; }
.lead { font-size: 11pt; line-height: 1.4; margin: 8pt 0 4pt; }
.kpi { width: 100%; margin: 4pt 0 2pt; } .kpi td { width: 33.3%; border: none; border-top: 2px solid #1d3c6e;
  padding: 3pt 6pt 2pt 0; vertical-align: top; font-size: 8.6pt; }
.kpi b { display: block; font-size: 17pt; color: #1d3c6e; line-height: 1.15; }
.cover-map { max-height: 150mm; margin: 2pt auto 0; }
.quick { border: 1px solid #1d3c6e; background: #f4f7fb; padding: 4pt 7pt; margin: 6pt 0 0; page-break-inside: avoid; }
.quick pre { background: none; border: none; padding: 2pt 0 0; margin: 0; font-size: 8pt; }
"""
# Until 28 Oct the 18-column ledger table overflowed the page, so Chromium shrank every page to fit (1.5x) and the
# layout (cover included) was designed at that scale. The ledger now fits; the same scale is set here explicitly
# (measured: glyph widths match the earlier PDF). A larger zoom gives larger type and more pages.
CSS += "html { zoom: 0.666; }\n"
# --doc only (appended after CSS, so these rules win): normal type size, page numbers in the bottom margin
# (CSS page-margin boxes, Chromium 131+), compact appendix tables, boxed equation, side-by-side cover blocks.
CSS_DOC = """
html { zoom: 1.0; }
@page { size: A4; margin: 12mm 13mm 14mm;
  @bottom-center { content: "resist · Best Documentation · page " counter(page) " of " counter(pages);
                   font-family: 'Segoe UI', Arial, sans-serif; font-size: 7.5pt; color: #666; } }
@page :first { @bottom-center { content: none; } }
body { font-size: 10pt; line-height: 1.23; }
h1 { font-size: 16pt; margin: 0 0 4pt; } h2 { font-size: 13pt; margin: 6pt 0 3pt; border-bottom: none; }
h3 { font-size: 12pt; margin: 9pt 0 3pt; border-bottom: 1px solid #bbb; } h4 { font-size: 10.5pt; margin: 6pt 0 2pt; }
p { margin: 2pt 0 4pt; } li { margin: 0.3pt 0; } ul, ol { margin: 1pt 0 3pt 0; }
table { font-size: 8.2pt; margin: 3pt 0 5pt; line-height: 1.22; } th, td { padding: 1pt 4pt; }
code { font-size: 8.8pt; } table code { font-size: 7.9pt; } pre { font-size: 8.2pt; padding: 4pt; margin: 4pt 0; }
pre code { font-size: inherit; }
img { max-height: 54mm; margin: 3pt auto 1pt; } .cap { font-size: 8pt; margin-bottom: 4pt; }
.part { font-size: 14pt; margin-top: 0; } h1.cont { page-break-before: auto; break-before: auto; margin-top: 12pt; }
.appx table { font-size: 6.9pt; line-height: 1.15; } .appx table.wide th, .appx table.wide td { padding: 0.6pt 2.5pt; } .appx table code { font-size: 6.6pt; } .appx th, .appx td { padding: 0.6pt 2.5pt; }
.appx p, .appx li { font-size: 8.8pt; } .appx pre { font-size: 7.1pt; line-height: 1.15; } .appx h3 { font-size: 11pt; margin-top: 8pt; }
table.eq th { font-size: 10.5pt; background: #f4f7fb; border: 1.6px solid #1d3c6e; padding: 5pt 10pt; text-align: center; }
table.eq th code { font-size: 10.5pt; background: none; }
.dcover h1 { font-size: 17pt; line-height: 1.2; margin-bottom: 3pt; }
.dcover .sub { font-size: 10pt; color: #333; margin: 0 0 5pt; }
.dcover table.cover td { font-size: 9.2pt; }
.dcover .lead { font-size: 10.2pt; margin: 5pt 0 3pt; }
.dcover img { max-height: 52mm; margin: 6pt auto 2pt; }
.dcover .row { display: flex; gap: 10pt; margin-top: 5pt; }
.dcover .row > div:first-child { flex: 0.9; } .dcover .row > div:last-child { flex: 1.1; }
.dcover table.res { width: 100%; font-size: 8.4pt; margin: 2pt 0; }
.dcover .eqbox { border: 1.6px solid #1d3c6e; background: #f4f7fb; padding: 5pt 7pt; font-size: 9pt; }
.dcover .eqbox code { font-size: 8.8pt; background: none; }
.dcover .quick { font-size: 9pt; } .dcover .quick pre { font-size: 7.8pt; }
.dcover .eqbox code { white-space: nowrap; }
.dcover table.qa { margin: 5pt 0 2pt; } .dcover table.qa td { padding: 2.5pt 8pt 2.5pt 0; border-top: 1px solid #d5dbe5; }
.dcover table.qa td:first-child { font-weight: 600; color: #1d3c6e; }
.dcover table.qa code { font-size: 8.4pt; background: none; white-space: nowrap; }
.dcover .where { font-size: 9pt; margin: 5pt 0 0; }
table.data td:nth-child(2) code, table.data th:nth-child(2) code { white-space: nowrap; }
table.terms { width: 100%; } table.terms th:first-child { width: 33%; }
"""
LONG_TABLE = 14              # rows (after the header) above which a table may break across pages
WIDE_TABLE = 13              # columns from which a table is set in the compact style (table.wide)
LIST_RE = re.compile(r"^(\s*)([*-]|\d+\.)\s+(.*)$")


def inline(s: str, base: Path) -> str:
    codes: list[str] = []

    def keep(m):
        codes.append("<code>" + html.escape(m.group(1)) + "</code>")
        return f"\x00{len(codes) - 1}\x00"
    s = re.sub(r"`([^`]+)`", keep, s)
    s = html.escape(s, quote=False)

    def img(m):
        p = (base / m.group(2)).resolve()
        if not p.exists():
            return f"[missing figure {html.escape(m.group(2))}]"
        data = base64.b64encode(p.read_bytes()).decode()
        return f'<img src="data:image/png;base64,{data}"><div class="cap">{m.group(1)}</div>'
    s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", img, s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2">\1</a>', s)
    s = re.sub(r"(?<![\"=>])(https?://[^\s<)]*[^\s<).,;:])", r'<a href="\1">\1</a>', s)   # no trailing punctuation
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", s)
    return re.sub("\x00(\\d+)\x00", lambda m: codes[int(m.group(1))], s)


def render_list(items, base):
    out, stack = [], []          # stack of (indent, tag)
    for ind, ordered, text in items:
        tag = "ol" if ordered else "ul"
        while stack and ind < stack[-1][0]:
            out.append(f"</li></{stack.pop()[1]}>")
        if stack and ind == stack[-1][0]:
            if tag == stack[-1][1]:
                out.append("</li><li>")
            else:
                out.append(f"</li></{stack.pop()[1]}><{tag}><li>")
                stack.append((ind, tag))
        else:
            out.append(f"<{tag}><li>")
            stack.append((ind, tag))
        first, rest = text[0], text[1:]
        while rest and not rest[-1].strip():
            rest.pop()
        if any(not r.strip() or r.lstrip().startswith("|") for r in rest):
            # the item holds blocks (a table, a second paragraph): render its dedented body as Markdown
            cut = min(len(r) - len(r.lstrip()) for r in rest if r.strip())
            out.append(md_to_html("\n".join([first] + [r[cut:] for r in rest]), base))
        else:
            out.append(inline(" ".join([first] + [r.strip() for r in rest]), base))
    while stack:
        out.append(f"</li></{stack.pop()[1]}>")
    return "".join(out)


PENDING_RE = re.compile(r"`?\[\[FINAL: ([^\]]*)\]\]`?")


def md_to_html(md: str, base: Path) -> str:
    # a number of the final model not known yet (marked [[FINAL: what]] in the source) prints as "(what: pending)"
    md = PENDING_RE.sub(lambda m: f"*({m.group(1).strip(' .')}: pending)*", md)
    lines, out, i = md.replace("\r\n", "\n").split("\n"), [], 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1
        elif ln.strip().startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith("```"):
                j += 1
            out.append("<pre><code>" + html.escape("\n".join(lines[i + 1:j])) + "</code></pre>")
            i = j + 1
        elif ln.startswith("    ") and not LIST_RE.match(ln):
            j = i
            while j < len(lines) and (lines[j].startswith("    ") or not lines[j].strip()):
                j += 1
            out.append("<pre><code>" + html.escape("\n".join(x[4:] for x in lines[i:j]).strip("\n")) + "</code></pre>")
            i = j
        elif re.match(r"^#{1,6} ", ln):
            n = len(ln) - len(ln.lstrip("#"))
            out.append(f"<h{min(n + 1, 4)}>{inline(ln[n:].strip(), base)}</h{min(n + 1, 4)}>")
            i += 1
        elif ln.strip() in ("---", "***"):
            i += 1
        elif ln.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                s = lines[i].strip()[1:]
                s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
                rows.append([c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)])   # \| stays in the cell
                i += 1
            body = [r for r in rows if not all(re.fullmatch(r":?-{2,}:?", c) for c in r)]
            trs = ["<tr>" + "".join(f"<{'th' if k == 0 else 'td'}>{inline(c, base)}</{'th' if k == 0 else 'td'}>"
                                    for c in r) + "</tr>" for k, r in enumerate(body)]
            # a long table may break across pages (header row repeated); a short one stays whole
            # a table with many columns (the feature ledger's weights) gets tight padding and no wrapping (table.wide)
            kinds = (["long"] if len(body) > LONG_TABLE else []) + (["wide"] if len(body[0]) >= WIDE_TABLE else [])
            cls = f' class="{" ".join(kinds)}"' if kinds else ""
            out.append(f"<table{cls}><thead>{trs[0]}</thead><tbody>{''.join(trs[1:])}</tbody></table>")
        elif LIST_RE.match(ln):
            items = []
            while i < len(lines):
                m = LIST_RE.match(lines[i])
                if m:
                    items.append([len(m.group(1)), m.group(2)[0].isdigit(), [m.group(3)]])
                elif lines[i].strip() and lines[i].startswith(" ") and items:
                    items[-1][2].append(lines[i])                    # continuation line (kept raw: may be a table)
                elif not lines[i].strip() and i + 1 < len(lines) and (LIST_RE.match(lines[i + 1]) or lines[i + 1].startswith("  ")):
                    if items and not LIST_RE.match(lines[i + 1]):
                        items[-1][2].append("")                      # blank line inside an item: block break
                else:
                    break
                i += 1
            out.append(render_list(items, base))
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not LIST_RE.match(lines[i]) \
                    and not lines[i].lstrip().startswith(("|", "#", "```")):
                para.append(lines[i].strip())
                i += 1
            out.append("<p>" + inline(" ".join(para), base) + "</p>")
    return "\n".join(out)


def cover() -> str:
    """Front page: team, prizes entered, and the associated leaderboard submissions (best models from subs/log.csv)."""
    import csv
    rows = list(csv.DictReader((ROOT / "subs" / "log.csv").open(encoding="utf-8")))
    models = sorted([r for r in rows if r["name"].startswith("m") and r["public_score"]], key=lambda r: float(r["public_score"]))
    subs = "; ".join(f"<b>{r['zindi_id']}</b> ({r['name']}, public RMSE {float(r['public_score']):.6f})" for r in _picks(rows))
    best = f"{float(models[0]['public_score']):.6f} ({models[0]['name']})"
    import json
    spec = json.loads((ROOT / "subs" / f"{models[0]['name']}.json").read_text())
    nd = 0
    while "model" not in spec:              # a step, blend or ensemble (m12 on): count steps, then read its base model
        for kind in ("grad_step", "multi_step"):
            nd += len(spec.get(kind, {}).get("probes", []))
        base = next((spec[k]["base"] for k in ("grad_step", "multi_step", "calibrated_ensemble") if k in spec),
                    next(iter(spec.get("blend_of", {})), None))
        if base is None:
            break
        spec = json.loads((ROOT / "subs" / f"{base}.json").read_text())
    nw = len(spec.get("model", [])) or 28
    step = f", then {nd} step coefficients along directions measured by gradient probes" if nd else ""
    m0 = models[0]["name"]
    fig = base64.b64encode((ROOT / "discovery" / "figs" / "region_maps.png").read_bytes()).decode()
    return f"""<h1>Coverage-gap estimation without the reference layers, and a bias the scorecard cannot see</h1>
<table class="cover">
<tr><td>Zindi team</td><td><b>resist</b> (submitter Wa_el)</td></tr>
<tr><td>Entered for</td><td><b>Best Documentation</b> (Part I) and <b>Best Bias Discovery</b> (Part II, clearly labelled)</td></tr>
<tr><td>Associated submissions</td><td>{subs}. Every submission is listed in Appendix A.</td></tr>
<tr><td>Code</td><td><b>github.com/WaelYTz/resist-one-road-out</b>: Part II now, Parts I and II in full from the close of
submissions. It rebuilds every table and submission from the challenge data (Appendix B).</td></tr>
</table>
<p class="lead"><b>Part II in one sentence.</b> In Overture's own road network, <b>2.88 million residents</b> live in
pockets whose only way out is <b>one road link</b>. These pockets are <b>three times as common where the wildfire
hazard is highest</b>, and the coverage scorecard, which counts road length and features, does not measure them.</p>
<img class="cover-map" src="data:image/png;base64,{fig}">
<table class="kpi"><tr>
<td><b>2.88 M</b>residents (7.1%) in 13,775 pockets with one road link out</td>
<td><b>3.1x</b>highest vs lowest wildfire-hazard quartile; still 1.71x (CI 1.23–2.52) adjusted for region, rural class and density; 5.25x within county</td>
<td><b>942,358</b>residents in 4,987 high-hazard pockets of over 30 homes: the size at which fire code IFC D107.1, where adopted, asks for a second access road</td>
</tr></table>
<table class="cover">
<tr><td>Checked outside Overture</td><td>29 of 33 random high-hazard pockets have no public second road in OpenStreetMap either; FHWA HPMS: 31 of 33 (an upper bound, since HPMS omits service roads)</td></tr>
<tr><td>Consequences</td><td>at planning lane capacity, 12 high-hazard pockets (26,531 residents) need over an hour just to drive out through the one link; for 338,640 pocket residents the link is over five road miles from any fire station Overture lists (ISO Class 10); a county action list of 5,095 pockets (825,000 residents, 195 counties)</td></tr>
<tr><td>What the score misses</td><td>in the highest hazard quartile, tracts with over 20% of residents in pockets score within 0.01 of tracts with none, in our models and in a leaderboard probe against the hidden scores (§4.12b). One query on the reference scores can test this</td></tr>
</table>
<p class="lead"><b>Part I in one sentence.</b> The reference layers were removed, so we rebuild what each would contain from
permitted data (TIGER highway length from Overture's own route numbers; facility counts from misfiled places and
building classes) and set {nw} global weights from low-amplitude leaderboard probes{step}.</p>
<table class="cover">
<tr><td>Best public RMSE</td><td>{best}; predicted vs actual score checked for every model (§6)</td></tr>
<tr><td>Reproducibility</td><td>35-minute rebuild, byte-identical submissions (SHA-256 per model), input-data manifest, code package with checksums (Appendix B); reader's guide and glossary (§1), every probe in the feature ledger (Appendix A2)</td></tr>
</table>
<div class="quick"><b>Quick start: three commands</b>
<pre>python discovery/verify_findings.py                                  # Part II: recompute the 33 headline numbers (seconds): PASS 33/33
python run_all.py --out features_smoke --regions eastern-wa          # Part I: 4-minute smoke test of the table rebuild
python src/make_submission.py subs/{m0}.json --check subs/{m0}.csv   # Part I: rebuild the best submission: 0 rows differ</pre></div>"""


def _log_rows() -> list[dict]:
    import csv
    return list(csv.DictReader((ROOT / "subs" / "log.csv").open(encoding="utf-8")))


def _picks(rows: list[dict]) -> list[dict]:
    """FINAL_PICKS (model names or Zindi IDs) if set, else the two best scored models in subs/log.csv."""
    if FINAL_PICKS:
        out = [r for p in FINAL_PICKS for r in rows if p in (r["name"], r["zindi_id"])]
        if len(out) != len(FINAL_PICKS):
            raise SystemExit(f"FINAL_PICKS {FINAL_PICKS}: not every pick is in subs/log.csv")
        return out
    models = [r for r in rows if re.match(r"m\d\d_", r["name"]) and r["public_score"]]
    return sorted(models, key=lambda r: float(r["public_score"]))[:2]


# models shown in the documentation cover's results table: name prefix -> what it adds (plain words)
DOC_KEY_MODELS = [("m01", "region levels, first road gap, no school listed (7 weights)"),
                  ("m04", "rebuilt highway reference, misfiled fire stations, rural and wildfire strata (14)"),
                  ("m09", "facility and establishment terms, regional scales (27)"),
                  ("m14", "+ pocket term (28), then steps along 13 measured directions"),
                  ("m16", "a teammate's fit to all earlier scores (m15), optimum on the line m14 → m15"),
                  ("m17", "the same fit with one prior per feature family"),
                  ("m18", "a teammate's step along 8 directions measured at three models"),
                  ("m19", "final model: step along 5 more feature combinations")]


def cover_documentation() -> str:
    """One-page cover of the Documentation PDF, about Part I only: the idea, the pipeline, the final model equation,
    the public RMSE of the key models, three commands and the associated submissions (FINAL_PICKS)."""
    rows = _log_rows()
    picks = _picks(rows)
    subs = "; ".join(f"<b>{r['zindi_id']}</b> ({r['name']}, public RMSE {float(r['public_score']):.6f})" for r in picks)
    n_scored = sum(1 for r in rows if r["public_score"])
    res = []
    const = next(r for r in rows if r["name"] == "p_const")
    res.append(f"<tr><td>constant 0.05</td><td>a probe: every tract 0.05</td><td>{float(const['public_score']):.6f}</td></tr>")
    for k, (pre, what) in enumerate(DOC_KEY_MODELS):
        r = next((r for r in rows if r["name"].startswith(pre + "_")), None)
        if r is not None and r["public_score"]:
            score = f"{float(r['public_score']):.6f}"
        else:            # not built or not scored yet
            score = "<i>pending</i>"
        cells = [html.escape(pre), html.escape(what), score]
        if k == len(DOC_KEY_MODELS) - 1:             # the final model in bold
            cells = [f"<b>{c}</b>" for c in cells]
        res.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    fig = ROOT / "docs" / "figs" / "diagram_pipeline.png"
    img = (f'<img src="data:image/png;base64,{base64.b64encode(fig.read_bytes()).decode()}">' if fig.exists()
           else "[missing figure docs/figs/diagram_pipeline.png: run python -I docs/fig_diagrams.py]")
    return f"""<div class="dcover">
<h1>Coverage-gap estimation without the reference layers: a reproducible methodology</h1>
<p class="sub">Zindi team <b>resist</b> · Bias Bounty Mapping Equity Challenge · entry for <b>Best Documentation</b>.
Self-contained; the team's Bias Discovery entry is a separate document. Final version of 31 Oct 2026; it replaces our
20 Oct upload.</p>
<table class="cover">
<tr><td>Associated submissions</td><td>{subs}: our two final picks. All {n_scored} scored submissions are in Appendix A.</td></tr>
<tr><td>Code</td><td><b>github.com/WaelYTz/resist-one-road-out</b> (full code published at the close of submissions);
code package with the SHA-256 of every file and every submission (Appendix B)</td></tr>
</table>
<table class="cover qa">
<tr><td>What is scored</td><td>For each census tract a coverage gap y in [0, 1]: the mean of its defined component gaps
(transport, buildings, points of interest), each <code>1 − min(1, Overture / reference)</code> against a reference
layer that was <b>removed</b> from the challenge package (TIGER roads, Microsoft footprints, USGS facilities, CBP
establishments). Submissions are scored by RMSE over 9,379 tracts; the public board shows 30% of them (§3).</td></tr>
<tr><td>What we estimate,<br>from what</td><td>What each removed layer would contain, from permitted data only (§2):
TIGER highway length from the route numbers Overture carries, counted on tract boundaries and once per concurrent
route (§5); missed fire stations and schools from misfiled places and building classes, and sparse establishments
from place counts (§6). The official formula turns each estimate into a gap-shaped feature f_j.</td></tr>
<tr><td>How the weights are set<br>without labels</td><td>A probe submission <code>p = 0.02·f</code> returns, through
its public RMSE alone, the public average of f·y, and these averages fix the weights through one linear system,
<code>w = G⁻¹b</code>. A gradient probe <code>ŷ + 0.001·v</code> returns the public slope along v, and a Newton step
removes it. No tract label is used, and no probe reveals one (§7).</td></tr>
</table>
{img}
<div class="row"><div>
<div class="eqbox"><b>Final model</b> (§4)<br><code>ŷ = clip( Σ_j w_j·f_j + Σ_k c_k·v_k , 0, 1 )</code>,
and ŷ = 1 on the two open-water tracts.<br><b>f_j</b>: per-tract gap features; <b>w_j</b>: global weights solved
from the probe averages; <b>v_k</b>: directions whose public gradient a probe measured; <b>c_k</b>: the step along
each.<br><b>How m19 is built</b> (frozen specs in <code>subs/</code>): m12 = 0.677·m09 + 0.323·m11, each a clipped
sum over 27 or 28 features; m14 = m12 + 13 steps; m15 = 0.7·m14 + 0.3·E1 and m17 = 0.7·m16 + 0.3·E3, where E1 and
E3 are a teammate's fits of 51 features to all earlier scores; m16 = m14 + 2·(m15 − m14); m18 = m17 + 8 steps;
<b>m19 = m18 + 5 steps</b>. One tract, end to end: §4.</div>
</div><div>
<table class="res"><tr><th>Model</th><th>What it adds</th><th>Public RMSE</th></tr>{''.join(res)}</table>
</div></div>
<div class="quick"><b>Reproduce in three commands</b> (from the repository root; Appendix B has every other one)
<pre>python run_all.py --out features_smoke --regions eastern-wa    # 4-min smoke test of the table rebuild
python -I src/make_submission.py subs/{picks[0]['name']}.json --check subs/{picks[0]['name']}.csv    # 0 rows differ
python run_all.py --out features_check      # full rebuild from the raw data (35 min for 8 of 9 steps)</pre>
The first two need the per-tract tables in <code>features/</code>: unzip the code package, or run
<code>python run_all.py</code> once. Models m11 and later also need <code>discovery/out/tract_metrics_all.parquet</code>
(Part II scripts 01–03).</div>
<p class="where"><b>Where the required items are answered:</b> data sources §2 · how each component was computed
§3–§7 · edge cases §8: zero population (26 tracts), water-dominated (43), no Overture data (2) · alternative
weightings, and why §7.2 · a requirement map with a short answer to each opens Part I, on the next page.</p>
</div>"""


def _verify_disc() -> str:
    """Run discovery/verify_findings.py; the Discovery PDF is built only when every check passes ('PASS k/n')."""
    import sys
    r = subprocess.run([sys.executable, "-I", str(ROOT / "discovery" / "verify_findings.py")], capture_output=True,
                       text=True, timeout=300)
    last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    if r.returncode != 0 or not last.startswith("PASS"):
        raise SystemExit(f"discovery/verify_findings.py does not pass ({last or r.stderr[-300:]}); PDF not built")
    return last


def cover_discovery() -> str:
    """One-page cover of the Discovery PDF (--disc), about Part II only. Every number on it is recomputed by
    discovery/verify_findings.py from discovery/out (FINDINGS.md §1, §2, §3, §4.6-§4.12c); the figure is
    discovery/figs/summary_three_claims.png (23_summary_figure.py)."""
    picks = _picks(_log_rows())
    subs = "; ".join(f"<b>{r['zindi_id']}</b> ({r['name']}, public RMSE {float(r['public_score']):.6f})" for r in picks)
    fig = base64.b64encode((ROOT / "discovery" / "figs" / "summary_three_claims.png").read_bytes()).decode()
    passed = _verify_disc()
    return f"""<div class="dcover">
<h1>One road out: the challenge's escape-route road layer hides second exits, and its coverage score does not count
ways out</h1>
<p class="sub">Zindi team <b>resist</b> (submitter Wa_el) · Bias Bounty Mapping Equity Challenge · entry for
<b>Best Bias Discovery</b> (the methodology is a separate Best Documentation entry). Final version of 31 Oct 2026; it
replaces our 20 Oct upload.</p>
<table class="cover">
<tr><td>Associated submissions</td><td>{subs}</td></tr>
<tr><td>Code and outputs</td><td><b>github.com/WaelYTz/resist-one-road-out</b>: <code>discovery/</code> (scripts 01–23,
every output table, cached external checks). Every number on this page is recomputed by
<code>discovery/verify_findings.py</code> (<b>{passed}</b>), and this PDF is built only when all checks pass</td></tr>
</table>
<p class="lead">The challenge's data README calls the scored <code>roads</code> layer the <i>"escape-route framing"</i>
(service and pedestrian classes dropped). In the network it defines, <b>2.88 million residents (7.1%)</b> live in
pockets whose only way out is <b>one road link</b>, 3.1 times as often in the highest wildfire-hazard quartile as in the
lowest (1.7 times at equal region, rural class and density). The challenge's data and score get these places wrong in
two ways. <b>The layer:</b> its class filter hides the second connection of 17.5% of the high-hazard pocket residents and
cuts 9,138 street networks off the routable graph. <b>The score:</b> no component counts ways out, and road length,
which it does measure, does not track the share of residents behind one link (Spearman 0.006 in the highest-hazard
quartile).</p>
<img src="data:image/png;base64,{fig}">
<table class="kpi"><tr>
<td><b>1.0 million</b>residents of the highest wildfire-hazard quartile live behind one link: 10.15% of them, against
3.28% in the lowest quartile (3.1x, county-block CI 2.35–4.63)</td>
<td><b>277 of 977</b>worst-decile tracts change when egress joins the score as a fourth component (weight 1/4): the
decile's share of pocket residents goes from 10.6% to 25.4%, its share of all residents from 8.6% to 8.9%</td>
<td><b>5,095 pockets</b>on a county action list: high-hazard pockets still single-exit with service and track roads
added, ~825,000 residents in 195 counties, each with its link road, coordinates and facilities inside</td>
</tr></table>
<table class="cover">
<tr><td>What to change</td><td><b>Organisers:</b> add <code>egress_gap</code>, the share of a tract's residents behind one
link, as a fourth component (§4.12c); keep service and track roads in the routable layer, flagged by class (§2, §4.7); test
our score claim with five lines on the reference scores (§4.12b). <b>Counties and fire agencies:</b> the action list is a
first pass at the list California's SB 99 requires (homes without two evacuation routes); 99 fire stations sit behind
one link, and for 267,343 people outside the pockets one of them is the nearest station (§2, §5b).</td></tr>
<tr><td>New in this entry</td><td>Another entry counts dwellings with one exit (9.9%) and makes the same point about the
score. This entry adds (§3): (1) the bias in the challenge's own layer (hidden exits, 98.4% of routing islands);
(2) checks outside Overture (current OpenStreetMap, FHWA HPMS); (3) a hazard gradient sized honestly (region,
rurality, density, county; county-block CIs; none inside rural tracts, 0.96x); (4) consequences in operational units;
(5) a fix with its ranking consequence, and a five-line test on the hidden scores; (6) every high-hazard pocket listed
by county.</td></tr>
<tr><td>Who carries it</td><td>Care homes: 4.9x as often behind one link in the highest- vs lowest-hazard quartile, 4.7x
at equal region and rural class (county-block CI 1.7–11.7; at equal density the CI includes 1). About 486,000 pocket
residents are 65+. Mobile-home parks: 2.6x as often in pockets as buildings. Tribal tracts: fewer pockets (0.72x) but
2.48x the share of residents in whole one-exit settlements. The routing islands the filter creates are 2.5x as common in
the most vulnerable SVI housing-and-transport quintile as in the least. Pockets themselves are less common in the most
vulnerable SVI tracts (0.58x), so a check stratified by SVI misses the rest.</td></tr>
<tr><td>Limits</td><td>4 of the 33 sampled pockets (12%, CI 5–27%) are Overture gaps. The score claim rests on our
models of the hidden score (probe-fitted: 0.093 vs 0.083 for high-hazard tracts with over 20% vs none of their residents
in pockets) until the organisers run the query. CAL FIRE damage records show no excess destruction in pockets (0.89x):
the risk is to people leaving, not to buildings.</td></tr>
<tr><td>Reading guide</td><td>§1 the finding · §2 who acts, consequences, named places · §3 what is new · §4 evidence ·
§5 named communities and the county action list · §6 reproduction</td></tr>
</table>
<div class="quick"><b>Reproduce</b> (from the repository root, with the challenge files in <code>data/</code>; §6 lists every script with its runtime and seed)
<pre>python -I discovery/verify_findings.py     # every number on this page and in §1, from discovery/out (3 s): {passed}
python -I discovery/23_summary_figure.py   # the figure above, from the same tables (2 s)
python discovery/01_islands.py eastern-wa && python discovery/02_egress.py eastern-wa   # pockets, one region (1 min)</pre></div>
</div>"""


def build_disc(out: Path) -> None:
    """--disc: cover_discovery(), then Part II (discovery/FINDINGS.md) at zoom 1.0 with page numbers."""
    path = ROOT / "discovery" / "FINDINGS.md"
    h = md_to_html(path.read_text(encoding="utf-8"), path.parent)
    h = re.sub(r"<table><thead>(<tr><th>(?:(?!</th>).)*</th></tr>)</thead><tbody></tbody></table>",
               r'<table class="eq"><thead>\1</thead><tbody></tbody></table>', h)
    # the abstract list and the one-figure summary under the README quote repeat the cover: the PDF keeps the quote
    # and goes on to the sources
    h, n_abs = re.subn(r"(<p>The challenge's own data README describes.*?</p>\n)<ul>.*?</ul>\n"
                       r"<p><img src=\"data:image/png;base64,[A-Za-z0-9+/=]+\"><div class=\"cap\">The entry in one figure"
                       r".*?</div></p>\n", r"\1", h, count=1, flags=re.S)
    if n_abs != 1:
        raise SystemExit("FINDINGS.md: abstract list and summary figure under the README quote not found")
    body = [cover_discovery(), '<h1 class="part">Part II — Bias Discovery (Best Bias Discovery)</h1>', h]
    css = CSS + CSS_DOC.replace("Best Documentation", "Best Bias Discovery") + ".dcover img { max-height: 84mm; }\n"
    doc = (f"<!doctype html><html><head><meta charset='utf-8'><title>resist: Best Bias Discovery</title>"
           f"<style>{css}</style></head><body>{''.join(body)}</body></html>")
    page = out.with_suffix(".html")
    page.write_text(doc, encoding="utf-8")
    _print_pdf(page, out)
    print(f"{out}: {out.stat().st_size / 1e6:.2f} MB")


def _print_pdf(page: Path, out: Path) -> None:
    """Print an HTML file to PDF with headless Edge/Chrome (same procedure as main())."""
    exe = next((b for b in BROWSERS if b.exists()), None)
    if exe is None:
        raise SystemExit(f"no Chromium browser found; open {page} and print it to PDF")
    out = out.resolve()
    out.unlink(missing_ok=True)
    prof = Path(tempfile.gettempdir()) / "bb_pdf_profile"
    subprocess.run([str(exe), "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={prof}",
                    f"--print-to-pdf={out}", page.resolve().as_uri()], check=True, timeout=180, capture_output=True)
    last = -1
    for _ in range(120):
        size_now = out.stat().st_size if out.exists() else -1
        if size_now > 0 and size_now == last:
            break
        last = size_now
        time.sleep(1)
    else:
        raise SystemExit(f"no PDF after 120 s; open {page} and print it to PDF")


def build_doc(out: Path) -> None:
    """--doc: cover_documentation(), then Part I, Appendix A and Appendix B at zoom 1.0 with page numbers."""
    body = [cover_documentation()]
    for title, path in DOC_PARTS:
        h = md_to_html(path.read_text(encoding="utf-8"), path.parent)
        # the file's own first heading, when it only repeats the part title, is dropped
        m = re.match(r"<h([2-4])>(.*?)</h\1>\n?", h)
        if m and re.sub(r"<[^>]+>", "", m.group(2)).strip().lower() in title.lower():
            h = h[m.end():]
        # a one-cell table is a boxed equation
        h = re.sub(r"<table><thead>(<tr><th>(?:(?!</th>).)*</th></tr>)</thead><tbody></tbody></table>",
                   r'<table class="eq"><thead>\1</thead><tbody></tbody></table>', h)
        if path.name == "METHODOLOGY.md":       # the cover already shows the pipeline diagram: drop its copy in §1
            h = re.sub(r'<p><img src="data:image/png;base64,[^"]*"><div class="cap">Pipeline .*?</div></p>', "", h,
                       count=1, flags=re.S)
            # these tables may break across pages (header row repeated) rather than leave a page part empty
            for head in ("<h4>Glossary</h4>\n<table>", "<table><thead><tr><th>Weighting rule</th>"):
                h = h.replace(head, head.replace("<table>", '<table class="long">'), 1)
            # §2's file names stay on one line (table.data); the code names of §1's term table get a wider column
            h = h.replace("<table><thead><tr><th>Used (region", '<table class="data"><thead><tr><th>Used (region', 1)
            h = h.replace("<table><thead><tr><th>Code name</th>", '<table class="terms"><thead><tr><th>Code name</th>', 1)
        if path.name == "METHODOLOGY.md" and "<h3>Part I appendix" in h:      # Part I appendix: compact tables
            h = h.replace("<h3>Part I appendix", '<div class="appx"><h3>Part I appendix', 1) + "</div>"
        elif path.name != "METHODOLOGY.md":
            h = f'<div class="appx">{h}</div>'
        # Part I starts after the cover on a new page; the appendices follow on (no half-empty pages)
        cls = "part" if path.name == "METHODOLOGY.md" else "part cont"
        body.append(f'<h1 class="{cls}">{html.escape(title)}</h1>')
        body.append(h)
    doc = (f"<!doctype html><html><head><meta charset='utf-8'><title>resist: Best Documentation</title>"
           f"<style>{CSS}{CSS_DOC}</style></head><body>{''.join(body)}</body></html>")
    page = out.with_suffix(".html")
    page.write_text(doc, encoding="utf-8")
    _print_pdf(page, out)
    print(f"{out}: {out.stat().st_size / 1e6:.2f} MB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs" / "writeup.pdf"))
    ap.add_argument("--doc", action="store_true", help="build the Documentation PDF (docs/writeup_documentation.pdf)")
    ap.add_argument("--disc", action="store_true", help="build the Discovery PDF (docs/writeup_discovery.pdf)")
    a = ap.parse_args()
    if a.disc:
        out = ROOT / "docs" / "writeup_discovery.pdf" if a.out == ap.get_default("out") else Path(a.out)
        return build_disc(out)
    if a.doc:
        out = ROOT / "docs" / "writeup_documentation.pdf" if a.out == ap.get_default("out") else Path(a.out)
        return build_doc(out)
    body = [cover()]
    for k, (title, path) in enumerate(PARTS):
        md = path.read_text(encoding="utf-8")
        body.append(f'<h1 class="part">{html.escape(title)}</h1>')
        body.append(md_to_html(md, path.parent))
    doc = f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body>{''.join(body)}</body></html>"
    page = Path(a.out).with_suffix(".html")
    page.write_text(doc, encoding="utf-8")
    exe = next((b for b in BROWSERS if b.exists()), None)
    if exe is None:
        raise SystemExit(f"no Chromium browser found; open {page} and print it to PDF")
    out = Path(a.out).resolve()
    out.unlink(missing_ok=True)
    prof = Path(tempfile.gettempdir()) / "bb_pdf_profile"      # own profile: works while the user's browser is open
    subprocess.run([str(exe), "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={prof}",
                    f"--print-to-pdf={out}", page.resolve().as_uri()], check=True, timeout=180, capture_output=True)
    last = -1                                 # msedge.exe hands the job to a background process and returns at once
    for _ in range(120):
        size_now = out.stat().st_size if out.exists() else -1
        if size_now > 0 and size_now == last:
            break
        last = size_now
        time.sleep(1)
    else:
        raise SystemExit(f"no PDF after 120 s; open {page} and print it to PDF")
    size = out.stat().st_size / 1e6
    print(f"{a.out}: {size:.2f} MB (form limit 10 MB)")


if __name__ == "__main__":
    main()

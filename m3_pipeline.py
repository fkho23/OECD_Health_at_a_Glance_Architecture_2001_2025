"""Information architecture of OECD Health at a Glance, 2001-2025: full analysis from extracted blocks to tables.

Inputs (folder INP): blocks/<DOC>.jsonl, heading_candidates.json (printed contents), pdf_bookmarks.json (PDF outlines),
m3_document_profiles.csv (areas, words), m3p6_abc_long_13ed.csv (link annotations). Outputs: CSV tables in OUT.
Run:  python m3_pipeline.py INP OUT
"""
import sys, os, re, json, difflib, itertools, collections, random, math
import numpy as np, pandas as pd
from scipy.stats import kruskal, kendalltau, rankdata

INP = globals().get("INP") or sys.argv[1]; OUT = globals().get("OUT") or sys.argv[2]; os.makedirs(OUT, exist_ok=True)
D = [f"P{i:02d}_HAG{2001 + 2 * (i - 1)}" for i in range(1, 14)]; YR = [int(d[-4:]) for d in D]
TOC = json.load(open(f"{INP}/heading_candidates.json", encoding="utf-8")); BM = json.load(open(f"{INP}/pdf_bookmarks.json", encoding="utf-8"))
PROF = pd.read_csv(f"{INP}/m3_document_profiles.csv"); NPG = PROF.set_index("document_id").pages; ABC = pd.read_csv(f"{INP}/m3p6_abc_long_13ed.csv")
BL = {d: [x for x in map(json.loads, open(f"{INP}/blocks/{d}.jsonl", encoding="utf-8")) if x["record_type"] == "block"] for d in D}

# ---------- 1. contents hierarchy: level of every printed entry from the PDF outline ----------
norm = lambda s: re.sub(r"\s+", " ", re.sub(r"^(chapter |part )?[ivx\d.]*[. ]+(?=[a-z])", "", re.sub(r"[^a-z0-9 .]", " ", s.lower()))).strip()
sim = lambda a, b: difflib.SequenceMatcher(None, a, b).ratio()
HEADER = re.compile("health at a glance", re.I)                       # running heads that leaked into the contents
# entries without an outline match (titles broken over two lines etc.): assigned by inspection, approved by F.K. on 6 Dec 2026
MANUAL = {("P01", 29): 1, ("P02", 43): 1, ("P03", 16): 2, ("P03", 46): 1, ("P04", 60): 1, ("P05", 89): 1, ("P07", 1): 1, ("P08", 13): 2, ("P09", 9): 1,
          ("P09", 12): 2, ("P09", 13): 2, ("P10", 2): 1, ("P10", 9): 2, ("P10", 14): 2, ("P10", 15): 2, ("P10", 78): 2, ("P11", 10): 2, ("P13", 17): 2}

def outline_level(d, e):
    best = (0, None)
    for b in BM.get(d) or []:
        s = sim(norm(e["title"].strip()), norm(b[1])) - (0 if abs((b[2] or 0) - (e.get("mapped_physical_page") or 0)) <= 4 else .05)
        if s > best[0] + 1e-9: best = (s, b)
    return best[1][0] if best[0] >= .8 else None

def contents(d):
    out = []
    for i, e in enumerate(TOC[d]["printed_toc"]):
        t = e["title"].strip()
        if HEADER.match(t): continue
        if d[:3] == "P06":                                               # 2011: PDF without outline -> printed numbering
            l = 1 if re.match(r"^\d+\. [A-Z]", t) or t in ("Introduction", "List of Acronyms", "Bibliography") or t.startswith(("Health System Char", "Data Sources for Non")) else 2; rule = "numbering"
        elif (d[:3], i) in MANUAL: l, rule = MANUAL[(d[:3], i)], "manual"
        else:
            o = outline_level(d, e); rule = "outline"
            l = (2 if t.startswith("References") else None) if o is None else (1 if o == 1 else 2)
        if d[:3] == "P05" and t == "Introduction" and len(out) > 3: l = 2   # chapter introduction
        assert l, (d, i, t)
        out.append((i, l, t, e["printed_page"], e.get("mapped_physical_page"), rule))
    return out
CT = {d: contents(d) for d in D}
pd.DataFrame([dict(document_id=d, toc_index=i, level=l, title=t, printed_page=p, mapped_page=m, rule=r) for d in D for i, l, t, p, m, r in CT[d]]).to_csv(f"{OUT}/S1_contents_levels.csv", index=False)

# ---------- 2. tree edit distance (Zhang-Shasha, unit costs, labels = level) ----------
class N:
    def __init__(s, l): s.l = l; s.c = []
def tree(levels):
    r = N(0); n = 1
    for l in levels: (r if l == 1 or not r.c else r.c[-1]).c.append(N(l)); n += 1
    return r, n
def ted(A, B):
    def prep(r):
        L, lm = [], []
        def go(x):
            f = None
            for c in x.c:
                g = go(c); f = g if f is None else f
            i = len(L); L.append(x.l); lm.append(i if f is None else f); return lm[i]
        go(r); return L, lm, sorted({v: i for i, v in enumerate(lm)}.values())
    a, la, ka = prep(A); b, lb, kb = prep(B); T = np.zeros((len(a), len(b)))
    for i in ka:
        for j in kb:
            m, n = i - la[i] + 2, j - lb[j] + 2; f = np.zeros((m, n)); f[:, 0] = range(m); f[0, :] = range(n)
            for x in range(1, m):
                for y in range(1, n):
                    p, q = la[i] + x - 1, lb[j] + y - 1
                    if la[p] == la[i] and lb[q] == lb[j]:
                        f[x, y] = min(f[x-1, y] + 1, f[x, y-1] + 1, f[x-1, y-1] + (a[p] != b[q])); T[p, q] = f[x, y]
                    else: f[x, y] = min(f[x-1, y] + 1, f[x, y-1] + 1, f[la[p] - la[i], lb[q] - lb[j]] + T[p, q])
    return T[-1, -1]
def mk(s):
    n = N(s[0]); n.c = [mk(k) for k in s[1:]]; return n
assert ted(mk(["f", ["d", ["a"], ["c", ["b"]]], ["e"]]), mk(["f", ["c", ["d", ["a"], ["b"]]], ["e"]])) == 2   # published example
def series(levels, denom="max"):
    out = []
    for a, b in zip(D[:-1], D[1:]):
        (ta, na), (tb, nb) = tree(levels[a]), tree(levels[b]); out.append(ted(ta, tb) / (max(na, nb) if denom == "max" else na + nb))
    return out
AUX = re.compile(r"^(references|introduction|foreword|bibliograph|reader|executive|editorial|list of|annex|acknowledg)", re.I)
LV = {d: [x[1] for x in CT[d]] for d in D}
SPEC = {"main": series(LV), "sum_of_sizes": series(LV, "sum"), "chapters_only": series({d: [l for l in LV[d] if l == 1] for d in D}),
        "without_auxiliary_entries": series({d: [x[1] for x in CT[d] if not AUX.match(x[2])] for d in D}),
        "without_18_manual_entries": series({d: [x[1] for x in CT[d] if x[5] != "manual"] for d in D})}
TED = pd.DataFrame(SPEC, index=[f"{a[-4:]}-{b[-4:]}" for a, b in zip(D[:-1], D[1:])]).round(3)
TED["nodes_from"] = [len(LV[d]) + 1 for d in D[:-1]]; TED["nodes_to"] = [len(LV[d]) + 1 for d in D[1:]]
TED["size_difference_share"] = ((TED.nodes_to - TED.nodes_from).abs() / TED[["nodes_from", "nodes_to"]].max(axis=1)).round(3)

# ---------- 3. section types by page span ----------
CH = {d: [(x[2], x[4]) for x in CT[d] if x[1] == 1] if d[:3] == "P06" else [(re.sub("[\x00-\x1f]", "", b[1]), b[2]) for b in BM[d] if b[0] == 1] for d in D}
THEM = ("what has driven", "pharmaceutical spending trend", "measuring what matter", "the health impact of", "digital health at", "which diseases")
def stype(t):
    s = t.strip().lower()
    if re.search("^annex|^bibliograph|^additional info|^health system char|^data sources", s): return "annex"
    if any(k in s for k in THEM): return "thematic"
    if "indicator overview" in s or "dashboards of" in s: return "dashboard"
    return "indicator" if re.match(r"^(chapter |part )?(\d+|[ivx]+)[. ]", s) else "front"
def spans(d): return [(t, p, (CH[d][i+1][1] if i + 1 < len(CH[d]) else NPG[d] + 1)) for i, (t, p) in enumerate(CH[d])]
ct = lambda s: re.sub(r"\s+", " ", re.sub(r"^(chapter |part )?(\d+|[ivx]+)[. ]+", "", re.sub(r"[^a-z0-9 .]", " ", s.lower()))).strip()
rows, CHN = [], {}
for d in D:
    c = collections.Counter(front=CH[d][0][1] - 1)
    for t, a, z in spans(d): c[stype(t)] += z - a
    assert sum(c.values()) == NPG[d]
    CHN[d] = [ct(t) for t, _ in CH[d] if stype(t) in ("indicator", "thematic", "dashboard")]
    rows.append(dict(year=int(d[-4:]), pages=int(NPG[d]), **{f"pages_{k}": c[k] for k in ("front", "dashboard", "thematic", "indicator", "annex")}, chapters=len(CHN[d])))
R = pd.DataFrame(rows)
TED["chapters_continued"] = [sum(max(sim(x, y) for y in CHN[b]) >= .8 for x in CHN[a]) for a, b in zip(D[:-1], D[1:])]; TED["chapters_from"] = [len(CHN[d]) for d in D[:-1]]
TED.to_csv(f"{OUT}/S2_tree_edit_distance.csv")

# ---------- 4. indicator units: length and layout regularity ----------
TYPES = ["body", "heading", "subheading", "indicator_definition", "chart", "table", "figure_caption", "footnote"]
U = []; unitrows = []
for d in D:
    byp = collections.defaultdict(collections.Counter)
    for b in BL[d]:
        a = b["bounding_box"]; byp[b["physical_page"]][b["block_type"]] += max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    sp = [(a, z) for t, a, z in spans(d) if stype(t) == "indicator"]; st = {}
    for i, l, t, pp, mp, r in CT[d]:
        if l != 2 or t.startswith(("References", "Introduction")): continue
        c = [] if d[:3] == "P06" else [(sim(norm(t), norm(b[1])), b) for b in BM[d] if b[0] > 1 and any(a <= b[2] < z for a, z in sp)]
        c = [(s, b) for s, b in c if s >= .8]; top = max([s for s, b in c], default=0); c = [b for s, b in c if s >= top - .02]   # best title match inside indicator chapters
        pg = min(c, key=lambda b: abs(b[2] - (mp or b[2])))[2] if c else mp
        if pg and any(a <= pg < z for a, z in sp): st.setdefault(pg, t)
    S = sorted(st); Ln, V = [], []
    for s in S:
        z = min([q for q in S if q > s] + [z for a, z in sp if a <= s < z]); Ln.append(z - s); last = not any(q > s and q == z for q in S)
        extra = []                                                        # pages after the second page of a chapter's last unit: blank, references or back cover?
        for p in range(s + 2, z) if last else []:
            tx = [b["cleaned_text"] for b in BL[d] if b["physical_page"] == p and b["block_type"] in ("body", "heading", "subheading", "indicator_definition", "chart", "figure_caption", "bibliography")]
            w_ = sum(len(x.split()) for x in tx); extra.append("references" if any(re.match(r"\s*references", x, re.I) for x in tx) else "blank" if w_ < 40 else "back_cover" if p >= NPG[d] - 2 else "other")
        unitrows.append(dict(year=int(d[-4:]), title=st[s], first_page=s, length_pages=int(z - s), last_in_chapter=last, pages_after_second=";".join(extra)))
        if 1 <= z - s <= 6:
            c = collections.Counter(); [c.update(byp[p]) for p in range(s, z)]; v = np.array([c[k] for k in TYPES], float)
            if v.sum(): V.append(v / np.linalg.norm(v))
    cs = [float(a @ b) for a, b in itertools.combinations(V, 2)]
    U.append(dict(units=len(S), units_two_pages=sum(x == 2 for x in Ln), unit_median_length=float(np.median(Ln)), layout_regularity=np.mean(cs)))
R = pd.concat([R, pd.DataFrame(U)], axis=1); UR = pd.DataFrame(unitrows); UR.to_csv(f"{OUT}/S3_indicator_units.csv", index=False)

# ---------- 5. references in running text, and the distance to the object they name ----------
NUM = r"(?:[A-Z]\.)?(?:\d+|[IVX]+)(?:\.\d+)+"
OBJ = re.compile(r"\b(figure|chart|graph|table)s?\s+(" + NUM + ")", re.I)
SEC = re.compile(r"\bsee (?:also )?(?:the )?(?:chapter|section|annex|box|indicator|part)\b|\bin chapter \d+\b|\bbox \d+\.\d+", re.I)
FIRST = re.compile(r"\bsee (?:also )?(?:chapter|section|annex|figure|table|box|indicator|the indicator|part)\b|\b(?:figure|table|box) \d+\.\d+\b|\bin chapter \d+\b|\bannex [a-z]\b", re.I)  # first pattern, without 'chart'
BAD = re.compile(r"(shows?|presents?|reveals?|illustrates?|provides?|and|indicates?)\b|\(")
X = []
for d in D:
    body = [b for b in BL[d] if b["block_type"] == "body"]; text = " ".join(b["cleaned_text"] for b in body); w = len(text.split())
    ins = lambda p: any(a <= p < z for t, a, z in spans(d) if stype(t) == "indicator"); anx = min([a for t, a, z in spans(d) if stype(t) == "annex"] + [10**6]); cap = {}
    for ty in ("figure_caption", "headings", "body"):
        for b in BL[d]:
            if b["block_type"] not in (("heading", "subheading") if ty == "headings" else (ty,)): continue
            s = b["cleaned_text"]; m = re.match(r"^\s*(?:(figure|chart|graph|table)s?\s+)?(" + NUM + r")[.\s]+(.*)", s, re.I)
            if not m or (ty != "figure_caption" and not m.group(1)) or BAD.match(m.group(3)) or (ty == "body" and len(s) > 220): continue
            cap.setdefault(("T" if (m.group(1) or "").lower().startswith("table") else "F", m.group(2).upper()), b["physical_page"])
    c = collections.Counter(words=w, obj_all=len(OBJ.findall(text)), sec_all=len(SEC.findall(text)), first_pattern=len(FIRST.findall(text)), chart=len(re.findall(r"\bcharts? " + NUM, text, re.I)), figure=len(re.findall(r"\bfigures? " + NUM, text, re.I)))
    for b in body:
        if not ins(b["physical_page"]): continue
        for m in OBJ.finditer(b["cleaned_text"]):
            t = "T" if m.group(1).lower().startswith("table") else "F"; k = m.group(2).upper(); c["n" + t] += 1
            pg = cap.get((t, k)) or (cap.get(("F", k)) if t == "T" and not k.startswith("A") else None)
            if pg is None: c["unresolved" + t] += 1; continue
            q = abs(pg - b["physical_page"]); c["near" + t] += q <= 1; c["same" + t] += q == 0; c["annex" + t] += pg >= anx
    lk = set()
    for b in BL[d]:
        if b["block_type"] == "bibliography": continue                   # 12-digit OECD DOIs in reference lists are publications, not data links
        s = b["cleaned_text"]; lk |= {m for m in re.findall(r"10\.1787/(\d{11,12})(?![\d-])", s) if not m.startswith("978")} | {m.lower() for m in re.findall(r"stat\.link/([a-z0-9]+)", s, re.I)}
    c["links_printed"] = len(lk); X.append(dict(c)); json.dump(sorted(lk), open(f"{OUT}/links_{d[-4:]}.json", "w"))
X = pd.DataFrame(X).fillna(0).astype(int); R = pd.concat([R, X], axis=1)
nav = ABC.pivot(index="year", columns="variable", values="value")
ann = pd.to_numeric(nav.C_statlinks) + np.where(np.array(YR) <= 2009, pd.to_numeric(nav.C_doi_links), 0)   # 2005-2009: 12-digit StatLink DOIs were filed as plain DOI links
R["links_clickable"] = ann.values.astype(int); R["links"] = R[["links_printed", "links_clickable"]].max(axis=1)
for k in ("text_words", "words_per_page", "words_per_100k_pt2", "text_area_share", "visual_area_share"): R[k] = PROF[k]

# ---------- 6. outcomes and edition-level statistics ----------
O = pd.DataFrame(dict(year=R.year, pages=R.pages, share_indicator=R.pages_indicator / R.pages, share_annex=R.pages_annex / R.pages, share_dashboard_thematic=(R.pages_dashboard + R.pages_thematic) / R.pages,
    units=R.units, units_per_100_pages=100 * R.units / R.pages, share_two_page_units=R.units_two_pages / R.units, layout_regularity=R.layout_regularity,
    words_per_100k_pt2=R.words_per_100k_pt2, text_area_share=R.text_area_share, visual_area_share=R.visual_area_share,
    refs_objects_10k=1e4 * R.obj_all / R.words, refs_sections_10k=1e4 * R.sec_all / R.words, share_figures_near=R.nearF / (R.nF - R.unresolvedF), links_per_100_pages=100 * R.links / R.pages))
O.to_csv(f"{OUT}/S4_outcomes_by_edition.csv", index=False); R.to_csv(f"{OUT}/S4_counts_by_edition.csv", index=False)
def exact_kw(x, sizes):
    """exhaustive permutation distribution of the Kruskal-Wallis H (ties handled through ranks; H is monotone in the sum of R_j^2/n_j)."""
    r = rankdata(x); n = len(x); idx = range(n)
    stat = lambda g: sum(sum(r[i] for i in k) ** 2 / len(k) for k in g)
    obs = stat([range(sum(sizes[:j]), sum(sizes[:j+1])) for j in range(len(sizes))]); ge = tot = 0; R_ = r.sum()
    for a in itertools.combinations(idx, sizes[0]):
        rest = [i for i in idx if i not in a]; sa = sum(r[i] for i in a); ta = sa ** 2 / sizes[0]
        for b in itertools.combinations(rest, sizes[1]):
            sb = sum(r[i] for i in b); t = ta + sb ** 2 / sizes[1] + (R_ - sa - sb) ** 2 / sizes[2]; tot += 1; ge += t >= obs - 1e-9
    return ge / tot, tot
def bh(p):
    p = np.array(p); o = np.argsort(p); m = len(p); q = np.empty(m); q[o] = np.minimum.accumulate((p[o] * m / np.arange(1, m + 1))[::-1])[::-1]; return np.minimum(q, 1)
def holm(p):
    p = np.array(p); o = np.argsort(p); m = len(p); q = np.empty(m); q[o] = np.maximum.accumulate(p[o] * (m - np.arange(m))); return np.minimum(q, 1)
def perm_tau(y, x, B=100000, seed=2026):
    t0 = kendalltau(y, x).statistic; rng = np.random.default_rng(seed); n = len(x); iu = np.triu_indices(n, 1); sx = np.sign(np.subtract.outer(x, x)); obs = abs(sum(-sx[iu])); ge = 0
    for s in range(0, B, 5000):
        P = np.argsort(rng.random((5000, n)), axis=1); xp = np.asarray(x)[P]; k = np.sign(xp[:, iu[1]] - xp[:, iu[0]]).sum(axis=1); ge += (np.abs(k) >= obs - 1e-9).sum()
    return t0, (ge + 1) / (B + 1)
PER = {"main_2001-07/2009-15/2017-25": (4, 4, 5), "alt_2001-07/2009-13/2015-25": (4, 3, 6), "alt_2001-05/2007-13/2015-25": (3, 4, 6)}
outs = [c for c in O.columns if c != "year"]; ST = []
for name, sz in PER.items():
    res = []
    for c in outs:
        x = O[c].round(10).values; g = np.split(x, np.cumsum(sz)[:-1]); H = kruskal(*g).statistic; p, tot = exact_kw(x, sz)
        res.append(dict(specification=name, outcome=c, mean_1=g[0].mean(), mean_2=g[1].mean(), mean_3=g[2].mean(), H=H, eta2_H=(H - 2) / (13 - 3), exact_p=p, assignments=tot))
    res = pd.DataFrame(res); res["BH_q"] = bh(res.exact_p); res["Holm_p"] = holm(res.exact_p); ST.append(res)
ST = pd.concat(ST); tau = pd.DataFrame([dict(outcome=c, **dict(zip(("tau_b", "tau_perm_p"), perm_tau(YR, O[c].round(10).values)))) for c in outs]); tau["tau_BH_q"] = bh(tau.tau_perm_p)
ST = ST.merge(tau, on="outcome"); ST.to_csv(f"{OUT}/S5_statistics.csv", index=False)

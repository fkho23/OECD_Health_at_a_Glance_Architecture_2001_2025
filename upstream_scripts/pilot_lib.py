"""FAZ 5 - Pilot analizler için ortak yardımcılar (veri bir kez çıkarılır: 03_SHARED_DATA/blocks/<DOC>.jsonl, blockx v0.2).
Bölüm türü: basılı içindekiler (heading_candidates.json) + gösterge tanımı yoğunluğundan KURAL TABANLI ÖNERİ; insan onayı YOK."""
import os, re, json, csv, collections, functools
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
PILOT = ["P01_HAG2001", "P04_HAG2007", "P07_HAG2013", "P10_HAG2019", "P11_HAG2021", "P13_HAG2025"]
ALL13 = [f"P{i:02d}_HAG{2001 + 2 * (i - 1)}" for i in range(1, 14)]
YEAR = {d: int(d[-4:]) for d in ALL13}
CORE5 = ["P01_HAG2001", "P04_HAG2007", "P07_HAG2013", "P10_HAG2019", "P13_HAG2025"]   # talimat: 5 rapor; 2021 COVID analizlerine ek
TEXT_TYPES = {"body", "heading", "subheading"}
SEED = 20261206

@functools.lru_cache(None)
def load(did):
    R = collections.defaultdict(list)
    for l in open(os.path.join(ROOT, "03_SHARED_DATA/blocks", f"{did}.jsonl"), encoding="utf-8"):
        r = json.loads(l); R[r["record_type"]].append(r)
    return dict(R)

@functools.lru_cache(None)
def validation_pages():
    """Doğrulama örneklemindeki sayfalar (algoritma ayarında KULLANILMAZ; KWIC/örnek seçiminde dışlanır)."""
    s = set()
    for r in csv.DictReader(open(os.path.join(ROOT, "02_METADATA/validation_sample.csv"), encoding="utf-8")):
        s.add((r["document_id"], int(r["physical_page"])))
    return frozenset(s)

@functools.lru_cache(None)
def codebook_example_pages():
    s = set()
    for f in ["STUDY_01_CONCEPTUAL", "STUDY_02_DISCOURSE", "STUDY_03_ARCHITECTURE", "STUDY_04_INDICATORS"]:
        t = open(os.path.join(ROOT, "05_STUDIES", f, "CODEBOOK.csv"), encoding="utf-8").read()
        for d, p in re.findall(r"\[(P\d\d_HAG\d{4}) s\.(\d+)\]", t): s.add((d, int(p)))
    return frozenset(s)

FRONT = re.compile(r"foreword|acknowledg|table of contents|^health at a glance|édition|preface|abbreviations", re.I)
OVER = re.compile(r"executive summary|editorial|^introduction|indicator overview|dashboard|trends$|key findings|summary", re.I)
ANNEX = re.compile(r"annex|bibliograph|references|^notes$|glossary|reader.s guide|statistical annex|currencies|main fields covered", re.I)
CHAP = re.compile(r"^(chapter\s+\d+|\d+\s*\.?\s*[A-Za-z])", re.I)
FIRSTSUB = re.compile(r"^\d+\.1\.?\s")
NOISE = re.compile(r"^health at a glance", re.I)
SUBNUM = re.compile(r"^\d+\.\d+\.?\s")

@functools.lru_cache(None)
def section_type_by_page(did):
    """Sayfa -> (section_type, chapter_title). Kural tabanlı öneri; status=auto_unverified."""
    cand = json.load(open(os.path.join(ROOT, "03_SHARED_DATA/heading_candidates.json"), encoding="utf-8"))[did]["printed_toc"]
    R = load(did); npages = max(b["physical_page"] for b in R["block"])
    defp = {b["physical_page"] for b in R["block"] if b["block_type"] == "indicator_definition"}
    ents = [e for e in cand if e.get("mapped_physical_page")]
    # TOC sırasına göre bölüm (chapter) bağlamı
    lab, chap = [], None
    for i, e in enumerate(ents):
        t = e["title"].strip(); nxt2 = [x["title"].strip() for x in ents[i + 1:i + 3]]
        if chap is not None and NOISE.search(t): continue          # mizanpaj başlığı TOC'a sızmış
        if ANNEX.search(t): lab.append((e, "annex_methodology", t)); continue
        if FRONT.search(t) and chap is None: lab.append((e, "front_matter", t)); continue
        is_chap = (CHAP.match(t) and not SUBNUM.match(t)) or (not SUBNUM.match(t) and any(FIRSTSUB.match(x) for x in nxt2) and not (chap and OVER.search(t)))
        if re.search(r"indicator overview|dashboard|trends$", t, re.I):
            chap = t; lab.append((e, "CHAPTER", chap)); continue
        if OVER.search(t) and chap is None and not CHAP.match(t):
            lab.append((e, "executive_summary_overview", t)); continue
        if is_chap: chap = t
        lab.append((e, "CHAPTER", chap or t))
    # monoton sayfa temizliği
    clean, mx = [], 0
    for e, ty, c in lab:
        p = e["mapped_physical_page"]
        if p >= mx: clean.append((p, ty, c)); mx = p
    # bölüm türü: tanım kutusu yoğunluğu ile gösterge/tematik ayrımı
    pages_of = collections.defaultdict(set)
    for k, (p, ty, c) in enumerate(clean):
        end = clean[k + 1][0] if k + 1 < len(clean) else npages + 1
        if ty == "CHAPTER": pages_of[c] |= set(range(p, max(p + 1, end)))
    ctype = {}
    for c, ps in pages_of.items():
        share = len(ps & defp) / max(1, len(ps))
        ctype[c] = "indicator_chapter" if share >= 0.2 else ("executive_summary_overview" if OVER.search(c) else "thematic_editorial_chapter")
    out = {}
    first = clean[0][0] if clean else 1
    for p in range(1, npages + 1):
        if p < first: out[p] = ("front_matter", "")
    for k, (p, ty, c) in enumerate(clean):
        end = clean[k + 1][0] if k + 1 < len(clean) else npages + 1
        for q in range(p, max(p + 1, end)):
            out[q] = (ctype[c] if ty == "CHAPTER" else ty, c if ty == "CHAPTER" else c)
    return out

TOK = re.compile(r"[^\W\d_][^\W\d_’'\-]*[^\W\d_]|[^\W\d_]")   # Unicode harfler (ör. Türkiye)
def norm_text(t):
    t = t.lower().replace("‑", "-").replace("‐", "-").replace("–", " ").replace("’", "'")
    return t
def tokens(t): return TOK.findall(norm_text(t))

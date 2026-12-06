"""blockx.py - Düzen farkındalıklı, blok düzeyi PDF çıkarma kütüphanesi (Faz 1B, sürüm 0.1.0).

Tasarım ilkeleri
- Kaynak PDF yalnızca okunur. Ham metin (raw_text) hiçbir dönüşüm yapılmadan saklanır.
- cleaned_text yalnızca kayıtlı, geri izlenebilir dönüşümlerle üretilir (transformations alanı).
- Olumsuzluk, kiplik, zamir, noktalama ve anlamlı tireler SİLİNMEZ; temizleme kelime/karakter silmez,
  yalnızca (a) satır sonu tirelemesi birleştirme, (b) ligatür açma, (c) yumuşak tire kaldırma,
  (d) PUA/kontrol karakterlerini görünür belirteçlere çevirme, (e) boşluk normalleştirme yapar.
- Tüm sınıflandırmalar kural tabanlıdır ve 'unverified' durumdadır; insan doğrulaması gerektirir.
"""
import re, collections, statistics, unicodedata, difflib
import pymupdf

SCHEMA_VERSION = "0.2.3"
EXTRACTION_METHOD = f"pymupdf-{pymupdf.VersionBind}:dict+rules-v0.2.3"

LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}
CAPTION_RE = re.compile(r"^\s*(Figure|Chart|Graph|Fig\.|Table|Box|Map|Infographic)\s+[A-Z]?\d+[\.\d]*[A-Za-z]?\b")
NUMCAP_RE = re.compile(r"^\s*\d{1,2}\.\d{1,2}\.\d{1,2}\.?\s*[A-Z]")          # 2007-2017 tipi "2.10.1. ..." şekil/tablo başlığı
NUMCAP2_RE = re.compile(r"^\s*\d{1,2}\.\d{1,2}\.\s+[A-Z]")                  # v0.2.2: 2015-2017 tipi "3.2. Life expectancy ..." (kalın, gövde puntosunda) şekil başlığı
SOURCE_RE = re.compile(r"^\s*(Source|Sources|Note|Notes)\s*:", re.I)
DEFHEAD_RE = re.compile(r"^\s*(Definitions?(\s+and\s+(comparability|deviations|methodology))?|Data limitations|Comparability)\s*$", re.I)
RUNHEAD_RE = re.compile(r"^\s*(\d{1,2}\.\s*)?[A-Z][A-Z0-9 ,\-\u2013:&'()]{3,}$")
REFHEAD_RE = re.compile(r"^\s*(References|Bibliography|Further reading)\s*$", re.I)
FOOTNOTE_RE = re.compile(r"^\s*(\d{1,2}|\*{1,3}|[a-z])[\.\)]?\s+\S")
STATLINK_RE = re.compile(r"(https?://)?(dx\.)?doi\.org/10\.1787/888\d+|StatLink", re.I)
TERMINAL = tuple('.!?:;)"”’')

def _bold(span):
    f = span.get("font", "")
    return bool(span.get("flags", 0) & 16) or bool(re.search(r"Bold|Black|Heavy|Semibold|Demi", f, re.I))

def _norm_hf(s):
    return re.sub(r"\d+", "#", re.sub(r"\s+", "", s.strip().lower()))

# ---------------------------------------------------------------- doc profile
def _join_spans(spans):
    """v0.2.1: boşluk karakterleri ayrı span olarak kodlanmış PDF'lerde (ör. P07_HAG2013) boşluk span'leri elendiğinde
    sözcükler birleşiyordu. Ardışık span'ler arasında yatay boşluk > 0.15 x punto ise ve iki tarafta boşluk yoksa ' ' eklenir."""
    out = ""
    for i, s in enumerate(spans):
        t = s["text"]
        if i and out and not out[-1].isspace() and not t[:1].isspace():
            prev = spans[i - 1]; gap = s["bbox"][0] - prev["bbox"][2]
            if gap > 0.15 * max(s.get("size", 1), prev.get("size", 1)): out += " "
        out += t
    return out

def doc_profile(doc, max_pages=None):
    """Belge düzeyi profil: gövde punto, başlık punto kademeleri, tekrar eden üst/alt bilgi, sözlük."""
    size_chars = collections.Counter(); hf = collections.Counter(); vocab = collections.Counter()
    head_sizes = collections.Counter(); line_sizes = collections.Counter(); n = doc.page_count if not max_pages else min(max_pages, doc.page_count)
    for i in range(n):
        p = doc[i]; H = p.rect.height
        txt = p.get_text("text")
        vocab.update(re.findall(r"[A-Za-z][A-Za-z\-]*[A-Za-z]", txt))
        for b in p.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                t = _join_spans([s for s in l["spans"] if s["text"].strip()]).strip()
                if not t: continue
                y0, y1 = l["bbox"][1], l["bbox"][3]
                if y1 < 0.08 * H or y0 > 0.92 * H: hf[_norm_hf(t)] += 1
                for s in l["spans"]:
                    if s["text"].strip(): size_chars[round(s["size"], 1)] += len(s["text"])
                sp = [s for s in l["spans"] if s["text"].strip()]
                if sp: line_sizes[round(max(sp, key=lambda s: len(s["text"]))["size"], 1)] += 1
    body = size_chars.most_common(1)[0][0] if size_chars else 9.0
    # başlık kademeleri: gövde*1.18 üzerindeki ve belgede en az 3 satırda kullanılan puntolar (kapak/ayraç gibi
    # tekil dev puntolar kademe sayılmaz); en büyük = düzey 1, en fazla 4 düzey
    for sz, c in line_sizes.items():
        if sz >= body * 1.18 and c >= 3: head_sizes[sz] = c
    levels = sorted(head_sizes, reverse=True)[:6]
    recurring = {k for k, v in hf.items() if v >= max(3, 0.15 * n)}
    return dict(body_size=body, heading_sizes=levels, recurring_hf=recurring, vocab=vocab, pages=n)

# ---------------------------------------------------------------- cleaning
def clean_lines(lines, vocab):
    """Satırları birleştir; dönüşüm kaydı döndür. Kelime/noktalama silmez."""
    log = []; out = ""
    for k, line in enumerate(lines):
        line = line.replace(" ", " ")
        if out == "":
            out = line.rstrip(); continue
        m = re.search(r"([A-Za-z]+)-$", out)
        n = re.match(r"([a-z][A-Za-z]*)", line.lstrip())
        if m and n:
            a, b = m.group(1), n.group(1)
            joined, hyph = a + b, a + "-" + b
            if vocab.get(hyph, 0) > 0 and vocab.get(joined, 0) == 0:
                out = out + line.lstrip(); log.append(f"keep_compound_hyphen:{hyph}")
            elif vocab.get(joined, 0) > 0:
                out = out[:-1] + line.lstrip(); log.append(f"dehyphenate:{hyph}->{joined}")
            else:
                out = out + line.lstrip(); log.append(f"hyphen_uncertain_kept:{hyph}")
        else:
            out = out + " " + line.strip()
    t = out
    if "­" in t: log.append(f"soft_hyphen_removed:{t.count(chr(173))}"); t = t.replace("­", "")
    for lg, rep in LIGATURES.items():
        if lg in t: log.append(f"ligature:{lg}->{rep}x{t.count(lg)}"); t = t.replace(lg, rep)
    pua = [ch for ch in t if unicodedata.category(ch) == "Co"]
    if pua:
        log.append("pua_tokenized:" + ",".join(sorted({f"U+{ord(c):04X}" for c in pua})))
        t = "".join(f"⟦U+{ord(c):04X}⟧" if unicodedata.category(c) == "Co" else c for c in t)
    ctrl = [ch for ch in t if unicodedata.category(ch) == "Cc" and ch not in "\n\t"]
    if ctrl:
        log.append("control_tokenized:" + ",".join(sorted({f"{ord(c):02X}" for c in ctrl})))
        t = "".join(f"⟦CTRL:{ord(c):02X}⟧" if (unicodedata.category(c) == "Cc" and c not in "\n\t") else c for c in t)
    t2 = re.sub(r"[ \t]+", " ", t).strip()
    if t2 != t: log.append("whitespace_normalized")
    return t2, log

# ---------------------------------------------------------------- page extraction
def _graphic_regions(page):
    regs = []
    W, H = page.rect.width, page.rect.height
    try:
        for r in page.cluster_drawings():
            if r.width * r.height > 0.01 * W * H and not (r.width > 0.95 * W and r.height > 0.95 * H):
                regs.append(pymupdf.Rect(r))
    except Exception:
        pass
    imgs = []
    for im in page.get_image_info():
        r = pymupdf.Rect(im["bbox"]) & page.rect
        if r.width * r.height > 0.005 * W * H: imgs.append(r)
    return regs, imgs

def _inside(r, R, frac=0.6):
    i = r & R
    return (i.width * i.height) >= frac * max(1e-6, r.width * r.height) if not i.is_empty else False

def extract_page(doc, pno, prof, doc_id, year, printed_page=None, with_tables=True):
    page = doc[pno]; W, H = page.rect.width, page.rect.height
    body = prof["body_size"]; hsz = prof["heading_sizes"]
    regs, imgs = _graphic_regions(page)
    tabs = []
    if with_tables:
        try:
            for t in page.find_tables().tables:
                cells = [c for row in t.extract() for c in row]
                fill = sum(1 for c in cells if c and str(c).strip()) / max(1, len(cells))
                tb = pymupdf.Rect(t.bbox)
                if any(_inside(tb, R, 0.5) for R in regs): continue   # grafik bölgesindeki ızgara = grafik
                if t.col_count >= 2 and t.row_count >= 3 and fill >= 0.5:
                    tabs.append(pymupdf.Rect(t.bbox))      # seyrek ızgaralar (grafik eksenleri) tablo sayılmaz
        except Exception: tabs = []
    units = []
    for b in page.get_text("dict")["blocks"]:
        if b.get("type") != 0: continue
        cur = None
        for l in b["lines"]:
            spans = [s for s in l["spans"] if s["text"].strip()]
            if not spans: continue
            # overprint: aynı metin + neredeyse aynı kutu -> yinelenen span
            uniq, seen = [], []
            for s in spans:
                key = (s["text"], tuple(round(v) for v in s["bbox"]))
                if key in seen: continue
                seen.append(key); uniq.append(s)
            dropped = len(spans) - len(uniq)
            text = _join_spans(uniq)
            sz = max(uniq, key=lambda s: len(s["text"]))["size"]
            bold = sum(len(s["text"]) for s in uniq if _bold(s)) > 0.6 * len(text)
            style = (round(sz, 1), bold)
            if cur is None or cur["style"] != style:
                cur = dict(style=style, lines=[], bbox=pymupdf.Rect(l["bbox"]), fonts=set(), overprint=0)
                units.append(cur)
            cur["lines"].append(text); cur["bbox"] |= pymupdf.Rect(l["bbox"]); cur["overprint"] += dropped
            cur["fonts"].update(s["font"] for s in uniq)
    dedup, seenu = [], {}
    for u in units:
        key = ("\n".join(u["lines"]), tuple(round(v) for v in u["bbox"]))
        if key in seenu: seenu[key]["overprint_blocks"] = seenu[key].get("overprint_blocks", 0) + 1; continue
        seenu[key] = u; dedup.append(u)
    units = dedup
    blocks = []
    for u in units:
        raw = "\n".join(u["lines"]); r = u["bbox"]; sz, bold = u["style"]
        flat = " ".join(u["lines"]).strip(); nch = len(flat)
        toks = flat.split(); numfrac = sum(bool(re.fullmatch(r"[\d\.,%\-–()+]+", t)) for t in toks) / max(1, len(toks))
        btype, sub, flags = "ambiguous", "", []
        top, bottom = r.y1 < 0.075 * H, r.y0 > 0.925 * H
        in_graphic = any(_inside(r, R) for R in regs + imgs)
        bodylike = abs(sz - body) <= body * 0.16 and nch >= 60 and numfrac < 0.3
        alpha = bool(re.search(r"[A-Za-z]{3}", flat))
        if (top or bottom) and (_norm_hf(flat) in prof["recurring_hf"] or (top and RUNHEAD_RE.match(flat) and nch < 90) or re.fullmatch(r"\|?\s*\d{1,3}\s*\|?", flat) or (sz <= body * 1.05 and nch < 140)):
            btype = "header_footer"
        elif STATLINK_RE.search(flat) and nch < 160:
            btype = "figure_caption"; sub = "statlink"
        elif (CAPTION_RE.match(flat) and (nch < 200 or bold or abs(sz - body) > body * 0.16)) or (NUMCAP_RE.match(flat) and nch < 300) \
                or (NUMCAP2_RE.match(flat) and bold and nch < 200 and abs(sz - body) <= body * 0.16):
            btype = "figure_caption"; sub = "table_title" if flat.lstrip().startswith("Table") else "figure_title"
        elif SOURCE_RE.match(flat):
            btype = "figure_caption"; sub = "source_or_note"
        elif DEFHEAD_RE.match(flat):
            btype = "subheading"; sub = "indicator_definition_heading"
        elif sz >= body * 1.18 and nch < 250 and alpha:
            lvl = (hsz.index(sz) + 1) if sz in hsz else (1 if hsz and sz > hsz[0] else 4)
            btype = "heading" if lvl <= 1 else "subheading"; sub = f"level_{lvl}"
        elif any(_inside(r, T) for T in tabs):
            btype = "table"
        elif bodylike:
            btype = "body"; sub = "inside_box" if in_graphic else ""
        elif in_graphic and (nch < 200 or numfrac > 0.5):
            btype = "chart"; sub = "chart_label_or_value"
        elif bold and sz >= body * 0.95 and nch < 160 and not flat.endswith(".") and alpha:
            btype = "subheading"; sub = "bold_inline_level"
        elif sz <= body * 0.86 and r.y0 > 0.6 * H and FOOTNOTE_RE.match(flat) and numfrac < 0.5 and alpha and nch >= 15:
            btype = "footnote"
        elif numfrac > 0.6 and nch < 120:
            btype = "chart"; sub = "numeric_fragment"; flags.append("low_confidence_type")
        elif sz <= body * 0.9 and nch < 80:
            btype = "chart"; sub = "short_small_label"; flags.append("low_confidence_type")
        elif abs(sz - body) <= body * 0.16 and nch >= 30:
            btype = "body"
        elif sz < body * 0.86 and nch >= 30:
            btype = "body"; sub = "small_print"; flags.append("low_confidence_type")
        cleaned, log = clean_lines(u["lines"], prof["vocab"])
        if u["overprint"]: log.append(f"overprint_spans_removed:{u['overprint']}")
        if u.get("overprint_blocks"): log.append(f"overprint_duplicate_blocks_removed:{u['overprint_blocks']}")
        if any(x.startswith("control_tokenized") for x in log): flags.append("encoding_suspect")
        if any(x.startswith("pua_tokenized") for x in log): flags.append("contains_pua_symbol")
        if any(x.startswith("hyphen_uncertain") for x in log): flags.append("hyphen_uncertain")
        blocks.append(dict(rect=r, btype=btype, sub=sub, raw=raw, cleaned=cleaned, log=log, flags=flags,
                           size=sz, bold=bold, fonts=sorted(u["fonts"])))
    # şekil başlığı devamı: başlık bloğuyla dikey olarak örtüşen/hemen altındaki kısa blok
    for c in [b for b in blocks if b["btype"] == "figure_caption" and b["sub"] in ("figure_title", "table_title")]:
        for b in blocks:
            if b is c or b["btype"] not in ("body", "ambiguous", "chart"): continue
            vr = b["rect"]; cr = c["rect"]
            overlap_y = min(vr.y1, cr.y1) - max(vr.y0, cr.y0)
            if (overlap_y > 2 and vr.x0 >= cr.x0 - 5 and vr.x0 - cr.x1 < 15) and len(b["cleaned"]) < 250:
                b["btype"], b["sub"] = "figure_caption", "caption_continuation"
    # dekoratif: metinsiz büyük görsel
    for im in imgs:
        if im.width * im.height > 0.3 * W * H and not any(_inside(b["rect"], im, 0.3) for b in blocks if b["btype"] not in ("header_footer",)):
            blocks.append(dict(rect=im, btype="decorative", sub="image_no_text", raw="", cleaned="", log=[], flags=[], size=0, bold=False, fonts=[]))
    order_blocks(blocks, W, H)
    out = []
    for k, b in enumerate(sorted(blocks, key=lambda x: x["order"])):
        out.append(dict(document_id=doc_id, publication_year=year, physical_page=pno + 1, printed_page=printed_page,
            block_id=f"{doc_id}_p{pno+1:04d}_b{k:03d}", parent_section_id=None, block_type=b["btype"], block_subtype=b["sub"],
            bounding_box=[round(v, 1) for v in b["rect"]], reading_order=k, raw_text=b["raw"], cleaned_text=b["cleaned"],
            transformations=b["log"], font_size=round(b["size"], 1), bold=b["bold"], fonts=b["fonts"],
            continues_to_block_id=None, extraction_method=EXTRACTION_METHOD, schema_version=SCHEMA_VERSION,
            quality_flag=b["flags"], verification_status="unverified"))
    return out

def order_blocks(blocks, W, H):
    """Basit XY-kesme: üst bilgi -> (tam genişlik bloklarla ayrılan bantlar; her bantta sol sütun, sonra sağ sütun) -> alt bilgi."""
    hf_top = [b for b in blocks if b["btype"] == "header_footer" and b["rect"].y0 < 0.5 * H]
    rest = [b for b in blocks if b not in hf_top and b["btype"] != "header_footer"]
    hf_bot = [b for b in blocks if b["btype"] == "header_footer" and b not in hf_top]
    rest.sort(key=lambda b: (b["rect"].y0, b["rect"].x0))
    spanning = [b for b in rest if b["rect"].width > 0.6 * W]
    bands, cur = [], []
    for b in rest:
        if b in spanning:
            if cur: bands.append(cur); cur = []
            bands.append([b])
        else:
            cur.append(b)
    if cur: bands.append(cur)
    seq = sorted(hf_top, key=lambda b: (b["rect"].y0, b["rect"].x0))
    for band in bands:
        left = [b for b in band if (b["rect"].x0 + b["rect"].x1) / 2 < W / 2]
        right = [b for b in band if b not in left]
        if left and right:
            seq += sorted(left, key=lambda b: b["rect"].y0) + sorted(right, key=lambda b: b["rect"].y0)
        else:
            seq += sorted(band, key=lambda b: (b["rect"].y0, b["rect"].x0))
    seq += sorted(hf_bot, key=lambda b: (b["rect"].y0, b["rect"].x0))
    for k, b in enumerate(seq): b["order"] = k

def link_document(blocks):
    """Belge sırasında: parent_section_id (en yakın önceki başlık), gösterge tanımı ve kaynakça kipleri,
    sayfalar arası cümle devamı bağlantısı."""
    cur_head, cur_sub, mode = None, None, None
    last_body = None
    prev_page = None
    for b in blocks:
        t = b["block_type"]; txt = b["cleaned_text"]
        if prev_page is not None and b["physical_page"] != prev_page and mode == "indicator_definition":
            mode = None                                   # tanım kutusu sayfa sonunda biter (HAG düzeni)
        prev_page = b["physical_page"]
        if t in ("figure_caption", "chart", "table") and mode == "indicator_definition":
            mode = None
        if t == "heading":
            cur_head, cur_sub = b["block_id"], None
            mode = "bibliography" if REFHEAD_RE.match(txt) else None
        elif t == "subheading":
            cur_sub = b["block_id"]
            mode = "indicator_definition" if b["block_subtype"] == "indicator_definition_heading" else ("bibliography" if REFHEAD_RE.match(txt) else None)
        else:
            b["parent_section_id"] = cur_sub or cur_head
            if t == "body" and mode == "indicator_definition": b["block_type"] = "indicator_definition"
            elif mode == "bibliography" and (t in ("body", "footnote", "ambiguous") or re.fullmatch(r"\[\d{1,3}\]", txt.strip())):
                b["block_type"] = "bibliography"; b["block_subtype"] = b["block_subtype"] or "reference_entry"
        if t in ("heading", "subheading"): b["parent_section_id"] = cur_head if t == "subheading" else None
        if b["block_type"] in ("body", "indicator_definition"):
            if last_body and last_body["physical_page"] in (b["physical_page"] - 1, b["physical_page"]) \
               and last_body["block_type"] == b["block_type"] \
               and not last_body["cleaned_text"].rstrip().endswith(TERMINAL) and re.match(r"^[a-z(–\-,;]", txt):
                # v0.2.3: sütun/kutu geçişlerinde sayfa İÇİ devam da bağlanır (Faz 5B: paragrafların %4–20'si küçük harfle başlıyordu)
                last_body["continues_to_block_id"] = b["block_id"]
                last_body["quality_flag"].append("sentence_continues_next_page" if last_body["physical_page"] != b["physical_page"] else "sentence_continues_within_page")
            last_body = b
    return blocks

# ---------------------------------------------------------------- headings (fast, whole document)
def detect_headings(doc, prof):
    """Tipografik başlık adayları (tablo tespiti olmadan, hızlı)."""
    body = prof["body_size"]; hsz = prof["heading_sizes"]; out = []
    for i in range(doc.page_count):
        H = doc[i].rect.height
        for b in doc[i].get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                spans = [s for s in l["spans"] if s["text"].strip()]
                if not spans: continue
                t = _join_spans(spans).strip(); sz = max(spans, key=lambda s: len(s["text"]))["size"]
                if (l["bbox"][3] < 0.075 * H or l["bbox"][1] > 0.925 * H) and (_norm_hf(t) in prof["recurring_hf"] or re.fullmatch(r"\|?\s*\d{1,3}\s*\|?", t)): continue
                if round(sz, 1) >= body * 1.18 and 2 < len(t) < 200 and re.search(r"[A-Za-z]{3}", t):
                    lvl = hsz.index(round(sz, 1)) + 1 if round(sz, 1) in hsz else (1 if hsz and sz > hsz[0] else 4)
                    out.append(dict(page=i + 1, level=lvl, text=t, size=round(sz, 1)))
    merged = []
    for h in out:   # aynı sayfa ve puntoda ardışık satırları birleştir (çok satırlı başlık)
        if merged and merged[-1]["page"] == h["page"] and merged[-1]["size"] == h["size"]:
            merged[-1]["text"] += " " + h["text"]
        else:
            merged.append(dict(h))
    return merged

def parse_printed_toc(doc, max_scan=30):
    """Basılı içindekiler: 'Başlık ..... 12' veya 'Başlık' + ayrı satırda numara biçimleri."""
    entries = []; started = False
    for i in range(min(max_scan, doc.page_count)):
        t = doc[i].get_text("text")
        if re.search(r"table of contents|^\s*contents\s*$", t, re.I | re.M): started = True
        if not started: continue
        L = [l.strip() for l in t.splitlines() if l.strip()]
        before = len(entries)
        for k, l in enumerate(L):
            m = re.match(r"^(.{3,150}?)\s*(?:\.\s?){2,}\s*(\d{1,3})$", l) or re.match(r"^(.{3,150}?)\s{2,}(\d{1,3})$", l)
            if m: entries.append((m.group(1).strip(" ."), int(m.group(2)), i + 1)); continue
            if re.fullmatch(r"\d{1,3}", l) and k > 0 and re.search(r"[A-Za-z]{3}", L[k - 1]):
                entries.append((re.sub(r"\s*(?:\.\s?){2,}\s*$", "", L[k - 1]).strip(" ."), int(l), i + 1))
        if before > 0 and len(entries) == before: break      # içindekiler bitti
    return entries

def similar(a, b):
    na, nb = re.sub(r"[^a-z0-9]", "", a.lower()), re.sub(r"[^a-z0-9]", "", b.lower())
    if not na or not nb: return 0.0
    if na in nb or nb in na: return 1.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


# ======================================================================= v0.2.0: belge yapısı katmanı
# Belge -> Bölüm -> Alt bölüm -> Sayfa -> Metin bloğu -> Paragraf -> Cümle ; ayrıca şekil/tablo nesneleri ve gösterge adayları.
# Hiçbir katman metni değiştirmez: paragraf ve cümleler blokların cleaned_text alanına karakter ofsetleriyle bağlanır,
# böylece her bulgu (belge, fiziksel sayfa, blok, bbox, ofset) üzerinden orijinal PDF konumuna geri izlenebilir.
ABBREV = re.compile(r"\b(e\.g|i\.e|et al|etc|vs|cf|Fig|Figs|No|Nos|Vol|pp|p|ca|approx|Dr|Mr|Ms|Prof|St|U\.S|U\.K|Inc|Ltd|Co|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.$", re.I)
TEXT_TYPES = ("body", "indicator_definition", "footnote", "bibliography")

def _level(b):
    if b["block_type"] == "heading": return 1
    st = b.get("block_subtype", "")
    m = re.match(r"level_(\d)", st)
    if m: return max(2, int(m.group(1)))
    if st == "bold_inline_level": return 7
    if st == "indicator_definition_heading": return 8
    return 7

def split_sentences(text):
    """Kural tabanlı cümle bölme; kısaltmaları (e.g., et al., Fig.) ve tek harfli baş harfleri korur.
    (başlangıç, bitiş) karakter ofsetleri döner; metin değiştirilmez."""
    spans, start = [], 0
    for m in re.finditer(r"([.!?])([\"\u201d\u2019)\]]*)(\s+)(?=[\"\u201c(\[]?[A-Z0-9\u27e6])", text):
        cand = text[start:m.end(2)].strip()
        if ABBREV.search(text[start:m.end(1)].strip()) or re.search(r"\b[A-Z]\.$", text[start:m.end(1)]) or len(cand) < 3:
            continue
        spans.append((start, m.end(2)))
        start = m.end(3)
    if text[start:].strip(): spans.append((start, len(text.rstrip())))
    out = []
    for a, z in spans:
        while a < z and text[a].isspace(): a += 1
        if text[a:z].strip(): out.append((a, z))
    return out

def structure_document(blocks, doc_id):
    """link_document() sonrasında çağrılır. Döndürür: dict(sections, paragraphs, sentences, objects, indicator_candidates);
    blokları yerinde zenginleştirir: section_id, section_path, paragraph_id, object_id."""
    sections, stack, sec_n = [], [], 0
    for b in blocks:
        if b["block_type"] in ("heading", "subheading") and b["cleaned_text"].strip():
            lvl = _level(b)
            while stack and stack[-1]["level"] >= lvl: stack.pop()
            sec_n += 1
            sec = dict(record_type="section", section_id=f"{doc_id}_s{sec_n:04d}", level=lvl, title=b["cleaned_text"][:300],
                       heading_block_id=b["block_id"], parent_section_id=stack[-1]["section_id"] if stack else None,
                       start_page=b["physical_page"], path=" > ".join([s["title"][:60] for s in stack] + [b["cleaned_text"][:60]]),
                       is_indicator_definition_heading=b.get("block_subtype") == "indicator_definition_heading")
            sections.append(sec); stack.append(sec)
            b["section_id"] = sec["section_id"]
        else:
            b["section_id"] = stack[-1]["section_id"] if stack else None
        b["section_path"] = " > ".join(s["title"][:60] for s in stack) if stack else ""
    # paragraflar: metin blokları; sayfalar arası devam eden bloklar tek paragrafta birleşir
    paragraphs, sentences, by_id, p_n = [], [], {b["block_id"]: b for b in blocks}, 0
    consumed = set()
    for b in blocks:
        if b["block_type"] not in TEXT_TYPES or b["block_id"] in consumed: continue
        chain = [b]
        while chain[-1].get("continues_to_block_id") and chain[-1]["continues_to_block_id"] in by_id:
            nxt = by_id[chain[-1]["continues_to_block_id"]]
            if nxt["block_id"] in consumed: break
            chain.append(nxt)
        for c in chain: consumed.add(c["block_id"])
        p_n += 1
        pid = f"{doc_id}_para{p_n:05d}"
        text, members, off = "", [], 0
        for c in chain:
            if text: text += " "; off += 1
            members.append(dict(block_id=c["block_id"], physical_page=c["physical_page"], start=off, end=off + len(c["cleaned_text"]), bbox=c["bounding_box"]))
            text += c["cleaned_text"]; off = len(text)
            c["paragraph_id"] = pid
        paragraphs.append(dict(record_type="paragraph", paragraph_id=pid, block_type=b["block_type"], section_id=b.get("section_id"),
                               block_ids=[m["block_id"] for m in members], pages=sorted({m["physical_page"] for m in members}),
                               cross_page=len({m["physical_page"] for m in members}) > 1, text=text, members=members))
        for k, (a, z) in enumerate(split_sentences(text), 1):
            src = [m for m in members if m["start"] < z and m["end"] > a]
            sentences.append(dict(record_type="sentence", sentence_id=f"{pid}_sent{k:03d}", paragraph_id=pid, section_id=b.get("section_id"),
                                  char_start=a, char_end=z, text=text[a:z],
                                  provenance=[dict(block_id=m["block_id"], physical_page=m["physical_page"], block_char_start=max(a, m["start"]) - m["start"],
                                                   block_char_end=min(z, m["end"]) - m["start"], bbox=m["bbox"]) for m in src],
                                  cross_page=len({m["physical_page"] for m in src}) > 1))
    # şekil/tablo nesneleri: başlık bloğu + aynı sayfada altındaki grafik/tablo/kaynak/statlink blokları (sütun örtüşmesi)
    objects, o_n = [], 0
    pages = {}
    for b in blocks: pages.setdefault(b["physical_page"], []).append(b)
    for pg, pbs in pages.items():
        caps = [b for b in pbs if b["block_type"] == "figure_caption" and b.get("block_subtype") in ("figure_title", "table_title")]
        caps.sort(key=lambda b: (b["bounding_box"][1], b["bounding_box"][0]))
        for i, c in enumerate(caps):
            x0, y0, x1, y1 = c["bounding_box"]
            nxt_y = min([d["bounding_box"][1] for d in caps if d is not c and d["bounding_box"][1] > y0 and not (d["bounding_box"][2] < x0 or d["bounding_box"][0] > x1)] or [1e9])
            o_n += 1
            oid = f"{doc_id}_p{pg:04d}_obj{o_n:03d}"
            members = [c]
            for b in pbs:
                if b is c or b.get("object_id"): continue
                bx0, by0, bx1, by1 = b["bounding_box"]
                horiz = min(bx1, x1 + 260) - max(bx0, x0 - 20) > 0.3 * (bx1 - bx0 + 1e-6)
                if horiz and y0 - 5 <= by0 < nxt_y and b["block_type"] in ("chart", "table", "figure_caption"):
                    members.append(b)
            for m in members: m["object_id"] = oid
            xs = [m["bounding_box"] for m in members]
            objects.append(dict(record_type="object", object_id=oid, object_type="table" if c.get("block_subtype") == "table_title" else "figure",
                                physical_page=pg, caption_block_id=c["block_id"], caption=c["cleaned_text"][:400],
                                member_block_ids=[m["block_id"] for m in members],
                                source_note=" ".join(m["cleaned_text"] for m in members if m.get("block_subtype") == "source_or_note")[:600],
                                statlinks=re.findall(r"10\.1787/888\d+", " ".join(m["cleaned_text"] for m in members)),
                                bbox=[min(x[0] for x in xs), min(x[1] for x in xs), max(x[2] for x in xs), max(x[3] for x in xs)],
                                section_id=c.get("section_id"), link_confidence="heuristic"))
    # gösterge adayları (YALNIZCA aday; STUDY 04 eşleme kararı insan doğrulaması ister)
    inds = []
    for sec in sections:
        if sec["is_indicator_definition_heading"]:
            parent = next((s for s in sections if s["section_id"] == sec["parent_section_id"]), None)
            defs = [p for p in paragraphs if p["section_id"] == sec["section_id"] and p["block_type"] == "indicator_definition"]
            inds.append(dict(record_type="indicator_candidate", candidate_id=f"{sec['section_id']}_ind", indicator_label_raw=(parent or {}).get("title"),
                             indicator_section_id=(parent or {}).get("section_id"), definition_heading=sec["title"], definition_paragraph_ids=[p["paragraph_id"] for p in defs],
                             definition_text=" ".join(p["text"] for p in defs)[:4000], page=sec["start_page"], status="candidate_unverified"))
    return dict(sections=sections, paragraphs=paragraphs, sentences=sentences, objects=objects, indicator_candidates=inds)

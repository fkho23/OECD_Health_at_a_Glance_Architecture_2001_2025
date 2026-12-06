"""FAZ 5 - STUDY 03 pilot analizleri (belge mimarisi). PİLOT; insan onaylı ağaç YOK -> tüm yapısal ölçüler otomatik çıkarımdandır.
Hiyerarşi kaynakları karşılaştırması: (H1) PDF yer imleri, (H2) basılı içindekiler (TOC), (H3) tipografik başlıklar (blockx section).
Ağaç benzerliği: Zhang–Shasha (zss) TOC türevli bölüm→birim ağaçları (düğüm etiketi=düzey) + profil tabanlı alternatif.
Görsel bileşen tespiti alternatifleri: blockx object, başlık düzenli ifadesi, find_tables, vektör çizim yoğun sayfa, gömülü görüntü.
Sayfa boyutu rejimi kontrolü: alan normalleştirmesi (100.000 pt² başına). Çıktılar: 05_STUDIES/STUDY_03_ARCHITECTURE/pilot/"""
import os, sys, re, csv, json, math, collections, difflib, hashlib, statistics as stt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_lib as L
import zss
OUT = os.path.join(L.ROOT, "05_STUDIES/STUDY_03_ARCHITECTURE/pilot"); os.makedirs(OUT, exist_ok=True)
def w(name, rows):
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8") as f:
        x = csv.DictWriter(f, fieldnames=list(rows[0])); x.writeheader(); x.writerows(rows)
BM = json.load(open(os.path.join(L.ROOT, "03_SHARED_DATA/pdf_bookmarks.json"), encoding="utf-8"))
TOC = json.load(open(os.path.join(L.ROOT, "03_SHARED_DATA/heading_candidates.json"), encoding="utf-8"))
PA = collections.defaultdict(dict)
for r in csv.DictReader(open(os.path.join(L.ROOT, "03_SHARED_DATA/page_level_audit.csv"), encoding="utf-8")):
    if r["document_id"] in L.PILOT: PA[r["document_id"]][int(r["physical_page"])] = r
nt = lambda s: re.sub(r"^(chapter\s+)?[\d.]+\s*", "", re.sub(r"[^a-z0-9 .]", " ", s.lower())).strip()
def sim(a, b): return difflib.SequenceMatcher(None, nt(a), nt(b)).ratio()
SUB = re.compile(r"^\d+\.\d+\.?\s")
def toc_levels(did):
    """TOC girdilerine düzey: bölüm (1) / birim (2). pilot_lib bölüm sezgiseli ile."""
    st = L.section_type_by_page(did); ents = [e for e in TOC[did]["printed_toc"] if e.get("mapped_physical_page")]
    chaps = {c for (_, c) in st.values() if c}; out = []
    for e in ents:
        t = e["title"].strip()
        lvl = 1 if (t in chaps or L.CHAP.match(t) and not SUB.match(t) or L.ANNEX.search(t) or L.OVER.search(t) or L.FRONT.search(t)) else 2
        out.append((lvl, t, e["mapped_physical_page"]))
    return out
hier, agree, prof, sizes = [], [], [], []
trees = {}
for d in L.PILOT:
    R = L.load(d); S = R["section"]; pages = max(b["physical_page"] for b in R["block"])
    bm = BM.get(d) or []; tl = toc_levels(d)
    typ = [s for s in S if s["level"] <= 6 and not s["is_indicator_definition_heading"]]
    for src, items in (("H1_pdf_bookmarks", [(x[0], x[1]) for x in bm]), ("H2_printed_toc", [(l, t) for l, t, _ in tl]), ("H3_typographic_blockx", [(s["level"], s["title"]) for s in typ])):
        lv = collections.Counter(l for l, _ in items)
        hier.append(dict(document_id=d, year=L.YEAR[d], source=src, entries=len(items), max_depth=max(lv) if lv else 0, distinct_levels=len(lv),
                         entries_per_100_pages=round(100 * len(items) / pages, 1), level_counts=json.dumps(dict(sorted(lv.items())))))
    # kaynaklar arası eşleşme (TOC referans DEĞİL; yalnızca uyum)
    for a_name, A_, b_name, B_ in (("H2_printed_toc", [t for _, t, _ in tl], "H1_pdf_bookmarks", [x[1] for x in bm]),
                                   ("H2_printed_toc", [t for _, t, _ in tl], "H3_typographic_blockx", [s["title"] for s in typ]),
                                   ("H1_pdf_bookmarks", [x[1] for x in bm], "H3_typographic_blockx", [s["title"] for s in typ])):
        if not A_ or not B_: continue
        Bn = [nt(x) for x in B_]
        hit = sum(1 for x in A_ if max(difflib.SequenceMatcher(None, nt(x), y).ratio() for y in Bn) >= 0.8)
        agree.append(dict(document_id=d, year=L.YEAR[d], source_a=a_name, source_b=b_name, n_a=len(A_), n_b=len(B_), share_a_found_in_b=round(hit / len(A_), 3),
                          note="kaynaklar arası uyum; insan referansı yok"))
    # ağaç (TOC türevli): kök -> bölüm -> birim ; etiket = düzey (yalnız şekil)
    root = zss.Node("R"); cur = None; nch = nun = 0
    for l, t, p in tl:
        if l == 1: cur = zss.Node("L1"); root.addkid(cur); nch += 1
        else:
            (cur or root).addkid(zss.Node("L2")); nun += 1
    trees[d] = (root, 1 + nch + nun)
    # bileşen alanları ve yoğunluk
    area = collections.Counter(); pa_tot = 0; ent = []; words = 0; nums = 0
    for p in range(1, pages + 1):
        a = PA[d].get(p); 
        if not a: continue
        W, H = float(a["width_pt"]), float(a["height_pt"]); pa_tot += W * H
    byp = collections.defaultdict(collections.Counter)
    for b in R["block"]:
        x0, y0, x1, y1 = b["bounding_box"]; ar = max(0, x1 - x0) * max(0, y1 - y0)
        area[b["block_type"]] += ar; byp[b["physical_page"]][b["block_type"]] += ar
        if b["block_type"] in ("body", "heading", "subheading", "indicator_definition", "footnote"):
            words += len(re.findall(r"[A-Za-z]+", b["cleaned_text"])); nums += len(re.findall(r"\d+(?:[.,]\d+)?", b["cleaned_text"]))
    for p, c in byp.items():
        tot = sum(c.values())
        if tot > 0: ent.append(-sum((v / tot) * math.log2(v / tot) for v in c.values() if v > 0))
    tot = sum(area.values())
    textA = sum(area[k] for k in ("body", "heading", "subheading", "indicator_definition", "footnote", "bibliography"))
    visA = sum(area[k] for k in ("chart", "table", "figure_caption", "decorative"))
    objs = R.get("object", []); figs = sum(1 for o in objs if o["object_type"] == "figure"); tabs = sum(1 for o in objs if o["object_type"] == "table")
    regime = collections.Counter((round(float(a["width_pt"])), round(float(a["height_pt"]))) for a in PA[d].values()).most_common(1)[0][0]
    pr = dict(document_id=d, year=L.YEAR[d], page_size_regime=f"{regime[0]}x{regime[1]}", pages=pages, page_area_total_pt2=round(pa_tot),
              text_words=words, words_per_page=round(words / pages, 1), words_per_100k_pt2=round(1e5 * words / pa_tot, 1),
              numeric_tokens_per_1000_words=round(1000 * nums / words, 1) if words else "",
              objects=len(objs), figures=figs, tables=tabs, objects_per_page=round(len(objs) / pages, 3), objects_per_10k_words=round(1e4 * len(objs) / words, 2),
              text_area_share=round(textA / tot, 3), visual_area_share=round(visA / tot, 3), text_to_visual_area_ratio=round(textA / visA, 2) if visA else "",
              median_page_blocktype_entropy_bits=round(stt.median(ent), 3) if ent else "", toc_chapters=nch, toc_units=nun,
              typographic_sections=len(typ), max_typographic_level=max((s["level"] for s in typ), default=0))
    for k in ("body", "heading", "subheading", "indicator_definition", "chart", "table", "figure_caption", "footnote", "bibliography", "header_footer", "decorative", "ambiguous"):
        pr[f"area_share_{k}"] = round(area[k] / tot, 4) if tot else ""
    prof.append(pr)
    # bölüm uzunlukları (TOC birimleri; sayfa)
    tl_sorted = [x for x in tl]
    for i, (l, t, p) in enumerate(tl_sorted):
        nxt = tl_sorted[i + 1][2] if i + 1 < len(tl_sorted) else pages + 1
        # FAZ 5B: title_hash deterministik MD5 (önceden Python hash(), PYTHONHASHSEED'e bağlıydı; tekrar üretilemezdi)
        sizes.append(dict(document_id=d, year=L.YEAR[d], level=l, title_hash=int(hashlib.md5(nt(t).encode()).hexdigest()[:8], 16) % 10**8, title_short=t[:60], start_page=p, length_pages=max(0, nxt - p)))
w("m3_hierarchy_sources.csv", hier); w("m3_hierarchy_source_agreement.csv", agree); w("m3_document_profiles.csv", prof); w("m3_section_lengths.csv", sizes)
# yapısal benzerlik matrisleri
ted, profd = [], []
keys = ["words_per_100k_pt2", "objects_per_10k_words", "text_area_share", "visual_area_share", "median_page_blocktype_entropy_bits", "numeric_tokens_per_1000_words"]
P = {p["document_id"]: p for p in prof}
mu = {k: stt.mean(float(P[d][k]) for d in L.PILOT) for k in keys}; sd = {k: stt.pstdev(float(P[d][k]) for d in L.PILOT) or 1 for k in keys}
for a in L.PILOT:
    for b in L.PILOT:
        ta, na = trees[a]; tb, nb = trees[b]
        dist = zss.simple_distance(ta, tb)
        ted.append(dict(doc_a=a, doc_b=b, tree_edit_distance=dist, normalised_ted=round(dist / max(na, nb), 3), nodes_a=na, nodes_b=nb))
        ed = math.sqrt(sum(((float(P[a][k]) - mu[k]) / sd[k] - (float(P[b][k]) - mu[k]) / sd[k]) ** 2 for k in keys))
        profd.append(dict(doc_a=a, doc_b=b, profile_euclidean_z=round(ed, 3)))
w("m3_structural_similarity_ted.csv", ted); w("m3_structural_similarity_profile.csv", profd)
# alternatif görsel bileşen tespiti
alt = []
for d in L.PILOT:
    R = L.load(d); objp = collections.Counter(o["physical_page"] for o in R.get("object", []))
    a = PA[d]; pages = sorted(a)
    cap = sum(int(a[p]["figure_captions"]) + int(a[p]["table_captions"]) for p in pages)
    ft = sum(int(a[p]["tables_detected"]) for p in pages)
    vd = {p for p in pages if int(a[p]["vector_drawings"]) >= 50}; im = sum(int(a[p]["images"]) for p in pages)
    ob = set(objp)
    j = len(ob & vd) / len(ob | vd) if (ob | vd) else 0
    alt.append(dict(document_id=d, year=L.YEAR[d], A_blockx_objects=sum(objp.values()), B_caption_regex=cap, C_find_tables=ft, D_pages_vector_heavy=len(vd), E_embedded_images=im,
                    pages_with_object_A=len(ob), jaccard_pages_A_vs_D=round(j, 3), note="yöntemler arası tutarlılık; doğruluk değil"))
w("m3_visual_detection_methods.csv", alt)
print("M3 tamam"); [print(p["document_id"], p["page_size_regime"], p["words_per_page"], p["objects"], p["visual_area_share"], p["toc_chapters"], p["toc_units"]) for p in prof]
for r in alt: print(r)

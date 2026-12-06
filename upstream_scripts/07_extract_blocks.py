"""FAZ 1B - Blok düzeyi çıkarma (CLI). Kaynak PDF'ler salt okunur.
Kullanım:
  python3 04_SCRIPTS/07_extract_blocks.py --doc P06_HAG2011 [--start 1 --end 50] [--no-tables]
      -> 03_SHARED_DATA/blocks/<DOC>.jsonl  (tam belge; record_type: block|section|paragraph|sentence|object|indicator_candidate)
  python3 04_SCRIPTS/07_extract_blocks.py --doc P06_HAG2011 --pages 12,40,41 --stdout
      -> seçili sayfalar (bağlam için her sayfanın bir önceki sayfası da işlenir; yalnızca istenenler yazdırılır)
Not: Bu sürümün çıktıları 'unverified'dır. Tüm korpus çıkarımı insan doğrulaması (validation_sample.csv) sonrası yapılmalıdır.
"""
import os, sys, json, csv, argparse
import pymupdf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blockx
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def printed_map(doc_id):
    m = {}
    for r in csv.DictReader(open(os.path.join(ROOT, "03_SHARED_DATA/page_level_audit.csv"), encoding="utf-8")):
        if r["document_id"] == doc_id and r["printed_page_detected"]:
            m[int(r["physical_page"])] = int(r["printed_page_detected"])
    return m

def folder_of(doc_id):
    return "PRIMARY_OECD_REPORTS" if doc_id.startswith("P") else "SUPPORTING_DOCUMENTS"

def year_of(doc_id):
    reg = json.load(open(os.path.join(ROOT, "02_METADATA/source_registry.json"), encoding="utf-8"))
    for r in reg["primary"]:
        if r[0] == doc_id: return int(r[1])
    for s in reg["supporting"]:
        if s["document_id"] == doc_id: return s["publication_year"]
    return None

_PROF = {}
def run(doc_id, pages, with_tables=True):
    doc = pymupdf.open(os.path.join(ROOT, "01_SOURCE_DOCUMENTS", folder_of(doc_id), f"{doc_id}.pdf"))
    if doc_id not in _PROF: _PROF[doc_id] = blockx.doc_profile(doc)
    prof = _PROF[doc_id]; pm = printed_map(doc_id); yr = year_of(doc_id)
    blocks = []
    for p in pages:
        blocks += blockx.extract_page(doc, p - 1, prof, doc_id, yr, pm.get(p), with_tables=with_tables)
    blocks = blockx.link_document(blocks)
    struct = blockx.structure_document(blocks, doc_id)      # v0.2.0: bölüm/paragraf/cümle/nesne/gösterge adayı
    return blocks, prof, struct

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--doc", required=True); ap.add_argument("--start", type=int, default=1); ap.add_argument("--end", type=int)
    ap.add_argument("--pages"); ap.add_argument("--stdout", action="store_true"); ap.add_argument("--no-tables", action="store_true")
    a = ap.parse_args()
    doc = pymupdf.open(os.path.join(ROOT, "01_SOURCE_DOCUMENTS", folder_of(a.doc), f"{a.doc}.pdf"))
    if a.pages:
        want = [int(x) for x in a.pages.split(",")]
        pages = sorted({q for p in want for q in (p - 1, p) if q >= 1})
    else:
        pages = list(range(a.start, (a.end or doc.page_count) + 1)); want = pages
    blocks, prof, struct = run(a.doc, pages, not a.no_tables)
    blocks = [dict(record_type="block", **b) for b in blocks if b["physical_page"] in want]
    recs = blocks + [r for k in ("sections", "paragraphs", "sentences", "objects", "indicator_candidates") for r in struct[k]]
    if a.stdout:
        for b in recs: print(json.dumps(b, ensure_ascii=False))
    else:
        os.makedirs(os.path.join(ROOT, "03_SHARED_DATA/blocks"), exist_ok=True)
        out = os.path.join(ROOT, "03_SHARED_DATA/blocks", f"{a.doc}.jsonl")
        with open(out, "w", encoding="utf-8") as f:
            for b in recs: f.write(json.dumps(b, ensure_ascii=False) + "\n")
        print(out, len(blocks), "blocks", {k: len(v) for k, v in struct.items()})

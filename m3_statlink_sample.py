"""Draw the StatLink sample whose registration was checked in December 2026 (10 addresses per edition, 2005-2019, seed 2026).
Run:  python m3_statlink_sample.py TABLES      (reads links_YYYY.json written by m3_pipeline.py and prints edition, DOI)
Each DOI was then looked up at https://api.crossref.org/works/<DOI> and, where Crossref held no record, at https://doi.org/<DOI>.
The answers are in Supplementary File 6, sheet statlink_registration.
"""
import sys, json, random
rng = random.Random(2026)
for y in range(2005, 2020, 2):
    links = [x for x in json.load(open(f"{sys.argv[1]}/links_{y}.json")) if x.isdigit()]
    for x in rng.sample(links, 10): print(y, "10.1787/" + x, sep="\t")

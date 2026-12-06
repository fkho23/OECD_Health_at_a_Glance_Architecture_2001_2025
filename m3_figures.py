"""Figures 1-5 of the article, drawn from the CSV tables written by m3_pipeline.py.
Run:  python m3_figures.py TABLES INPUTS OUT      (TABLES: output folder of m3_pipeline.py; INPUTS: folder 'inputs' of this archive)
"""
import sys, os
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
TAB, INP, OUT = sys.argv[1:4]; os.makedirs(OUT, exist_ok=True)
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans"], "font.size": 9, "axes.labelsize": 9, "axes.titlesize": 9, "legend.fontsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7,
    "axes.linewidth": .6, "xtick.major.size": 3, "ytick.major.size": 3, "xtick.major.width": .6, "ytick.major.width": .6, "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "savefig.dpi": 400, "savefig.bbox": "tight", "axes.titlelocation": "left", "lines.linewidth": 1.5, "patch.linewidth": .6, "pdf.fonttype": 42})
R = pd.read_csv(f"{TAB}/S4_counts_by_edition.csv"); O = pd.read_csv(f"{TAB}/S4_outcomes_by_edition.csv"); TED = pd.read_csv(f"{TAB}/S2_tree_edit_distance.csv", index_col=0); F = pd.read_csv(f"{INP}/first_rule_measurements.csv")
v0 = F.tree_distance_to_previous_edition.dropna().values; sl = F.statlinks.values
yr = R.year.values; B, OR, G, LB, GY = "#0072B2", "#D55E00", "#009E73", "#56B4E9", "#8A8A8A"
def letters(ax, s, dx):
    for a, l in zip(ax, s): a.text(dx, 1.02, l, transform=a.transAxes, fontweight="bold", fontsize=10, va="bottom", ha="left")
def save(fig, n): fig.savefig(f"{OUT}/{n}.png"); fig.savefig(f"{OUT}/{n}.pdf"); plt.close(fig)
# Figure 1
fig, ax = plt.subplots(figsize=(7.0, 3.0)); bt = np.zeros(13)
for k, c, n in (("front", "#BDBDBD", "Front matter and summary"), ("dashboard", "#E69F00", "Dashboard chapter"), ("thematic", OR, "Thematic chapter"), ("indicator", B, "Indicator chapters"), ("annex", LB, "Annexes and bibliography")):
    v = R["pages_" + k].values; ax.bar(range(13), v, bottom=bt, color=c, width=.78, label=n); bt = bt + v
for i, t in enumerate(R.pages): ax.text(i, t + 4, str(t), ha="center", fontsize=7)
ax.set_xticks(range(13), yr); ax.set_ylim(0, 300); ax.set_ylabel("PDF pages"); ax.legend(ncol=3, loc="lower center", bbox_to_anchor=(.5, 1.0)); save(fig, "Figure1")
# Figure 2
fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.0), gridspec_kw=dict(width_ratios=[1.35, 1], wspace=.28)); x = np.arange(12)
ax[0].bar(x, TED.main, color=[OR if p == "2007-2009" else "#B8B8B8" for p in TED.index], width=.7)
ax[0].plot(x - .13, TED.without_auxiliary_entries, "o", mfc="white", mec=B, ms=4.5, label="Without auxiliary entries"); ax[0].plot(x + .13, TED.without_18_manual_entries, "D", mfc="white", mec=G, ms=4, label="Without 18 inspected entries")
ax[0].set_xticks(x, [p[2:4] + "→" + p[-2:] for p in TED.index], rotation=60); ax[0].set_ylabel("Normalised tree edit distance"); ax[0].set_ylim(0, .5); ax[0].legend(loc="upper right"); ax[0].set_title("Contents structure changed most by 2009")
ax[1].plot(yr, R.units, "o-", color=B, ms=4); ax[1].set_ylim(0, 100); ax[1].set_xticks(yr[::2]); ax[1].set_ylabel("Indicator units"); ax[1].set_title("Units quadrupled, length did not change"); ax[1].text(2009.5, 30, "All 823 units:\ntwo pages of content", fontsize=8)
letters(ax, "ab", -.15); save(fig, "Figure2")
# Figure 3
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.8), gridspec_kw=dict(wspace=.3))
ax[0].plot(yr, 100 * R.pages_annex / R.pages, "o-", color=LB, ms=4); ax[0].plot(yr, 100 * R.links / R.pages, "s-", color=G, ms=4); ax[0].set_ylim(-4, 112); ax[0].set_ylabel("Per 100 pages"); ax[0].set_title("Links replaced the annex")
ax[0].text(2013.5, 102, "Data links", color="#007A5A", fontsize=8); ax[0].text(2012, 18, "Annex, bibliography", color="#2A7FB0", fontsize=8)
ax[1].bar(yr, R.nT, width=1.3, color=LB); ax[1].set_ylabel("References to tables"); ax[1].set_title("Text stopped pointing to tables"); ax[1].set_ylim(0, 76)
for i in range(13): ax[1].text(yr[i], R.nT[i] + 1.2, str(R.nT[i]), ha="center", fontsize=7)
for a in ax: a.set_xticks(yr[::2])
letters(ax, "ab", -.16); save(fig, "Figure3")
# Figure 4
P = [("share_indicator", "Indicator chapters,\nshare of pages"), ("share_annex", "Annexes, bibliography,\nshare of pages"), ("share_dashboard_thematic", "Dashboard and thematic,\nshare of pages"), ("units_per_100_pages", "Indicator units\nper 100 pages"),
     ("layout_regularity", "Layout regularity\n(mean cosine)"), ("share_figures_near", "Figures on adjacent page,\nshare of references"), ("words_per_100k_pt2", "Words per\n100,000 pt²"), ("text_area_share", "Text, share of\nblock area"),
     ("visual_area_share", "Visuals, share of\nblock area"), ("refs_objects_10k", "References to figures,\ntables per 10,000 words"), ("refs_sections_10k", "References to sections\nper 10,000 words"), ("links_per_100_pages", "Data links\nper 100 pages")]
fig, ax = plt.subplots(3, 4, figsize=(7.2, 5.4), gridspec_kw=dict(hspace=.62, wspace=.42))
for a, (k, t) in zip(ax.flat, P):
    a.axvspan(2008, 2016, color="#EBEBEB", lw=0); a.plot(yr, O[k], "o-", color=B, ms=3, lw=1.2); a.set_title(t, fontsize=8); a.set_xlim(2000, 2026); a.set_xticks([2001, 2013, 2025])
    a.set_ylim(*((.5, 1.04) if k in ("layout_regularity", "share_figures_near") else (0, O[k].max() * 1.18)))
save(fig, "Figure4")
# Figure 5
fig, ax = plt.subplots(1, 3, figsize=(7.2, 2.7), gridspec_kw=dict(wspace=.36))
for a, x, y0, y1, yl, t, lab in ((ax[0], yr[1:], v0, TED.main, (0, .95), "Change in contents", "Normalised edit distance"), (ax[1], yr, 1e4 * R.first_pattern / R.words, 1e4 * (R.obj_all + R.sec_all) / R.words, (0, 85), "In-text references", "Per 10,000 words"), (ax[2], yr, sl, R.links, (-8, 270), "Data links", "Links per edition")):
    a.plot(x, y0, "o--", color=GY, ms=3.5); a.plot(x, y1, "o-", color=B, ms=3.5); a.set_ylim(*yl); a.set_title(t); a.set_ylabel(lab); a.set_xticks([2001, 2009, 2017, 2025])
ax[0].text(2009.5, .72, "first rule", color="#606060", fontsize=8); ax[0].text(2003, .06, "corrected", color=B, fontsize=8)
letters(ax, "abc", -.22); save(fig, "Figure5")

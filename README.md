# Information architecture of OECD *Health at a Glance*, 2001–2025

Code, inputs and derived data for the manuscript *Longitudinal Analysis of the Information Architecture of OECD Health at a Glance Reports, 2001–2025: A Document-Structure Study*. The manuscript has not yet been peer reviewed.

The study measures how 13 editions of the report are built: contents hierarchy, allocation of pages, indicator units, text density, in-text references and links to data.

Repository: Furkan Karahüseyinoğlu, Munzur University, Tunceli, Türkiye (ORCID 0000-0003-1641-2387). Archive (all versions): https://doi.org/10.5281/zenodo.24902204

## Contents

| Path | Content |
|---|---|
| `m3_pipeline.py` | Contents levels, tree distances, section types, indicator units, references, data links, outcomes, statistical tests |
| `m3_figures.py` | Figures 1–5 from the result tables |
| `m3_statlink_sample.py` | Draws the 80 StatLinks of the registration check |
| `inputs/` | Printed contents, PDF outlines, page and area profiles, link counts, first measurements shown in Figure 5 |
| `tables/` | Output of `m3_pipeline.py` as used in the manuscript |
| `figures/` | Output of `m3_figures.py` (PNG, PDF) |
| `supplementary/` | Corpus with DOI and SHA-256 checksums, indicator units, statements in the reports, tests, measurement audit, rules and patterns |
| `upstream_scripts/` | Block extraction from the PDF files (`blockx.py` 0.2.3) and the source of the document profiles. Comments are in Turkish; the scripts expect the folder layout of the project, so paths must be adapted |

## Run

```
pip install -r requirements.txt
python m3_figures.py tables inputs figures
python m3_statlink_sample.py tables
python m3_pipeline.py INPUTS OUT
```

The first two scripts run with this repository alone. `m3_pipeline.py` also needs the text blocks extracted from the 13 reports (`INPUTS/blocks/<DOC>.jsonl`), next to the files of `inputs/`. The reports and these blocks are not redistributed because the licences of the early editions do not permit it. Addresses and checksums of the reports are in `supplementary/Supplementary_File_1_Corpus_and_contents.xlsx`.

Analyses were run with Python 3.13.18.

## Use of large language models

Claude (Anthropic) was used to write and run the extraction and analysis code and to compare measurements with the source pages.

## Versions

1.0.1: documentation and metadata only (README, CITATION, LICENSE). Code, inputs, tables and figures are the same as in 1.0.0.

## Licence

Code: MIT (`LICENSE`). Derived data, tables, figures and documentation: CC BY 4.0 (`LICENSE-DATA.md`).

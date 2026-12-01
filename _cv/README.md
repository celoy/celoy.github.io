# CV

`cv.tex` → `assets/pdf/CV_Eloy.pdf`, linked from the about page and the social icons.

| File | Role |
| --- | --- |
| `cv.tex` | Hand-written sections: positions, education, distinctions, grants, supervision, responsibilities, software |
| `bib2tex.py` | Writes `publications.tex` from `_bibliography/papers.bib` (the same bib as the publications page) |
| `latexmkrc` | Runs `bib2tex.py`, then pdflatex |
| `openalex_watch.py` | Weekly check: works in OpenAlex that are not in `papers.bib`, with draft BibTeX |
| `openalex_seen.txt` | OpenAlex works already reviewed (baseline of 2026-12-01) |
| `../.github/workflows/cv.yml` | On every push touching `_cv/` or `papers.bib`: builds the PDF, commits it, redeploys the site |

## Build locally

```bash
cd _cv && latexmk        # → _cv/cv.pdf (needs python3 and a TeX distribution)
```

## What to edit

- **New paper**: add it to `_bibliography/papers.bib` only. It appears on the publications page and in the CV.
  Add `cv = {false}` to an entry to hide it from the CV but keep it on the website.
- **New student or postdoc**: `cv.tex` (Supervision) **and** `SUPERVISED` in `bib2tex.py` (underlining).
- **Positions, education, distinctions, grants**: `cv.tex` **and** the short list in `_includes/cv_short.liquid`
  (shown on the about page between news and selected publications).

## Weekly scheduled task

Prompt for a weekly scheduled task (Cowork), working folder `~/Documents/Python/celoy.github.io`:

> Weekly update of my publication list and CV, in ~/Documents/Python/celoy.github.io.
>
> 1. Run `git pull --ff-only`. If it fails or the working tree has uncommitted changes, stop and tell me.
> 2. Run `python3 _cv/openalex_watch.py` and read the report. If it says "Nothing new", stop and say so.
> 3. For each new work: if it is a peer-reviewed publication of mine (journal article, published
>    proceedings paper, or accepted paper), add it to `_bibliography/papers.bib` in date order
>    (newest first), in the style of the neighbouring entries: abbreviated journal name, `abbr`,
>    authors as "Family, I.", `doi`, `bibtex_show = {true}`. Start from the draft in the report and
>    check authors, volume and pages on the DOI landing page. If it is not CV material (abstract,
>    magazine piece, preprint of a paper already listed, duplicate), record it with
>    `python3 _cv/openalex_watch.py --mark <ID>`. If unsure, do neither and ask me.
> 4. For each "possible update", complete the entry (doi, volume, pages, year) and remove the
>    "Accepted" note.
> 5. If a co-author looks like a new student or postdoc of mine, do not guess: ask me.
> 6. Run `cd _cv && latexmk` and check that the CV builds without errors.
> 7. Show me the diff of `papers.bib` and `openalex_seen.txt`. Commit and push only after I confirm.

After the push, `cv.yml` rebuilds the PDF and redeploys the site.

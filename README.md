# CV and short CV

Both documents are generated from one file, `data/cv.yaml`. `build.py` renders it through the
Jinja templates in `templates/` into LaTeX, and `latexmk` compiles the result. Nothing under
`build/` is committed.

| Output | Variant | Length |
|---|---|---|
| `build/cv-Nikola_Maruszewski.pdf` | `cv` | full CV, 11pt |
| `build/resume-Nikola_Maruszewski.pdf` | `resume` | short CV, 10pt, at most 2 pages |

## Building

Requires TeX Live (MacTeX on macOS) and [uv](https://docs.astral.sh/uv/). `uv` installs the
Python dependencies declared inline in `build.py`.

```sh
make            # build both PDFs into build/
make cv         # or: make resume
make watch      # rebuild on every change to data/ or templates/
make list       # print which entries and bullets each variant includes
make fonts      # render the CV in each supported font, for comparison
make clean
```

The build fails if the short CV exceeds `max_pages`, if a text field the templates print is
missing, or if LaTeX reports an error. Overfull boxes wider than 1pt are printed as warnings.

## Editing `data/cv.yaml`

All content lives in this file. The templates only decide layout.

**Text markup.** Any text field accepts `**bold**`, `*italic*`, `[text](url)`, and `"quotes"`.
LaTeX special characters (`& % $ # _ ~ ^ { }`) are escaped automatically. For anything the
markup cannot express, replace the string with `{latex: '...'}`, which is passed through
unchanged.

**Dates.** Use `"YYYY-MM"` strings (`"YYYY-MM-DD"` for media items). A range is `start` plus
`end`. Use `end: present` for ongoing roles and `expected: true` for degrees in progress.

**Variants.** Every mapping (an entry, a role, a bullet, a contact) may carry `only: cv`,
`only: resume`, or `only: []` to hide it from both. Without `only`, an item appears in both
documents. A bullet is either a plain string or `{text: ..., only: ...}`.

**Variant settings.** The `variants:` block sets each document's section order and options:
`fontsize`, `pub_media` (show media coverage), `honors_compact` (one line per honor), and
`max_pages`. A `pagebreak` entry in `sections` forces a new page, and the build fails if the
content before it overflows.

**Publications.** `authors` is a list. `me` is replaced by the name in `profile` and set in
bold, and a trailing `*` marks equal contribution. The citation reads
`<authors>. <venue> (<venue_short>), <location>, <Month Year>. DOI: <doi>. Also, arXiv
<arxiv.category> arXiv:<arxiv.id>, <arxiv.date>. <extra>`. `doi` and `arxiv` (a mapping with `id`,
`category` such as `Hardware Architecture (cs.AR)`, and `date` as `"YYYY-MM"`) are optional and
render as links; `extra` is free text for anything else.

**Honors and grants.** An honor with a `grant:` field also appears under Research Grants, with
the grant text appended.

**Coursework.** `coursework` on an education entry is a list of course titles, rendered as one
"Relevant Coursework" bullet.

## Layout

All spacing and page-break rules live in `templates/cv.sty`. The section templates in
`templates/sections/` contain no manual spacing. A role (its title, summary, and bullets) never
splits across pages, and an organization's name stays with its first role. Section headings
need room for at least five lines below them, or they move to the next page.

## Publishing

On every push to `master` that touches `data/`, `templates/`, `build.py`, or the `Makefile`,
GitHub Actions builds both PDFs and uploads them to the rolling `latest` release. It then
triggers a redeploy of [marusz.com](https://marusz.com), which downloads the PDFs from that
release. The trigger needs a fine-grained personal access token with Actions read/write
permission on `egelja/egelja.github.io`, stored as the `SITE_DISPATCH_TOKEN` secret in this
repository.

Stable PDF links:

- https://github.com/egelja/resume/releases/download/latest/cv-Nikola_Maruszewski.pdf
- https://github.com/egelja/resume/releases/download/latest/resume-Nikola_Maruszewski.pdf

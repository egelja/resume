#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["jinja2>=3.1", "pyyaml>=6"]
# ///
"""Render data/cv.yaml into LaTeX for each variant and compile it.

Usage:
  uv run build.py [all|cv|resume]      build PDFs into build/
  uv run build.py --list [cv|resume]   show what each variant includes
  uv run build.py fonts                render the CV in every font to build/fonts/
  uv run build.py --watch              rebuild on changes to data/ or templates/
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import jinja2
import yaml

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "cv.yaml"
TEMPLATES = ROOT / "templates"
BUILD = ROOT / "build"

FONTS = {
    "cm": r"\usepackage{lmodern}",
    "xcharter": r"\usepackage{XCharter}",
    "libertinus": r"\usepackage{libertinus}",
}

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS_FULL = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]


class BuildError(Exception):
    pass


# --------------------------------------------------------------------------- data

_DROP = object()


def _normalize(node):
    """Turn YAML-parsed dates back into ISO strings."""
    if isinstance(node, dict):
        return {k: _normalize(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_normalize(v) for v in node]
    if isinstance(node, (dt.date, dt.datetime)):
        return node.isoformat()[:10]
    return node


def prune(node, variant: str):
    """Drop every mapping whose `only` excludes this variant; strip `only` keys."""
    if isinstance(node, dict):
        if "only" in node:
            only = node["only"]
            allowed = [only] if isinstance(only, str) else list(only or [])
            if variant not in allowed:
                return _DROP
        out = {}
        for k, v in node.items():
            if k == "only":
                continue
            pv = prune(v, variant)
            if pv is not _DROP:
                out[k] = pv
        return out
    if isinstance(node, list):
        return [p for p in (prune(x, variant) for x in node) if p is not _DROP]
    return node


def load() -> dict:
    with DATA.open() as f:
        data = _normalize(yaml.safe_load(f))
    for name, v in data["variants"].items():
        for s in v["sections"]:
            if s != "pagebreak" and not (TEMPLATES / "sections" / f"{s}.tex.j2").exists():
                raise BuildError(f"variant {name!r}: unknown section {s!r}")
    return data


# ------------------------------------------------------------------------ filters

_ESCAPES = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
    "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
}
_ESC_RE = re.compile(r"[\\&%$#_{}~^]")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_ITAL_RE = re.compile(r"(?<![*\w])\*(?=\S)(.+?)(?<=\S)\*(?![*\w])")
_QUOTE_RE = re.compile(r'"([^"]*)"')


def _check(value, what="value"):
    if isinstance(value, jinja2.Undefined):
        value._fail_with_undefined_error()
    if value is None:
        raise BuildError(f"missing {what}")


def url(u: str) -> str:
    _check(u, "url")
    return str(u).replace("\\", "/").replace("%", r"\%").replace("#", r"\#")


def tex(value) -> str:
    """Mini-markdown -> LaTeX, escaping everything else."""
    _check(value)
    if isinstance(value, dict):
        if "latex" in value:
            return value["latex"]
        if "text" in value:
            return tex(value["text"])
        raise BuildError(f"cannot render mapping {value!r}")
    s = str(value)
    links: list[str] = []

    def stash(m: re.Match) -> str:
        links.append(rf"\href{{{url(m.group(2))}}}{{{tex(m.group(1))}}}")
        return f"\x00{len(links) - 1}\x00"

    s = _LINK_RE.sub(stash, s)
    s = _ESC_RE.sub(lambda m: _ESCAPES[m.group(0)], s)
    s = _BOLD_RE.sub(r"\\textbf{\1}", s)
    s = _ITAL_RE.sub(r"\\textit{\1}", s)
    s = _QUOTE_RE.sub(r"``\1''", s)
    return re.sub("\x00(\\d+)\x00", lambda m: links[int(m.group(1))], s)


def link(text, href=None) -> str:
    body = tex(text)
    if href is None or isinstance(href, jinja2.Undefined):
        return body
    return rf"\href{{{url(href)}}}{{{body}}}"


def _parse(d: str) -> tuple[int, int, int | None]:
    m = re.fullmatch(r"(\d{4})-(\d{2})(?:-(\d{2}))?", str(d))
    if not m:
        raise BuildError(f"bad date {d!r}; expected YYYY-MM or YYYY-MM-DD")
    return int(m.group(1)), int(m.group(2)), int(m.group(3)) if m.group(3) else None


def month(d) -> str:
    _check(d, "date")
    if str(d).lower() == "present":
        return "Present"
    y, m, _ = _parse(d)
    return f"{MONTHS[m - 1]} {y}"


def month_full(d) -> str:
    y, m, _ = _parse(d)
    return f"{MONTHS_FULL[m - 1]} {y}"


def day_full(d) -> str:
    y, m, day = _parse(d)
    return f"{MONTHS[m - 1]} {day}, {y}" if day else month_full(d)


def daterange(entry: dict) -> str:
    if "date" in entry:
        return month(entry["date"])
    if "start" not in entry:
        raise BuildError(f"entry has no date/start: {entry}")
    start = month(entry["start"])
    if "end" not in entry:
        return start
    end = month(entry["end"])
    if entry.get("expected"):
        end = f"Expected {end}"
    return f"{start} -- {end}"


def make_authors(name: str):
    def authors(lst) -> str:
        out = []
        for a in lst:
            a = str(a)
            star = a.endswith("*")
            a = a.rstrip("*").strip()
            s = rf"\textbf{{{tex(name)}{'*' if star else ''}}}" if a == "me" else tex(a) + ("*" if star else "")
            out.append(s)
        if len(out) <= 2:
            return " and ".join(out)
        return ", ".join(out[:-1]) + ", and " + out[-1]
    return authors


def courses(lst) -> str:
    """Join course titles with '; '."""
    return "; ".join(tex(c) for c in lst)


def has_equal(lst) -> bool:
    return any(str(a).endswith("*") for a in lst)


# ------------------------------------------------------------------------- render

def env(name: str) -> jinja2.Environment:
    e = jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATES),
        block_start_string="<%", block_end_string="%>",
        variable_start_string="<<", variable_end_string=">>",
        comment_start_string="<#", comment_end_string="#>",
        trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True,
        autoescape=False,
    )
    e.filters.update(tex=tex, url=url, link=link, month=month, month_full=month_full,
                     day_full=day_full, daterange=daterange, authors=make_authors(name),
                     has_equal=has_equal, courses=courses)
    return e


def render(data: dict, variant: str, font: str | None = None) -> str:
    d = prune(data, variant)
    v = d["variants"][variant]
    v.setdefault("options", {})
    font = font or d.get("style", {}).get("font", "cm")
    if font not in FONTS:
        raise BuildError(f"unknown font {font!r}; choose from {sorted(FONTS)}")
    ctx = {**d, "variant": v, "font_preamble": FONTS[font]}
    return env(d["profile"]["name"]).get_template("main.tex.j2").render(ctx)


def compile_tex(tex_path: Path) -> Path:
    shutil.copy(TEMPLATES / "cv.sty", tex_path.parent / "cv.sty")
    cmd = ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "-file-line-error",
           tex_path.name]
    r = subprocess.run(cmd, cwd=tex_path.parent, capture_output=True, text=True)
    log = tex_path.with_suffix(".log")
    if r.returncode != 0:
        tail = log.read_text(errors="replace").splitlines()[-40:] if log.exists() else [r.stdout]
        raise BuildError(f"LaTeX failed for {tex_path.name}:\n" + "\n".join(tail))
    text = log.read_text(errors="replace")
    overfull = re.findall(r"Overfull \\hbox \(([\d.]+)pt too wide\)", text)
    big = [o for o in overfull if float(o) > 1.0]
    if big:
        print(f"  warning: {len(big)} overfull hbox(es) > 1pt in {log.name}: {big}")
    return tex_path.with_suffix(".pdf")


def page_count(tex_path: Path) -> int:
    m = re.search(r"Output written on .*?\((\d+) pages?", tex_path.with_suffix(".log").read_text(errors="replace"))
    return int(m.group(1)) if m else -1


def check_page1(tex_path: Path) -> None:
    aux = tex_path.with_suffix(".aux").read_text()
    m = re.search(r"\\newlabel\{page1end\}\{\{[^}]*\}\{(\d+)\}", aux)
    log = tex_path.with_suffix(".log").read_text(errors="replace")
    t = re.search(r"CVPAGE1END total=([\d.]+)pt goal=([\d.]+)pt baseline=([\d.]+)pt", log)
    if m and int(m.group(1)) > 1:
        over = f" by about {float(t.group(1)) / float(t.group(3)):.0f} lines" if t else ""
        raise BuildError(f"{tex_path.stem}: page-1 content overflows onto page {m.group(1)}{over}. "
                         "Trim content or tag bullets `only: cv`.")
    if t:
        free = (float(t.group(2)) - float(t.group(1))) / float(t.group(3))
        print(f"  {tex_path.stem}: page 1 has about {free:.0f} lines free")


def build(variant: str, data: dict) -> Path:
    v = data["variants"][variant]
    BUILD.mkdir(exist_ok=True)
    tex_path = BUILD / f"{v['file']}.tex"
    tex_path.write_text(render(data, variant))
    pdf = compile_tex(tex_path)
    if "pagebreak" in v["sections"]:
        check_page1(tex_path)
    pages = page_count(tex_path)
    limit = v.get("options", {}).get("max_pages")
    if limit and pages > limit:
        raise BuildError(f"{tex_path.stem}: {pages} pages, over the limit of {limit} (options.max_pages).")
    print(f"  {variant}: {pdf.relative_to(ROOT)} ({pages} pages)")
    return pdf


def build_fonts(data: dict) -> None:
    out = BUILD / "fonts"
    out.mkdir(parents=True, exist_ok=True)
    for font in FONTS:
        p = out / f"cv-{font}.tex"
        p.write_text(render(data, "cv", font=font))
        compile_tex(p)
        print(f"  {font}: {p.with_suffix('.pdf').relative_to(ROOT)}")


def list_variant(data: dict, variant: str) -> None:
    d = prune(data, variant)
    v = d["variants"][variant]
    print(f"== {variant}: {v['title']} ({v['file']}.pdf)")
    for s in v["sections"]:
        if s == "pagebreak":
            print("  ---- page break ----")
            continue
        print(f"  [{s}]")
        for item in d.get(s if s != "grants" else "honors", []):
            if s == "grants" and "grant" not in item:
                continue
            label = next((item[k] for k in ("institution", "org", "title", "name", "category")
                          if k in item), "?")
            label = label.get("latex", label) if isinstance(label, dict) else label
            print(f"    - {label}")
            for r in item.get("roles", []):
                print(f"        * {r['title']} ({len(r.get('bullets', []))} bullets)")
            if "bullets" in item:
                print(f"        ({len(item['bullets'])} bullets)")


def watch(targets: list[str]) -> None:
    def stamp():
        return max(p.stat().st_mtime for p in [*TEMPLATES.rglob("*"), DATA] if p.is_file())
    last = 0.0
    print("watching data/ and templates/ (Ctrl-C to stop)")
    while True:
        s = stamp()
        if s != last:
            last = s
            try:
                data = load()
                for t in targets:
                    build(t, data)
            except (BuildError, yaml.YAMLError, jinja2.TemplateError) as e:
                print(f"error: {e}")
        time.sleep(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?", default="all")
    ap.add_argument("--list", action="store_true", help="list variant contents instead of building")
    ap.add_argument("--watch", action="store_true", help="rebuild on change")
    args = ap.parse_args()
    try:
        data = load()
        variants = list(data["variants"])
        if args.target == "fonts":
            build_fonts(data)
            return 0
        targets = variants if args.target == "all" else [args.target]
        for t in targets:
            if t not in variants:
                raise BuildError(f"unknown target {t!r}; choose from all, fonts, {', '.join(variants)}")
        if args.list:
            for t in targets:
                list_variant(data, t)
        elif args.watch:
            watch(targets)
        else:
            for t in targets:
                build(t, data)
    except (BuildError, jinja2.TemplateError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

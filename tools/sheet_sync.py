#!/usr/bin/env python3
"""Compare the Google Sheet version of the Mastery Guide with the site, and
prepare the edits that bring the sheet in line.

The site is the master copy. This script only ever *reads* the sheet, through
its public .xlsx export (no login needed); the edits are made separately, by
Claude through the Google Sheets connector or by hand from the change list.
See "Google Sheet sync" in CLAUDE.md for the whole procedure.

Usage:
    python3 tools/sheet_sync.py                       # print the change list
    python3 tools/sheet_sync.py --save before.xlsx    # ... and keep the export
    python3 tools/sheet_sync.py --requests out/       # ... and write the edits
    python3 tools/sheet_sync.py --verify before.xlsx  # after editing the sheet

--requests writes one JSON file per tab, each holding a `requests` list for the
connector's update_spreadsheet tool (spreadsheets.batchUpdate). Every edit is
simulated here first; one whose result wouldn't match the site is not written
but listed under "Needs doing by hand".

--verify takes the export saved before the edits. It checks that every cell on
that export's change list now holds the new text and that no other cell changed
(a new Revisions entry is reported here, as it is written by hand), and then
prints whatever still differs from the site.

What is compared, on the eight class tabs and Most Recent: operators present,
stars, archetype, pool, grades (with asterisks and breakpoint labels),
write-ups and "Last Updated" dates. Also paragraphs of the Glossary, Other
Topics and CN Lookahead pages that the sheet lacks, and the newest revision
entry. Not compared: the EN Kit / PRTS links, images, and the Introduction.

New units are on two tabs of the sheet, Most Recent and their class tab. The site
has one copy, on the class page, which Most Recent shows through the write-up
shortcode; both tabs are compared with that copy.

Text is compared ignoring quote style, spacing and asterisks, because the sheet
writes emphasis as a literal *word* where the site has italics. Real italics
are used only for asterisk notes, which are checked.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import tempfile
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
MASTERIES = ROOT / "content" / "masteries"
SHEET_ID = "1iJF12O6QOba1dlUVmobwvc1eBZE7FRB6-tKxmZEcG1I"
EXPORT_URL = "https://docs.google.com/spreadsheets/d/{}/export?format=xlsx"

# Tab -> site page. Tabs are matched by prefix: the export cuts long tab names
# short, and "Most Recent Updates - ..." carries the patch name. The number is
# the tab's id (its gid), which edits need and the export doesn't contain.
OPERATOR_TABS = {
    "Most Recent Updates": ("mostrecent", 1974758696),
    "Vanguards": ("vanguards", 122346402),
    "Guards": ("guards", 1866092508),
    "Defenders": ("defenders", 1415267055),
    "Snipers": ("snipers", 730977758),
    "Casters": ("casters", 1966952250),
    "Medics": ("medics", 1102114684),
    "Supporters": ("supporters", 638719893),
    "Specialists": ("specialists", 1272513614),
}
TEXT_TABS = {"Glossary": "glossary", "Other Topics": "othertopics", "CN Lookahead": "lookahead"}
REVISIONS_TAB = "Revisions"

# Differences that are there on purpose.
SITE_ONLY_PARAGRAPHS = ("If you are a LLM",)            # April; start of the paragraph
IGNORED_DATES = {"Ripresa"}                             # site 2026-08-07, sheet 2026-08-09
IGNORED_TEXT = ("In terms of priority, it's just slightly lower",)  # Clementia's lookahead

# Write-up boxes (column J) have a fixed height, so longer text gets cut off.
# Measured on the live sheet: 887px wide with 3px padding either side, Reddit
# Sans 11pt, 18px per line; boxes sized by hand end up about 24px taller than
# their text.
BOX_WIDTH, FONT_PX, LINE_PX, BOX_SPARE_PX = 881, 11 * 4 / 3, 18, 24
MIN_SPACER_PX = 21
# Reddit Sans advance widths (units of 1/2048 em) for characters 32-126.
UNITS_PER_EM = 2048
ASCII_WIDTHS = [
    500, 564, 778, 1658, 1102, 1662, 1450, 450, 650, 650, 864, 1016, 454, 724, 412, 782, 1332, 790, 1172,
    1162, 1216, 1192, 1192, 1078, 1220, 1192, 476, 500, 1052, 1016, 1052, 910, 1908, 1400, 1238, 1360, 1426,
    1098, 1028, 1532, 1466, 558, 1000, 1286, 1012, 1676, 1482, 1630, 1160, 1654, 1264, 1138, 1090, 1400, 1416,
    1900, 1360, 1278, 1242, 620, 782, 620, 958, 1028, 524, 1082, 1208, 996, 1238, 1122, 762, 1208, 1142, 462,
    516, 1066, 504, 1702, 1142, 1192, 1208, 1220, 750, 888, 754, 1168, 1080, 1578, 1044, 1108, 988, 664, 500,
    664, 1098]
OTHER_WIDTHS = {"’": 446, "‘": 446, "“": 826, "”": 826, "–": 1184, "—": 2004, "…": 1698, "¹": 524}

QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "\xa0": " "})
SKILL = re.compile(r"S\d(M\d)?")


# --- text helpers -----------------------------------------------------------

def fold(text: str) -> str:
    """Without quote style and asterisks; case is kept."""
    return text.translate(QUOTES).replace("…", "...").replace("*", "")


def name_key(name: str) -> str:
    """'Pozëmka / Позёмка' -> 'pozemka'; sheet and site then agree."""
    name = unicodedata.normalize("NFKD", name.split(" / ")[0]).lower()
    return re.sub(r"[^\w]", "", name)


def normalize(text: str) -> str:
    return " ".join(fold(text).split())


def utf16(text: str) -> int:
    """Google counts text positions in UTF-16 units."""
    return len(text.encode("utf-16-le")) // 2


def line_count(text: str) -> int:
    """Lines the text takes in a write-up box, wrapped like the sheet does."""
    def width(s: str) -> float:
        units = sum(ASCII_WIDTHS[ord(c) - 32] if 32 <= ord(c) < 127 else OTHER_WIDTHS.get(c, 1100) for c in s)
        return units * FONT_PX / UNITS_PER_EM

    lines = 0
    for paragraph in text.split("\n"):
        lines += 1
        used = 0.0
        for word in paragraph.split(" "):
            needed = width(word)
            if used and used + width(" ") + needed > BOX_WIDTH:
                lines += 1
                used = needed
            else:
                used += (width(" ") if used else 0) + needed
    return lines


# --- the sheet --------------------------------------------------------------

@dataclass
class Run:
    text: str
    italic: bool = False
    link: bool = False


@dataclass
class Tab:
    name: str
    cells: dict[tuple[str, int], list[Run]] = field(default_factory=dict)
    heights: dict[int, float] = field(default_factory=dict)      # px
    merges: dict[str, str] = field(default_factory=dict)         # "J29" -> "J38"

    def text(self, column: str, row: int) -> str:
        return "".join(run.text for run in self.cells.get((column, row), []))

    @property
    def last_row(self) -> int:
        return max(row for _, row in self.cells)


@dataclass
class SheetOperator:
    name: str
    tab: Tab
    row: int
    end: int                                  # first row of the next operator
    skills: list[dict] = field(default_factory=list)
    updated: tuple[int, str] | None = None    # (row, yyyy-mm-dd)

    @property
    def runs(self) -> list[Run]:
        return self.tab.cells.get(("J", self.row), [])

    @property
    def text(self) -> str:
        return "".join(run.text for run in self.runs)


def load_sheet(path: Path) -> dict[str, Tab]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    book = zipfile.ZipFile(path)

    def on(properties, tag: str) -> bool:
        found = properties.find(ns + tag) if properties is not None else None
        return found is not None and found.get("val", "1") not in ("0", "none")

    styles = ET.fromstring(book.read("xl/styles.xml"))
    fonts = [on(font, "i") for font in styles.find(ns + "fonts")]
    italic_style = [fonts[int(xf.get("fontId", 0))] for xf in styles.find(ns + "cellXfs")]

    strings = []
    for item in ET.fromstring(book.read("xl/sharedStrings.xml")):
        runs = []
        for part in item:
            if part.tag == ns + "t":
                runs.append((part.text or "", None, False))
            elif part.tag == ns + "r":
                props = part.find(ns + "rPr")
                runs.append((part.find(ns + "t").text or "", on(props, "i"), on(props, "u")))
        strings.append(runs)

    targets = {r.get("Id"): r.get("Target") for r in ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))}
    tabs = {}
    for entry in ET.fromstring(book.read("xl/workbook.xml")).iter(ns + "sheet"):
        root = ET.fromstring(book.read("xl/" + targets[entry.get(rel + "id")].replace("/xl/", "")))
        tab = tabs[entry.get("name")] = Tab(entry.get("name"))
        for row in root.iter(ns + "row"):
            tab.heights[int(row.get("r"))] = float(row.get("ht", 15.75)) * 4 / 3
        for merge in root.iter(ns + "mergeCell"):
            first, _, last = merge.get("ref").partition(":")
            tab.merges[first] = last
        for cell in root.iter(ns + "c"):
            value = cell.find(ns + "v")
            if value is None:
                continue
            column, row = re.fullmatch(r"([A-Z]+)(\d+)", cell.get("r")).groups()
            base = italic_style[int(cell.get("s", 0))]
            runs = strings[int(value.text)] if cell.get("t") == "s" else [(value.text or "", None, False)]
            tab.cells[column, int(row)] = [Run(t, base if i is None else i, u) for t, i, u in runs]
    return tabs


def find_tab(tabs: dict[str, Tab], prefix: str) -> Tab:
    for name, tab in tabs.items():
        if name.startswith(prefix):
            return tab
    sys.exit(f"No tab starting with {prefix!r} in the sheet: was it renamed?")


def sheet_operators(tab: Tab) -> dict[str, SheetOperator]:
    """An operator block starts at a name in A with stars in D one row below."""
    last = tab.last_row
    starts = [r for r in range(1, last) if tab.text("A", r).strip() and "★" in tab.text("D", r + 1)]
    operators = {}
    for row, end in zip(starts, starts[1:] + [last + 1]):
        op = SheetOperator(tab.text("A", row).strip(), tab, row, end)
        columns: list[str] = []
        for r in range(row + 1, end):
            label = tab.text("A", r).strip()
            if label == "Skill":
                columns = [c for c in "BCDEFGHI" if tab.text(c, r).strip()]
            elif SKILL.fullmatch(label) and columns:
                breakpoint_label = tab.text("C", r).strip()
                has_label = breakpoint_label.startswith("Breakpoint")
                grade_row = r + 1 if has_label else r
                # A label alone ("Breakpoint - S1M1", grades None) has no grade row of its own.
                no_grades = has_label and bool(SKILL.fullmatch(tab.text("A", r + 1).strip()))
                op.skills.append({
                    "skill": label, "label": breakpoint_label if has_label else "", "label_cell": f"C{r}",
                    "cells": [f"{c}{grade_row}" for c in columns],
                    "grades": ["" if no_grades else tab.text(c, grade_row).strip() for c in columns]})
            if m := re.match(r"\s*Last Updated:\s*(\S+)", tab.text("J", r), re.I):
                op.updated = (r, m[1])
        operators[name_key(op.name)] = op
    return operators


# --- the site ---------------------------------------------------------------

@dataclass
class SiteOperator:
    name: str
    id: str
    pool: str
    rows: list[list[str]]                     # [skill, grades..., optional breakpoint label]
    runs: list[Run]
    links: dict[str, str]                     # link text -> url
    updated: str

    @property
    def text(self) -> str:
        return "".join(run.text for run in self.runs)


def markdown_runs(paragraphs: list[str]) -> tuple[list[Run], dict[str, str]]:
    """Markdown as the sheet writes it: asterisk notes italic, links as links,
    emphasis left as a literal *word*."""
    runs: list[Run] = []
    links = {}

    def add(text: str, italic: bool) -> None:
        position = 0
        for m in re.finditer(r"\[([^\]]+)\]\(([^)]*)\)", text):
            runs.append(Run(unescape(text[position:m.start()]), italic))
            runs.append(Run(unescape(m[1]), italic, True))
            links[unescape(m[1])] = m[2]
            position = m.end()
        runs.append(Run(unescape(text[position:]), italic))

    for i, paragraph in enumerate(paragraphs):
        if i:
            runs.append(Run("\n\n"))
        if note := re.fullmatch(r"\\\*\s*\*(.*)\*(\.?)", paragraph, re.S):
            add("\\* " + note[1] + note[2], True)
        else:
            add(paragraph, False)
    return [run for run in runs if run.text], links


def unescape(text: str) -> str:
    return re.sub(r"\\([\\`*_{}\[\]()#+\-.!>~|])", r"\1", text)


def paragraphs_of(markdown: str) -> list[str]:
    markdown = re.sub(r"\{\{[<%].*?[%>]\}\}", "", markdown, flags=re.S)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", markdown)]
    return [p for p in paragraphs if p and not p.startswith(SITE_ONLY_PARAGRAPHS)]


@cache
def site_operators(page: str) -> dict[str, SiteOperator]:
    """The page's write-ups, including those it shows from a class page through
    the write-up shortcode (Most Recent)."""
    source = (MASTERIES / f"{page}.md").read_text(encoding="utf-8")
    operators = {}
    for block in re.split(r"^###\s+", source, flags=re.M)[1:]:
        block = re.split(r"^#{1,2}\s", block, flags=re.M)[0]
        heading, _, body = block.partition("\n")
        table = re.search(r"\{\{< mastery-table-(?:is|enhanced) (.*?)>\}\}", body)
        if not table:
            continue
        params = dict(re.findall(r'(\w+)="([^"]*)"', table[1]))
        rows = [[v.strip() for v in row.split(",")] for row in params.get("rows", "").split("|") if row]
        updated = re.search(r'last-updated "([^"]+)"', body)
        runs, links = markdown_runs(paragraphs_of(body))
        operators[name_key(heading)] = SiteOperator(
            heading.strip(), params["id"], params.get("pool", ""), rows, runs, links, updated[1] if updated else "")
    for wanted in re.findall(r'\{\{%\s*write-up\s+"([^"]+)"', source):
        found = [(key, op) for other, _ in OPERATOR_TABS.values() if other != page
                 for key, op in site_operators(other).items() if wanted == op.id or name_key(wanted) == key]
        if not found:
            sys.exit(f"{page}.md shows write-up {wanted!r}, but no class page has it")
        operators[found[0][0]] = found[0][1]
    return operators


# --- comparing --------------------------------------------------------------

@dataclass
class Change:
    tab: str
    cell: str
    operator: str
    kind: str                                 # grade, label, pool, class, stars, write-up, date
    old: str
    new: str
    sheet_op: SheetOperator | None = None
    site_op: SiteOperator | None = None


def word_diff(old: str, new: str) -> list[tuple[str, str, str]]:
    """[(words before, removed, added)], by whole words, ignoring quote style."""
    a, b = old.split(), new.split()
    matcher = difflib.SequenceMatcher(None, [fold(w) for w in a], [fold(w) for w in b], autojunk=False)
    return [(" ".join(a[max(0, i1 - 4):i1]), " ".join(a[i1:i2]), " ".join(b[j1:j2]))
            for op, i1, i2, j1, j2 in matcher.get_opcodes() if op != "equal"]


def compare(tabs: dict[str, Tab]) -> tuple[list[Change], list[str]]:
    """The cell changes, and notes on what has to be done by hand."""
    characters = {c["id"]: c for c in yaml.safe_load(
        (ROOT / "assets/game_img/processed/characters.yml").read_text(encoding="utf-8"))}
    pool_names = yaml.safe_load((ROOT / "data/pools.yaml").read_text(encoding="utf-8"))
    operator_pools = yaml.safe_load((ROOT / "data/operator_pools.yaml").read_text(encoding="utf-8"))
    changes: list[Change] = []
    manual: list[str] = []

    for prefix, (page, _) in OPERATOR_TABS.items():
        sheet = sheet_operators(find_tab(tabs, prefix))
        site = site_operators(page)
        manual += [f"{prefix}: {op.name} is on the site but not in the sheet" for k, op in site.items() if k not in sheet]
        manual += [f"{prefix}: {op.name} (row {op.row}) is in the sheet but not on the site"
                   for k, op in sheet.items() if k not in site]

        for key, web in site.items():
            if key not in sheet:
                continue
            op = sheet[key]

            def differs(cell: str, kind: str, old: str, new: str) -> None:
                changes.append(Change(prefix, cell, op.name, kind, old, new, op, web))

            character = characters.get(f"char_{web.id}", {})
            pool = web.pool or pool_names.get(str(operator_pools.get(web.id, "")), "")
            archetype = character.get("sub_profession_name", "")
            for offset, kind, new in ((1, "stars", character.get("stars", "")), (2, "class", archetype), (3, "pool", pool)):
                old = " ".join(op.tab.text("D", op.row + offset).split())
                if new and new != "unknown" and old != new:
                    differs(f"D{op.row + offset}", kind, old, new)

            compare_grades(prefix, web, op, differs, manual)

            if normalize(op.text) != normalize(web.text):
                differs(f"J{op.row}", "write-up", op.text, web.text)
            if op.updated and web.updated and op.updated[1] != web.updated and op.name not in IGNORED_DATES:
                differs(f"J{op.updated[0]}", "date", op.updated[1], web.updated)

            for paragraph in split_runs(op.runs):
                text = "".join(run.text for run in paragraph)
                if re.match(r"\s*\*\s", text) and any(not r.italic for r in paragraph if r.text.strip(" *")):
                    manual.append(f"{prefix}!J{op.row} {op.name}: asterisk note isn't fully italic")
    return changes, manual


def compare_grades(prefix: str, web: SiteOperator, op: SheetOperator, differs, manual: list[str]) -> None:
    if [row[0] for row in web.rows] != [s["skill"] for s in op.skills]:
        manual.append(f"{prefix}: {op.name} has other skill rows: site {[r[0] for r in web.rows]}, "
                      f"sheet {[s['skill'] for s in op.skills]}")
        return
    for row, skill in zip(web.rows, op.skills):
        grades, label = row[1:], ""
        if grades and grades[-1].startswith("Breakpoint"):
            label = grades.pop()
        if len(grades) != len(skill["cells"]):
            manual.append(f"{prefix}: {op.name} {row[0]} has {len(grades)} grades on the site, "
                          f"{len(skill['cells'])} columns in the sheet")
            continue
        if label != skill["label"]:
            if label and skill["label"]:
                differs(skill["label_cell"], "label", skill["label"], label)
            else:
                manual.append(f"{prefix}: {op.name} {row[0]} breakpoint: site {label!r}, sheet {skill['label']!r}")
                continue
        # "None" across the whole row is one merged cell in the sheet, or left out under a breakpoint label.
        if set(grades) == {"None"} and set(skill["grades"]) <= {"None", ""}:
            continue
        if "" in skill["grades"]:
            manual.append(f"{prefix}: {op.name} {row[0]} needs separate cells: site {grades}, sheet {skill['grades']}")
            continue
        for cell, old, new in zip(skill["cells"], skill["grades"], grades):
            if old != new:
                differs(cell, "grade", old, new)


def split_runs(runs: list[Run]) -> list[list[Run]]:
    paragraphs: list[list[Run]] = [[]]
    for run in runs:
        for i, part in enumerate(run.text.split("\n")):
            if i:
                paragraphs.append([])
            if part:
                paragraphs[-1].append(Run(part, run.italic, run.link))
    return paragraphs


def compare_text_tabs(tabs: dict[str, Tab]) -> list[str]:
    """Site paragraphs the sheet lacks, each with the words that differ."""
    found = []
    for prefix, page in TEXT_TABS.items():
        cells = [p for runs in find_tab(tabs, prefix).cells.values()
                 for p in "".join(r.text for r in runs).split("\n") if p.strip()]
        sheet_text = " ".join(normalize(p) for p in cells)
        source = (MASTERIES / f"{page}.md").read_text(encoding="utf-8").split("+++", 2)[-1]
        for paragraph in paragraphs_of(source):
            if paragraph.startswith(("#", "|", "- [", "*Estimated", "---")):
                continue
            for line in paragraph.split("\n"):
                line = "".join(r.text for r in markdown_runs([re.sub(r"^\s*([-*]|\d+\.)\s+", "", line)])[0])
                text = normalize(line)
                if len(text) < 60 or text in sheet_text or any(normalize(i) in text for i in IGNORED_TEXT):
                    continue
                words = set(text.split())
                nearest = max(cells, key=lambda c: len(words & set(normalize(c).split())) / (len(words) + len(c.split())))
                if difflib.SequenceMatcher(None, text.split(), normalize(nearest).split()).ratio() < 0.5:
                    found.append(f"{prefix}: not in the sheet: {line[:150]}")
                else:
                    found += [f"{prefix}: … {before} [{old}] -> [{new}]" for before, old, new in word_diff(nearest, line)]
    return found


def compare_revisions(tabs: dict[str, Tab]) -> list[str]:
    tab = find_tab(tabs, REVISIONS_TAB)
    entries = {}
    for (column, row), runs in tab.cells.items():
        if column == "A" and re.fullmatch(r"\d{5}(\.0)?", runs[0].text):
            entries.setdefault(date(1899, 12, 30) + timedelta(days=int(float(runs[0].text))), []).append(row)
    newest = max(entries)
    source = (MASTERIES / "revisions.md").read_text(encoding="utf-8")
    parts = re.split(r"^\*\*(\w+ \d+, \d{4})\*\*\s*$", source, flags=re.M)[1:]
    found = []
    for day, body in zip(parts[::2], parts[1::2]):
        day = datetime.strptime(day, "%B %d, %Y").date()
        if day > newest:
            found.append(f"{REVISIONS_TAB}: no entry for {day}: insert a row at the top")
        elif day == newest and not any(normalize(tab.text("B", r)) == normalize(unescape(body)) for r in entries[day]):
            found.append(f"{REVISIONS_TAB}!B{entries[day][0]}: entry for {day} differs from the site "
                         "(fine if the difference is only web or sheet maintenance)")
    return found


# --- box heights ------------------------------------------------------------

@dataclass
class Resize:
    tab: str
    row: int
    operator: str
    old: int
    new: int


def resizes(changes: list[Change]) -> list[Resize]:
    """New heights for the boxes of changed write-ups whose text no longer
    fits, or that got shorter and now leaves a clear gap. Only the empty spacer row at the bottom of
    the box changes, so the grade table beside it stays put."""
    found = []
    for change in changes:
        if change.kind != "write-up":
            continue
        tab, op = change.sheet_op.tab, change.sheet_op
        last = int(tab.merges.get(change.cell, change.cell)[1:])
        height = lambda r: tab.heights.get(r, 21)
        box = sum(height(r) for r in range(op.row, last + 1))
        lines = line_count(change.new)
        spare = box - lines * LINE_PX
        gap = spare > 2 * BOX_SPARE_PX and lines < line_count(change.old)
        if not (spare < 0 or gap) or any(tab.text(c, last).strip() for c in "ABCDEFGH"):
            if spare < 0:
                print(f"WARNING: {op.name}'s text needs {-spare:.0f}px more, but row {last} isn't empty", file=sys.stderr)
            continue
        old = round(height(last))
        new = max(MIN_SPACER_PX, round(old - spare + BOX_SPARE_PX))
        if new != old:
            found.append(Resize(change.tab, last, op.name, old, new))
    return found


# --- edits ------------------------------------------------------------------

def merged_text(old_runs: list[Run], site_runs: list[Run]) -> list[Run]:
    """The sheet's text with only the differing words taken from the site, so
    the rest keeps the sheet's own quote style and formatting."""
    def tokens(runs: list[Run]) -> list[tuple[str, list[tuple[bool, bool]]]]:
        text = "".join(r.text for r in runs)
        flags = [(r.italic, r.link) for r in runs for _ in r.text]
        return [(m[0], flags[m.start():m.end()]) for m in re.finditer(r"\s+|\S+", text)]

    a, b = tokens(old_runs), tokens(site_runs)
    key = lambda token: ("\n" if "\n" in token else " ") if token.isspace() else fold(token)
    matcher = difflib.SequenceMatcher(None, [key(t) for t, _ in a], [key(t) for t, _ in b], autojunk=False)
    result: list[Run] = []
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        for text, flags in a[i1:i2] if op == "equal" else b[j1:j2]:
            for character, (italic, link) in zip(text, flags):
                if result and (result[-1].italic, result[-1].link) == (italic, link):
                    result[-1].text += character
                else:
                    result.append(Run(character, italic, link))
    return result


def replacements(old: str, new: str) -> list[tuple[str, str]] | None:
    """Find/replace pairs turning old into new, each find occurring once at the
    time it runs. None if that isn't practical and the cell is better replaced."""
    a, b = re.findall(r"\s+|\S+", old), re.findall(r"\s+|\S+", new)
    segments: list[list[int]] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if segments and i1 - segments[-1][1] <= 6:         # close together: one replacement
            segments[-1][1], segments[-1][3] = i2, j2
        else:
            segments.append([i1, i2, j1, j2])
    if sum(j2 - j1 for _, _, j1, j2 in segments) > len(b) / 3:
        return None
    pairs, current = [], old
    for i1, i2, j1, j2 in segments:
        for context in range(4, 40, 2):
            before, after = "".join(a[max(0, i1 - context):i1]), "".join(a[i2:i2 + 2])
            before, after = before.rpartition("\n")[2], after.partition("\n")[0]
            find = (before + "".join(a[i1:i2]) + after).strip()
            replace = (before + "".join(b[j1:j2]) + after).strip()
            if find and "\n" not in find and current.count(find) == 1:
                break
        else:
            return None
        current = current.replace(find, replace)
        pairs.append((find, replace))
    return pairs if current == new else None


def build_requests(changes: list[Change], boxes: list[Resize]) -> tuple[dict[str, list[dict]], list[str]]:
    requests: dict[str, list[dict]] = {}
    manual = []

    def write(change: Change, cell: dict, fields: str) -> None:
        column, row = re.fullmatch(r"([A-Z])(\d+)", change.cell).groups()
        requests.setdefault(change.tab, []).append({"updateCells": {
            "start": {"sheetId": OPERATOR_TABS[change.tab][1], "rowIndex": int(row) - 1, "columnIndex": ord(column) - 65},
            "rows": [{"values": [cell]}], "fields": fields}})

    for change in changes:
        if change.kind != "write-up":
            text = f"Last Updated: {change.new}" if change.kind == "date" else change.new
            write(change, {"userEnteredValue": {"stringValue": text}}, "userEnteredValue")
            continue

        runs = merged_text(change.sheet_op.runs, change.site_op.runs)
        text = "".join(run.text for run in runs)
        if normalize(text) != normalize(change.new):
            manual.append(f"{change.tab}!{change.cell} {change.operator}: couldn't build the new text")
            continue
        if inside := [run.text for run in runs if run.link and not change.site_op.links.get(run.text, "").startswith("http")]:
            manual.append(f"{change.tab}!{change.cell} {change.operator}: write-up has links to other parts of the guide "
                          f"({', '.join(inside)}), whose sheet targets aren't in the export")
            continue
        formats, position = [], 0
        for run in runs:
            style: dict = {"italic": True} if run.italic else {}
            if run.link:
                style |= {"link": {"uri": change.site_op.links[run.text]}, "underline": True,
                          "foregroundColorStyle": {"themeColor": "BACKGROUND"}}
            formats.append({"startIndex": position, "format": style} if position else {"format": style})
            position += utf16(run.text)
        formatted = any(f["format"] for f in formats)

        pairs = replacements(change.old, text)
        if pairs is None:
            write(change, {"userEnteredValue": {"stringValue": text}, "textFormatRuns": formats},
                  "userEnteredValue,textFormatRuns")
            continue
        row = change.sheet_op.row
        area = {"sheetId": OPERATOR_TABS[change.tab][1], "startRowIndex": row - 1, "endRowIndex": row,
                "startColumnIndex": 9, "endColumnIndex": 10}
        for find, replace in pairs:
            requests.setdefault(change.tab, []).append({"findReplace": {
                "find": find, "replacement": replace, "matchCase": True, "range": area}})
        if formatted:                          # changing the text can drop italics and links
            write(change, {"textFormatRuns": formats}, "textFormatRuns")

    for box in boxes:
        requests.setdefault(box.tab, []).append({"updateDimensionProperties": {
            "range": {"sheetId": OPERATOR_TABS[box.tab][1], "dimension": "ROWS", "startIndex": box.row - 1, "endIndex": box.row},
            "properties": {"pixelSize": box.new}, "fields": "pixelSize"}})
    return requests, manual


# --- output -----------------------------------------------------------------

def report(changes: list[Change], boxes: list[Resize], notes: list[str], manual: list[str]) -> None:
    short = [c for c in changes if c.kind != "write-up"]
    texts = [c for c in changes if c.kind == "write-up"]
    print(f"{len(changes)} cells to change, {len(boxes)} row heights\n")
    if short:
        print("## Grades and details\n")
        for c in short:
            print(f"- {c.tab}!{c.cell} {c.operator}, {c.kind}: {c.old or '(empty)'} -> {c.new}")
        print()
    if texts:
        print("## Write-ups\n")
        for c in texts:
            print(f"- {c.tab}!{c.cell} {c.operator}")
            old, new = c.old.split(), c.new.split()
            if difflib.SequenceMatcher(None, [fold(w) for w in old], [fold(w) for w in new], autojunk=False).ratio() < 0.6:
                print(f"    rewritten: {len(old)} -> {len(new)} words")
                continue
            for before, removed, added in word_diff(c.old, c.new):
                print(f"    … {before} [{removed}] -> [{added}]")
        print()
    if boxes:
        print("## Row heights\n")
        for b in boxes:
            print(f"- {b.tab} row {b.row} ({b.operator}): {b.old} -> {b.new} px")
        print()
    for title, lines in (("Other pages", notes), ("Needs doing by hand", manual)):
        if lines:
            print(f"## {title}\n")
            print("\n".join(f"- {line}" for line in lines) + "\n")


def verify(before: dict[str, Tab], now: dict[str, Tab]) -> bool:
    """Did exactly the planned edits happen?"""
    expected = {}
    for change in compare(before)[0]:
        tab = find_tab(before, change.tab).name
        text = f"Last Updated: {change.new}" if change.kind == "date" else change.new
        expected[tab, change.cell] = normalize(text)
    problems = []
    for name in before.keys() | now.keys():
        if name not in before or name not in now:
            problems.append(f"tab {name!r} was added, removed or renamed")
            continue
        for cell in before[name].cells.keys() | now[name].cells.keys():
            place = (name, f"{cell[0]}{cell[1]}")
            text = now[name].text(*cell)
            if place in expected:
                if normalize(text) != expected[place]:
                    problems.append(f"{name}!{place[1]} doesn't hold the new text: {text[:80]!r}")
            elif before[name].cells.get(cell) != now[name].cells.get(cell):
                problems.append(f"{name}!{place[1]} changed but wasn't on the list: {text[:80]!r}")
    print(f"Verified {len(expected)} planned cells: " + ("all as expected, nothing else changed.\n" if not problems else "\n"))
    print("".join(f"- {p}\n" for p in sorted(problems)))
    return not problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sheet-id", default=SHEET_ID, help="compare another copy (must be viewable by link)")
    parser.add_argument("--xlsx", type=Path, help="use a saved export instead of downloading one")
    parser.add_argument("--save", type=Path, help="keep the downloaded export here (about 32 MB)")
    parser.add_argument("--requests", type=Path, metavar="DIR", help="write the edits as JSON, one file per tab")
    parser.add_argument("--verify", type=Path, metavar="BEFORE.xlsx", help="check the edits made since this export")
    args = parser.parse_args()

    if args.xlsx:
        tabs = load_sheet(args.xlsx)
    else:
        with tempfile.TemporaryDirectory() as folder:
            path = args.save or Path(folder) / "sheet.xlsx"
            urllib.request.urlretrieve(EXPORT_URL.format(args.sheet_id), path)
            tabs = load_sheet(path)

    verified = verify(load_sheet(args.verify), tabs) if args.verify else True
    changes, manual = compare(tabs)
    boxes = resizes(changes)
    requests, unbuilt = build_requests(changes, boxes)
    report(changes, boxes, compare_text_tabs(tabs) + compare_revisions(tabs), manual + unbuilt)
    if args.requests:
        args.requests.mkdir(parents=True, exist_ok=True)
        for tab, items in requests.items():
            path = args.requests / f"{tab.lower().replace(' ', '-')}.json"
            path.write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"Wrote {path} ({len(items)} requests)")
    if not verified:
        sys.exit(1)


if __name__ == "__main__":
    main()

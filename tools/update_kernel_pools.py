#!/usr/bin/env python3
"""Move operators to Kernel in data/operator_pools.yaml when EN's game data does.

Run by the `regenerate` job in .github/workflows/hugo.yaml on every build. Almost
always does nothing: EN expands the Kernel pool about once a year.

An operator is in Kernel when `classicPotentialItemId` is filled in for them in
excel-en/character_table.json ("classic" is the game data's name for Kernel).
That isn't an official pool label, but it matched this file exactly for every 5*
and 6* when this was written, and in every expansion since late 2023 the whole
batch was filled in at once, by a game update near the date the pool changed
(days before or after it).

  changed        5* and 6* listed as Standard ("1") that have the field -> "2".
                 Only those lines are touched; comments and order stay.
  never changed  4* and lower: their pools are fixed, whatever the field says.
                 Pool "14" is Kernel already. Any other pool is reported instead.
  one way only   nobody is moved back to Standard, so updating the file by hand
                 before the game data catches up is fine.
  safety stop    if the field stops looking like a Kernel marker, or too many
                 operators would move at once, nothing changes and it's reported.

Whatever happened is written as GitHub issues (--issues FILE), which the
workflow's `kernel-issue` job opens (--open-issues FILE): one per expansion, with
the follow-up steps that can't be automated, and one per problem. Each issue holds
a hidden marker, and one that already exists, open or closed, is never opened
again. So closing a problem's issue acknowledges it.

  python3 tools/update_kernel_pools.py --dry-run   # print what it would do
  python3 tools/update_kernel_pools.py             # update the file
"""
import argparse
import csv
import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pack_attention_issue import gh

ROOT = Path(__file__).resolve().parent.parent
POOLS = ROOT / "data" / "operator_pools.yaml"
ASSETS = ROOT / "assets" / "game_img"
FIELD = "classicPotentialItemId"
STANDARD, KERNEL, KERNEL_POOLS = "1", "2", {"2", "14"}
# The largest batch so far was 28 (CN, April 2024).
MAX_MOVES = 40
LABEL = "kernel-expansion"

# `"377_gdglow": "1"`, with or without the quotes around the id.
LINE = re.compile(r"""^(?P<head>(["']?)(?P<id>\w+)\2\s*:\s*(["']?))(?P<pool>\d+)(?=\4\s*(?:\#|$))""")


def rarity(char: dict) -> int:
    return int(str(char["rarity"]).removeprefix("TIER_"))


def check(text: str, characters: dict) -> tuple[list, list]:
    """(ids to move, problems) for the pool file's text."""
    pools = {m["id"]: m["pool"] for m in map(LINE.match, text.splitlines()) if m}
    units = {i.removeprefix("char_"): c for i, c in characters.items()
             if i.startswith("char_") and rarity(c) in (5, 6)}
    marked = {i for i, c in units.items() if c.get(FIELD)}

    kernel = {i for i, pool in pools.items() if pool in KERNEL_POOLS and i in units}
    if len(kernel & marked) < len(kernel) / 2:
        return [], [f"`{FIELD}` is filled in for only {len(kernel & marked)} of the {len(kernel)} 5★ and 6★ Kernel "
                    "operators in `operator_pools.yaml`, so it no longer looks like a Kernel marker. Nothing was changed."]
    moves = sorted(i for i in marked if pools.get(i) == STANDARD)
    if len(moves) > MAX_MOVES:
        return [], [f"{len(moves)} operators would move to Kernel at once, more than the limit of {MAX_MOVES}. Nothing "
                    "was changed. If it's right, raise `MAX_MOVES` in `tools/update_kernel_pools.py`."]
    problems = [
        f"{units[i]['name']} (`{i}`) is in Kernel according to the game data, but "
        + (f"is listed under pool \"{pools[i]}\"" if i in pools else "isn't listed")
        + " in `operator_pools.yaml`. Please check it by hand."
        for i in sorted(marked) if pools.get(i) not in {STANDARD, *KERNEL_POOLS}]
    return moves, problems


def move(text: str, ids: list) -> str:
    def edit(line: str) -> str:
        m = LINE.match(line)
        if not m or m["id"] not in ids or m["pool"] != STANDARD:
            return line
        return m["head"] + KERNEL + line[m.end():]
    return "".join(map(edit, text.splitlines(keepends=True)))


# --- The issue ---------------------------------------------------------------

def en_day(utc: str) -> datetime:
    """EN server date (UTC-7) of a gold_shop.json time."""
    return datetime.strptime(utc, "%Y-%m-%dT%H:%MZ") - timedelta(hours=7)


def us(day: datetime) -> str:
    """The date format of the tracking sheet."""
    return f"{day.month}/{day.day}/{day.year}"


def banner_dates(ids: list, banners: list, today: datetime) -> tuple[datetime | None, datetime | None]:
    """Start of the Standard banner nearest to today, and of the first Kernel
    banner with one of the moved operators (None if it isn't loaded yet)."""
    standard = [en_day(b["start"]) for b in banners if b["pool"] == "standard" and b["type"] == "normal"]
    kernel = [en_day(b["start"]) for b in banners if b["pool"] == "kernel"
              and any(f'"char_{i}"' in json.dumps(b) for i in ids)]
    return min(standard, key=lambda d: abs(d - today), default=None), min(kernel, default=None)


def expansion_issue(ids: list, characters: dict, released: dict, banners: list, today: datetime) -> dict:
    def by_release(stars: int) -> list:
        return sorted((i for i in ids if rarity(characters[f"char_{i}"]) == stars),
                      key=lambda i: (released.get(i) or "9999", i))

    names = {i: characters[f"char_{i}"]["name"] for i in ids}
    shared = Counter(c["name"] for i, c in characters.items() if i.startswith("char_"))
    six, five = by_release(6), by_release(5)
    standard, kernel = banner_dates(ids, banners, today)

    body = [
        f"EN's Kernel pool has expanded. The game data now has {len(ids)} more operators in Kernel, and "
        "`data/operator_pools.yaml` was updated to match, so the site already shows them as Kernel.", "",
        f"- **6★ ({len(six)}):** {', '.join(names[i] for i in six) or 'none'}",
        f"- **5★ ({len(five)}):** {', '.join(names[i] for i in five) or 'none'}", "",
        "## Still to do", "",
        "- [ ] **Selector guide.** Only if a selector is on sale that still uses the old pools: paste the lines "
        "below under `[poolOverrides]` in `content/guides/selector/index.md`, and remove them once it ends.",
        "- [ ] **Guide sheet.** Ask Claude to sync the Google Sheet with the site. The pool changes will be in its list "
        "for you to approve.",
        "- [ ] **Tracking sheet.** Add the row below to the Kernel Expansions tab.", ""]
    if six:
        # Names shared by several operators only resolve by id (ica/resolve-operator.html).
        body += ["Selector overrides:", "", "```toml",
                 *(f'"{names[i] if shared[names[i]] == 1 else i}" = "standard"' for i in six), "```", ""]
        dates = [datetime.strptime(d, "%Y-%m-%d") for d in (released.get(i, "") for i in six)
                 if re.fullmatch(r"\d{4}-\d\d-\d\d", d)]
        row = [us(standard) if standard else "", ", ".join(names[i] for i in six),
               us(min(dates)) if dates else "", us(max(dates)) if dates else ""]
        body += ["Kernel Expansions row (6★ only, tab-separated):", "", "```", "\t".join(row), "```", "",
                 "The first date is the start of the nearest Standard banner, since the game data doesn't say exactly when "
                 "the pool changed. "
                 + (f"The first Kernel banner with any of these operators starts {us(kernel)}." if kernel
                    else "No Kernel banner with any of these operators is loaded yet."), ""]
    return {"title": f"Kernel expansion: {len(ids)} operators moved", "body": "\n".join(body),
            "marker": f"<!-- kernel-expansion: {' '.join(ids)} -->"}


def problem_issue(problem: str) -> dict:
    return {"title": "Kernel pool check needs a look",
            "body": f"{problem}\n\nFound by `tools/update_kernel_pools.py`. Closing this issue acknowledges it: the same "
                    "problem won't be reported again.\n",
            "marker": f"<!-- kernel-problem: {hashlib.sha256(problem.encode()).hexdigest()[:16]} -->"}


def open_issues(path: Path, dry_run: bool) -> None:
    existing = [i["body"] or "" for i in json.loads(
        gh("issue", "list", "--label", LABEL, "--state", "all", "--json", "body", "--limit", "200"))]
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER")
    mention = f"@{owner} " if owner else ""  # a mention always sends an email
    for issue in json.loads(path.read_text(encoding="utf-8")):
        if any(issue["marker"] in body for body in existing):
            print(f"Already reported: {issue['title']}")
            continue
        body = f"{mention}{issue['body']}\n{issue['marker']}\n"
        if dry_run:
            print(f"[dry run] create: {issue['title']}\n{body}")
            continue
        gh("label", "create", LABEL, "--force", "--color", "5319e7", "--description", "EN Kernel pool changes")
        print(gh("issue", "create", "--title", issue["title"], "--label", LABEL, "--body", body).strip())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="print what would happen; change nothing")
    ap.add_argument("--summary", type=Path, help="if operators moved, write a commit message here")
    ap.add_argument("--issues", type=Path, help="if there is something to report, write the issues here (JSON)")
    ap.add_argument("--open-issues", type=Path, metavar="FILE", help="only open the issues written by --issues")
    ap.add_argument("--pools", type=Path, default=POOLS, help=argparse.SUPPRESS)
    ap.add_argument("--characters", type=Path, default=ASSETS / "excel-en" / "character_table.json", help=argparse.SUPPRESS)
    ap.add_argument("--today", type=datetime.fromisoformat, help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.open_issues:
        open_issues(args.open_issues, args.dry_run)
        return

    characters = json.loads(args.characters.read_text(encoding="utf-8"))
    # newline="" keeps the file's own line endings.
    with args.pools.open(encoding="utf-8", newline="") as f:
        text = f.read()
    ids, problems = check(text, characters)
    issues = [problem_issue(p) for p in problems]

    if ids:
        with (ASSETS / "processed" / "release_log.csv").open(encoding="utf-8-sig", newline="") as f:
            released = {r["char_id"].removeprefix("char_"): r["en_first_seen"] for r in csv.DictReader(f)}
        banners = json.loads((ASSETS / "processed" / "gold_shop.json").read_text(encoding="utf-8"))["banners"]
        today = args.today or datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=7)
        issues.insert(0, expansion_issue(ids, characters, released, banners, today))
        summary = [f"Move {len(ids)} operators to Kernel", ""] + [
            f"{stars}★: " + ", ".join(sorted(characters[f'char_{i}']["name"] for i in ids
                                             if rarity(characters[f"char_{i}"]) == stars))
            for stars in (6, 5) if any(rarity(characters[f"char_{i}"]) == stars for i in ids)]
        print("\n".join(summary))
        if not args.dry_run:
            with args.pools.open("w", encoding="utf-8", newline="") as f:
                f.write(move(text, ids))
            if args.summary:
                args.summary.write_text("\n".join(summary) + "\n", encoding="utf-8")
    else:
        print("Kernel pools: nothing to move.")
    for problem in problems:
        print(f"Problem: {problem}")

    if args.dry_run:
        for issue in issues:
            print(f"\n[dry run] issue: {issue['title']}\n\n{issue['body']}")
    elif issues and args.issues:
        args.issues.write_text(json.dumps(issues, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

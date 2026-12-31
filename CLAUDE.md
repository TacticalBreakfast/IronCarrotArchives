# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Hugo static site (Blowfish theme) hosting TacticalBreakfast's Arknights Mastery Priority Guide at ironcarrotarchives.com. Content-heavy, no application code — there is no test suite, linter, or package manager.

## Commands

```bash
hugo server                 # local dev at :1313
hugo server -F              # include future-dated pages (see "Future dates" below)
hugo build --gc --minify    # production-equivalent build; use to verify template changes

# Generate the four publishable variants (ICA / LD / SG / Reddit) of a guide article
# (ICA is two files, see "One copy of each write-up"); also archives the outgoing patch (see "Article archive"; --no-archive for test runs)
python3 tools/build_article_variants.py path/to/202607-wang-raw.md

# Compare the Google Sheet version of the guide with the site (see "Google Sheet sync")
python3 tools/sheet_sync.py

git submodule update --remote assets/game_img   # manual game-asset refresh (normally automatic, see Submodules)

# Move operators to Kernel if EN's game data has (normally automatic, see "Kernel pool updates")
python3 tools/update_kernel_pools.py --dry-run

# Regenerate data/efficiencies/*.json (skips if no input changed; --force to override)
python3 tools/build_item_values.py
```

Deployment is automatic on push to `main` via `.github/workflows/hugo.yaml`, and on dispatch by the game-data watcher (see "Submodules"). Its first job regenerates the efficiency data, updates the Kernel pools, and may push a bot commit back to `main` (see "Efficiency data" and "Kernel pool updates"), so `git pull` before working after any game-data update.

## Submodules

Two, with very different update policies:

- `themes/blowfish` — pinned to a release tag. **Excluded from Dependabot**, so upgrades are manual.
- `assets/game_img` — game images plus `processed/characters.yml`, from ArknightsGuideAssets. **Updated automatically** by gamedata-watch (TacticalBreakfast/ICAUtilities, a systemd timer on the maintainer's home server). Every 10 minutes it dispatches ArknightsGuideAssets' syncs when upstream game data or CN images change, and once that repo has settled (newest commit ≥5 minutes old, no runs queued or running) it dispatches `hugo.yaml` with the `assets_ref` input. That run's `regenerate` job moves the pointer and commits it in its bot commit (title "Update assets/game_img to …"); `build` checks out the same commit itself, so the deploy doesn't depend on the push. Pushes made with `GITHUB_TOKEN` don't trigger workflows, which is why the build happens in the dispatched run rather than on the bot commit.

Dependabot stays as a **backup** for this submodule. `.github/dependabot.yml` sets `cooldown: default-days: 1`, so a PR opens only if the newest assets commit is over a day old and still not on the site, i.e. the watcher missed it. Don't raise it much: Dependabot evaluates only the newest commit, so commits arriving more often than the cooldown mean no PR is ever opened (why it was 0 while the syncs ran on daily crons).

## `assets/` vs `static/` — the distinction that breaks things

Hugo's `resources.Get` **only reads `assets/`**. Anything resolved through the asset pipeline must live there:

- Images referenced by the mastery-table shortcodes and `home/page.html`'s `heroImage`
- `defaultSocialImage` in `params.toml` (Blowfish resolves it via `resources.Get`)

Putting such a file in `static/` produces a silent failure — no build error, just a missing image in production. `static/` is for files served verbatim (`robots.txt`, favicons).

## Theme override model

Files in `layouts/` shadow `themes/blowfish/layouts/`. They fall into two categories, and the difference matters when upgrading the theme:

**Forks of theme files** — carry local edits on top of an upstream base, so they silently go stale when the theme updates:
`_default/list.html` (adds `hideChildPages`), `_default/rss.xml` (adds `excludeFromRSS` filter, strips email from `<author>`), `partials/article-link/card.html` (full rewrite into the compact `mastery-card` layout), `partials/footer.html`, `partials/header/fixed.html`, `partials/home/page.html`, `partials/recent-articles/list.html`, `partials/toc.html`, `_default/index.json` (search index — see below).

**Purely custom** — no theme equivalent, unaffected by upgrades:
`_default/redirect.html`, `partials/extend-head.html`, and everything in `layouts/shortcodes/`.

### Upgrading the theme

Don't diff against the theme's `main`. Diff the *pinned tag* against the *target tag*, intersected with the fork list above:

```bash
git -C themes/blowfish fetch --tags
git -C themes/blowfish diff <current-tag> <target-tag> -- layouts/_default/list.html ...
```

Only forks that upstream also touched need a merge. To see what a fork actually changed, diff it against the tag it was forked from (`git -C themes/blowfish show <tag>:<path>`). Use absolute paths — `cd`-ing into the submodule makes it easy to accidentally compare the theme against itself.

## Mastery tables

The core content abstraction. Two shortcodes, differing only in that `-is` adds an Integrated Strategies grade column:

- `mastery-table-enhanced` — `{{< mastery-table-enhanced id="2027_wang" rows="S3M3,S++,S++|S2M3,A,S+" >}}`
- `mastery-table-is` — rows take a fourth grade value

**These two share nearly all their logic and must be kept in sync.** `mastery-table-enhanced.html` carries a maintainer note to this effect. A change to one almost always belongs in both.

From the `id` (e.g. `2027_wang`) they resolve, without further parameters:

| Lookup | Source | Yields |
|---|---|---|
| `char_<id>` | `assets/game_img/processed/characters.yml` | star rating, sub-profession |
| `<id>` | `data/operator_pools.yaml` → `data/pools.yaml` | banner/pool name |
| `<id>`, skill number | `assets/game_img/charavatars/`, `skills/` | portrait, skill icons |

Missing lookups degrade rather than fail: no `characters.yml` entry means no stars/sub-profession, and a sub-profession of `"unknown"` (a new archetype EN has no name for yet, e.g. a unit published before its EN patch) shows no class line — the search index's operator subtitle drops it the same way; no `operator_pools.yaml` entry renders "Gacha pool not set (oops)".

Upcoming CN units go into `operator_pools.yaml` when they enter the lookahead, not at release: `tools/build_lookahead_variant.py` rebuilds every lookahead entry's `**6★ · Pool**` line from it on each run (same lookup as the shortcodes, so the labels match the guide) and warns about any unit missing from it.

Optional parameters exist for the cases the conventions don't cover: `en_link`/`cn_link` (required for alternate forms like Amiya Guard `1001_amiya2` and Amiya Medic `1037_amiya3`, whose auto-generated links would be wrong), `icons` (pipe-separated per-row icon filename overrides, empty segment = default), and `pool`.

See `docs/adding-new-operators.md` for the full operator-addition procedure.

## Kernel pool updates (`tools/update_kernel_pools.py`)

EN expands the Kernel pool about once a year. The `regenerate` job checks on every build and changes the moved operators from `"1"` to `"2"` in `operator_pools.yaml`; its docstring has the rules.

- **The marker is `classicPotentialItemId`** in `excel-en/character_table.json` ("classic" = Kernel). Not an official pool label, so the script stops and reports if it stops looking like one. It's filled in by a game update up to about a week either side of the real pool change, so the date is approximate.
- **5★ and 6★ only.** 4★ pools never change, even though the marker does for some of them.
- **One way.** It never moves anyone back to Standard, so updating the file by hand earlier is fine (no issue is opened then).
- **The `kernel-issue` job** opens one GitHub issue per expansion (label `kernel-expansion`), which emails the owner, with what can't be automated: `poolOverrides` on the selector page if a selector is on sale, the Google Sheet sync (`sheet_sync.py` lists the pool changes), and a row for the maintainer's tracking sheet. An issue is never opened twice, even after it's closed.
- **The deploy doesn't depend on it**: the build gets the updated file as an artifact, and a crash fails only the `kernel-issue` job.

## One copy of each write-up (`write-up` shortcode)

New operators go straight onto their class page. `mostrecent.md` has only the patch heading, the article links, and one line per unit, `{{% write-up "4229_aphris" %}}`, which shows the class page's write-up there. Edit write-ups on the class page only. The shortcode works on any page, so other compilations can use it too.

- **Use the operator id**, as in the mastery tables. An in-game name also works when it belongs to one operator.
- **`{{% %}}` is required**: the heading is output as Markdown, which gives it its anchor and TOC entry. The body goes through `RenderString`, since Hugo doesn't run shortcodes found in a shortcode's output. `ica/write-up-index.html` finds the write-ups by the same `### Name` + mastery-table shape the search index uses, and skips `mostrecent.md`.
- **A missing write-up fails the build** on purpose: the old site stays up, instead of a page going live without that operator.
- **Each patch:** run `build_article_variants.py`, paste each entry of `…-ica-class-entries.md` into the class page and section its comment names (without the comment), then replace `mostrecent.md` with `…-ica-markdown.md`. Nothing moves at the next patch, so that's when to check the outgoing units for wording that only fit at release (the script prints a reminder).

## Article archive (`content/masteries/archive.md`)

Every past patch's article links (SG / LD / Reddit), replacing a hand-maintained Reddit post. The page is just `{{% article-archive %}}` under the maintainer's intro; the entries live in `data/article_archive.yaml`.

- **Newest first, in file order — never re-sort.** `date` is the EN patch *month* (`"yyyy-mm"`, quoted), and some months have two patches, so the order can't be derived from it. The shortcode emits Markdown (`## <year>`, `### <event>`) so both reach the TOC — hence `{{% %}}`.
- **The current patch is not in it** — it's on `mostrecent.md`. `build_article_variants.py` adds it when the *next* article is built, reading the live `mostrecent.md` (by then with its final links): title from `## Masteries for …`, links from its `article-links`, month from the `en_first_seen` in `release_log.csv` of the units in its `write-up` lines (fallback: the page's publish month, with a note). Missing or `TBD` links are left out with a warning. Rerunning never duplicates: it skips when Most Recent already holds the new patch, or the patch is already archived (by title or any link). Short labels like "(MH2)" are added by hand.
- **`article-links` and the archive share `partials/ica/article-links.html`**, which skips `TBD` values (the builder's placeholder), so a not-yet-published site shows no button rather than a dead one.
- Menu entry is under Other Content (front matter, `weight = 50`), deliberately not with the guide pages.

## Google Sheet sync (`tools/sheet_sync.py`)

The guide also exists as a public Google Sheet, `1iJF12O6QOba1dlUVmobwvc1eBZE7FRB6-tKxmZEcG1I`. **The site is the master copy**; the sheet is brought in line after a site update is pushed. The script only reads the sheet (public .xlsx export, no login); edits go through the claude.ai Google Sheets connector.

The sheet is live with no review stage, so always in this order:

1. `python3 tools/sheet_sync.py --save before.xlsx --requests <dir>` (outside the repo) prints the change list and writes one batch of edits per tab.
2. Show the maintainer the full list, before and after, and **wait for approval. Approval covers that list only.** Offer to try anything unusual on a backup copy first (ask for its link).
3. Send each tab's file as one `update_spreadsheet` call (a batch applies completely or not at all). `occurrencesChanged` should be 1 for every find/replace. Do the "Needs doing by hand" items and the new Revisions entry separately (newest on top, date in A, text in B).
4. `python3 tools/sheet_sync.py --verify before.xlsx`, then ask the maintainer to look over the resized boxes.

**Permission prompts are set per machine**, in `~/.claude/settings.json`: `permissions.ask` must list the connector's write tools (`mcp__claude_ai_Google_Sheets__update_spreadsheet`, `update_values`, `update_formulas`, `append_values`, `batch_clear_values`, `insert_dimension`, `copy_sheet_to_another_spreadsheet`). Without it, auto mode can approve a write by itself, and claude.ai's own "Always ask" setting did not apply in VS Code. Check for the rules before the first write on a machine.

Non-obvious things about the sheet:

- **Class tabs:** an operator block has the name in A and the write-up in J on its first row; stars, archetype and pool below in D; then the grade table and `Last Updated: …` in J. Grade columns differ between tables with and without IS, so find them from the header row. A breakpoint label takes the skill's own row and pushes the grades one row down, except where there are none (Puzzle S1M1).
- **Write-up boxes have a fixed height**, so longer text is cut off. Resize only the empty spacer row at the bottom of the box, which leaves the grade table alone. Text wraps at about 138 characters, 18px a line, and about 24px of spare room looks right; too tall is also wrong. The script measures this with the font's real character widths. Revisions rows size themselves, even though the API reports 21px.
- **Formatting:** asterisk notes are in real italics, but emphasis inside a write-up is a literal `*word*`. Rewriting a cell can drop its links and italics, so set `textFormatRuns` again in the same batch (positions are in UTF-16 units).
- **Differences that are there on purpose** are listed at the top of the script; add to that list rather than "fixing" them. Revision notes about only the web or only the sheet version also differ.
- **New units are on two tabs**, Most Recent and their class tab, as real copies. The script compares both with the site's one copy, so a change to such a unit shows up twice in the list.
- `last-updated` changes only for major, confident rewrites, never for grade-only changes or small fixes, and the sheet copies the site's date.

## Search

Search is the theme's Fuse.js over `index.json`, which the `_default/index.json` fork extends. Upstream indexes whole pages only, so a name search ranked pages by length — Guards, the longest page, came last for every Guard. The fork adds an entry per heading-level item on Masteries pages, linking to its anchor, and normalizes curly quotes (Hugo renders `'` as `’`, and `.Plain` emits it as `&rsquo;`, so typed searches like `ch'en` otherwise match nothing).

Entries are detected **by content shape**, so these formats are load-bearing — deviate and the item silently drops out of search:

- **Operator:** `### Name` whose next non-blank line is a `mastery-table-enhanced`/`-is` shortcode. Subtitle comes from `characters.yml` via the shortcode's `id`.
- **Lookahead operator:** `#### Name` whose next non-blank line is a bold `**6★ · Pool**` line; the enclosing `###` is used as the event name.
- **Glossary term:** any `###` on a page listed in `$termPages` (currently `glossary`).

The search JS (`assets/js/search.js`) is deliberately not forked. It uses `threshold: 0.0` (exact substring, no typo tolerance).

## Selector guide (`content/guides/selector/index.md`)

A standalone guide, separate from the Masteries. Built from four shortcodes whose shared logic lives in `layouts/partials/ica/`:

- `selector-tier` — grid of operator tiles, one per line (`Name | optional note`); `size="compact"` for the Gold shop / free selector / Kernel-update lists; rows are centred by default, `align="left"` left-aligns. `order-labels="Sooner | Later"` marks a list as ordered: tiles get position numbers (CSS counters, following the written line order) and a ← sooner / later → bar beneath. The numbers are deliberate — the row wraps on phones, where left/right alone would mislead. Ordered lists also wrap evenly (8 → 4+4, never 6+2) via a per-list inline `<style>` with container queries, since the break points depend on the tile count; the tile/gap sizes in `selector-tier.html` must match `custom.css`. Tiles are sized with an explicit `width`, not `flex-basis` — Firefox ignores `flex-basis` when sizing the shrink-to-fit `.sel-ordered` box, which made rows wrap early there. Test layout changes in **both Chrome and Firefox** (`/mnt/c/Program Files/Mozilla Firefox/firefox.exe --headless --remote-debugging-port`, driven over WebDriver BiDi) and at ~1024–1270px wide too — the content column narrows there while the TOC sidebar is still shown.
- `selector-tier flag="Label"` makes a list a **source**: every full-size tile elsewhere on the page for the same unit shows `Label` as an outlined amber badge linking back to that list (`ica/selector-flags.html` scans the page's raw content, like the blurb lookup). Used for the Gold shop and free selector lists so the tiers flag "you may get this one another way" with nothing maintained twice. A label ending in `?` renders dashed/unfilled for unreliable sources. Badges are deliberately outlined, normal-case and not a border — a gold border would read as "recommended". Labels must fit one line in a 6.75rem tile (~91px inner); "Free selector?" is about the limit. Compact tiles and the source lists themselves never show flags.
- `selector-blurb title="…" units="A | B"` — a blurb tiles link to. Renders a plain HTML `<h4>`, deliberately *not* a markdown heading, so blurbs stay out of the TOC.
- `selector-status` (`question | answer`, Yes/No/Unknown become badges) and `selector-timeline` (Last/Current/Next; the row whose label starts with "Current" is highlighted).

Behaviour that isn't obvious from any single file:

- **Names resolve against `characters.yml`** (`ica/resolve-operator.html`): in-game name, accents/apostrophes optional via `ica/fold.html` (shared with the search index). Only `char_` ids are considered, so summons can't shadow operators. Use a raw id (`1001_amiya2`) for names shared by several operators. Unknown or ambiguous names are **build warnings**, not errors — check `hugo` output.
- **Kernel status** comes from `data/operator_pools.yaml` (`"2"` = Kernel, `"1"` = Standard), overridden page-wide by the `poolOverrides` table in the page's front matter. That override exists for when the EN Kernel pool update lands mid-selector — the selector on sale keeps the old pools. Its comment block in the front matter explains usage.
- **Tile links:** portrait/name → the unit's blurb if one exists on the page, else their Mastery write-up; a small "Mastery" link appears on every tile that has a write-up (deliberately, even when redundant, for visual consistency). Mastery links come from `ica/mastery-anchors.html`, which scans class pages the same way the search index does and skips `mostrecent.md` (it only shows write-ups from the class pages).
- **One publish switch:** `draft` in `selector/index.md`. Its menu entry is defined in that page's front matter (not `menus.en.toml`) so a draft leaves no dead link, and `content/guides/_index.md` sets `build.render: never` so no empty `/guides/` page exists.
- The page is a **bundle** (its own folder) so `featured.png`/`.jpg` beside `index.md` is picked up as the header image (`showHero = true`, `heroStyle = "big"` so the whole image shows — `custom.css` lifts the theme's 50vh cap and clears the header bar), and the social preview image. Blowfish only uses page-bundle images named `*featured*`/`*cover*`/`*thumbnail*` for social previews — a `featureimage` param alone doesn't change them; pages without one fall back to `defaultSocialImage`. The homepage card shows the front matter `cardIcon` instead (`icon.png` here); that works on any page, resolved beside the page and then in `assets/`, and without it a card center-crops the feature image.
- `last-updated` takes an optional second argument `"month"` for month-precision notes.

## Upcoming Banners page (`content/guides/upcoming-banners/`)

Current and upcoming Standard and Kernel banners, with the gold certificate shop operators marked. Shortcode `banners` (`section="now|upcoming|next"`), partials in `layouts/partials/ica/banners/`, script `assets/js/banners.js`, styles under the `ban-` prefix.

- **Nothing is maintained by hand.** All of it comes from `assets/game_img/processed/gold_shop.json`, built in the assets repo by `parse_gold_shop.py` (its docstring documents the fields; wrong readings are corrected there, in its override CSV). It reads JP data and gives EN dates, so the submodule update that brings new banners also rebuilds the page.
- **Standard and Kernel only.** Event and collab banners are left out on purpose: they'd need their own reading and upkeep, and the site isn't a wiki replacement.
- **Sections are decided at build time and again in the browser**, since no build runs when a banner starts or ends: cards move from Upcoming to Now, then disappear.
- **Not Loaded Yet** is a window, not a guess: it opens when the last loaded banner starts and closes when the first pool runs out of loaded banners. In practice that is 3 or 11 days; over 7 only the end is shown, and past the end it says "due any time now". A Standard Recall is ignored here because it runs beside the normal Standard banner, while a Kernel Recall replaces the Kernel one.
- **Special banners:** Locating lists every operator the player can choose from (no "Shop" label, as the player picks those too); a Recall folds its possible 6★s away. A normal banner without operators yet says so instead of failing the build.
- Both sections are in date order; banners starting the same day go Standard, its Recall, Kernel. The sort key is `order` in `data.html`, which the script reuses when moving cards.
- The script loads from `extend-head-uncached.html` for the same reason as the efficiency one (see "Efficiency pages"). Publish switch: `draft`; menu entry in the page's front matter.

## Unlisted pages (`content/lab/`)

Low-upkeep info pages shared by link only. `lab/_index.md` cascades `build.list: never` (keeps a page out of the sitemap, search, RSS and every page list) and `robots: noindex, nofollow` to the whole folder, so a new page needs nothing extra. There is no `/lab/` page, on purpose.

- **Unlisted, not private**: this repo is public. Nothing sensitive goes here.
- **Never link to these pages** from the rest of the site, a menu or `robots.txt` (public, and blocking the folder there would stop search engines from seeing the noindex tag). To check: build, then `grep -rl "/lab/" public` should find nothing outside `public/lab/`.

**Gold shop statistics** (`shop-stats.md`): shortcode `shop-stats` (`section="next|standard|kernel"`, `rarity`), data in `partials/ica/shop-stats/data.html`, script `assets/js/shop-stats.js` (same head-loading as the banners one). Nothing is maintained by hand: banners from `gold_shop.json`, pools from `operator_pools.yaml`, release order from `release_log.csv`. "Next" is the Standard units never in the shop, in **EN** release order (first appearances followed EN where CN differed); Kernel units are never "first", having been in Standard. Kernel counts and dates are Kernel runs only. A unit seen on any Kernel banner counts as Kernel even while `operator_pools.yaml` still says Standard, with a build warning; the rest of the site still needs the file updated. Locating is left out, since players pick those operators. The date rules exist twice, in the shortcode and the script — keep them in step. The script also sorts every table by column heading; operators with no run stay at the bottom of the date columns either way.

**Roster statistics** (`roster-stats.md`): shortcode `roster-stats` (`section="switch|pools|classes|archetypes|modules"`, or `"limited"` with a `season`), counts in `partials/ica/roster-stats/data.html`, limited operators in `limited.html` beside it, script `assets/js/roster-stats.js` (same head-loading; only the EN / CN switch, as both servers' tables are in the page). Counted from the game data on every build, replacing two tabs of the maintainer's tracking sheet. It adds about 0.35 s to a build, mostly CN's 22 MB `character_table.json`; if that ever matters, move the counting to a script like the efficiency data's.

- **Pools** come from `operator_pools.yaml`, except CN's Standard/Kernel split: that file follows EN, so CN's comes from CN's own marker (`ica/cn-kernel.html`, reusable). A unit without a pool shows as "Not set", with a build warning; a new pool key needs adding to `$poolNames`.
- **IS modules** include the special operator ones (type `SO`), which only work in IS too. An archetype EN has no name for shows CN's.
- **Limited: spark reduction is a pattern, not game data** (the 4th limited after them in the same season, 5th for CNY). It has held for every unit so far.
- **Limited: selector range** comes from the CN selector item's text, else the last Standard 6★ before the previous anniversary limited. W's is blank on purpose. EN dates are blank until release.

**Mastery grades** (`grades.md`): shortcode `mastery-grades`, script `assets/js/mastery-grades.js` (same head-loading). One row per skill in the guide, read from the class pages' mastery tables on every build (via `ica/write-up-index.html`), so nothing is maintained by hand. Hidden because the guide isn't a tier list. The template sets the row data (grade ranks, primary or secondary); the script only sorts and filters.

- **Primary** is an operator's one best skill: the best grade in either column wins, then the better Story grade, then Advanced, then the one listed first.
- **None and `--` stay at the end** whichever way a grade column is sorted. Asterisks are dropped from grades and shown as `Y` under "Note?" (Story and Advanced only). IS grades and breakpoints are left out.
- **A new grade must be added to `$grades`** in the shortcode; an unknown one is a build warning and sorts last.

**M3 rates** (`m3-rates.md`): shortcode `m3-rates`, script `assets/js/m3-rates.js` (same head-loading). How many CN players raised each operator to E2, M3 and module level 1 / 3, from yituliu's survey, replacing the maintainer's hand-kept sheet. The numbers are `assets/game_img/processed/m3_rates.json`, fetched every Monday by `fetch_m3_rates.py` in the assets repo (its docstring has the fields and the checks; a bad reply keeps the last file and fails the run). Without the file the page says "No data yet", with a build warning.

- **Shown:** upcoming units and those released on EN in the last six months, plus older ones whose X / Y / Δ module is upcoming or recent by the same rule (`ica/m3-rates/new-modules.html`, dates from `uniEquipGetTime`), worked out on every build. The data file has everyone. A row there for a module shows the module's dates.
- **New modules' shares are corrected estimates ("~").** yituliu drops old uploads per operator, not per module, so a new module on an older operator is measured against players who uploaded before it existed (3–8 times too low). The partial scales by the sample of the operators released with the module. All other numbers are as published.
- **Module counts are players at exactly that level**, as yituliu publishes them, so "Lv 1" is people who stopped there. X, Y and Δ only, always shown. IS and RA modules are left out of the data too: they're cheap or free, and an operator can have several (Raidian).
- **Colours** (`$limits` in the shortcode, which also fills in the key): M3 60 / 30, module Lv 3 30 / 15, Lv 1 15 / 8, for whichever share the switch shows. The module ones are set so about as many 6★ rates pass them as pass the M3 ones. The template works out both shares' colours; the script only swaps them.
- **The credit line must stay**: yituliu's data is CC BY-NC 4.0.

## Efficiency data (`data/efficiencies/`)

Sanity values of items and operator costs, replacing a retired Google Sheet. Shown on `content/guides/promotion-costs/` (full roster), `content/guides/recent-promotion-costs/`, `content/guides/promotion-stats/`, `content/guides/shop-packs/` and `content/guides/farming-stages/` — see "Efficiency pages" below.

| File | Kind | Holds |
|---|---|---|
| `value_rules.yaml` | hand-edited | infinite-shop eras, the packs-profile rules, the recent-operator window — with the reasoning in comments |
| `item_values.json` | generated | item values per profile (`standard`, `packs`) and era; recent-operator values and stats |
| `operator_costs.json` | generated | every operator's E1/E2 and M1–M3 costs as item counts; levelling XP/LMD per rarity |
| `stats.json` | generated | stats page data, current era only: spreads, extremes, material demand (direct and with crafting), cost breakdown |
| `farming_rules.yaml` | hand-edited | farming stages page: events and activity types to leave out, per-event stage overrides |
| `farming_stages.json` | generated | farm stages and materials of current/upcoming events, in CN order, with an `attention` list |
| `packs.yaml` | hand-edited | shop packs: pull maths, colour thresholds, CNY→USD price map, `event_dates`, per-pack `overrides` (by goodId), notes, and the packs not in the scrape (regular, starter, OP, common) |
| `pack_values.json` | generated | every scraped CN pack valued, with EN names/sale windows/prices; events in expected EN order; the hand-written packs; an `attention` list |

`data/event_names.yaml` (hand-edited, shared by the shop packs and farming pages) holds EN names of events EN data doesn't have yet, by CN event id. Look names up through `tools/event_names.py`: EN data → that file → a rerun's original + " - Rerun" → CN name. A new generator that lists events should use it and add `EVENT_NAME_INPUTS` to its fingerprint.

`tools/build_item_values.py` builds the JSON files from the rules plus `assets/game_img` (yituliu values in `processed/item_efficiency.json`, CN excel tables, `processed/release_log.csv`). Its docstring documents the output structure in full. **Never hand-edit the JSON** — change the rules or the script and rerun.

Non-obvious decisions, all deliberate:

- **Fingerprinted.** Each JSON records hashes of its inputs (including the script itself) and is rebuilt only when one changes, so most runs do nothing. Even a docstring edit to the script regenerates both files.
- **CI commits it back.** The `regenerate` job in `hugo.yaml` is the only job with `contents: write`. It pushes with a rebase-and-retry loop, and the build uses its output via an artifact, so a failed push never blocks a deploy (the next run retries). The bot commit's message is a human-readable summary of what changed — `git log -- data/efficiencies/` is the change log. Dependabot PRs don't show these changes; they appear in the bot commit after merging. A separate `attention` job (`tools/pack_attention_issue.py`, `issues: write`) emails new entries in the packs' `attention` list by keeping one open issue labelled `pack-attention` in step with it: new entries open it or add a comment (each @-mentions the owner), fixed ones drop from its body silently, and it closes itself when the list is empty. Closing it by hand acknowledges its entries: with none open, the most recently closed issue's list counts as already reported, so only an entry not on it opens a new one (the script empties the list before closing an issue itself, so fixed entries that return are reported again). The build doesn't depend on that job, so its failure never blocks a deploy. `--dry-run` prints what it would do (only reads GitHub).
- **Eras are linear and rebuilt, not stored.** An era = the infinite shop as of one material. Older eras put not-yet-added materials back to their `full_value` and carry only the *change* up the workshop recipes, which holds the byproduct credit at today's amount — so the current era equals the yituliu values exactly. When CN adds a material to the infinite shop, add it to `infinite_shop` with its pre-shop value, ideally **before** merging the assets update that brings yituliu's new values. If that's missed, the site shows wrong older eras until it's added, but nothing is lost: the pre-shop value is in git history (`processed/item_efficiency.json` in the assets repo, or `data/efficiencies/item_values.json` here — the last version before the value drops).
- **CN tables throughout**, so CN-only operators and materials are included; EN only supplies names. Display name = EN name, else the CN appellation, plus a BGN/PCGN romanization for Cyrillic ones (`Тоска (Toska)`). Use character ids everywhere else — CN names change on localization.
- **Excluded operators:** summons/deployables, unobtainable entries, and units promoted through gameplay (`spTargetType` ≠ `"NONE"`: Raidian, Mechanist). The script warns if `special_operator_table` ever disagrees.
- **Amiya's alternate forms** (`form_of`) count once in promotion averages but per skill in mastery averages. Never assume skill count from rarity — base Amiya is a 5★ with three.
- **Skill levels 1–7 are never included**: no ticket or pack covers them.
- **Modules: X, Y and Δ only** (`uniequip_table` `typeName2` `X`/`Y`/`D`; ISW/RA/SO are `A`/`B` and cost only blocks). Assigned to operators via `charEquip`, not `charId` — the Amiya forms' modules all carry base Amiya's `charId`. Cost = all three phases: material + Module Data Blocks (yituliu's value; time-gated, which matters for packs) + LMD; Data Supplements are listed in `value_rules.yaml` → `modules.not_counted`. Shown on the full list and stats page only — no shop pack covers modules, so the recent page leaves them out.
- **Recipe tables are split:** most crafting is in `building_data` → `workshopFormulas`, but dualchips are made in the Factory (`manufactFormulas`). Newer Tier 3 materials (Grindstone, Aggregate Cyclicene, …) have no recipe at all — they're farm-only and appear only as ingredients.
- **Shop packs** (`tools/build_pack_values.py`, run by `build_item_values.py` after the item values, since it uses the `packs` profile; its docstring documents `pack_values.json`). Event packs come from `processed/shop_packs.json` in the assets repo (built monthly from three sources: yituliu's pack API for contents, prts.wiki as a second source — stale since Oct 2026 — and CN game data, which fills in packs neither lists by copying an earlier same-name pack's contents; each pack records `contentsSource`, and copied or disputed contents land in the `attention` list; packs are only ever added). Each pack's **goodId is shared by CN and EN**, which is how EN names, sale windows and real USD prices (cents) are found in EN `shop_client_table.json` — the scrape's `enName` is only a fallback, then its `mtlName` (a Claude API machine translation made once per pack by the scraper, needs the assets repo's `ANTHROPIC_API_KEY` Actions secret; shown with an "(MTL)" tag). A rerun pack reuses its original goodId, so its EN window = the earliest one starting no earlier than the CN start (older windows belong to earlier runs). A pack's own sale window often outlasts its event; live/ended is decided at display time, never in the generator. Price precedence: override → EN data → price map (`estimated` entries flagged) → none. Valued with the sheet's maths (in `packs.yaml`); the **colour cutoffs are derived**, not typed, from `op_packs` (skipping those marked `threshold: false`: $1, $5): green = the worst-value double pack, yellow = the best-value pack without the double; Kernel pulls count 0; selectors and α/β/γ "one of three" vouchers aren't valued (note only). **Ticket values in the packs profile drop the cheapest quarter** (`value_rules.yaml` → `tickets_exclude_bottom_quartile`). The cost pages' ticket table (`efficiency-tickets`) shows these same packs-profile values, so the pages agree; the plain averages (`operator_values → averages`) are still generated but not shown. The `attention` list (bot commit message + `pack_values.json`) is where weak spots surface: goodIds matched by price only (`goodIdMatchedBy: "price"` from the scraper), live packs without an EN price or name, missing item values, shown events with no EN name (add to `data/event_names.yaml`). Copied contents are not listed for chip packs (regular and predictable).
- **Shop packs page** (`content/guides/shop-packs/`): shortcodes `efficiency-packs` (used as `{{% %}}`: one `### Event` heading per event, under the page's `## Events`, same no-blank-lines rule as `efficiency-recent`), `-packs-table section="regular|starter|common"`, `-packs-op`, `-packs-key` (colour legend), `-packs-notes` (the numbered notes, Markdown; `upcoming` is linked once per not-yet-on-EN event, from its date line); partials in `layouts/partials/ica/efficiency/packs/`. Each pack is its own `<tbody>` (numbers row + a full-width contents row — ten columns didn't fit). Live/ended is decided at build time (`now`) **and again in the browser** (`efficiency.js`, "Shop packs") from each pack's EN window: ended packs, then empty events and their TOC entries (both Blowfish TOCs; the anchor id is on a `div` inside the heading), disappear without a rebuild. Hidden (cosmetic) packs never render. Within an event, packs are ordered by group (`packs.yaml` → `pack_groups`, assigned from contents by `pack_group()` in the generator, overridable per pack), then price. Notes are numbered in `packs.yaml` order — `pack_values.json` lists them as an array because Hugo sorts map keys.
- **Farming stages page** (`content/guides/farming-stages/`, shortcode `efficiency-farming`, generator `tools/build_farming_stages.py`, run by `build_item_values.py`). Meant to need no upkeep. A farm stage = a normal-difficulty stage with a Tier 3 material as a regular (`dropType` NORMAL) drop, never "the last three". Shown: side stories (`act<N>side`), reruns (`sre`) and chapters (`mainss`, which show "ALL" instead of stages); vignettes and Monster Hunter collabs are excluded by activity type in `farming_rules.yaml`. CN moves a side story's stages to its rerun, so EN's tables are the fallback. Order is CN's, deliberately, even where EN's differs. An event stays until its EN `endTime`, decided at build time and again in the browser (`efficiency.js`, "Farming stages"). The length after each name (`days`) is EN's if known, else CN's, with the last part day counted as a day. Red ring = `value_rules.yaml` → `infinite_shop`. Its `attention` list (not exactly three stages, unknown event kind, no EN name) goes in the bot commit message only, not the emailed issue.
- **Farming page images** are copied by the assets repo's `sparse_sync.yml` into `game_img/items/` (material icons) and `game_img/event_art/` (story-archive collages from act40side on, plus chapter banners); its folder list must match `IMAGES_PATHS` in ICAUtilities' `gamedata-watch.py`. The shortcode cuts a fixed strip out of the collage, since the picture is always in the same place; a missing image is a build warning, not an error.
- **Reader-facing text in `packs.yaml`** (`notes:`, pack `text:`, common-pack names) is the maintainer's to write — don't edit it.
- **Recent operators** come from `release_log.csv` (assets repo), grouped by `cn_patch` (a patch's start date, so older patches can be backfilled without renumbering). A recent-operator group may be empty — 4★s are rare — and pages should then omit it.

### Efficiency pages

Shortcodes `efficiency-era`, `-roster`, `-recent`, `-recent-key`, `-tickets` (cost pages) and `-overview`, `-extremes`, `-materials`, `-upcoming`, `-breakdown` (stats page, current era only, no selector), shared partials in `layouts/partials/ica/efficiency/`, script `assets/js/efficiency.js`, styles under the `eff-` prefix in `custom.css`.

- **Templates never calculate.** Hugo renders the default era's numbers from the JSON; `efficiency-era` lets readers pick another, and the script fetches one generated file with every era (`resources.FromString` in `context.html`) and rewrites the cells marked `data-eff-*`. The choice is stored in `localStorage` and shared across pages. Only the recent page is coloured: values against the *recent* operators of the same rarity (above average / top quartile, from `recent_operators → rarities`); a rarity with a single recent operator stays uncoloured. Measured against the whole roster every recent operator looked expensive, and the full roster isn't coloured at all — its averages are still generated (`operator_values → averages`) for later use. The rule exists twice — `level.html` and the script — keep them in step.
- **Roster anchors `#op-<char id>` are load-bearing**: the search index (`efficiencyRoster = true` in the roster page's front matter adds one entry per operator, from the data) and the "Costs" link in both mastery-table shortcodes point at them. The "Costs" link appears only while `/guides/promotion-costs` is published *and listed* (`ica/efficiency/roster-url.html`).
- **Material counts** (`efficiency-materials`): "with crafting" expands Tier 5 → 4 → 3 through the workshop recipes (all make one item); sanity counts each material once at its own value. No E1 uses Tier 3+ materials, so E1 never shows in these counts. Skill levels 1–7 are excluded throughout.
- **The script loads from `partials/extend-head-uncached.html`** via `ica/efficiency/script.html`, which checks `.HasShortcode`. Not from the shortcodes themselves: they used `.Page.Store` to emit it once, but Hugo doesn't reset `.Store` on dev-server rebuilds, so after any edit `hugo server` served the pages without it. `extend-head.html` can't be used — Blowfish passes it only `.Site`, cached. A new shortcode that needs the script must be added to that `.HasShortcode` list.
- **Operator names link to their write-up** (`ica/efficiency/write-ups.html`): class page, else `lookahead.md`, else no link. Lookahead entries have no id, so their `#### Name` is resolved through `ica/resolve-operator.html`; an unresolved name silently gets no link. Only this partial looks past the class pages — `ica/mastery-anchors.html` (shared with the selector guide) must not.
- **The full list scrolls in its own box** (`.eff-table-wrap--frozen`, 75vh) so its header row can stay pinned: a sticky header only sticks inside its nearest scrolling box, and that box must scroll sideways on phones anyway. Because of that, a link to a row (`#op-…`, used by search and the Mastery tables' "Costs" links) is re-positioned by `showLinkedRow()` in the script — the browser alone puts the box under the site's fixed header.
- **`.eff-table` sets `display: table`** to undo the theme's `display: block` on tables, which stopped rows filling the width.
- **One publish switch per page**: `draft`. Menu entries live in each page's front matter (parent `Efficiency`, defined in `menus.en.toml`), as with the selector guide. `promotion-costs` and `shop-packs` carry `aliases` for the old homepage cards' URLs (`/other/ticketeff/`, `/other/paidpackslist/`), which pointed at the retired Google Sheet.
- Rarities arrive from JSON as floats — wrap in `int` before `printf "%d"`.

## Local tooling quirks

- Hugo is a **snap** with a private `/tmp`: `hugo -d /tmp/...` writes somewhere other processes can't see. Build into `public/` (gitignored) and copy out.
- `hugo server` **serves from disk by default** (writes `public/`). Two servers at once overwrite each other; use `--renderToMemory`.
- Neither Node nor a Linux browser is installed. Windows Chrome (`/mnt/c/Program Files/Google/Chrome/Application/chrome.exe`) can reach WSL servers thanks to mirrored networking; its `--screenshot` mode can't scroll to anchors and has a ~500px minimum window width, so use the DevTools protocol with `Emulation.setDeviceMetricsOverride` for true phone viewports. Force light/dark with `HUGO_PARAMS_AUTOSWITCHAPPEARANCE=false HUGO_PARAMS_DEFAULTAPPEARANCE=dark`.

## Content model

Front matter is TOML (`+++`) except `_index.md` files, which use YAML.

- The RSS feed (`_default/rss.xml` fork) includes **every regular page on the site** except those with `excludeFromRSS = true` — it is *not* limited to `mainSections`. A page appears in the feed once, when first published; updating it later does not re-announce it. To announce an update, add a page in `content/articles/` with `layout = 'redirect'` and `externalUrl` pointing at the updated page (internal paths like `/guides/selector/` work).
- `excludeFromRSS = true` filters a page out of the feed regardless of section — implemented by the `rss.xml` fork, not by Hugo. Set on every `other/` page and every `masteries/` page, **including `mostrecent.md`**: each patch is announced by its `content/articles/` redirect page (new URL, so readers treat it as new), and leaving `mostrecent` in the feed too gave every patch a duplicate entry. It was left in until Dec 2026, from before the redirect pages pointed at it.
- The `rss.xml` fork also sorts by `.ByDate.Reverse`. Without it, Hugo's default weight-then-date ordering puts posts in the feed in an order that ignores their dates.
- Externally-hosted articles (`content/articles/`) use `layout = 'redirect'` plus `externalUrl`, which renders `_default/redirect.html` — a meta-refresh with a JS fallback.
- `hideChildPages: true` on a section `_index.md` suppresses the theme's auto-generated child grid (used by `masteries/_index.md`, which lists its children via a `{{< list >}}` shortcode instead).

## Gotchas

**Future dates.** Hugo hides pages dated in the future, in both `hugo server` and production builds. Content dates use a `00:00:00` time component by convention to avoid a page silently vanishing until later that day. `hugo server -F` reveals them.

**`docs/` is gitignored.** `docs/site-overview.md`, `maintenance-guide.md`, and `adding-new-operators.md` are local-only working notes. They are not on GitHub and can drift from the code — verify before relying on them.

**AI-crawler blocking is two-layer:** `static/robots.txt` (user-agent blocklist) plus a `noai, noimageai` robots meta tag injected via `partials/extend-head.html`.

"""Farm stages of side stories: data/efficiencies/farming_stages.json.

Run by tools/build_item_values.py; not meant to be run on its own.

Inputs:
  data/efficiencies/farming_rules.yaml            hand-edited exceptions
  data/efficiencies/value_rules.yaml              infinite_shop (red border)
  data/event_names.yaml                           EN names EN data lacks
  assets/game_img/excel-{cn,en}/activity_table.json   events, dates, EN names
  assets/game_img/excel-{cn,en}/stage_table.json      stages and their drops
  assets/game_img/excel-{cn,en}/item_table.json       material names and icons

How the stages are found: a farm stage is a normal-difficulty stage of the
event with a Tier 3 material as a regular (dropType NORMAL) drop. Position
isn't used, so boss stages, story nodes, EX and S stages never match. Side
stories and reruns have three (every one in the data since 2021 but one).

Events shown: side stories (ids act<N>side), their reruns (act<N>sre) and main
story chapters (act<N>mainss), less farming_rules.yaml's exclusions. Every
stage of a chapter is worth farming, so chapters list none and are marked
`all`. Stages come from CN data; EN's are used if CN no longer has them (CN
moves an event's stages to its rerun when that starts).

farming_stages.json (generated -- never hand-edit):
  _generated  provenance + input fingerprints
  events      in CN release order: [{id, name, name_source (en | yaml | rerun |
              cn), cn_name, cn_start, en_start, en_end, days, all,
              art, stages: [{code, item}]}]
              en_* = EN dates in UTC, null until EN data has the event.
              days = how long it runs, from EN's dates if known, else CN's.
              Events start in the afternoon and end in the early morning, so
              the last part day counts as a day (13.87 -> 14).
              art = file in assets/game_img/event_art (may not exist).
              Holds every event EN hasn't finished as far as the data says,
              plus the RECENT latest others. Whether an event has ended on EN
              is decided where the page is shown (build time, then the
              reader's browser), so the file only changes when an input does.
  items       {item id: {name, icon, infinite_shop}} for the materials used;
              icon = file in assets/game_img/items
  attention   [text] things that need a look (also in the bot commit message)
"""

import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from build_item_values import ASSETS, ROOT, fingerprint, generated, load_json, up_to_date, write_json
from event_names import EVENT_NAME_INPUTS, event_name, load_event_names, original_id

RULES = ROOT / "data/efficiencies/farming_rules.yaml"
VALUE_RULES = ROOT / "data/efficiencies/value_rules.yaml"
OUTPUT = ROOT / "data/efficiencies/farming_stages.json"
TABLES = {server: {name: ASSETS / f"excel-{server}/{name}_table.json" for name in ("activity", "stage", "item")}
          for server in ("cn", "en")}
INPUTS = [RULES, VALUE_RULES, *EVENT_NAME_INPUTS, *(p for t in TABLES.values() for p in t.values()),
          Path(__file__).resolve()]

SIDE_STORY_RE = re.compile(r"^act\w+(side|sre)$")
CHAPTER_RE = re.compile(r"^act\d+mainss$")
# Farmable materials: 5-digit ids 30xxx and 31xxx (not Carbon, chips, ...).
MATERIAL_RE = re.compile(r"^3[01]\d{3}$")
STAGES_PER_EVENT = 3
RECENT = 10
CN_TIME = timezone(timedelta(hours=8))


def iso(ts, tz=timezone.utc) -> str:
    text = datetime.fromtimestamp(ts, tz=tz).isoformat(timespec="seconds")
    return text.replace("+00:00", "Z")


def farm_stages(activity: dict, stages: dict, items: dict) -> dict:
    """Event id -> [{code, item}], in stage order."""
    found = {}
    for stage in stages.values():
        event = activity["zoneToActivity"].get(stage["zoneId"])
        if not event or stage["difficulty"] != "NORMAL":
            continue
        for drop in (stage.get("stageDropInfo") or {}).get("displayDetailRewards") or []:
            if drop["dropType"] == "NORMAL" and drop["type"] == "MATERIAL" and MATERIAL_RE.match(drop["id"]) \
                    and items.get(drop["id"], {}).get("rarity") == "TIER_3":
                found.setdefault(event, []).append({"code": stage["code"], "item": drop["id"]})
    natural = lambda s: [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", s["code"])]
    return {event: sorted(found[event], key=natural) for event in found}


def build(force: bool = False):
    """Regenerate farming_stages.json if an input changed. Returns summary lines
    for the CI commit message, or None when nothing was regenerated."""
    inputs = fingerprint(INPUTS)
    if up_to_date(OUTPUT, inputs) and not force:
        print(f"{OUTPUT.relative_to(ROOT)} is up to date.")
        return None
    old = load_json(OUTPUT) if OUTPUT.exists() else None

    with RULES.open(encoding="utf-8") as f:
        rules = yaml.safe_load(f) or {}
    with VALUE_RULES.open(encoding="utf-8") as f:
        infinite = {str(m["id"]) for m in yaml.safe_load(f)["infinite_shop"]}
    exclude, exclude_types = set(rules.get("exclude") or []), set(rules.get("exclude_types") or [])
    overrides = rules.get("overrides") or {}
    manual = load_event_names()

    cn, en = ({name: load_json(path) for name, path in TABLES[server].items()} for server in ("cn", "en"))
    cn_items, en_items = cn["item"]["items"], en["item"]["items"]
    cn_events, en_events = cn["activity"]["basicInfo"], en["activity"]["basicInfo"]
    en_names = {k: d.get("name") for k, d in en_events.items()}
    detected = farm_stages(en["activity"], en["stage"]["stages"], cn_items)
    detected.update(farm_stages(cn["activity"], cn["stage"]["stages"], cn_items))

    now = datetime.now(timezone.utc).timestamp()
    events, attention = [], []
    for event_id, d in cn_events.items():
        if event_id in exclude or d["type"] in exclude_types:
            continue
        on_en = en_events.get(event_id) or {}
        current = not on_en.get("endTime") or on_en["endTime"] > now
        chapter = bool(CHAPTER_RE.match(event_id))
        label = f"{event_name(event_id, d['name'], en_names, manual)[0]} [{event_id}]"
        if not chapter and not SIDE_STORY_RE.match(event_id):
            if event_id in detected and current:
                attention.append(f"{label}: has stages dropping Tier 3 materials but isn't a known kind of "
                                 f"side story ({d['type']}), so it isn't shown")
            continue
        over = overrides.get(event_id) or {}
        everything = bool(over.get("all", chapter and "stages" not in over))
        stages = [] if everything else \
            [{"code": s["code"], "item": str(s["item"])} for s in over["stages"]] if "stages" in over else \
            detected.get(event_id, [])
        if not everything and not stages:
            if current:
                attention.append(f"{label}: no farm stages found, so it isn't shown -- if that's right, "
                                 f"add it to farming_rules.yaml exclude")
            continue
        if not everything and "stages" not in over and len(stages) != STAGES_PER_EVENT and current:
            attention.append(f"{label}: {len(stages)} farm stages found instead of {STAGES_PER_EVENT} "
                             f"({', '.join(s['code'] for s in stages)}) -- check")
        name, source = event_name(event_id, d["name"], en_names, manual)
        dates = on_en if on_en.get("startTime") and on_en.get("endTime") else d
        if source == "cn" and current:
            attention.append(f"{label}: no EN name -- add one to data/event_names.yaml")
        events.append({
            "id": event_id, "name": name, "name_source": source, "cn_name": d["name"],
            "cn_start": iso(d["startTime"], CN_TIME),
            "en_start": iso(on_en["startTime"]) if on_en.get("startTime") else None,
            "en_end": iso(on_en["endTime"]) if on_en.get("endTime") else None,
            "days": math.ceil((dates["endTime"] - dates["startTime"]) / 86400),
            "all": everything,
            # A rerun uses the original's picture; chapters have a banner instead.
            "art": f"{event_id}_zone1.png" if chapter else
                   f"storyentrypic_{original_id(event_id) or event_id}.png",
            "stages": stages,
        })
    events.sort(key=lambda e: (e["cn_start"], e["id"]))
    on_en = [e["id"] for e in sorted((e for e in events if e["en_end"]), key=lambda e: e["en_end"])]
    events = [e for e in events if not e["en_end"] or e["id"] in on_en[-RECENT:]]

    used = sorted({s["item"] for e in events for s in e["stages"]})
    data = {
        "_generated": generated(inputs, "edit data/efficiencies/farming_rules.yaml and rerun "
                                        "tools/build_item_values.py."),
        "events": events,
        "items": {i: {"name": (en_items.get(i) or cn_items[i])["name"],
                      "icon": cn_items[i]["iconId"].lower() + ".png",
                      "infinite_shop": i in infinite} for i in used},
        "attention": attention,
    }
    write_json(OUTPUT, data)
    print(f"Wrote {OUTPUT.relative_to(ROOT)}: {len(events)} events")
    for line in attention:
        print(f"  attention: {line}")
    return summarize(old, data)


def summarize(old: dict | None, new: dict) -> list:
    before = {e["id"]: e for e in (old or {}).get("events", [])}
    lines = []
    added = [e["name"] for e in new["events"] if e["id"] not in before]
    if added:
        lines.append("New farming events: " + ", ".join(added))
    changed = [e["name"] for e in new["events"] if e["id"] in before
               and (e["stages"], e["all"]) != (before[e["id"]]["stages"], before[e["id"]]["all"])]
    if changed:
        lines.append("Farm stages changed: " + ", ".join(changed))
    if new["attention"]:
        lines.append("Farming stages needing attention:")
        lines += [f"  {line}" for line in new["attention"]]
    return lines

"""Check, fit and reschedule a publishing plan against real working hours."""
# SPDX-License-Identifier: MIT
from __future__ import annotations

import copy
import math
from datetime import date, timedelta

from .core import AmaError

FIELDS = ("id", "title", "promise", "format", "day", "status", "tasks")


def _hours(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise AmaError("invalid_hours", f"{name} must be a number of hours.")
    return float(v)


def _date(v, name) -> date:
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        raise AmaError("invalid_date", f"{name}: {v!r} is not a date such as 2026-12-31.") from None


def _load(plan):
    items = plan.get("items") if isinstance(plan, dict) else None
    if not isinstance(items, list) or not all(isinstance(i, dict) and i.get("id") for i in items):
        raise AmaError("unknown_shape", "A plan needs a list of items, each with an id.")
    for i in items:
        if type(i["id"]) not in (str, int) or not isinstance(i.get("tasks", {}), dict):
            raise AmaError("unknown_shape", "Use a text or integer ID and a task-to-hours mapping.")
        deps = i.get("depends_on", [])
        if not isinstance(deps, list) or not all(type(d) in (str, int) for d in deps):
            raise AmaError("unknown_shape", "depends_on must list item IDs.")
    drops = plan.get("drop_first", [])
    if not isinstance(drops, list) or not all(type(d) in (str, int) for d in drops):
        raise AmaError("unknown_shape", "drop_first must list item IDs.")
    ids = [i["id"] for i in items]
    if len(set(ids)) < len(ids):
        raise AmaError("duplicate_id", "Item ids must be unique.")
    capacity = plan.get("capacity_hours")
    if capacity is None:
        raise AmaError("missing_capacity", "How many hours are available each week?", "Ask the creator; do not assume.")
    if _hours(capacity, "capacity_hours") <= 0:
        raise AmaError("no_capacity", "No working hours are available, so nothing can be scheduled.",
                       "Reschedule, or publish something already finished.")
    for i in items:
        missing = [d for d in i.get("depends_on") or [] if d not in ids]
        if missing:
            raise AmaError("unknown_dependency", f"{i['id']} depends on unknown item(s): {', '.join(map(str, missing))}")
    return items


def _order(items) -> list[str]:
    need = {i["id"]: set(i.get("depends_on") or []) for i in items}
    out = []
    while need:
        free = [k for k, v in need.items() if not v - set(out)]
        if not free:
            raise AmaError("dependency_cycle", f"These items wait for each other: {', '.join(map(str, need))}")
        out += free
        for k in free:
            del need[k]
    return out


def effort(item) -> float:
    total = 0.0
    for name, h in (item.get("tasks") or {}).items():
        h = _hours(h, f"{item['id']}.{name}")
        if h < 0:
            raise AmaError("invalid_hours", f"{item['id']}.{name} is negative.")
        total += h
    return round(total, 2)


def check(plan: dict) -> dict:
    items = _load(plan)
    _order(items)
    issues = []

    def add(code, message, item=None):
        issues.append({"level": "error", "code": code, "message": message} | ({"item": item} if item else {}))

    buffer = _hours(plan.get("buffer", 0.15), "buffer")
    if not 0 <= buffer < 1:
        raise AmaError("invalid_setting", "buffer must be between 0 and 1.")
    usable = plan["capacity_hours"] * (1 - buffer)
    start = _date(plan["start"], "start") if plan.get("start") else min((_date(i["day"], i["id"]) for i in items if i.get("day")), default=date.today())
    start -= timedelta(days=start.weekday())
    weeks, by_id = {}, {i["id"]: i for i in items}
    for i in items:
        gone = [f for f in FIELDS if not i.get(f)]
        if gone:
            add("missing_field", f"{i['id']} lacks {', '.join(gone)}.", i["id"])
        if not i.get("day"):
            continue
        day = _date(i["day"], i["id"])
        if day < start:
            add("before_start", f"{i['id']} is dated before the plan starts.", i["id"])
        week = start + timedelta(days=7 * ((day - start).days // 7))
        weeks.setdefault(week, []).append(i)
        for d in i.get("depends_on") or []:
            if by_id[d].get("day") and day < _date(by_id[d]["day"], d):
                add("before_dependency", f"{i['id']} is due before {d}, which it is made from.", i["id"])
    rows = []
    for week, members in sorted(weeks.items()):
        hours = round(sum(effort(i) for i in members if i.get("status") != "done"), 2)
        rows.append({"start": week.isoformat(), "hours": hours, "usable": round(usable, 2), "capacity": plan["capacity_hours"]})
        if hours > usable + 1e-9:
            add("over_capacity", f"Week of {week}: {hours:g} h planned, {usable:g} h usable after the buffer.")
        main = [i for i in members if i.get("primary")]
        if len(main) > 1:
            add("several_primary", f"Week of {week} has {len(main)} main items.")
        for m in main:
            if any(effort(i) > effort(m) for i in members):
                add("primary_not_largest", f"{m['id']} is the main item but not the largest piece of work.", m["id"])
    unknown = [x for x in plan.get("drop_first") or [] if x not in by_id]
    if unknown:
        add("unknown_drop", f"drop_first names unknown item(s): {', '.join(map(str, unknown))}")
    if not plan.get("drop_first"):
        add("no_drop_order", "List which items may be cancelled, and in which order.")
    return {"ready": not issues, "issues": issues, "weeks": rows,
            "counts": {"projects": sum(not i.get("depends_on") for i in items), "publications": len(items)}}


def fit(plan: dict) -> dict:
    """Remove items in the agreed order until every week fits. Anything made from a removed item goes too."""
    plan = copy.deepcopy(plan)
    _load(plan)
    removed = []
    for victim in list(plan.get("drop_first") or []):
        if "over_capacity" not in {i["code"] for i in check(plan)["issues"]}:
            break
        gone = {victim}
        while True:
            more = {i["id"] for i in plan["items"] if set(i.get("depends_on") or []) & gone} - gone
            if not more:
                break
            gone |= more
        present = [i["id"] for i in plan["items"] if i["id"] in gone]
        removed += present
        plan["items"] = [i for i in plan["items"] if i["id"] not in gone]
    if plan.get("drop_first"):
        plan["drop_first"] = [x for x in plan["drop_first"] if x not in removed] or ["nothing left to drop"]
    result = check(plan | {"drop_first": [x for x in plan.get("drop_first", []) if x in {i["id"] for i in plan["items"]}]})
    return {"plan": plan, "removed": removed, "check": result}


def slip(plan: dict, item_id: str, new_day: str) -> dict:
    """Move one item; everything made from it keeps its distance."""
    plan = copy.deepcopy(plan)
    items = {i["id"]: i for i in _load(plan)}
    if item_id not in items:
        raise AmaError("unknown_item", f"No item called {item_id}.")
    old = {k: _date(i["day"], k) for k, i in items.items() if i.get("day")}
    if item_id not in old:
        raise AmaError("invalid_date", f"{item_id} has no date to move.")
    items[item_id]["day"] = _date(new_day, item_id).isoformat()
    moved = [item_id]
    for k in _order(plan["items"]):
        parents = [d for d in items[k].get("depends_on") or [] if d in moved and d in old]
        if not parents or k not in old:
            continue
        parent = max(parents, key=lambda d: items[d]["day"])
        distance = max(timedelta(0), old[k] - old[parent])
        target = max(old[k], _date(items[parent]["day"], parent) + distance)
        if target != old[k]:
            items[k]["day"] = target.isoformat()
            moved.append(k)
    return {"plan": plan, "moved": moved, "check": check(plan)}

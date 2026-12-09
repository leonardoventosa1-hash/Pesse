#!/usr/bin/env python3
"""Plan retention without deleting anything. Only verified, managed backups qualify."""
from datetime import datetime, timezone, timedelta
import re
import json
import sys

PATTERN = re.compile(r"pesse-(\d{8}-\d{6})\.tar\.gz\.age")
def plan(items, now):
    now = now.astimezone(timezone.utc)
    eligible = []
    for x in items:
        match = PATTERN.fullmatch(x.get("name", ""))
        if not match or x.get("verified") is not True or not x.get("id"):
            continue
        try:
            t = datetime.strptime(match.group(1), "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if t <= now:
            eligible.append((t, x["id"]))
    eligible.sort(reverse=True)
    if len({i for _, i in eligible}) != len(eligible):
        raise ValueError("Duplicate backup IDs")
    if len(eligible) < 2 or now - eligible[0][0] > timedelta(hours=36):
        return []
    keep = {i for _, i in eligible[:2]}
    weeks, months, years = set(), set(), set()
    for t, i in eligible:
        age = now - t
        if age < timedelta(days=7):
            keep.add(i)
        iso = t.isocalendar()
        week = (iso.year, iso.week)
        if age < timedelta(days=35) and week not in weeks:
            keep.add(i)
            weeks.add(week)
        month = (t.year, t.month)
        month_delta = (now.year - t.year)*12 + now.month - t.month
        if 0 <= month_delta < 12 and month not in months:
            keep.add(i)
            months.add(month)
        if t.year not in years:
            keep.add(i)
            years.add(t.year)
    return [i for t, i in eligible if i not in keep and now-t >= timedelta(days=7)]

if __name__ == "__main__":
    payload = json.load(sys.stdin)
    print(json.dumps({"mode":"dry-run","candidates":plan(payload["backups"],datetime.now(timezone.utc))}))

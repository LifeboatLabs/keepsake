"""Counts for a local export review. No links, paths, locations or filenames."""
from collections import Counter
from pathlib import Path
import re

PART = re.compile(r"mydata~([0-9]+)(?:-(\d{1,5}))?(?:\s*\(\d+\))?\.zip", re.I)


def part_numbers(files):
    groups = {}
    for file in set(files):
        match = PART.fullmatch(Path(file).name)
        if match:
            groups.setdefault(match[1], Counter())[int(match[2] or 1)] += 1
    warnings = []
    gaps = []
    if len(groups) > 1:
        warnings.append("These ZIPs appear to be from different requests. Check one export at a time.")
    for parts in groups.values():
        # Report ranges instead of enumerating arbitrary numbers from a filename.
        previous = 0
        for n in sorted(parts):
            if n > previous + 1:
                gaps.append(str(previous+1) if n == previous+2 else f"{previous+1}–{n-1}")
            previous = n
        if any(n > 1 for n in parts.values()):
            warnings.append("A ZIP part number appears twice. Check for extra downloads before importing.")
    if gaps:
        label = "ZIP part " if len(gaps)==1 and gaps[0].isdigit() else "ZIP parts "
        warnings.insert(0,label + ", ".join(gaps[:10]) + " may be missing" +
                        ". Compare the numbers with Snapchat’s export page and select all the parts together.")
    return warnings


def review(files, rows, jobs, unresolved):
    """Compare counts independently of matching. Equal counts never imply completeness."""
    counted = {}
    def bucket(day):
        ym = day[:7] or "Undated"
        return counted.setdefault(ym, dict(month=ym, listed=0, media=0, unmatched=0, dated=0, paired=0))
    for _, date, _ in rows:
        bucket(date)["listed"] += 1
    for _, layer, date, how in jobs:
        info = bucket(date)
        info["media"] += 1
        info["dated"] += int(how == "Media ID")
        info["paired"] += int(layer is not None)
    for date, _ in unresolved:
        bucket(date)["unmatched"] += 1
    warnings = part_numbers(files)
    months = sorted(counted.values(), key=lambda x:x["month"])
    empty = [x for x in months if x["listed"] and not x["media"] and x["month"] != "Undated"]
    if empty:
        n = len(empty)
        warnings.append(f"{n} listed " + ("month has" if n == 1 else "months have") +
                        " no dated media files here. Check the ZIPs and date range. Undated files may account for some gaps.")
    if any(x["unmatched"] for x in months) and not empty:
        warnings.append("Some history rows could not be paired. Files with the same timestamp can be ambiguous.")
    labels = Counter(job[3] for job in jobs)
    return dict(months=months, warnings=warnings, direct=labels["Media ID"],
                estimated=labels["ZIP time"]+labels["Unique day"],
                day=labels["Filename day"], unknown=labels["Unknown"])

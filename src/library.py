"""Import jobs, report generation and library integrity checks."""
import csv
import datetime as dt
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from collections import Counter
from contextlib import ExitStack

import archive
import media
import search


def safe_path(root, rel):
    if not isinstance(rel, str) or not re.fullmatch(
        r"(?:(?:Ready|Originals|Overlays)/(?:(?:\d{4}/\d\d|Undated)/)?|\.keepsake/)[a-zA-Z0-9_-]+\.[a-zA-Z0-9]+", rel
    ):
        raise ValueError("Unexpected library path")
    path = root/rel
    if path.suffix.lstrip(".").lower() not in archive.PHOTO | archive.VIDEO:
        raise ValueError("Unexpected library file type")
    if path.resolve() != path or not path.is_relative_to(root):
        raise ValueError("Library contains a redirected path")
    return path


def new_library(parent):
    name = "Keepsake " + dt.datetime.now().strftime("%Y-%m-%d %H%M%S")
    for i in range(1000):
        root = parent/(name + (f" ({i})" if i else ""))
        try:
            root.mkdir()
            (root/".keepsake").mkdir()
            return root
        except FileExistsError:
            continue
    raise ValueError("Choose another destination.")


def clean_cell(value):
    value = str(value)
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\n", "\r")):
        return "'" + value
    return value


def report_rows(catalog):
    yield ("ID", "Source filename", "Type", "Date (UTC)", "Matched by", "Copy verified on import",
           "Identical original ID", "Review", "Original", "Original SHA256", "Ready", "Ready SHA256",
           "Overlay", "Overlay SHA256")
    for it in catalog["items"]:
        yield (it["id"], it["name"], it["kind"], it["date"], it["how"], "yes" if it.get("hash") else "no",
               it.get("duplicate", ""), " / ".join(it["notes"]), it.get("original",""), it.get("hash",""),
               it.get("ready",""), it.get("readyHash",""), it.get("layer",""), it.get("layerHash",""))
    for date, kind in catalog["unresolved"]:
        yield ("", "", kind, date, "", "", "", "History record without a confident match")
    for notice in (catalog.get("audit") or {}).get("warnings", []):
        yield ("", "", "", "", "", "", "", notice)
    for notice in catalog["problems"]:
        yield ("", "", "", "", "", "", "", notice)


def finalise(root, catalog):
    with (root/"report.csv").open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.writer(fp)
        for row in report_rows(catalog):
            writer.writerow(map(clean_cell, row))
    target = root/"keepsake.json"
    temporary = root/".keepsake"/"catalog.tmp"
    temporary.write_text(json.dumps(catalog, ensure_ascii=True), encoding="utf-8")
    temporary.replace(target)


def load(root):
    path = root/"keepsake.json"
    if (not path.is_file() or path.is_symlink() or path.stat().st_size > 512 << 20
            or (root/".keepsake").resolve() != root/".keepsake"):
        raise ValueError("Choose the Keepsake folder that contains keepsake.json.")
    try:
        catalog = json.loads(path.read_text(encoding="utf-8"))
        if not all(k in catalog for k in ("problems","unresolved","expected","history","matched","bytes","complete")):
            raise ValueError
        if catalog["format"] != 1 or not isinstance(catalog["items"], list):
            raise ValueError
        audit = catalog.get("audit")
        if audit is not None:
            if not isinstance(audit, dict) or not isinstance(audit.get("months"),list):
                raise ValueError
            if not isinstance(audit.get("warnings"),list) or any(not isinstance(m,str) for m in audit["warnings"]):
                raise ValueError
            for month in audit["months"]:
                if not isinstance(month,dict) or not re.fullmatch(r"(?:\d{4}-\d\d|Undated)",month["month"]):
                    raise ValueError
                if not all(type(month[n])==int and month[n]>=0 for n in ("listed","media","unmatched","paired")):
                    raise ValueError
        for i, item in enumerate(catalog["items"], 1):
            if not all(isinstance(item[k], str) for k in ("name", "date", "how")) or not isinstance(item["notes"], list):
                raise ValueError
            if item["id"] != i or item["kind"] not in ("Photo", "Video", "Overlay"):
                raise ValueError
            for field in ("original", "ready", "layer", "thumb"):
                if item.get(field):
                    safe_path(root, item[field])
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError("This library is invalid or was created with a different version.") from None
    return catalog


def import_files(plan, root, burn, update, stop):
    catalog = dict(format=1, items=[], audit=plan.get("audit"), history=plan["history"], unresolved=plan["unresolved"],
                   problems=plan["problems"][:], matched=plan["matched"], complete=False,
                   expected=plan["count"], bytes=plan["size"])
    hashes, handles = {}, {}
    jobs = plan["jobs"] + [(layer, None, layer.day, "Unpaired") for layer in plan["orphans"]]
    finalise(root, catalog)
    try:
        with (root/".keepsake"/"progress.jsonl").open("x", encoding="utf-8") as journal:
            for i, (main, overlay, date, how) in enumerate(jobs, 1):
                if stop():
                    break
                update("Copying and checking", i-1, len(jobs), main.name)
                it = dict(id=i, name=main.name, kind="Overlay" if main.layer else main.kind, size=main.size,
                          date=date, how=how, notes=[])
                folder = date[:7].replace("-", "/") if date else "Undated"
                stem = (date or "undated").replace(" ", "_").replace(":", "-") + f"_{i:06d}"
                if how == "Unpaired":
                    it["notes"].append("Unpaired overlay")
                elif how == "Unknown":
                    it["notes"].append("Unknown date")
                elif how == "Filename day":
                    it["notes"].append("Day only")
                for src, field, hashfield, subdir in [
                        (main, "original", "hash", "Overlays" if main.layer else "Originals"),
                        (overlay, "layer", "layerHash", "Overlays")]:
                    if not src:
                        continue
                    rel = f"{subdir}/{folder}/{stem}.{src.ext}"
                    path = safe_path(root, rel)
                    try:
                        it[hashfield] = media.copy_checked(src, path, handles, stop)
                        it[field] = rel
                    except InterruptedError:
                        path.unlink(missing_ok=True)
                        raise
                    except Exception as e:
                        if isinstance(e, OSError) and e.errno == 28:
                            raise
                        if not isinstance(e, FileExistsError):
                            path.unlink(missing_ok=True)
                        it["notes"].append(f"{field.title()} copy failed ({type(e).__name__})")
                if it.get("hash") and not main.layer:
                    if it["hash"] in hashes:
                        it["duplicate"] = hashes[it["hash"]]
                    else:
                        hashes[it["hash"]] = i
                    media.prepare(root, it, burn)
                catalog["items"].append(it)
                journal.write(json.dumps(it)+"\n")
                journal.flush()
            else:
                catalog["complete"] = True
    except InterruptedError:
        pass
    finally:
        for handle in handles.values():
            handle.close()
        if not catalog["complete"]:
            catalog["problems"].append("Stopped early. Use the original source export for a new full import.")
        finalise(root, catalog)
        (root/".keepsake"/"progress.jsonl").unlink(missing_ok=True)
    return catalog


def verify(root, catalog, update, stop):
    """Check bytes against hashes, never infer that Snapchat sent every file."""
    failed, count = [], 0
    for i, it in enumerate(catalog["items"]):
        if stop():
            return dict(cancelled=True, checked=count, failed=failed)
        update("Verifying saved files", i, len(catalog["items"]), it["name"])
        for key, h in [("original", "hash"), ("layer", "layerHash"), ("ready", "readyHash")]:
            if it.get(key) and it.get(h):
                try:
                    ok = media.digest(safe_path(root, it[key])) == it[h]
                except (OSError, ValueError):
                    ok = False
                count += 1
                if not ok:
                    failed.append([it["id"], key])
    return dict(cancelled=False, checked=count, failed=failed)


def build_index(root, catalog, vectors, update, stop):
    paths = [it for it in catalog["items"] if it.get("thumb") and it["id"] not in vectors]
    index = search.index_path(root)
    if index.resolve() != index:
        raise ValueError("Index path is redirected.")
    with index.open("ab+") as f:
        f.truncate(f.tell()//2052*2052)
        for i, it in enumerate(paths):
            if stop():
                break
            update("Indexing pictures", i, len(paths), it["name"])
            try:
                vector = search.image_vector(safe_path(root, it["thumb"])).astype("<f4").tobytes()
            except OSError:
                continue
            f.write(it["id"].to_bytes(4, "little")+vector)
            f.flush()
            vectors[it["id"]] = vector


def overview(catalog):
    items = catalog["items"]
    return dict(total=len(items), audit=catalog.get("audit"), copied=sum(bool(it.get("hash")) for it in items if it["kind"] != "Overlay"),
                videos=sum(it["kind"] == "Video" for it in items), paired=sum("layer" in it for it in items),
                thumbs=sum("thumb" in it for it in items), bytes=catalog["bytes"],
                review=sum(bool(it["notes"]) for it in items), duplicates=sum("duplicate" in it for it in items),
                problems=catalog["problems"][:60], expected=catalog["expected"], complete=catalog["complete"],
                unmatched=len(catalog["unresolved"]), history=catalog["history"], matched=catalog["matched"],
                matches=dict(Counter(it["how"] for it in items)),
                years=sorted(set(it["date"][:4] for it in items if it.get("date")), reverse=True))

"""Read Snapchat exports without extracting paths or following any download URLs."""
from __future__ import annotations

import audit
import datetime as dt
import json
import os
import re
import stat
import zipfile
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, urlsplit

PHOTO = {"jpg", "jpeg", "png", "webp", "heic", "heif", "gif", "avif"}
VIDEO = {"mov", "mp4", "m4v", "webm", "3gp", "mkv"}
DATE = re.compile(r"^(\d{4}-\d\d-\d\d)(?:[_ -]|$)")
LAYER = re.compile(r"[-_](?:overlay|sticker|caption)(?:[-_]\d+)?$", re.I)
META_SIZE = 128 << 20
LIMIT = 400000
MAX_FILE = 16 << 30


def stamp(s):
    """Normalise to UTC and never interpret a date without a time as midnight."""
    s = str(s or "").strip().replace(" UTC", "+00:00").replace("Z", "+00:00")
    if not re.match(r"^\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d", s):
        return ""
    try:
        t = dt.datetime.fromisoformat(s)
        if t.tzinfo:
            t = t.astimezone(dt.timezone.utc)
        return t.strftime("%Y-%m-%d %H:%M:%S") if 2000 <= t.year <= 2099 else ""
    except (ValueError, OverflowError):
        return ""


def identifier(value):
    s = str(value or "").replace("\\", "/").split("/")[-1].lower()
    s = re.sub(r"\.[a-z0-9]{2,5}$", "", s)
    s = DATE.sub("", s)
    return re.sub(r"[-_](?:main|overlay|sticker|caption)(?:[-_]\d+)?$", "", s)


def row_keys(obj):
    found = {identifier(obj.get(k)) for k in (
        "Media ID", "Media Id", "MediaID", "media_id", "File Name", "Filename",
        "Snap ID", "Snap Id", "ID", "id", "filename", "mediaId", "Media Filename")}
    for field in ("Download Link", "Media Download Url", "Media Download URL"):
        try:
            params = parse_qs(urlsplit(str(obj.get(field, ""))).query, max_num_fields=60)
            for key, values in params.items():
                if key.lower() in {"sid", "mid", "mediaid", "media_id", "snap_id"}:
                    found.update(identifier(v) for v in values)
        except ValueError:
            continue
    return found - {""}


@dataclass
class Entry:
    path: Path
    info: zipfile.ZipInfo | None
    name: str
    size: int
    clock: str = ""

    @property
    def ext(self):
        return self.name.rsplit(".", 1)[-1].lower()

    @property
    def key(self):
        return identifier(self.name)

    @property
    def day(self):
        m = DATE.match(self.name)
        if not m:
            return ""
        try:
            return dt.date.fromisoformat(m[1]).isoformat()
        except ValueError:
            return ""

    @property
    def kind(self):
        return "Video" if self.ext in VIDEO else "Photo"

    @property
    def layer(self):
        return self.ext in PHOTO and LAYER.search(self.name.rsplit(".", 1)[0])

    @contextmanager
    def read(self, handles):
        if self.info is None:
            with self.path.open("rb") as f:
                yield f
        else:
            # Keep central directories open between reads for 100k-file archives.
            if self.path not in handles:
                if len(handles) >= 48:
                    handles.pop(next(iter(handles))).close()
                handles[self.path] = zipfile.ZipFile(self.path)
            with handles[self.path].open(self.info) as f:
                yield f


def entries(paths, problems, archives):
    def single(path):
        if path.suffix.lower() != ".zip":
            yield Entry(path, None, path.name, path.stat().st_size)
            return
        archives.add(path)
        try:
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    p = PurePosixPath(info.filename.replace("\\", "/"))
                    if info.is_dir() or "__MACOSX" in p.parts or p.name.startswith("."):
                        continue
                    if ".." in p.parts or p.is_absolute() or stat.S_ISLNK(info.external_attr >> 16):
                        problems.append("Skipped an unsafe path inside a ZIP.")
                        continue
                    if any(x.lower() in {"chat_media", "bitmoji", "profile", "stories", "chat"} for x in p.parts[:-1]):
                        continue
                    clock = stamp("%04d-%02d-%02d %02d:%02d:%02d" % info.date_time)
                    yield Entry(path, info, p.name, info.file_size, clock)
        except (OSError, zipfile.BadZipFile, ValueError, EOFError, RuntimeError) as e:
            problems.append(f"Cannot read {path.name} ({type(e).__name__}). Download this part again.")

    for path in map(Path, paths):
        if path.is_dir():
            def error(_):
                problems.append("A source folder was inaccessible.")
            for root, dirs, files in os.walk(path, onerror=error, followlinks=False):
                dirs[:] = sorted(d for d in dirs if d.lower() not in {
                    "chat_media", "chat", "stories", "bitmoji", "__macosx", "profile"}
                    and not d.startswith(".") and not (Path(root)/d).is_symlink()
                    and not getattr(Path(root)/d, "is_junction", lambda: False)())
                if "keepsake.json" in files:
                    dirs.clear()
                    continue
                for name in sorted(files):
                    f = Path(root)/name
                    if not name.startswith(".") and not f.is_symlink() and f.is_file():
                        yield from single(f)
        else:
            yield from single(path)


def scan(paths, cancelled=lambda: False):
    problems, mains, layers, rows, handles = [], [], [], [], {}
    ignore, manifests = 0, 0
    archives = set()
    try:
        for n, e in enumerate(entries(paths, problems, archives)):
            if cancelled():
                raise InterruptedError
            if n >= LIMIT:
                raise ValueError("More than 400,000 entries. Try a smaller date range.")
            if e.name.lower() in {"memories_history.json", "memories.json"}:
                try:
                    if e.size > META_SIZE:
                        raise ValueError
                    with e.read(handles) as f:
                        body = json.loads(f.read(META_SIZE+1).decode("utf-8-sig"))
                    items = body if isinstance(body, list) else body.get("Saved Media")
                    if not isinstance(items, list) or len(items) + len(rows) > LIMIT:
                        raise ValueError
                    manifests += 1
                    for obj in items:
                        if not isinstance(obj, dict):
                            problems.append("Skipped an invalid history entry.")
                            continue
                        typ = str(obj.get("Media Type", "")).lower()
                        kind = "Video" if typ in ("video", "movie") else "Photo" if typ in ("photo", "image") else ""
                        rows.append((row_keys(obj), stamp(obj.get("Date")), kind))
                except (RuntimeError, OSError, ValueError, EOFError, AttributeError, zipfile.BadZipFile, RecursionError):
                    problems.append("The history JSON is invalid, encrypted or too large. Kept media separate.")
            elif e.ext in PHOTO | VIDEO:
                if e.layer:
                    layers.append(e)
                else:
                    mains.append(e)
            else:
                ignore += 1
    finally:
        for h in handles.values():
            h.close()
    if not mains:
        if problems:
            raise ValueError(problems[0] + " No supported photos or videos found.")
        raise ValueError("No photos or videos here. A history file alone contains no photos. "
                         "Download the media from Snapchat’s My Data page, then select all the ZIP parts together.")
    if not manifests:
        problems.append("No memories_history.json. File dates are used when available. Missing records cannot be checked.")
    if manifests > 1:
        problems.append("Multiple history files. Overlapping exports can cause extra unmatched records.")
    if ignore:
        problems.append(f"Skipped {ignore} other files (such as HTML and unrelated data).")
    links, pairs, matched, unused = match(mains, layers, rows)
    unresolved = [(date, typ) for i, (_, date, typ) in enumerate(rows) if i not in matched]
    jobs = []
    for i, main in enumerate(mains):
        date, how = links.get(i, (main.day, "Filename day" if main.day else "Unknown"))
        jobs.append((main, pairs.get(i), date, how))
    report = audit.review(archives, rows, jobs, unresolved)
    return dict(jobs=jobs, audit=report, orphans=unused, unresolved=unresolved, problems=problems, history=len(rows),
                count=len(mains), videos=sum(m.kind == "Video" for m in mains), pairs=len(pairs),
                size=sum(e.size for e in mains + layers), matched=len(matched))


def match(mains, layers, rows):
    """Only one-to-one links. Never assign by list position or closest date."""
    groups, by_layer = defaultdict(list), defaultdict(list)
    for i, e in enumerate(mains):
        if e.key:
            groups[e.key].append(i)
    for i, layer in enumerate(layers):
        by_layer[layer.key].append(i)
    links, pairs, used_layers, used_rows = {}, {}, set(), set()
    for key, indexes in by_layer.items():
        owners = groups.get(key, [])
        if len(owners) == len(indexes) == 1:
            a, b = mains[owners[0]], layers[indexes[0]]
            if a.day and b.day and a.day != b.day:
                continue
            pairs[owners[0]] = b
            used_layers.add(indexes[0])
    claims = defaultdict(list)
    reserved = set()
    for j, (keys, date, typ) in enumerate(rows):
        candidates = {i for key in keys for i in groups.get(key, [])}
        reserved.update(candidates)
        if len(candidates) == 1:
            i = next(iter(candidates))
            if date and (not typ or mains[i].kind == typ):
                claims[i].append(j)
    for i, indexes in claims.items():
        if len(indexes) == 1:
            j = indexes[0]
            links[i] = rows[j][1], "Media ID"
            used_rows.add(j)

    # ZIP stores a wall clock in two-second buckets. Only accept same-day
    # UTC-looking matches. An offset, collision or conflicting ID stays unresolved.
    for precision in ("ZIP time", "Unique day"):
        files, dates = defaultdict(list), defaultdict(list)
        for i, e in enumerate(mains):
            if i in reserved or i in links or not e.day:
                continue
            if precision == "ZIP time" and not e.clock.startswith(e.day):
                continue
            files[(e.kind, e.clock if precision == "ZIP time" else e.day)].append(i)
        for j, (keys, date, typ) in enumerate(rows):
            if j in used_rows or keys or not date or not typ:
                continue
            bucket = date[:-2] + f"{int(date[-2:]) // 2 * 2:02d}" if precision == "ZIP time" else date[:10]
            dates[(typ, bucket)].append(j)
        for key, ids in files.items():
            if len(ids) == 1 and len(dates.get(key, [])) == 1:
                j = dates[key][0]
                links[ids[0]] = rows[j][1], precision
                used_rows.add(j)
    return links, pairs, used_rows, [e for i, e in enumerate(layers) if i not in used_layers]

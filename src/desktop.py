"""Keepsake desktop bridge. Only a random loopback port, only the local user."""
from __future__ import annotations

import argparse
import io
import datetime as dt
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import archive
import library
import media
import search

ROOT = media.ROOT
UI = ROOT/"ui"
TOKEN = secrets.token_urlsafe(32)
TEMP = None


def dialog(mode):
    titles = {"source": "Choose Snapchat ZIP files together", "folder": "Choose your Snapchat export folder",
              "destination": "Where should Keepsake create a new library?", "open": "Choose a saved Keepsake library"}
    title = titles[mode]
    if os.name == "nt":
        snippet = """
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$form = New-Object Windows.Forms.Form
$form.TopMost = $true
$form.ShowInTaskbar = $false
$form.Opacity = 0
$form.Show()
"""
        if mode == "source":
            snippet += """
$d = New-Object Windows.Forms.OpenFileDialog
$d.MultiSelect = $true
$d.Filter = 'Snapchat ZIP files|*.zip'
$d.Title = 'Select all Snapchat ZIP parts together'
if ($d.ShowDialog($form) -eq 'OK') { $d.FileNames }
"""
        else:
            snippet += """
$d = New-Object Windows.Forms.FolderBrowserDialog
$d.Description = '""" + title + """'
if ($d.ShowDialog($form) -eq 'OK') { $d.SelectedPath }
"""
        shell = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        p = subprocess.run([str(shell), "-NoProfile", "-STA", "-Command", snippet],
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        if p.returncode:
            raise ValueError("Windows could not open the file picker. Try the command line options in README.md.")
        paths = p.stdout.decode("utf-8-sig").splitlines()
    else:
        # A fresh process puts Tk on its own main thread (including on macOS).
        p = subprocess.run([sys.executable, "-c", """import sys,json,tkinter as tk
from tkinter import filedialog
r=tk.Tk()
r.withdraw()
print(json.dumps(filedialog.askopenfilenames(title=sys.argv[1],filetypes=[('ZIP','*.zip')]) if sys.argv[2]=='source'
                 else [filedialog.askdirectory(title=sys.argv[1])]))""", title, mode], capture_output=True)
        if p.returncode:
            raise ValueError("The desktop picker requires Tk. You can also use --input, --destination or --open.")
        paths = json.loads(p.stdout)
    return [Path(p).resolve(strict=True) for p in paths if p]


def demo_zip(folder):
    path = folder/"Sample.zip"
    from PIL import ImageDraw, ImageFont
    records = []
    with zipfile.ZipFile(path, "w") as z:
        for n, (name, day) in enumerate([("palms","2025-08-24"), ("red","2025-08-22"), ("beach","2025-08-19"),
                                        ("dog","2024-05-04"), ("sand","2024-05-02"), ("red","2024-04-09")]):
            key = f"demo-{n}"
            thumb = folder/(name + ".jpg")
            if not thumb.exists():
                with media.Image.open(ROOT/"sample"/f"{name}.jpg") as source:
                    media.make_preview(media.ImageOps.exif_transpose(source), thumb)
            z.write(thumb, f"memories/{day}_{key}-main.jpg")
            if n == 0:
                with media.Image.open(thumb) as base:
                    overlay = media.Image.new("RGBA",base.size)
                w,h = overlay.size
                band = ImageDraw.Draw(overlay)
                band.rectangle((0,int(h*.66),w,int(h*.80)),fill=(0,0,0,148))
                band.text((w//2,int(h*.73)), "One last sunset", anchor="mm",fill="white",
                          font=ImageFont.load_default(size=max(14,int(h*.062))))
                data = io.BytesIO()
                overlay.save(data,"PNG")
                z.writestr(f"memories/{day}_{key}-overlay.png",data.getvalue())
            records.append({"Date": f"{day} 14:3{n}:17 UTC", "Media Type": "PHOTO", "Media ID": key})
        z.writestr("json/memories_history.json", json.dumps({"Saved Media": records}))
    return path


class Desktop:
    def __init__(self):
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.stage = "home"
        self.error = ""
        self.busy = False
        self.progress = {}
        self.plan = self.summary = self.root = self.catalog = self.check = None
        self.dest = None
        self.demo = False
        self.vectors = {}
        self.sources = []
        self.names = []
        self.gen = 0

    def update(self, title, now=0, total=0, detail=""):
        self.progress = dict(title=title, now=now, total=total, detail=detail)

    def begin(self, job):
        with self.lock:
            if self.busy:
                raise ValueError("A task is already running.")
            self.stop.clear()
            self.error = ""
            self.busy = True
            self.update("Getting ready")
            def run():
                try:
                    job()
                except InterruptedError:
                    self.error = "Stopped. The source export is unchanged."
                except ValueError as e:
                    self.error = str(e)[:500]
                except ImportError:
                    self.error = "AI search needs the bundled runtime and Microsoft Visual C++ x64 runtime. See START HERE."
                except OSError as e:
                    self.error = ("The destination ran out of space." if e.errno == 28 else
                                  "Could not read or write a file. Try a shorter local folder with write access.") + \
                                 " Source files are unchanged."
                except Exception as e:
                    self.error = "Task failed ("+type(e).__name__+"). Keep your original export and try again."
                finally:
                    with self.lock:
                        self.busy = False
            threading.Thread(target=run, daemon=True).start()

    def state(self):
        with self.lock:
            return dict(stage=self.stage, busy=self.busy, progress=self.progress, error=self.error, gen=self.gen,
                        models=search.installed(), ffmpeg=media.FFMPEG.is_file(), indexed=len(self.vectors),
                        demo=self.demo, dest=str(self.dest or ""), folder=str(self.root or ""),
                        canAdd=bool(self.sources) and all(p.suffix.lower()==".zip" for p in self.sources), names=self.names[:5], parts=len(self.names), summary=self.summary, check=self.check)

    def scan(self, paths):
        self.update("Reading export", detail="Checking file names and history…")
        paths = list(dict.fromkeys(paths))
        self.plan = archive.scan(paths, self.stop.is_set)
        self.sources = paths
        self.names = [p.name for p in paths]
        self.summary = {key:self.plan[key] for key in ("history","count","videos","pairs","size","matched","audit")}
        self.summary.update(orphans=len(self.plan["orphans"]), problems=self.plan["problems"][:10],
                            unmatched=len(self.plan["unresolved"]))
        self.stage = "plan"
        self.demo = False
        self.free()

    def free(self):
        if self.dest and self.stage == "plan":
            self.summary["free"] = shutil.disk_usage(self.dest).free

    def show(self, root, catalog=None, sample=False):
        data = catalog if catalog is not None else library.load(root)
        vectors = search.load_index(root)
        self.summary = library.overview(data)
        self.root, self.catalog, self.vectors, self.demo = root, data, vectors, sample
        self.stage = "gallery"
        self.check = self.plan = None
        self.sources = []
        self.gen += 1

    def create(self, burn=False):
        if self.stage != "plan" or not self.dest:
            raise ValueError("Choose a source and destination.")
        self.free()
        if self.summary["free"] < self.plan["size"] * 2 + 10_000_000:
            raise ValueError("Choose a drive with more space for originals and ready copies.")
        root = library.new_library(self.dest)
        self.root = root
        catalog = library.import_files(self.plan, root, burn, self.update, self.stop.is_set)
        self.show(root, catalog)

    def index(self):
        if not search.installed():
            raise ValueError("Search models missing. Use the full portable download or see README.md.")
        library.build_index(self.root, self.catalog, self.vectors, self.update, self.stop.is_set)
        self.gen += 1

    def demo_run(self):
        self.update("Opening the sample library")
        work = Path(tempfile.mkdtemp(dir=TEMP)).resolve()
        plan = archive.scan([demo_zip(work)])
        root = library.new_library(work)
        self.show(root, library.import_files(plan, root, False, self.update, self.stop.is_set), True)
        if not self.stop.is_set() and search.installed():
            self.index()

    def action(self, action, data):
        if action == "cancel":
            self.stop.set()
            return
        if action == "reset":
            self.stage, self.error, self.gen = "home", "", self.gen+1
            self.check = self.plan = self.catalog = self.root = self.summary = None
            self.demo, self.vectors, self.names = False, {}, []
            self.dest, self.sources = None, []
        elif action == "add" and self.stage == "plan" and self.sources:
            self.update("Choose files", detail="Select the other ZIP parts of this export.")
            more = dialog("source")
            if more:
                self.scan(self.sources + more)
        elif action == "demo":
            self.demo_run()
        elif action in ("source", "folder", "destination", "open"):
            self.update("Choose files" if action == "source" else "Choose a folder",
                        detail="Look for the file picker on your desktop.")
            paths = dialog(action)
            if not paths:
                return
            if action == "destination":
                self.dest = paths[0]
                self.free()
            elif action == "open":
                self.show(paths[0])
            else:
                self.scan(paths)
        elif action == "create":
            self.create(bool(data.get("burn")))
        elif action == "reveal" and self.root:
            if os.name == "nt":
                os.startfile(self.root)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(self.root)])
        elif self.stage == "gallery" and action == "verify":
            self.check = library.verify(self.root, self.catalog, self.update, self.stop.is_set)
            self.gen += 1
        elif self.stage == "gallery" and action == "index":
            self.index()
        else:
            raise ValueError("That action is unavailable.")

    def query(self, data):
        if self.stage != "gallery" or self.busy:
            raise ValueError("Library unavailable.")
        text = str(data.get("q","")).strip()[:160]
        group, year = data.get("group"), data.get("year")
        items = self.catalog["items"]
        failed = {a for a, _ in self.check["failed"]} if self.check else set()
        def fits(it):
            if year and not it["date"].startswith(year):
                return False
            return (group in ("", "All", None) or it["kind"] == group or
                    (group == "Duplicates" and it.get("duplicate")) or
                    (group == "Overlays" and it.get("layer")) or
                    (group == "Review" and (it["notes"] or it["id"] in failed)))
        results = [it for it in items if fits(it)]
        visual = bool(self.vectors and text and data.get("visual"))
        if visual:
            allowed = {it["id"]:it for it in results if it["id"] in self.vectors}
            ranked = search.rank(text, {k:self.vectors[k] for k in allowed})
            results = [allowed[k] for k in ranked]
        else:
            results = [it for it in results if text.casefold() in (it["name"]+" "+it["date"]).casefold()]
            results.sort(key=lambda it:it["date"], reverse=data.get("order") != "old")
        offset = max(0,int(data.get("offset",0)))
        return dict(visual=visual, count=len(results), items=[dict(it, failed=it["id"] in failed)
                                                             for it in results[offset:offset+48]])


app = Desktop()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, data, mime="application/json", code=200):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'none'; form-action 'none'; object-src 'none'; base-uri 'none'")
        super().end_headers()

    def route(self):
        origin = "http://" + self.server.authority
        if self.headers.get("Host") != self.server.authority or self.headers.get("Origin",origin) != origin:
            return None
        p = urlsplit(self.path).path
        return p[len(TOKEN)+2:] if p.startswith("/"+TOKEN+"/") else None

    def do_POST(self):
        action = self.route()
        if not action or self.headers.get("X-Keepsake") != "desktop":
            return self.send({}, code=403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 <= size <= 4096:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(size))
            if action == "query":
                return self.send(app.query(data))
            if action == "quit":
                if app.busy:
                    raise ValueError("Stop the current task before quitting.")
                self.send({})
                threading.Thread(target=self.server.shutdown).start()
                return
            if action == "cancel":
                app.stop.set()
            else:
                app.begin(lambda: app.action(action,data))
            return self.send({})
        except ValueError as e:
            self.send({"error":str(e)[:350]}, code=400)
        except Exception:
            self.send({"error":"This operation could not finish. Try reopening the library."}, code=400)

    def do_GET(self):
        name = self.route()
        try:
            if name is None:
                return self.send({},code=403)
            if name == "status":
                return self.send(app.state())
            if name in ("","app.js","review.js","style.css","mark.svg"):
                p = UI/(name or "index.html")
                return self.send(p.read_bytes(), {".js":"text/javascript",".css":"text/css",
                        ".html":"text/html; charset=utf-8",".svg":"image/svg+xml"}[p.suffix])
            if name in ("palms.jpg","dog.jpg","red.jpg","beach.jpg","sand.jpg"):
                return self.file(ROOT/"sample"/name)
            if name == "report" and app.root and app.stage == "gallery":
                path = app.root/"report.csv"
                if path.resolve() == path:
                    return self.file(path, True)
            m = re.fullmatch(r"media/([1-9][0-9]*)/(thumb|ready|original|layer|previewLayer)",name)
            if m and app.catalog:
                item = app.catalog["items"][int(m[1])-1]
                path = library.safe_path(app.root, item[m[2]])
                return self.file(path, urlsplit(self.path).query == "save")
        except (KeyError, IndexError, ValueError, OSError, TypeError):
            pass
        self.send({},code=404)

    def file(self, path, download=False):
        with path.open("rb") as f:
            size = os.fstat(f.fileno()).st_size
            start, end = 0, size-1
            part = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range",""))
            if part:
                start = int(part[1])
                end = min(end,int(part[2] or end))
                if end < start:
                    return self.send({}, code=416)
            self.send_response(206 if part else 200)
            if part:
                self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
            mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            if not mime.startswith(("image/","video/")):
                mime = "application/octet-stream"
            self.send_header("Content-Type",mime)
            self.send_header("Accept-Ranges","bytes")
            self.send_header("Content-Length",str(end-start+1))
            if download:
                self.send_header("Content-Disposition",'attachment; filename="'+path.name+'"')
            self.end_headers()
            f.seek(start)
            remaining = end-start+1
            try:
                while remaining > 0:
                    block = f.read(min(remaining,256*1024))
                    if not block:
                        break
                    self.wfile.write(block)
                    remaining -= len(block)
            except (ConnectionError, OSError):
                pass


def main():
    global TEMP
    args = argparse.ArgumentParser()
    args.add_argument("--no-browser",action="store_true")
    args.add_argument("--input",nargs="+",type=Path)
    args.add_argument("--destination",type=Path)
    args.add_argument("--open",type=Path)
    args.add_argument("--demo",action="store_true")
    opts = args.parse_args()
    with tempfile.TemporaryDirectory() as TEMP, ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        server.authority = f"127.0.0.1:{server.server_port}"
        url = f"http://{server.authority}/{TOKEN}/"
        if opts.destination:
            app.dest = opts.destination.resolve(strict=True)
        if opts.input:
            app.begin(lambda:app.scan([p.resolve(strict=True) for p in opts.input]))
        elif opts.open:
            app.begin(lambda:app.show(opts.open.resolve(strict=True)))
        elif opts.demo:
            app.begin(app.demo_run)
        print("Keepsake is running on this computer. Keep this window open.\n"
              "If no browser opened, use this private local address:\n"+url+
              "\nUse Quit in Keepsake to stop.", flush=True)
        if not opts.no_browser:
            if os.name == "nt":
                try:
                    os.startfile(url)
                except OSError:
                    print("Copy the address above into your browser.")
            else:
                webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            app.stop.set()
            while app.busy:
                time.sleep(.1)


if __name__ == "__main__":
    main()

"""Rebuild portable Windows bundle on any OS. All upstream files are hash pinned."""
from pathlib import Path
import base64
import argparse
import hashlib
import json
import shutil
import tempfile
import urllib.request
import zipfile

BASE = Path(__file__).resolve().parent
PINS = json.loads((BASE/"dependencies.json").read_text(encoding="utf-8"))
WIN = "Keepsake-0.2.0-Windows-x64.zip"
SRC = "Keepsake-0.2.0-Source.zip"
PROJECT = ["checker", "public", "src", "ui", "tests", "docs", "sample", "models/CLIP-LICENSE.txt", ".github",
           "dependencies.json", "requirements.txt", "README.md", "START-HERE.txt", "LICENSE", "THIRD-PARTY.md",
           ".gitignore", "package_app.py", "Start Keepsake.cmd", "Optional Video Support.cmd", "Run Tests.cmd"]


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(pin, cache):
    cache.mkdir(parents=True, exist_ok=True)
    dst = cache/pin["name"]
    if not dst.exists():
        print("Downloading",pin["name"],flush=True)
        part = dst.with_suffix(".part")
        with urllib.request.urlopen(pin["url"], timeout=150) as stream, part.open("wb") as f:
            shutil.copyfileobj(stream,f)
        if sha(part) != pin["sha256"]:
            raise RuntimeError(f"Hash mismatch for {pin['name']}")
        part.replace(dst)
    if sha(dst) != pin["sha256"]:
        raise RuntimeError("Check cached file "+pin["name"])
    return dst


def package(zname, out, root):
    out.mkdir(parents=True,exist_ok=True)
    path = out/zname
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for p in sorted(root.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                z.write(p, (Path("Keepsake")/p.relative_to(root)).as_posix())
    checksum = sha(path)
    (out/(zname+".sha256")).write_text(checksum+"  "+zname+"\n", encoding="utf-8")
    print(zname,checksum,flush=True)


def source(root):
    for name in PROJECT:
        original = BASE/name
        copy = root/name
        copy.parent.mkdir(exist_ok=True,parents=True)
        if original.is_dir():
            shutil.copytree(original,copy,ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(original,copy)


def checker(out):
    """Build the offline, network-disabled ZIP inventory with the shared calendar UI."""
    def load(name):
        return (BASE/name).read_text(encoding="utf-8")
    page = load("checker/page.html")
    replacements = {
        "LOGO":load("ui/mark.svg"),"STYLE":load("ui/style.css"),
        "PHOTO":base64.b64encode((BASE/"sample/palms.jpg").read_bytes()).decode("ascii"),
        "SCRIPT":"\n".join(load(name) for name in ["checker/zip.js","ui/review.js","checker/check.js"])
    }
    for key,value in replacements.items():
        page = page.replace("@@"+key+"@@",value)
    out.mkdir(parents=True,exist_ok=True)
    path = out/"Keepsake-Check.html"
    path.write_bytes(page.replace("\r\n","\n").encode("utf-8"))
    (out/(path.name+".sha256")).write_text(sha(path)+"  "+path.name+"\n",encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["source","windows","all","models","video","checker"])
    parser.add_argument("--cache",type=Path,default=BASE/".cache")
    parser.add_argument("--out",type=Path,default=BASE/"dist")
    opts=parser.parse_args()
    if opts.command in {"checker","all"}:
        checker(opts.out)
        if opts.command == "checker":
            return
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        if opts.command == "video":
            pin=next(p for p in PINS if p["kind"]=="video")
            with zipfile.ZipFile(fetch(pin,opts.cache)) as z:
                name=next(f for f in z.namelist() if f.startswith("imageio_ffmpeg/binaries/ffmpeg") and f.endswith(".exe"))
                tools=BASE/"tools"
                tools.mkdir(exist_ok=True)
                with z.open(name) as src, (tools/"ffmpeg.exe").open("xb") as dst:
                    shutil.copyfileobj(src,dst)
            print("Video rendering installed. Restart Keepsake.")
            return
        if opts.command=="models":
            path=BASE/"models"
            path.mkdir(exist_ok=True)
            for p in PINS:
                if p["kind"]=="model":
                    shutil.copyfile(fetch(p,opts.cache),path/p["name"])
            return
        source(root)
        if opts.command in {"source","all"}:
            package(SRC,opts.out,root)
        if opts.command in {"windows","all"}:
            for pin in PINS:
                if pin["kind"]=="video":
                    continue
                original=fetch(pin,opts.cache)
                if pin["kind"]=="model":
                    shutil.copyfile(original,root/"models"/original.name)
                else:
                    with zipfile.ZipFile(original) as z:
                        z.extractall(root/"runtime")
            (root/"runtime/python313._pth").write_text("python313.zip\n.\n../src\n",encoding="ascii")
            package(WIN,opts.out,root)


if __name__=="__main__":
    main()

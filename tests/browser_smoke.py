"""Exercise the shipping app in another process. Only OS pickers are bypassed."""
import argparse
from contextlib import contextmanager
import csv
import hashlib
import io
import json
import os
from pathlib import Path
from queue import Queue
import subprocess
import sys
import tempfile
import threading
import zipfile

from PIL import Image
from playwright.sync_api import expect, sync_playwright


def check(value, message):
    if not value:
        raise AssertionError(message)


def fixture(app, base):
    a, b = base/"mydata~12345.zip", base/"mydata~12345-3.zip"
    overlay = Image.new("RGBA", (48, 32))
    overlay.paste((0, 166, 255, 200), (1, 1, 14, 4))
    buf = io.BytesIO()
    overlay.save(buf, "PNG")
    rows = [{"Date":f"2024-01-0{i} 11:23:50 UTC", "Media Type":"Image",
             "Media Download Url":f"https://example.invalid/?sid={name}&token=private_fake_token"}
            for i, name in enumerate(["missing","broken","beach","repeat","dog"], 1)]
    with zipfile.ZipFile(a,"w") as z:
        z.write(app/"sample/dog.jpg","memories/2024-01-05_dog-main.jpg")
        z.writestr("json/memories_history.json",json.dumps({"Saved Media":rows}))
        z.writestr("memories/2024-01-02_broken-main.jpg",b"deliberately broken")
    with zipfile.ZipFile(b,"w") as z:
        z.write(app/"sample/beach.jpg","memories/2024-01-03_beach-main.jpg")
        z.write(app/"sample/beach.jpg","memories/2024-01-04_repeat-main.jpg")
        z.writestr("memories/2024-01-05_dog-overlay.png",buf.getvalue())
    return a, b


@contextmanager
def session(browser, python, app, *options):
    cmd = [str(python),"-B",str(app/"src/desktop.py"),"--no-browser",*map(str,options)]
    process = subprocess.Popen(cmd,stdout=subprocess.PIPE,encoding="utf-8",cwd=app)
    context = browser.new_context(accept_downloads=True, service_workers="block")
    try:
        ready = Queue()
        def read_url():
            for line in process.stdout:
                if line.startswith("http://127.0.0.1:"):
                    ready.put(line.strip())
                    return
            ready.put(None)
        threading.Thread(target=read_url,daemon=True).start()
        url = ready.get(timeout=45)
        check(url,"The app exited before serving its interface")
        errors = []
        def local_only(route):
            if route.request.url.startswith(url):
                route.continue_()
            else:
                errors.append("A page tried a request outside this local session")
                route.abort()
        context.route("**/*",local_only)
        page = context.new_page()
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.set_default_timeout(60000)
        page.goto(url)
        yield page
        click(page,"quit")
        expect(page.get_by_text("Keepsake is closed.")).to_be_visible()
        check(process.wait(timeout=15)==0,"Process did not exit cleanly")
        check(not errors,errors)
    finally:
        context.close()
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdout.close()


def click(page, name):
    page.locator('[data-do="'+name+'"]').first.click()


def exercise(browser, python, app, base):
    parts = fixture(app,base)
    def hashes():
        return [hashlib.sha256(p.read_bytes()).digest() for p in parts]
    before = hashes()
    with session(browser,python,app,"--input",*parts,"--destination",base) as page:
        expect(page.locator("main")).to_contain_text("4 of 5 history entries matched")
        expect(page.locator("main")).to_contain_text("ZIP part 2 may be missing.")
        expect(page.locator(".year-grid button")).to_have_count(1)
        expect(page.locator(".readout")).to_contain_text("5 listed, 4 media")
        click(page,"create")
        expect(page.locator(".tile")).to_have_count(4)
        root, = base.glob("Keepsake */")
        catalog = json.loads((root/"keepsake.json").read_bytes())
        dog = next(i for i in catalog["items"] if "_dog-" in i["name"])
        check(dog.get("baked"),"Missing overlay from part two")
        check((root/dog["original"]).read_bytes()==(app/"sample/dog.jpg").read_bytes(),
              "Original did not match the sample")
        click(page,"view")
        page.wait_for_function("document.querySelector('.viewer img')?.naturalWidth > 0")
        click(page,"original")
        expect(page.locator(".viewer img")).to_have_attribute("src",f'media/{dog["id"]}/original')
        click(page,"close")
        click(page,"report")
        page.locator("summary").click()
        text = page.locator("#diagnostic").input_value()
        check("review 2" in text and "duplicates 1" in text and all(s not in text for s in ("private_fake_token","dog-main",str(base))),
              "Unexpected diagnostic content")
        with page.expect_download() as download:
            page.locator('a[href="report"]').click()
        file = download.value
        check(file.suggested_filename=="report.csv","Wrong download")
        csv_text = file.path().read_text(encoding="utf-8-sig")
        check("private_fake_token" not in csv_text,"Private URL in report")
        report = list(csv.DictReader(io.StringIO(csv_text)))
        check(len([r for r in report if r["ID"]])==4,"Wrong number of media rows")
        check(sum("History record" in r["Review"] for r in report)==1,"Incorrect history warnings")
        check(any("ZIP part 2 may be missing." in r["Review"] for r in report),"Missing ZIP warning")
        click(page,"verify")
        expect(page.locator("main")).to_contain_text("8 files rechecked · 0 changed or missing.")
        click(page,"index")
        expect(page.locator("#mode")).to_be_visible()
        page.locator("#q").fill("golden retriever")
        expect(page.locator("#count")).to_have_text("Closest matches · 3")
        expect(page.locator(".tile img").first).to_have_attribute("alt",dog["name"])
    # This is always a test copy in the temporary destination.
    beach = next(i for i in catalog["items"] if "_beach-" in i["name"])
    (root/beach["ready"]).write_bytes(b"intentionally changed")
    with session(browser,python,app,"--open",root) as page:
        expect(page.locator("#mode")).to_be_visible()
        expect(page.locator(".tile")).to_have_count(4)
        click(page,"report")
        click(page,"verify")
        expect(page.locator("main")).to_contain_text("8 files rechecked · 1 changed or missing.")
        page.locator('[data-group="Overlays"]').click()
        expect(page.locator(".tile")).to_have_count(1)
        expect(page.locator(".tile img")).to_have_attribute("alt",dog["name"])
        page.locator('[data-group="Duplicates"]').click()
        expect(page.locator(".tile")).to_have_count(1)
        expect(page.locator(".tile img")).to_have_attribute("alt","2024-01-04_repeat-main.jpg")
        page.get_by_role("button",name="Review",exact=True).click()
        expect(page.locator(".tile")).to_have_count(3)
        expect(page.locator(".tile .tag",has_text="Changed")).to_have_count(1)
    check(before==hashes(),"Source ZIPs changed during the test")
    check((root/beach["original"]).read_bytes()==(app/"sample/beach.jpg").read_bytes(),
          "A change to Ready damaged an original")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--app",type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument("--python",type=Path,default=Path(sys.executable))
    opts = p.parse_args()
    expect.set_options(timeout=60000)
    with tempfile.TemporaryDirectory(prefix="Keepsake QA ") as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("KEEPSAKE_TEST_CHROMIUM"))
        try:
            exercise(browser,opts.python.absolute(),opts.app.resolve(),Path(tmp).resolve())
        finally:
            browser.close()
    print("PASS - import, preview, CSV, local AI search, restart, damage detection and browser request checks.")
    if os.environ.get("GITHUB_ACTIONS")=="true" and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as out:
            print("\n**Browser passed** · Two ZIPs, import, visual search, CSV, restart and damage detection."
                  " Native file pickers were bypassed.",file=out)


if __name__ == "__main__":
    main()

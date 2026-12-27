"""Exercise the self-contained HTML on a local file URL, including an interrupted export."""
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile

from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def run(page, folder):
    dates = ["2024-03-05", "2024-04-01", "2024-05-08"]
    history = [{"Date":d+" 18:22:07 UTC","Media Type":"Image","Download Link":"",
                "Media Download Url":"","Location":"not for the page"} for d in dates]
    a,b,c = [folder/name for name in ["mydata~314159.zip","mydata~314159-2.zip","mydata~314159-3.zip"]]
    with zipfile.ZipFile(a,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("json/memories_history.json",json.dumps({"Saved Media":history}))
        z.write(ROOT/"sample/beach.jpg","memories/2024-03-05_aa-main.jpg")
        z.write(ROOT/"sample/dog.jpg","chat_media/chat.jpg")
    with zipfile.ZipFile(b,"w") as z:
        with z.open("memories/2024-04-01_bb-main.jpg","w",force_zip64=True) as out:
            out.write((ROOT/"sample/beach.jpg").read_bytes())
    with zipfile.ZipFile(c,"w",zipfile.ZIP_DEFLATED) as z:
        sticker = Image.new("RGBA",(64,64))
        sticker.paste((246,81,19,255),(8,8,50,50))
        data = io.BytesIO()
        sticker.save(data,"WEBP",lossless=True)
        z.writestr("memories/2024-03-05_aa-overlay.png",data.getvalue())
        z.write(ROOT/"sample/palms.jpg","memories/2024-05-08_cc-main.jpg")
    page.goto((ROOT/"dist/Keepsake-Check.html").as_uri())
    page.locator("#demo").click()
    expect(page.locator(".year-grid .gap")).to_have_count(3)
    page.locator("#start").click()
    page.locator("#files").set_input_files([a,c])
    expect(page.locator("#result")).to_contain_text("ZIP part 2 may be missing.")
    expect(page.locator(".year-grid .gap")).to_have_count(1)
    expect(page.locator("#result")).to_contain_text("1 of 1 overlays paired")
    expect(page.locator("#result")).not_to_contain_text("not for the page")
    page.locator("#previewOne").click()
    expect(page.locator("#preview")).to_be_visible()
    pixel="c=>Array.from(c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data)"
    restored=page.locator("#preview").evaluate(pixel)
    page.locator("#flip").click()
    if restored[0]<230 or page.locator("#preview").evaluate(pixel)==restored:
        raise RuntimeError("The paired preview did not change")
    with page.expect_file_chooser() as chooser:
        page.locator("#add").click()
    chooser.value.set_files([b])
    expect(page.locator("#result")).to_contain_text("3 media files found")
    expect(page.locator(".year-grid .gap")).to_have_count(0)
    expect(page.locator("#result")).not_to_contain_text("may be missing")
    page.set_viewport_size({"width":375,"height":740})
    if page.evaluate("document.documentElement.scrollWidth>innerWidth"):
        raise RuntimeError("The report exceeds the mobile viewport")
    page.locator("#start").click()
    bad=folder/"damaged.zip"
    bad.write_bytes(b"missing ZIP footer")
    page.locator("#files").set_input_files([bad])
    expect(page.locator("#status")).to_contain_text("complete export ZIP")
    with zipfile.ZipFile(bad,"w") as z:
        z.writestr("json/memories_history.json",json.dumps({"Saved Media":history}))
    corrupt=bytearray(bad.read_bytes())
    corrupt[corrupt.index(b"Saved Media")]^=1
    bad.write_bytes(corrupt)
    page.locator("#files").set_input_files([])
    page.locator("#files").set_input_files([bad])
    expect(page.locator("#status")).to_contain_text("checksum")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("KEEPSAKE_TEST_CHROMIUM"))
        page=browser.new_page()
        errors=[]
        page.on("pageerror", lambda e:errors.append(str(e)))
        page.on("request",lambda r:errors.append("External request") if r.url.startswith(("http:", "https:")) else None)
        try:
            run(page,Path(tmp))
            if errors:
                raise RuntimeError(errors)
        finally:
            browser.close()
    print("PASS - offline page, missing part, WebP preview, ZIP64 member, mobile layout and damaged data.")

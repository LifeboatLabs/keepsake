"""Pure synthetic imports and an optional integration test on the CC0 sample."""
import datetime
import http.client
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from PIL import Image
import piexif
import archive
import desktop
import library
import media
import search


def image(overlay=False):
    out = io.BytesIO()
    im = Image.new("RGBA" if overlay else "RGB", (64, 96), (0,0,0,0) if overlay else "navy")
    if overlay:
        im.paste((250,40,0,255), (8,8,56,88))
    im.save(out, format="PNG" if overlay else "JPEG")
    return out.getvalue()


def date(n=0, typ="Image", **kwargs):
    return {"Date":f"2023-02-07 13:32:{n:02d} UTC", "Media Type":typ, **kwargs}


def no(*args):
    return False


class ArchiveFixture:
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.out = library.new_library(self.base)
        self.file = "2023-02-07_aaa-main.jpg"

    def pack(self, files, records=None, name="first.zip"):
        path = self.base/name
        with zipfile.ZipFile(path,"w",zipfile.ZIP_DEFLATED) as z:
            for fn, data in files.items():
                z.writestr(zipfile.ZipInfo("memories/"+fn,(2023,2,7,13,32,0)), data)
            if records is not None:
                z.writestr("json/memories_history.json", json.dumps({"Saved Media":records}))
        return path

    def recover(self, *paths, burn=False):
        self.plan = archive.scan(paths)
        return library.import_files(self.plan, self.out, burn, no, no)


class Case(ArchiveFixture, unittest.TestCase):
    def test_different_zip_overlay_and_exif(self):
        a = self.pack({self.file:image()},[date(8, **{"Media ID":"aaa"})])
        b = self.pack({"2023-02-07_aaa-overlay.png":image(True)},name="second.zip")
        before = [media.digest(p) for p in (a,b)]
        catalog = self.recover(a,b)
        item = catalog["items"][0]
        self.assertTrue(item["baked"])
        self.assertEqual(item["how"], "Media ID")
        self.assertEqual(item["notes"], [])
        self.assertEqual((self.out/item["original"]).read_bytes(),image())
        self.assertEqual((self.out/item["layer"]).read_bytes(),image(True))
        with Image.open(self.out/item["ready"]) as im:
            self.assertGreater(im.getpixel((32,48))[0],200)
        self.assertEqual(piexif.load(str(self.out/item["ready"]))["Exif"][36867],b"2023:02:07 13:32:08")
        self.assertEqual(library.load(self.out), catalog)
        self.assertEqual([media.digest(p) for p in (a,b)], before)
        self.assertEqual(library.verify(self.out,catalog,no,no)["checked"], 3)
        (self.out/item["ready"]).write_bytes(b"changed")
        self.assertEqual(library.verify(self.out,catalog,no,no)["failed"],[[1,"ready"]])

    def test_extract_folder_filename_privacy(self):
        directory = self.base/"extracted"
        directory.mkdir()
        (directory/self.file).write_bytes(image())
        record = date(11, **{"Download Link":"https://example.invalid/page?sid=aaa&secret=private",
                             "Location":"Private-GPS"})
        (directory/"memories_history.json").write_text(json.dumps({"Saved Media":[record]}))
        item = self.recover(directory)["items"][0]
        self.assertEqual(item["how"],"Media ID")
        self.assertEqual(piexif.load(str(self.out/item["ready"]))["Exif"][36867],b"2023:02:07 13:32:11")
        for f in ["keepsake.json","report.csv"]:
            self.assertNotIn("private",(self.out/f).read_text(encoding="utf-8").lower())

    def test_ambiguous_history(self):
        p = self.pack({self.file:image(),"2023-02-07_bbb-main.jpg":image()},[date(),date(1)])
        c = self.recover(p)
        self.assertEqual(len(c["unresolved"]),2)
        self.assertEqual(c["items"][1]["duplicate"],1)
        self.assertEqual([it["how"] for it in c["items"]],["Filename day"]*2)

    def test_unique_day(self):
        p = self.pack({self.file:image()},[date(19)])
        self.assertEqual(self.recover(p)["items"][0]["how"],"Unique day")

    def test_zip_time_resolution(self):
        p = self.pack({self.file:image()},[date(1),date(10)])
        c = self.recover(p)
        self.assertEqual(c["items"][0]["how"],"ZIP time")
        self.assertEqual(len(c["unresolved"]),1)

    def test_known_wrong_id_never_uses_day(self):
        p = self.pack({self.file:image()},[date(0,**{"Media ID":"not-aaa"})])
        self.assertEqual(self.recover(p)["items"][0]["how"],"Filename day")

    def test_malformed(self):
        p = self.pack({"../no.jpg":image(), "=1+2.jpg":b"not a jpeg", "two-overlay.png":image(True)})
        c = self.recover(p)
        self.assertEqual(len(c["items"]),2)
        self.assertTrue(c["items"][0]["notes"])
        self.assertTrue(any("unsafe" in msg for msg in c["problems"]))
        self.assertIn("'=1+2.jpg",(self.out/"report.csv").read_text(encoding="utf-8"))
        self.assertFalse((self.base/"no.jpg").exists())
        self.assertEqual(c["items"][1]["kind"],"Overlay")

    def test_no_media(self):
        with self.assertRaisesRegex(ValueError,"No photos"):
            archive.scan([self.pack({},[date()])])

    def test_bad_zip(self):
        p = self.base/"damaged.zip"
        p.write_bytes(b"bad data")
        with self.assertRaisesRegex(ValueError,"Cannot read"):
            archive.scan([p])

    def test_no_overwrite(self):
        self.assertNotEqual(library.new_library(self.base),self.out)

    def test_hostile_catalog(self):
        for s in ("../a.jpg","C:/Users/you.jpg","Ready/../secrets.jpg","Originals/t.html/hi.mp4"):
            with self.assertRaises(ValueError):
                library.safe_path(self.out,s)

    def test_stopped_import(self):
        p = self.pack({self.file:image()})
        c = library.import_files(archive.scan([p]),self.out,False,no,lambda:True)
        self.assertFalse(c["complete"])
        self.assertEqual(c,library.load(self.out))

    def test_bad_crc(self):
        p = self.pack({self.file:image()})
        data=bytearray(p.read_bytes())
        data[data.index(image())+50] ^= 1
        p.write_bytes(data)
        it = self.recover(p)["items"][0]
        self.assertNotIn("hash",it)
        self.assertTrue(any("failed" in note for note in it["notes"]))

    @unittest.skipUnless(media.FFMPEG.is_file(),"FFmpeg optional")
    def test_movie_with_layer(self):
        p=self.base/"test.mp4"
        subprocess.run([str(media.FFMPEG),"-loglevel","error","-f","lavfi","-i","color=c=blue:s=64x96:d=0.6",
                        "-f","lavfi","-i","sine=frequency=440:duration=0.6","-c:v","libx264","-c:a","aac",str(p)],check=True)
        z = self.pack({"2023-02-07_test-main.mp4":p.read_bytes(),"2023-02-07_test-overlay.png":image(True)},
                      [date(0,"Video")])
        it=self.recover(z,burn=True)["items"][0]
        self.assertTrue(it.get("baked"),it)
        self.assertTrue(it.get("thumb"))
        self.assertEqual(p.read_bytes(),(self.out/it["original"]).read_bytes())
        self.assertIn(b"soun",(self.out/it["ready"]).read_bytes())
        data=(self.out/it["ready"]).read_bytes()
        stamp=int(media.iso_date(it["date"]).timestamp())+2082844800
        self.assertEqual(struct.unpack_from(">I",data,data.index(b"mvhd")+8)[0],stamp)

    def test_movie_header(self):
        p=self.base/"movie.mp4"
        p.write_bytes(struct.pack(">I4sI4s",28,b"moov",20,b"mvhd")+bytes(12))
        media.patch_mp4(p,media.iso_date("2023-02-07 11:32:33"))
        self.assertTrue(any(p.read_bytes()[20:]))

    def test_local_guard(self):
        h=desktop.ThreadingHTTPServer(("127.0.0.1",0),desktop.Handler)
        h.authority="127.0.0.1:"+str(h.server_port)
        threading.Thread(target=h.serve_forever,daemon=True).start()
        self.addCleanup(h.server_close)
        self.addCleanup(h.shutdown)
        for path,head,code in (("/status",{},403),("/"+desktop.TOKEN+"/status",{"Host":"other.example"},403),
                               ("/"+desktop.TOKEN+"/status",{"Origin":"https://example.org"},403),
                               ("/"+desktop.TOKEN+"/status",{},200)):
            con=http.client.HTTPConnection("127.0.0.1",h.server_port)
            con.request("GET",path,headers=head)
            resp=con.getresponse()
            self.assertEqual(resp.status,code)
            resp.read()
            con.close()

    @unittest.skipUnless(search.installed(),"Install model files to test local ranking")
    def test_real_ai(self):
        self.addCleanup(setattr,desktop,"TEMP",desktop.TEMP)
        desktop.TEMP=str(self.base)
        app=desktop.Desktop()
        app.demo_run()
        self.assertEqual(len(app.vectors),6)
        for q,expected in [("dog on a beach",5),("sunset with palm trees",1),("blue ocean",3)]:
            self.assertEqual(app.query({"q":q,"visual":True})["items"][0]["id"],expected)
        self.assertIn(app.query({"q":"red car","visual":True})["items"][0]["id"],[2,6])
        self.assertEqual(len(search.load_index(app.root)),6)


if __name__ == "__main__":
    unittest.main()

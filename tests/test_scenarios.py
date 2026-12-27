"""End-to-end checks on generated, disposable data. Never takes a user path."""
import json
import socket
import struct
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

from test_keepsake import ArchiveFixture, date, image, no
import archive
import desktop
import library
import media
import search


class Scenarios(ArchiveFixture, unittest.TestCase):
    def test_multiyear_history_and_privacy(self):
        # The history is out of order. An offset moves one item across New Year.
        source = self.base/"Export café 01.zip"
        history = [
            {"Date":"2025-01-01T00:30:12+01:00", "Media Type":"PHOTO",
             "Media Download Url":"https://example.invalid/?mid=alpha&token=DO_NOT_SAVE"},
            date(20, **{"Media ID":"missing"}),
            date(12, **{"Download Link":"https://example.invalid/?sid=beta", "Location":"DO_NOT_SAVE"}),
        ]
        with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("json/memories_history.json",
                       json.dumps({"Saved Media":history}).encode("utf-8-sig"))
            z.writestr("memories/2023-02-07_beta-main.jpg", image())
            z.writestr("chat_media/private.jpg", image())
            z.writestr("__MACOSX/memories/._ignore.jpg", image())
        photos = self.pack({"2024-12-31_alpha-main.jpg":image()}, name="02.zip")
        stickers = self.pack({"2024-12-31_alpha-overlay.png":image(True)}, name="03.zip")
        with patch.object(socket.socket, "connect", side_effect=AssertionError("External access")) as conn:
            c = self.recover(stickers, source, photos)
            conn.assert_not_called()
        self.assertEqual((c["history"],c["matched"],len(c["unresolved"])), (3,2,1))
        self.assertEqual([it["date"] for it in c["items"]], ["2023-02-07 13:32:12","2024-12-31 23:30:12"])
        self.assertTrue(c["items"][1]["baked"])
        self.assertEqual(c["items"][1]["duplicate"], 1)
        self.assertEqual(library.verify(self.out, c, no, no), {"checked":5,"cancelled":False,"failed":[]})
        for f in ("keepsake.json", "report.csv"):
            output = (self.out/f).read_text(encoding="utf-8")
            self.assertNotIn("DO_NOT_SAVE",output)
            self.assertNotIn("example.invalid",output)

    def test_large_scan_out_of_order(self):
        # Exercise matching at scale without writing thousands of unneeded derivatives.
        count = 10000
        pixel = image()
        src = self.pack({f"2023-02-07_item-{i}-main.jpg":pixel for i in range(count)},
                        [date(i%60, **{"Media ID":f"item-{i}"}) for i in reversed(range(count))])
        plan = archive.scan([src])
        self.assertEqual((plan["matched"], plan["count"], plan["unresolved"]), (count,count,[]))
        for i, (_, _, when, how) in enumerate(plan["jobs"]):
            self.assertEqual((when, how), (f"2023-02-07 13:32:{i%60:02d}", "Media ID"))

    def test_zip64_member(self):
        source = self.base/"large format.zip"
        with zipfile.ZipFile(source,"w",allowZip64=True) as z:
            with z.open("memories/"+self.file, "w", force_zip64=True) as f:
                f.write(image())
        c = self.recover(source)
        self.assertEqual((self.out/c["items"][0]["original"]).read_bytes(), image())

    def test_low_space_stops_before_writing(self):
        app = desktop.Desktop()
        app.scan([self.pack({self.file:image()})])
        app.dest = self.base
        before = set(self.base.iterdir())
        with patch.object(desktop.shutil, "disk_usage",return_value=SimpleNamespace(free=1)):
            with self.assertRaisesRegex(ValueError, "space"):
                app.create()
        self.assertEqual(set(self.base.iterdir()),before)

    def test_video_without_renderer_preserves_both_parts(self):
        # Small structural fixture for the MP4 time-header path, no codec required.
        movie = struct.pack(">I4sI4s",28,b"moov",20,b"mvhd")+bytes(12)
        archive_zip = self.pack({"2023-02-07_v-main.mp4":movie, "2023-02-07_v-overlay.png":image(True)},
                                [date(10,"Video", **{"Media ID":"v"})])
        with patch.object(media, "FFMPEG", self.base/"absent"):
            item = self.recover(archive_zip,burn=True)["items"][0]
        self.assertIn("Video overlay saved separately",item["notes"])
        self.assertFalse(item.get("baked"))
        self.assertEqual((self.out/item["original"]).read_bytes(),movie)
        self.assertEqual((self.out/item["layer"]).read_bytes(),image(True))
        self.assertNotEqual((self.out/item["ready"]).read_bytes(),movie)

    def test_missing_and_changed_bytes_after_reopen(self):
        item = self.recover(self.pack({self.file:image(),"2023-02-07_aaa-overlay.png":image(True)}))["items"][0]
        (self.out/item["layer"]).unlink()
        (self.out/item["ready"]).write_bytes(b"truncated")
        app = desktop.Desktop()
        app.show(self.out)
        app.action("verify",{})
        self.assertEqual(app.check["failed"],[[1,"layer"],[1,"ready"]])
        self.assertTrue(app.query({"group":"Review"})["items"][0]["failed"])
        self.assertEqual((self.out/item["original"]).read_bytes(),image())

    @unittest.skipUnless(search.installed(),"Install model files for resumable AI search")
    def test_resume_index_after_partial_record(self):
        c = self.recover(self.pack({self.file:image(), "second.jpg":image()}))
        vectors = {}
        library.build_index(self.out,c,vectors,no,lambda:bool(vectors))
        self.assertEqual(set(vectors),{1})
        with search.index_path(self.out).open("ab") as stream:
            stream.write(b"incomplete")
        app = desktop.Desktop()
        app.show(self.out)
        self.assertEqual(set(app.vectors),{1})
        app.index()
        self.assertEqual(set(search.load_index(self.out)),{1,2})
        self.assertEqual(search.index_path(self.out).stat().st_size,2*2052)

    def test_parts_months_add_and_reopen(self):
        first=self.pack({self.file:image()},[
            date(7,**{"Media ID":"aaa"}),
            {"Date":"2022-06-17 12:00:10 UTC","Media Type":"Image","Media ID":"june"}],
            name="mydata~55555555.zip")
        third=self.pack({"2023-02-07_aaa-overlay.png":image(True)},name="mydata~55555555-3.zip")
        second=self.pack({"2022-06-17_june-main.jpg":image()},name="mydata~55555555-2.zip")
        app=desktop.Desktop()
        app.scan([third,first])
        audit=app.summary["audit"]
        self.assertEqual(audit["months"][0]["month"],"2022-06")
        self.assertEqual(audit["months"][0]["unmatched"],1)
        self.assertIn("ZIP part 2 may be missing.",audit["warnings"][0])
        with patch.object(desktop,"dialog",return_value=[second,third]):
            app.action("add",{})
        self.assertEqual(app.summary["audit"]["warnings"],[])
        self.assertEqual(app.summary["count"],2)
        self.assertEqual(len(app.sources),3)
        app.dest=self.base
        app.create()
        self.assertEqual(library.load(app.root)["audit"]["direct"],2)
        self.assertEqual(app.query({"group":"Overlays"})["count"],1)

    def test_mixed_and_repeated_downloads(self):
        import audit
        warnings=audit.part_numbers(["mydata~123-2.zip","mydata~123-2 (1).zip","mydata~2345.zip"])
        self.assertIn("ZIP part 1 may be missing.",warnings[0])
        self.assertTrue(any("different requests" in w for w in warnings))
        self.assertTrue(any("twice" in w for w in warnings))
        self.assertFalse(audit.part_numbers(["summer-3.zip","never.zip"]))

    def test_realistic_empty_links(self):
        stamp="2023-02-07_18304522-0000-0000-bbdd-778811000810"
        history=[date(1,**{"Location":"Latitude, Longitude: 0.0, 0.0","Download Link":"","Media Download Url":""})]
        row=self.recover(self.pack({stamp+"-main.jpg":image()},history))["items"][0]
        self.assertEqual(row["how"],"ZIP time")
        self.assertEqual(row["date"],"2023-02-07 13:32:01")

    @unittest.skipUnless(media.FFMPEG.is_file(),"FFmpeg optional")
    def test_rotated_video_webp_in_png_and_opaque_fallback(self):
        from PIL import Image
        import io,subprocess
        ff=[str(media.FFMPEG),"-nostdin","-loglevel","error"]
        movie=self.base/"landscape.mp4"
        portrait=self.base/"portrait.mp4"
        subprocess.run(ff+["-f","lavfi","-i","color=c=blue:s=96x64:d=0.3","-c:v","libx264",str(movie)],check=True)
        subprocess.run(ff+["-display_rotation:v:0","90","-i",str(movie),"-c","copy",str(portrait)],check=True)
        layer=io.BytesIO()
        with Image.open(io.BytesIO(image(True))) as im:
            im.save(layer,"WEBP",lossless=True)
        pack=self.pack({"2023-02-07_a-main.mp4":portrait.read_bytes(),"2023-02-07_a-overlay.png":layer.getvalue(),
                        "2023-02-07_b-main.mp4":portrait.read_bytes(),"2023-02-07_b-overlay.png":image()},
                       [date(1,"Video",**{"Media ID":"a"}),date(9,"Video",**{"Media ID":"b"})])
        a,b=self.recover(pack,burn=True)["items"]
        self.assertTrue(a.get("baked"),a)
        frame=subprocess.check_output(ff+["-i",str(self.out/a["ready"]),"-frames:v","1","-f","image2pipe","-c:v","png","-"])
        with Image.open(io.BytesIO(frame)) as im:
            self.assertEqual(im.size,(64,96))
            self.assertGreater(im.getpixel((32,48))[0],190)
            self.assertGreater(im.getpixel((2,2))[2],180)
        self.assertFalse(b.get("baked"))
        self.assertIn("Video overlay saved separately",b["notes"])
        self.assertEqual((self.out/b["original"]).read_bytes(),portrait.read_bytes())

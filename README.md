# Keepsake

**Search your Snapchat Memories on your own computer.** A free, independent, open-source Windows desktop utility. No account, hosted gallery, API key or remote inference. The first beta is intended for careful testing on copies.

## Try it without Snapchat

Double-click **Run Tests.cmd** in the extracted Windows portable build. It creates disposable examples and prints a pass or fail result. The full automated check also runs on Windows and Apple silicon Macs through GitHub Actions. The [test guide](docs/TESTING.md) describes the simulated data, what each job checks and how to read failures. The Mac job tests the Python source. The downloadable desktop bundle targets Windows x64.

## Start on Windows 10 or 11, x64

1. Download the portable Windows ZIP from Releases and use **Extract All**. The source archive contains the code and build instructions.
2. Open **Start Keepsake.cmd** in the extracted folder. The launcher starts a local process and opens your browser. Keep the console open.
3. Select **Try sample library** and search for *dog on the beach*, *red car* and *sunset with palm trees*. The sample uses CC0 photos, a deliberate duplicate and synthetic dates. It is removed on normal exit.
4. For a real export, follow [Snapchat’s My Data instructions](https://help.snapchat.com/hc/en-gb/articles/7012305371156-How-do-I-download-my-data-from-Snapchat). Request Memories only, with JSON if offered. Start with a short date range. Download every ZIP part. For a link-only export, obtain the actual photos and videos through Snapchat first. Keepsake never follows account links.
5. Choose all ZIP parts together, or an extracted folder that only contains this export. Mixing multiple exports or ZIPs with extracted copies may duplicate items. Check the counts and choose a destination, preferably outside any cloud-synced folder. Keep paths short on Windows.
6. Choose **Create library**. Files are streamed into a new folder. Budget at least twice the uncompressed media size plus previews and video processing space. Read Review and Report before using the result. Originals, downloaded ZIPs and independent backups should be kept.
7. **Enable visual search** creates a local index. Indexing is optional and can be resumed. For a name or date search, switch Visual to File name. **Quit** stops the service. **Open saved library** reopens a finished library.

## What you get

| Folder or file | Contents |
| --- | --- |
| Originals | Byte-preserved media copies organised by year and month. Unknown dates go to Undated. |
| Overlays | Matched and unpaired overlay originals. |
| Ready | Copies for importing into photo apps, with recovered timestamps where supported. |
| report.csv | Private inventory, match method, fingerprints, duplicates and items requiring review. |
| keepsake.json | Local library catalogue. Keep it alongside these folders. |
| .keepsake | Local preview images and optional CLIP search vectors. |

Use **Report → Recheck files** to compare the saved originals, overlays and ready copies against their recorded SHA-256 hashes. This can catch accidental changes since import. It does not establish that Snapchat included every memory, that all video frames decode, or that an inferred date is correct. The catalogue is local and editable. Keep a separate backup.

## Matching and limits

- Supports independent ZIP parts and ordinary directories, including common `memories/YYYY-MM-DD_id-main.jpg` and `-overlay.png` names. Only import your own trusted export. The folder picker reads media in subfolders and ZIPs. Use a dedicated folder.
- Reads `memories_history.json` and its Saved Media records. Direct media IDs take priority, including supported identifiers found locally in URL parameters. Archive URL values and GPS fields from the history are excluded from the catalogue. Original files can still contain location metadata.
- For records without IDs, a unique type and two-second ZIP clock match on the filename day is an estimate. An unambiguous remaining same-day, same-type pair is a weaker estimate. Offsets, overlapping exports, missing records, colliding times and loose filenames can cause mismatches. Ambiguous groups stay unresolved. Estimates are labelled in the report. A date-only filename never invents a time of day.
- Uses UTC. Writes JPEG EXIF when supported and updates standard MP4/MOV time headers in separate ready copies. Existing format-specific metadata can take precedence in other apps. Some pictures retain a filename date only. Overlaid stills are re-encoded as JPEG. With a multi-picture JPEG, the overlaid Ready copy shows the first frame only. The full original stays intact and the item is flagged in Review. Check orientation and framing before sharing.
- Original bytes are retained even when previews are unsupported. Some formats, including HEIC, may need a separate viewer. The app keeps exact duplicates since their captions may differ. Unsupported extensions and unrelated files are skipped. Unsupported or damaged files cannot always be recovered. No deleted content or account recovery.
- Optional video setup enables MP4/MOV thumbnails and, if selected before import, overlay rendering into H.264/AAC copies. The video renderer can change quality, colour and metadata. Without it, supported videos can play with a separate overlay in the viewer. An exported video alone omits that overlay. Test the result with sound.
- AI search uses local CLIP embeddings of thumbnails. It ranks up to 60 closest previews per search, even for unrelated queries. English scene descriptions work best. It does not scan audio, read full videos or identify people. Indexing many files can take hours.
- This beta caps each file at 16 GiB, JSON at 128 MiB and archive scans at 400,000 entries. Avoid split-volume ZIP formats, encrypted files and ZIPs inside ZIPs. Use shorter date ranges if needed. Interrupted imports require a new import. Stop safely finalises a partial report when storage permits. AI indexing is resumable.

## Privacy and trust

The app binds to a random port on 127.0.0.1 with a per-run private address. Only the desktop file picker and explicit command-line options select input paths. The bundled interface has no external scripts, fonts, analytics or network calls outside that address. Model inference runs locally with runtime telemetry disabled. Keep your private local address private and choose Quit when done. Browser history, extensions, synchronisation clients and shared computer accounts are outside the app’s control. Output folders are ordinary unencrypted files. Use a private user account and a trusted browser profile.

The optional Windows video setup is a separate, explicit download from PyPI with SHA-256 verification. Building from source fetches pinned dependencies. You can disconnect from the internet during import, search and verification. The beta is unsigned. Do not disable security controls to run it.

## For developers

Use 64-bit CPython 3.12 or 3.13. The portable Windows build includes the interpreter. For a source checkout in PowerShell, run

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe package_app.py models
.\.venv\Scripts\python.exe src\desktop.py --demo
```

For development on Linux or macOS use the equivalent virtual environment commands and install Tk for desktop picking. The pinned Mac AI runtime needs Apple silicon and macOS 14 or newer. With a configured environment, run

```shell
python src/desktop.py --input part1.zip part2.zip --destination ./existing-output-folder
python src/desktop.py --open "./existing-output-folder/Keepsake YYYY-MM-DD HHMMSS"
python tests/selftest.py
python package_app.py all
```

The build command runs with the standard library alone, downloads the hash-pinned Windows runtime, wheels and models, and creates source and portable ZIPs with checksum files in `dist/`. The optional `python package_app.py video` step is for Windows only. Other platforms use an installed FFmpeg with libx264 support if available. To run against an existing offline cache, supply `--cache PATH` after the packaging command.

The Windows job builds the portable download and tests it with and without video rendering. The macOS job runs on Apple silicon with the renderer. Each job drives the app in Chromium, restarts it and checks for a deliberately changed file. Review [the test plan](docs/TESTING.md) before a public release. Review [component licences](THIRD-PARTY.md) for redistributable packages.

## Contributing

Synthetic reproduction cases are welcome. Please never attach exports, account information, GPS, personal images, raw history or reports. Use the counts-only text in the Report window and describe how to reproduce the issue with fake data. If reporting a security concern, use private vulnerability reporting when available.

Keepsake code is MIT licensed. This project is independent and unaffiliated with Snap Inc. Snapchat and Memories are referenced only to identify the supported export format.

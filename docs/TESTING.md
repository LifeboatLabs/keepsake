# Test Keepsake without Snapchat

No Snapchat account, real Memories, user credentials or developer secrets are required. Test fixtures are generated from scratch in temporary directories, using five CC0 images for content search. Do not submit a real export, report, link, local address or photo to CI or an issue.

## GitHub Actions

Commit the **contents** of the source folder to the repository root, including the hidden .github directory. Open **Actions → Keepsake checks** and choose the run for the new commit. On the default branch, **Run workflow** can also start a check on demand. GitHub-hosted runners use the repository’s Actions allowance. See [runner details](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).

| Job | What it runs |
| --- | --- |
| Windows x64 portable | Builds the ZIP, extracts it under a path with spaces and runs the actual Windows test launcher. First pass permits only the missing optional video renderer. Installs the renderer in the test copy, repeats with zero skips and drives the embedded portable app in Chromium. |
| macOS Apple silicon | Uses Python 3.13 on macOS 15 with native arm64 packages. Exercises the source app with the real local models, video rendering and Chromium. |

Check both jobs for the same commit. Same-repository branches run on push. Forks run on pull requests. New commits cancel superseded checks. If a job fails, open the first failed step. A dependency download failure still leaves that platform unverified. A green Windows build alone says nothing about the Mac job.

The Windows job saves a short-lived **Keepsake-build** artifact on the default branch after its checks pass. It contains source and portable downloads plus checksums, with no user data or test outputs. Both test jobs have read-only repository permission. Normal pushes never publish a release. A maintainer can run the workflow on main and explicitly select the public beta option. Only then, after both jobs pass, a separate release job can publish the tagged prerelease and checksums.

## Local checks

* **Portable Windows** — Extract the entire package. Open **Run Tests.cmd** and look for PASS or FAIL. The first pass allows the optional FFmpeg check to skip. The AI checks are required. The console stays open for the result. Use `Run Tests.cmd --ci` for unattended execution.
* **Source** — Install the requirements in README.md and run `python tests/selftest.py`. Add `--strict` to fail on any skipped test. Load the pinned models with `python package_app.py models` and provide FFmpeg with libx264 to run the full suite. The suite itself works offline.
* **Browser** — In the development environment, run `python -m pip install playwright==1.62.0`, then `python -m playwright install chromium`, then `python tests/browser_smoke.py`. The browser test requires the AI models. The test driver may also use `--app` and `--python` to start a different extracted build. Keep these paths pointed at trusted code.

To test the standalone file in the same development environment, run `python package_app.py checker` and `python tests/checker_smoke.py`. After changing the checker, its shared calendar or its CSS, copy the built HTML to public/Keepsake-Check.html and commit both the source and the output. CI verifies they agree.

## What the tests exercise

The suite checks timestamps and UTC conversion, video with audio, overlays across ZIP parts, duplicate content, damaged data, a forced ZIP64 member, filename safety, low disk space, interrupted work, a 10,000-record shuffled history, saved-file integrity and real offline image search. The large scan uses small synthetic files and checks matching, not multi-gigabyte transfer performance.

The browser test starts the real app with two generated exports, an unmatched history row, two pictures, an exact duplicate, a caption in a different ZIP and one corrupt file. It checks the gallery, switches between an original and its Ready copy, downloads the private CSV, checks the diagnostic, indexes the pictures and searches for a golden retriever. It quits, changes one disposable Ready copy, restarts the app and verifies the Duplicates and Review filters, the reported change and the integrity of the original and input archives. Page requests outside the local session are blocked and fail the test. This is a browser check, not a whole-machine network audit.

## What still needs a volunteer

The tests pass file paths directly to the app and bypass system pickers. They cannot prove compatibility with every Snapchat export or test a signed Mac installer. Ask a volunteer who already has Snapchat to try a short export **on their own computer** before a broad release. Ask only for the app version, operating system, export type, aggregate counts and a description of what went wrong. Never ask for access to their account or their archive.

## Before releasing to other people

1. Use a clean Windows x64 computer, a short path and a folder with spaces. Extract the whole package. Run the tests. Check the default browser opens and file and folder pickers work. Repeat with the network disconnected.
2. Try the built-in sample. Search for red car and dog on a beach. Six photos, one duplicate and 13 verified files are expected.
3. Select all ZIP parts from a short official Memories export. Include pictures, a video with audio, and an overlay. Never share private data for this test. Confirm the year, month, time, orientation, stickers, image count, video duration, sound and original file sizes against the source.
4. Compare the output to Snapchat and the history. Inspect every uncertain pair and match method. Record only aggregate counts and synthetic examples. Check that report.csv is private and the optional counts-only bug text contains no identifying information.
5. Quit and reopen the library. Recheck files, then move one Ready file in a disposable test library and verify it gets flagged. Put it back. Try stopping an import and starting a fresh one. Try stopping and resuming visual indexing.
6. Install the optional video support in a second test and try a captioned portrait video. Confirm both the separate overlay and original remain. Check the result with sound.
7. Before recommending large archives, test multi-gigabyte ZIP64 files, a nearly full destination, and a long import. Confirm adequate free space and responsive status updates. Keep a second backup on another drive.
8. If any check fails, fix the issue, repeat the case on synthetic media, add a regression test and mark any remaining limitations clearly.

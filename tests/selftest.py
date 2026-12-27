"""Run unattended checks with no export, account, internet or personal media."""
import argparse
import os
from pathlib import Path
import platform
import sys
import unittest

HERE = Path(__file__).resolve().parent
# The embedded Windows interpreter has isolated search paths.
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent/"src"))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--strict", action="store_true", help="Fail if any check is skipped.")
    p.add_argument("--portable", action="store_true", help="Require AI. Only FFmpeg may be absent.")
    args = p.parse_args()
    print("Keepsake self-test on",platform.system(),platform.machine(),flush=True)
    print("Using temporary test files and public sample photos only.",flush=True)
    tests = unittest.defaultTestLoader.discover(str(HERE), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    acceptable = result.wasSuccessful() and result.testsRun > len(result.skipped)
    if args.strict:
        acceptable &= not result.skipped
    elif args.portable:
        acceptable &= all(reason == "FFmpeg optional" for _,reason in result.skipped)
    total = result.testsRun
    verdict = "PASS" if acceptable else "FAIL"
    print(f"\n{verdict}  |  {total} checks, {len(result.skipped)} skipped, "
          f"{len(result.failures)} failures, {len(result.errors)} errors.",flush=True)
    for _,reason in result.skipped:
        print("Skipped:",reason)
    if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a",encoding="utf-8") as out:
            print(f"### {platform.system()} {platform.machine()} · {verdict}",file=out)
            print(f"\n{total} checks · {len(result.skipped)} skipped · "
                  f"{len(result.failures)} failures · {len(result.errors)} errors\n",file=out)
            print("Uses simulated exports and CC0 photographs. No Snapchat account or private data.",file=out)
    return 0 if acceptable else 1


if __name__ == "__main__":
    sys.exit(main())

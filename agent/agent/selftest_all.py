"""Run every agent self-test (the code checks of each agent) and print one line per test. No model calls ($0).

  docker compose run --rm --entrypoint python agent -m agent.selftest_all            all of them
  docker compose run --rm --entrypoint python agent -m agent.selftest_all news topics  only these

Each self-test runs in its own process (as if run alone), so one cannot change what another sees. The result is the
self-test's own "n/m passed" line, or its exit code when it prints none. Exit code 1 if any test failed.
selftest_resolver is left out: it is a rolled-back demo that prints, not a pass/fail test.
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys
import time

SKIP = {"selftest_all", "selftest_resolver"}
SCORE = re.compile(r"(\d+)\s*/\s*(\d+)\s+passed")


def main(argv: list[str]) -> int:
    here = pathlib.Path(__file__).parent
    names = sorted(p.stem for p in here.glob("selftest_*.py") if p.stem not in SKIP)
    if argv:
        names = [n for n in names if n.removeprefix("selftest_") in argv]
    failed = 0
    t_all = time.monotonic()
    for n in names:
        t = time.monotonic()
        r = subprocess.run([sys.executable, "-m", f"agent.{n}"], capture_output=True, text=True, timeout=900)
        out = (r.stdout or "") + (r.stderr or "")
        m = SCORE.findall(out)
        fails = [ln.strip() for ln in out.splitlines() if ln.startswith("FAIL")]
        if m:
            got, total = map(int, m[-1])
            ok = got == total and r.returncode == 0
            verdict = f"{got}/{total} passed"
        else:
            ok = r.returncode == 0
            verdict = "ran ok" if ok else f"exit code {r.returncode}"
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {n.removeprefix('selftest_'):12} {verdict:16} {time.monotonic() - t:5.0f}s")
        for line in (fails or ([out.strip().splitlines()[-1]] if not ok and out.strip() else []))[:5]:
            print(f"        {line[:160]}")
    print(f"\n{len(names) - failed}/{len(names)} self-tests passed in {time.monotonic() - t_all:.0f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

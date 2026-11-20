#!/usr/bin/env python3
"""Same seed, same output: generate one combination several times and require identical results.

    python3 tools/determinism_check.py --seed 11                 # c20 plus two drawn combos, 5 runs each
    python3 tools/determinism_check.py --seed 7 --combos c20,c03 --runs 8
    python3 tools/determinism_check.py --seed 7 --sample 0       # c20 only

Each run is a real Generate.py subprocess (golden.py's harness, same --ap-core and
--ap-pylibs options) with its own PYTHONHASHSEED, so output that follows
str or set hash order fails here as well as output that follows object
addresses. Every golden.py artefact must match across runs: patch members,
slot data, placements, multidata precollected items (in order), spheres, hint
data, item pool and the spoiler up to its Playthrough.

Two spoiler parts are written by the core from its own playthrough search and
are not compared as text: the Playthrough itself (golden.py's SOFT note), and
the ORDER of "Starting Items" - create_playthrough removes and re-pushes every
progression starting item while it culls spheres, so the list comes out
reordered by that cull. The starting items themselves are compared, sorted.
The multidata precollected list, which the server sends, is built before
create_playthrough and is compared in order.

--seed is both the AP seed and the draw of the extra combos, so a failure is
replayed by its seed. c20 is always included: minimal accessibility with
starting_races 5, where pre_fill starts dozens of progression items in the
inventory.
"""

from __future__ import annotations

import argparse
import os
import random
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import golden  # noqa: E402

ALWAYS = ["c20"]


def fingerprint(artefacts: dict) -> dict[str, str]:
    out = {}
    for name, artefact in artefacts.items():
        if name in golden.SOFT:
            continue
        if name == "spoiler":
            text = golden.unart(artefact).decode("utf-8")
            out[name] = golden.art(golden.spoiler_with_sorted_starting_items(text))["sha256"]
            continue
        out[name] = artefact["sha256"]
    return out


def chosen_combos(args) -> list[dict]:
    by_id = {combo["id"]: combo for combo in golden.combos(golden.MATRIX)}
    if args.combos:
        names = args.combos.split(",")
    else:
        others = sorted(set(by_id) - set(ALWAYS))
        names = ALWAYS + sorted(random.Random(args.seed).sample(others, min(args.sample, len(others))))
    unknown = [name for name in names if name not in by_id]
    if unknown:
        raise SystemExit(f"unknown combo id(s) {unknown}; see `golden.py matrix`")
    return [by_id[name] for name in names]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--seed", type=int, required=True, help="AP seed, and the draw of the extra combos")
    parser.add_argument("--runs", type=int, default=5, help="generations per combo (default 5)")
    parser.add_argument("--sample", type=int, default=2, help="combos drawn from golden.py's matrix besides c20")
    parser.add_argument("--combos", help="comma-separated combo ids in place of c20 plus the draw")
    parser.add_argument("-j", "--jobs", type=int, default=min(16, os.cpu_count() or 4))
    golden.add_core_arguments(parser)
    args = parser.parse_args(argv)
    if args.runs < 2:
        raise SystemExit("--runs must be at least 2")
    golden.use_core(args)
    golden.check_core()
    combos = chosen_combos(args)
    jobs = [(combo, run) for combo in combos for run in range(args.runs)]
    workdir = Path(tempfile.mkdtemp(prefix="determinism-"))
    results: dict[tuple[str, int], dict] = {}

    def generate(job: tuple[dict, int]) -> None:
        combo, run = job
        hashseed = str(args.seed * 1000 + run)
        results[(combo["id"], run)] = golden.generate(combo["options"], args.seed, hashseed,
                                                      workdir / f"{combo['id']}_{run}")

    try:
        generate(jobs[0])
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            list(pool.map(generate, jobs[1:]))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    failures = 0
    for combo in combos:
        runs = [results[(combo["id"], run)] for run in range(args.runs)]
        failed = [run for run, result in enumerate(runs) if result["status"] != "ok"]
        if failed:
            statuses = {golden.unart(runs[run]["artefacts"]["error"]).decode("utf-8") for run in failed}
            if len(failed) == args.runs and len(statuses) == 1:
                print(f"~ {combo['id']}/s{args.seed}: every run fails the same way ({statuses.pop()}); nothing to compare")
                continue
            failures += 1
            print(f"✗ {combo['id']}/s{args.seed}: runs {failed} of {args.runs} failed generation")
            continue
        prints = [fingerprint(result["artefacts"]) for result in runs]
        differing = sorted(name for name in set().union(*prints)
                           if len({fingerprint_.get(name) for fingerprint_ in prints}) > 1)
        if differing:
            failures += 1
            print(f"✗ {combo['id']}/s{args.seed}: differs across {args.runs} runs in {differing}")
            continue
        print(f"✓ {combo['id']}/s{args.seed}: {args.runs} runs identical ({len(prints[0])} artefacts)")
    print("OK" if not failures else f"DIFFERENT: {failures} combo(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

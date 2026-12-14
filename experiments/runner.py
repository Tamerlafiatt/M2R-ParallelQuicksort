
#!/usr/bin/env python3
"""Reproducible experiments for the original Parallel Quicksort."""

import argparse
import csv
import datetime
import json
import os
import pathlib
import platform
import random
import shutil
import subprocess
import sys

FIELDS = [
    "run_id", "timestamp_utc", "host", "compiler",
    "optimization", "algo", "n", "distribution",
    "seed", "level", "cores", "rep", "wall_ms",
    "correct", "user_cpu_ms", "sys_cpu_ms",
    "peak_rss_kb", "voluntary_ctx",
    "involuntary_ctx", "returncode", "error"
]

OUTFIELDS = [
    "algo", "n", "distribution", "seed", "level",
    "wall_ms", "correct", "user_cpu_ms",
    "sys_cpu_ms", "peak_rss_kb",
    "voluntary_ctx", "involuntary_ctx"
]

ROOT = pathlib.Path(__file__).resolve().parents[1]


def execute(cmd, timeout=60, check=True):
    return subprocess.run(
        cmd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=check
    )


def compile_binary(optimization, sanitizer="none"):
    """Compile the benchmark while preserving the original algorithms."""

    build = ROOT / "experiments" / "build"
    build.mkdir(parents=True, exist_ok=True)

    cc = os.environ.get("CC", "gcc")

    suffix = optimization.replace("-", "")
    if sanitizer != "none":
        suffix += "_" + sanitizer

    binary = build / f"original_{suffix}"

    # No -g: avoid unnecessary debug information for benchmarks.
    flags = [
        "-std=c99",
        "-pthread",
        "-Wall",
        "-Wextra",
        optimization
    ]

    if sanitizer != "none":
        flags += [
            "-fno-omit-frame-pointer",
            "-fsanitize=" + (
                "address,undefined"
                if sanitizer == "asan"
                else "thread"
            )
        ]

    source = ROOT / "experiments" / "original_harness.c"

    cmd = [
        cc,
        *flags,
        str(source),
        "-o",
        str(binary)
    ]

    print("Compiling benchmark:", flush=True)
    print(" ".join(map(str, cmd)), flush=True)

    try:
        proc = execute(cmd, timeout=120)

    except subprocess.CalledProcessError as e:
        print("\nCOMPILATION FAILED", file=sys.stderr)
        print("Command:", " ".join(e.cmd), file=sys.stderr)
        print("Exit code:", e.returncode, file=sys.stderr)
        print("STDOUT:\n", e.stdout or "", file=sys.stderr)
        print("STDERR:\n", e.stderr or "", file=sys.stderr)
        raise RuntimeError("Unable to compile Quicksort benchmark") from e

    if proc.stderr:
        print(proc.stderr, file=sys.stderr)

    if not binary.exists():
        raise RuntimeError("Compiler returned success but binary is missing")

    version = execute([cc, "--version"]).stdout.splitlines()[0]

    print("Compilation successful:", binary, flush=True)
    return binary, version


def matrix(args):
    sizes = [int(s) for s in args.sizes.split(",")]
    distributions = args.distributions.split(",")
    cores = [int(x) for x in args.cores.split(",")]
    levels = [int(x) for x in args.levels.split(",")]
    seeds = [int(x) for x in args.seeds.split(",")]

    if (
        not sizes or not cores or not levels or not seeds
        or min(sizes) < 0
        or min(cores) < 1
        or min(levels) < 0
        or args.reps < 1
    ):
        raise ValueError("Invalid experimental configuration")

    for n in sizes:
        for distribution in distributions:
            for seed in seeds:
                for rep in range(args.reps):
                    for cores_count in cores:

                        # Sequential baselines
                        for algo in ("seq", "libc"):
                            yield (
                                algo, n, distribution,
                                seed, 0, cores_count, rep
                            )

                        # Parallel implementation
                        for level in levels:
                            yield (
                                "par", n, distribution,
                                seed, level, cores_count, rep
                            )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--mode",
        choices=[
            "smoke", "latency", "scaling",
            "workloads", "resources", "full"
        ],
        default="smoke"
    )

    parser.add_argument("--sizes")
    parser.add_argument("--distributions")
    parser.add_argument("--cores")
    parser.add_argument("--levels")
    parser.add_argument("--seeds")
    parser.add_argument("--reps", type=int)

    parser.add_argument(
        "--optimization",
        choices=["-O0", "-O2", "-O3"],
        default="-O2"
    )

    parser.add_argument(
        "--sanitizer",
        choices=["none", "asan", "tsan"],
        default="none"
    )

    parser.add_argument("--timeout", type=float, default=40)
    parser.add_argument("--max-runs", type=int, default=0)
    parser.add_argument("--output", default=None)

    args = parser.parse_args()

    allowed = (
        sorted(os.sched_getaffinity(0))
        if hasattr(os, "sched_getaffinity")
        else list(range(os.cpu_count() or 1))
    )

    available = len(allowed)

    DEFAULT = {
        "smoke": (
            "0,1,2,100,1000",
            "random,sorted,reverse,equal,few_unique",
            "1,2", "0,1,2", "1,2", "1"
        ),
        "latency": (
            "1000,10000,100000,1000000,2000000",
            "random", "4", "0,2,3,4",
            "1,2,3,4,5,6,7,8,9,10", "3"
        ),
        "scaling": (
            "100000,1000000,2000000",
            "random", "1,2,4,8,16",
            "0,1,2,3,4", "1,2,3,4,5", "3"
        ),
        "workloads": (
            "1000,10000,100000",
            "random,sorted,reverse,equal,few_unique,nearly_sorted,organ_pipe",
            "4", "0,2,3", "1,2,3,4,5", "3"
        ),
        "resources": (
            "10000,100000,1000000",
            "random", "1,2,4,8,16",
            "0,2,3,4", "1,2,3,4,5", "3"
        ),
        "full": (
            "1000,10000,100000,1000000,2000000",
            "random,sorted,reverse,few_unique",
            "1,2,4,8,16", "0,2,3,4",
            "1,2,3,4,5,6,7,8,9,10", "3"
        )
    }

    defaults = DEFAULT[args.mode]

    keys = [
        "sizes", "distributions", "cores",
        "levels", "seeds", "reps"
    ]

    for key, value in zip(keys, defaults):
        if getattr(args, key) is None:
            setattr(
                args,
                key,
                int(value) if key == "reps" else value
            )

    requested = [int(x) for x in args.cores.split(",")]
    usable = [x for x in requested if x <= available]

    if not usable:
        raise RuntimeError(
            f"No requested CPU count fits the {available} available CPUs"
        )

    if len(usable) != len(requested):
        print(
            f"Skipping CPU counts exceeding {available}: {requested}",
            file=sys.stderr
        )

    args.cores = ",".join(map(str, usable))

    # Avoid excessively expensive pathological cases.
    runs = [
        task for task in matrix(args)
        if not (
            task[2] in ("equal", "few_unique", "organ_pipe")
            and task[1] > 100000
        )
    ]

    random.Random(20261107).shuffle(runs)

    if args.max_runs:
        runs = runs[:args.max_runs]

    binary, compiler = compile_binary(
        args.optimization,
        args.sanitizer
    )

    now = datetime.datetime.now(
        datetime.timezone.utc
    ).strftime("%Y%m%dT%H%M%SZ")

    output = pathlib.Path(
        args.output
        or str(ROOT / "results" / f"{args.mode}_{now}.csv")
    )

    output.parent.mkdir(parents=True, exist_ok=True)

    metadata = {
        "mode": args.mode,
        "host": platform.node(),
        "date_utc": datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat(),
        "compiler": compiler,
        "optimization": args.optimization,
        "sanitizer": args.sanitizer,
        "affinity_allowed": allowed,
        "platform": platform.platform(),
        "slurm": {
            k: v for k, v in os.environ.items()
            if k in (
                "SLURM_JOB_ID",
                "SLURM_JOB_PARTITION",
                "SLURM_CPUS_PER_TASK",
                "SLURM_JOB_NODELIST"
            )
        },
        "settings": vars(args),
        "binary": str(binary),
        "total_runs": len(runs)
    }

    output.with_suffix(".metadata.json").write_text(
        json.dumps(metadata, indent=2, default=str)
    )

    print(
        f"Running {len(runs)} configurations "
        f"(available CPUs: {available})",
        flush=True
    )

    failures = 0

    with output.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()

        for i, (
            algo, n, distribution, seed,
            level, cores, rep
        ) in enumerate(runs, 1):

            cpulist = ",".join(map(str, allowed[:cores]))

            cmd = (
                [
                    shutil.which("taskset") or "taskset",
                    "-c",
                    cpulist
                ]
                if sys.platform == "linux"
                else []
            ) + [
                str(binary),
                algo,
                str(n),
                distribution,
                str(seed),
                str(level)
            ]

            measurements = {k: "" for k in OUTFIELDS}
            returncode = 0
            error = ""

            try:
                proc = execute(
                    cmd,
                    timeout=args.timeout,
                    check=False
                )

                returncode = proc.returncode
                error = proc.stderr.strip()[:300]

                lines = proc.stdout.strip().splitlines()

                if (
                    lines
                    and len(lines[-1].split(",")) == len(OUTFIELDS)
                ):
                    measurements = dict(
                        zip(OUTFIELDS, lines[-1].split(","))
                    )
                else:
                    returncode = returncode or 5
                    error += " missing CSV output"

            except subprocess.TimeoutExpired:
                returncode = 124
                error = "timeout"

            except OSError as e:
                returncode = 125
                error = str(e)

            failed = (
                returncode != 0
                or measurements.get("correct") != "1"
            )

            failures += int(failed)

            row = {
                "run_id": i,
                "timestamp_utc": datetime.datetime.now(
                    datetime.timezone.utc
                ).isoformat(),
                "host": platform.node(),
                "compiler": compiler,
                "optimization": args.optimization,
                "algo": algo,
                "n": n,
                "distribution": distribution,
                "seed": seed,
                "level": level,
                "cores": cores,
                "rep": rep,
                "returncode": returncode,
                "error": error
            }

            row.update({
                k: v for k, v in measurements.items()
                if k not in row
            })

            writer.writerow(row)
            file.flush()

            if i % 50 == 0 or failed or i == len(runs):
                print(
                    f"{i}/{len(runs)} "
                    f"failures={failures} "
                    f"algo={algo} "
                    f"n={n} "
                    f"cores={cores} "
                    f"level={level} "
                    f"latency_ms={measurements.get('wall_ms')}",
                    flush=True
                )

    print(
        f"DONE: {len(runs)} runs, {failures} failed. "
        f"Output: {output}",
        flush=True
    )

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())


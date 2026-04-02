# load_test.py
from __future__ import annotations

import argparse
import asyncio
import csv
import statistics
import time
from collections import Counter
from dataclasses import asdict
from typing import List

from vertex_call import call_vertex_generate_content, VertexResult


def percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    values_sorted = sorted(values)
    k = (len(values_sorted) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(values_sorted) - 1)
    if f == c:
        return values_sorted[f]
    return values_sorted[f] + (values_sorted[c] - values_sorted[f]) * (k - f)


async def worker(
    sem: asyncio.Semaphore,
    project: str,
    model: str,
    prompt: str,
    mode: str,
    max_output_tokens: int,
    results: List[VertexResult],
) -> None:
    async with sem:
        try:
            res = await call_vertex_generate_content(
                project=project,
                model=model,
                prompt=prompt,
                mode=mode,
                max_output_tokens=max_output_tokens,
            )
        except Exception as e:
            res = VertexResult(
                status_code=0,
                latency_ms=0.0,
                traffic_type=None,
                text_preview="",
                error=f"worker_failed: {e}",
            )
        results.append(res)


async def run_load(
    project: str,
    model: str,
    mode: str,
    concurrency: int,
    rps: float,
    duration_s: int,
    max_output_tokens: int,
    prompt: str,
) -> List[VertexResult]:
    sem = asyncio.Semaphore(concurrency)
    results: List[VertexResult] = []

    start = time.perf_counter()
    next_fire = start
    end = start + duration_s

    tasks = set()

    while time.perf_counter() < end:
        now = time.perf_counter()
        if now >= next_fire:
            t = asyncio.create_task(worker(sem, project, model, prompt, mode, max_output_tokens, results))
            tasks.add(t)
            t.add_done_callback(tasks.discard)

            next_fire += (1.0 / max(rps, 0.0001))
        else:
            await asyncio.sleep(min(0.01, next_fire - now))

    if tasks:
        await asyncio.gather(*tasks)

    return results


def summarize(results: List[VertexResult]) -> None:
    total = len(results)
    by_code = Counter(r.status_code for r in results)
    ok = sum(1 for r in results if 200 <= r.status_code < 300)
    s429 = by_code.get(429, 0)

    lat_ok = [r.latency_ms for r in results if 200 <= r.status_code < 300]
    lat_all = [r.latency_ms for r in results if r.status_code != 0]

    traffic = Counter((r.traffic_type or "UNKNOWN") for r in results if 200 <= r.status_code < 300)

    print("\n=== SUMMARY ===")
    print(f"Total requests: {total}")
    print(f"2xx success:    {ok}")
    print(f"429 count:      {s429}  ({(s429/total*100.0) if total else 0:.2f}%)")
    print(f"By status:      {dict(by_code)}")

    if lat_all:
        print("\nLatency (all non-zero responses):")
        print(
            f"  avg={statistics.mean(lat_all):.1f} ms  "
            f"p50={percentile(lat_all,50):.1f} ms  "
            f"p95={percentile(lat_all,95):.1f} ms"
        )
    if lat_ok:
        print("\nLatency (2xx only):")
        print(
            f"  avg={statistics.mean(lat_ok):.1f} ms  "
            f"p50={percentile(lat_ok,50):.1f} ms  "
            f"p95={percentile(lat_ok,95):.1f} ms"
        )

    print("\ntrafficType distribution (2xx only):")
    for k, v in traffic.most_common():
        print(f"  {k}: {v}")


def write_csv(path: str, results: List[VertexResult]) -> None:
    fieldnames = list(asdict(results[0]).keys()) if results else [
        "status_code","latency_ms","traffic_type","text_preview","error"
    ]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in results:
            w.writerow(asdict(r))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--model", required=True, help="e.g. gemini-2.5-flash (Priority supports global only)")
    ap.add_argument("--mode", default="none", choices=["none", "priority_spill", "priority_only"])
    ap.add_argument("--concurrency", type=int, default=20)
    ap.add_argument("--rps", type=float, default=5.0)
    ap.add_argument("--duration", type=int, default=60)
    ap.add_argument("--max-output-tokens", type=int, default=256)
    ap.add_argument("--out", default="results.csv")
    ap.add_argument("--prompt", default="Write a 3-bullet summary of why load testing matters.")
    args = ap.parse_args()

    print("=== RUN CONFIG ===")
    print(f"project={args.project}")
    print(f"model={args.model}")
    print(f"mode={args.mode}")
    print(f"concurrency={args.concurrency}  rps={args.rps}  duration_s={args.duration}")
    print(f"max_output_tokens={args.max_output_tokens}")
    print(f"out={args.out}")

    results = asyncio.run(
        run_load(
            project=args.project,
            model=args.model,
            mode=args.mode,
            concurrency=args.concurrency,
            rps=args.rps,
            duration_s=args.duration,
            max_output_tokens=args.max_output_tokens,
            prompt=args.prompt,
        )
    )

    write_csv(args.out, results)
    summarize(results)
    print(f"\nWrote: {args.out}")


if __name__ == "__main__":
    main()

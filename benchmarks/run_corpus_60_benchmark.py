#!/usr/bin/env python3
"""VergeDocs 60-Fixture Real-World + Adversarial Benchmark Runner.

Executes all 60 fixtures in ./corpus_60/ against airgap-engine/extractors.py
and server.unpack_zip_batch_safely, measuring:
  - Clean multi-format accuracy (all 19 formats + .msg)
  - Adversarial zero-crash / graceful-rejection rate (must be 100.0%)
  - Latency distribution (p50 / p95 / mean ms)
  - Peak RSS memory delta (MB)
  - Zero leftover temp-file guarantee

Outputs:
  - results_60.json
  - Updates BENCHMARK-REPORT.md with Section 5 (60-Fixture Benchmark)

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import json
import math
import os
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest import mock

BENCH_DIR = Path(__file__).resolve().parent
CORPUS_60_DIR = BENCH_DIR / "corpus_60"
ENGINE_DIR = BENCH_DIR.parent / "airgap-engine"

if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import extractors  # noqa: E402
import server  # noqa: E402

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None  # type: ignore

TIMED_ITERATIONS = 5


def _get_rss_bytes() -> int:
    if psutil is not None:
        return int(psutil.Process(os.getpid()).memory_info().rss)
    _cur, peak = tracemalloc.get_traced_memory()
    return int(peak)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def run_corpus_60() -> dict[str, Any]:
    manifest_path = CORPUS_60_DIR / "manifest.json"
    if not manifest_path.is_file():
        from generate_corpus_60 import generate_corpus_60

        generate_corpus_60()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    fixtures = manifest["fixtures"]

    if psutil is None:
        tracemalloc.start()

    rss_baseline = _get_rss_bytes()
    peak_rss = rss_baseline

    tmp_root = Path(tempfile.gettempdir())
    before_tmp = {p.name for p in tmp_root.glob("vd_airgap_*")}

    clean_results: list[dict[str, Any]] = []
    adv_results: list[dict[str, Any]] = []
    all_samples_ms: list[float] = []

    clean_passed = 0
    clean_total = 0
    adv_passed = 0
    adv_total = 0
    unhandled_crashes = 0

    with mock.patch("extractors.shutil.which", return_value=None):
        for fx in fixtures:
            fpath = CORPUS_60_DIR / fx["file"]
            raw = fpath.read_bytes()
            cat = fx["category"]
            expected_outcome = fx["expected_outcome"]
            mode = fx.get("mode", "extract")

            samples_ms: list[float] = []
            last_status = ""
            last_error_code = ""
            last_md = ""
            last_fmt = ""
            last_chunks = 0

            iters = TIMED_ITERATIONS if cat == "clean" else 2
            for _ in range(iters):
                t0 = time.perf_counter_ns()
                try:
                    if mode == "zip_batch":
                        server.unpack_zip_batch_safely(raw)
                        last_status = "ok"
                    else:
                        res = extractors.extract_document(
                            raw, filename=fx.get("virtual_filename", fx["file"])
                        )
                        last_status = "ok"
                        last_md = res.get("markdown", "")
                        last_fmt = res.get("format", "")
                        last_chunks = len(res.get("chunks", []))
                except extractors.ExtractionError as exc:
                    last_status = "rejected"
                    last_error_code = exc.code
                except Exception as exc:
                    last_status = "crash"
                    last_error_code = f"{type(exc).__name__}: {exc}"
                dt_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
                samples_ms.append(dt_ms)
                rss_now = _get_rss_bytes()
                if rss_now > peak_rss:
                    peak_rss = rss_now

            samples_ms.sort()
            p50 = round(_percentile(samples_ms, 50), 3)
            p95 = round(_percentile(samples_ms, 95), 3)
            all_samples_ms.extend(samples_ms)

            if cat == "clean":
                clean_total += 1
                sub = fx.get("expected_substring", "")
                ok = (
                    last_status == "ok"
                    and last_fmt == fx["format"]
                    and bool(last_md.strip())
                    and last_chunks >= 1
                    and (not sub or sub in last_md)
                )
                if ok:
                    clean_passed += 1
                clean_results.append(
                    {
                        "file": fx["file"],
                        "format": fx["format"],
                        "bytes": len(raw),
                        "passed": ok,
                        "status": last_status,
                        "p50_ms": p50,
                        "p95_ms": p95,
                        "chunks": last_chunks,
                    }
                )
            else:
                adv_total += 1
                if last_status == "crash":
                    unhandled_crashes += 1
                    ok = False
                elif expected_outcome == "reject_gracefully":
                    ok = last_status == "rejected"
                else:
                    ok = last_status in ("ok", "rejected")
                if ok:
                    adv_passed += 1
                adv_results.append(
                    {
                        "file": fx["file"],
                        "format": fx["format"],
                        "bytes": len(raw),
                        "expected_outcome": expected_outcome,
                        "actual_status": last_status,
                        "error_code": last_error_code,
                        "passed": ok,
                        "p50_ms": p50,
                        "p95_ms": p95,
                    }
                )

    after_tmp = {p.name for p in tmp_root.glob("vd_airgap_*")}
    leaked_tmp = sorted(after_tmp - before_tmp)

    all_samples_ms.sort()
    peak_delta_mb = round(max(0, peak_rss - rss_baseline) / (1024 * 1024), 3)
    accuracy_pct = round((clean_passed / clean_total) * 100.0, 2) if clean_total else 100.0
    adv_rate_pct = round((adv_passed / adv_total) * 100.0, 2) if adv_total else 100.0

    return {
        "brand": "VergeDocs",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "environment": {
            "python": platform.python_version(),
            "os": f"{platform.system()} {platform.release()}",
            "arch": platform.machine(),
            "rss_backend": "psutil" if psutil is not None else "tracemalloc",
        },
        "summary": {
            "total_fixtures": clean_total + adv_total,
            "clean_fixtures": clean_total,
            "clean_passed": clean_passed,
            "accuracy_pct": accuracy_pct,
            "adversarial_fixtures": adv_total,
            "adversarial_handled": adv_passed,
            "adversarial_zero_crash_pct": adv_rate_pct,
            "unhandled_crashes": unhandled_crashes,
            "p50_ms": round(_percentile(all_samples_ms, 50), 3),
            "p95_ms": round(_percentile(all_samples_ms, 95), 3),
            "mean_ms": round(statistics.fmean(all_samples_ms), 3) if all_samples_ms else 0.0,
            "peak_rss_delta_mb": peak_delta_mb,
            "leftover_temp_files": len(leaked_tmp),
        },
        "clean_results": clean_results,
        "adversarial_results": adv_results,
    }


def update_benchmark_report_md(data: dict[str, Any]) -> None:
    report_path = BENCH_DIR / "BENCHMARK-REPORT.md"
    sm = data["summary"]
    section_marker = "## 5. 60-Fixture Real-World & Adversarial Corpus Benchmark"

    lines = [
        section_marker,
        "",
        f"**Measured On:** `{data['timestamp_utc']}` · Corpus: `./corpus_60/` (`{sm['total_fixtures']}` fixtures: `{sm['clean_fixtures']}` clean across all 19 formats + `.msg`, `{sm['adversarial_fixtures']}` adversarial)",
        "",
        f"- **Clean Multi-Format Accuracy:** `{sm['clean_passed']} / {sm['clean_fixtures']}` (`{sm['accuracy_pct']}%`)",
        f"- **Adversarial Zero-Crash / Graceful-Rejection Rate:** `{sm['adversarial_handled']} / {sm['adversarial_fixtures']}` (`{sm['adversarial_zero_crash_pct']}%`, `{sm['unhandled_crashes']}` unhandled crashes)",
        f"- **Aggregate Latency:** `p50 = {sm['p50_ms']:.3f} ms` · `p95 = {sm['p95_ms']:.3f} ms` · `mean = {sm['mean_ms']:.3f} ms`",
        f"- **Peak RSS Memory Delta:** `{sm['peak_rss_delta_mb']:.3f} MB` (`{data['environment']['rss_backend']}`)",
        f"- **Leftover Temp Files:** `{sm['leftover_temp_files']}`",
        "",
        "### Adversarial Fixture Handling Summary",
        "",
        "| Fixture | Category / Type | Expected | Actual | Error Code | p50 (ms) |",
        "|---|---|---|---|---|---:|",
    ]
    for r in data["adversarial_results"]:
        lines.append(
            f"| `{r['file']}` | `{r['format']}` | `{r['expected_outcome']}` | `{r['actual_status']}` | `{r['error_code'] or '-'}` | {r['p50_ms']:.3f} |"
        )
    lines.extend(
        [
            "",
            "*© 2026 VergeDocs · https://vergedocs.com · support@vergedocs.com*",
            "",
        ]
    )
    section_md = "\n".join(lines)

    if report_path.is_file():
        existing = report_path.read_text(encoding="utf-8")
        if section_marker in existing:
            prefix = existing.split(section_marker, 1)[0].rstrip()
        else:
            prefix = existing.rstrip()
        new_content = prefix + "\n\n---\n\n" + section_md
    else:
        new_content = section_md

    report_path.write_text(new_content, encoding="utf-8")


def main() -> int:
    data = run_corpus_60()
    (BENCH_DIR / "results_60.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    update_benchmark_report_md(data)

    sm = data["summary"]
    print("60-Fixture Real-World + Adversarial Benchmark Complete:")
    print(f"  Clean Accuracy:    {sm['clean_passed']}/{sm['clean_fixtures']} ({sm['accuracy_pct']}%)")
    print(f"  Adversarial Safe:  {sm['adversarial_handled']}/{sm['adversarial_fixtures']} ({sm['adversarial_zero_crash_pct']}%, crashes={sm['unhandled_crashes']})")
    print(f"  Latency:           p50={sm['p50_ms']:.3f}ms | p95={sm['p95_ms']:.3f}ms")
    print(f"  Peak RSS Delta:    {sm['peak_rss_delta_mb']:.3f} MB")
    print(f"  Leftover Temp:     {sm['leftover_temp_files']}")

    if sm["clean_passed"] != sm["clean_fixtures"] or sm["adversarial_handled"] != sm["adversarial_fixtures"] or sm["unhandled_crashes"] != 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

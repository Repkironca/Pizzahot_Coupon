"""CLI entry point for updating Pizzahot_Coupon data."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from crawler.prerender import prerender_site
from crawler.scan_coupons import run_scan


def main() -> int:
    parser = argparse.ArgumentParser(description="Update Taiwan Pizza Hut coupon dataset.")
    parser.add_argument(
        "--mode",
        choices=("full", "incremental"),
        default="incremental",
        help="full scans all core ranges; incremental re-verifies alive codes + trailing edges",
    )
    parser.add_argument(
        "--random-probes",
        type=int,
        default=150,
        help="number of stratified random out-of-range sentinel probes per run",
    )
    parser.add_argument(
        "--m1-workers",
        type=int,
        default=1,
        help="concurrent threads for Stage 1 M1 AJAX alive checks (default: 1)",
    )
    parser.add_argument(
        "--m1-delay",
        type=float,
        default=0.55,
        help="base delay in seconds between M1 checks (calibrated default: 0.55)",
    )
    parser.add_argument(
        "--m1-jitter",
        type=float,
        default=0.20,
        help="random additional jitter in seconds for M1 checks (calibrated default: 0.20)",
    )
    parser.add_argument(
        "--m1-break-every",
        type=int,
        default=120,
        help="reset session & sleep after N M1 checks (0 to disable)",
    )
    parser.add_argument(
        "--m1-break-sec",
        type=float,
        default=12.0,
        help="breather sleep seconds between M1 blocks",
    )
    parser.add_argument(
        "--step2-delay",
        type=float,
        default=0.90,
        help="base delay in seconds between Stage 2 step_2 HTML fetches",
    )
    parser.add_argument(
        "--step2-jitter",
        type=float,
        default=0.30,
        help="random additional jitter in seconds for step_2 HTML fetches",
    )
    parser.add_argument(
        "--step2-break-every",
        type=int,
        default=80,
        help="reset session & sleep after N step_2 HTML fetches (0 to disable)",
    )
    parser.add_argument(
        "--step2-break-sec",
        type=float,
        default=15.0,
        help="breather sleep seconds between step_2 blocks",
    )
    parser.add_argument(
        "--max-m1",
        type=int,
        default=0,
        help="stop cleanly after N new M1 checks and save checkpoint without starting Stage 2",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="ignore existing scan_checkpoint.json and start fresh",
    )
    parser.add_argument(
        "--refresh-all",
        action="store_true",
        help="even in incremental mode, re-fetch step_2 HTML for previously known coupons",
    )
    args = parser.parse_args()

    try:
        run_scan(
            project_root=PROJECT_ROOT,
            mode=args.mode,
            random_probes=args.random_probes,
            m1_workers=args.m1_workers,
            m1_delay=args.m1_delay,
            m1_jitter=args.m1_jitter,
            m1_break_every=args.m1_break_every,
            m1_break_sec=args.m1_break_sec,
            step2_delay=args.step2_delay,
            step2_jitter=args.step2_jitter,
            step2_break_every=args.step2_break_every,
            step2_break_sec=args.step2_break_sec,
            max_m1=args.max_m1,
            resume=not args.no_resume,
            refresh_all=args.refresh_all,
        )
        if args.max_m1 == 0:
            prerender_site(PROJECT_ROOT)
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

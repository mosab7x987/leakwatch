"""Command line interface.

    python -m leakwatch generate example.com [--json]
    python -m leakwatch check example.com [--online] [--json]

Offline by default: ``check`` without ``--online`` makes no network calls.
Exit codes: 0 on success, 2 on invalid input/usage.
"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .check import check_variants
from .domains import InvalidDomain, parse_domain
from .generate import TECHNIQUES, generate_variants
from .report import build_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="leakwatch",
        description="Brand exposure / lookalike-domain watcher (offline by default).",
    )
    parser.add_argument("--version", action="version", version=f"leakwatch {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="generate ranked lookalike variants")
    gen.add_argument("domain")
    gen.add_argument("--limit", type=int, default=50, help="top N variants (default 50, 0 = all)")
    gen.add_argument("--min-risk", type=int, default=0, help="drop variants below this score")
    gen.add_argument(
        "--technique", action="append", choices=TECHNIQUES, metavar="NAME",
        help="only this technique (repeatable)",
    )
    gen.add_argument("--json", action="store_true", help="emit JSON")

    chk = sub.add_parser("check", help="exposure report (offline unless --online)")
    chk.add_argument("domain")
    chk.add_argument("--online", action="store_true",
                     help="resolve DNS and probe HTTP/HTTPS for the top variants")
    chk.add_argument("--max-checks", type=int, default=50,
                     help="variants to check online (default 50)")
    chk.add_argument("--timeout", type=float, default=3.0, help="HTTP timeout seconds")
    chk.add_argument("--top", type=int, default=10, help="top variants shown (default 10)")
    chk.add_argument("--json", action="store_true", help="emit JSON")
    return parser


def _print_variants(variants) -> None:
    print(f"{'RISK':>4}  {'LEVEL':<8}  {'TECHNIQUE':<13}  DOMAIN")
    for v in variants:
        suffix = f"  ({v.ascii_domain})" if v.ascii_domain != v.domain else ""
        print(f"{v.risk_score:>4}  {v.risk_level:<8}  {v.technique:<13}  {v.domain}{suffix}")


def _cmd_generate(args) -> int:
    parsed = parse_domain(args.domain)
    variants = generate_variants(
        parsed,
        techniques=tuple(args.technique) if args.technique else None,
        min_risk=args.min_risk,
        limit=None if args.limit == 0 else args.limit,
    )
    if args.json:
        print(json.dumps(
            {
                "domain": parsed.domain,
                "ascii_domain": parsed.ascii_domain,
                "count": len(variants),
                "variants": [v.to_dict() for v in variants],
            },
            ensure_ascii=False, indent=2,
        ))
    else:
        print(f"Lookalike variants for {parsed.domain} (top {len(variants)} by risk)")
        _print_variants(variants)
    return 0


def _cmd_check(args) -> int:
    parsed = parse_domain(args.domain)
    variants = generate_variants(parsed)
    checks = check_variants(
        variants, online=args.online, max_checks=args.max_checks, timeout=args.timeout
    )
    report = build_report(parsed, variants, checks, online=args.online, top=args.top)
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        return 0

    mode = "online" if args.online else "offline"
    print(f"Exposure report for {report.domain} [{mode}]")
    print(f"Score: {report.score}/100 ({report.level})")
    print("Breakdown: " + ", ".join(f"{k}={v}" for k, v in report.score_breakdown.items()))
    print(f"Variants generated: {report.variant_count} "
          f"({', '.join(f'{k}={v}' for k, v in report.counts_by_technique.items())})")
    print("\nEvidence:")
    for line in report.evidence:
        print(f"  - {line}")
    print(f"\nTop {len(report.top_variants)} variants by risk:")
    _print_variants(report.top_variants)
    if args.online:
        print(f"\nOnline checks ({len(report.checks)}):")
        for c in report.checks:
            if c.resolves:
                status = c.https_status if c.https_status is not None else c.http_status
                print(f"  {c.domain}  resolves {', '.join(c.addresses)}  "
                      f"http={status if status is not None else '-'}"
                      + (f"  server={c.server}" if c.server else ""))
            else:
                print(f"  {c.domain}  does not resolve")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "generate":
            return _cmd_generate(args)
        return _cmd_check(args)
    except InvalidDomain as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

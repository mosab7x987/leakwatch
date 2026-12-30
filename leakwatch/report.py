"""Exposure report: a score with its evidence attached.

Two different things are measured and kept separate in the breakdown:

- **Impersonation surface** (always available, offline): how many
  convincing lookalike names exist on paper. This alone caps at 45/100 —
  an offline run can never claim more than "medium", because nothing has
  been confirmed to exist.
- **Confirmed presence** (only with online checks): variants that actually
  resolve, answer HTTP, or combine a credential keyword with a live host.
  Only this part can push a report into high/critical.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .check import CheckResult
from .domains import ParsedDomain
from .generate import Variant

OFFLINE_CAP = 45


def exposure_level(score: int) -> str:
    if score >= 75:
        return "critical"
    if score >= 55:
        return "high"
    if score >= 35:
        return "medium"
    if score >= 15:
        return "low"
    return "minimal"


@dataclass(frozen=True)
class ExposureReport:
    domain: str
    ascii_domain: str
    brand: str
    tld: str
    online: bool
    score: int
    level: str
    variant_count: int
    counts_by_technique: dict
    counts_by_level: dict
    score_breakdown: dict
    evidence: tuple[str, ...]
    top_variants: tuple[Variant, ...]
    checks: tuple[CheckResult, ...]

    def to_dict(self) -> dict:
        return {
            "domain": self.domain,
            "ascii_domain": self.ascii_domain,
            "brand": self.brand,
            "tld": self.tld,
            "online": self.online,
            "score": self.score,
            "level": self.level,
            "variant_count": self.variant_count,
            "counts_by_technique": dict(self.counts_by_technique),
            "counts_by_level": dict(self.counts_by_level),
            "score_breakdown": dict(self.score_breakdown),
            "evidence": list(self.evidence),
            "top_variants": [v.to_dict() for v in self.top_variants],
            "checks": [c.to_dict() for c in self.checks],
        }


def build_report(
    parsed: ParsedDomain,
    variants: list[Variant],
    checks: list[CheckResult] | None = None,
    *,
    online: bool = False,
    top: int = 10,
) -> ExposureReport:
    """Score *variants* (and optional online *checks*) into a report."""
    checks = list(checks or [])
    by_technique = Counter(v.technique for v in variants)
    by_level = Counter(v.risk_level for v in variants)
    critical = [v for v in variants if v.risk_score >= 85]
    keyword = [v for v in variants if v.technique == "keyword"]
    homoglyph = [v for v in variants if v.technique == "homoglyph"]

    breakdown: dict[str, int] = {}
    evidence: list[str] = []

    breakdown["critical_variants"] = min(20, len(critical))
    evidence.append(
        f"{len(critical)} of {len(variants)} variants score >= 85 (critical) "
        f"on name alone; top: {variants[0].domain} ({variants[0].risk_score})"
        if variants else "no variants generated"
    )
    breakdown["keyword_surface"] = 10 if any(v.risk_score >= 85 for v in keyword) else (5 if keyword else 0)
    if keyword:
        evidence.append(
            f"{len(keyword)} brand+keyword combos (login/secure/verify, romanised "
            f"Arabic, and Arabic-script where the brand's script allows it); "
            f"top: {keyword[0].domain} ({keyword[0].risk_score})"
        )
    breakdown["homoglyph_surface"] = 10 if homoglyph else 0
    if homoglyph:
        unicode_example = next(
            (v for v in homoglyph if v.ascii_domain != v.domain), homoglyph[0]
        )
        evidence.append(
            f"{len(homoglyph)} homoglyph variants render like the brand; "
            f"e.g. {unicode_example.domain} -> {unicode_example.ascii_domain}"
        )
    breakdown["tld_surface"] = 5 if by_technique.get("tld_swap") else 0
    if by_technique.get("tld_swap"):
        evidence.append(
            f"the exact brand on {by_technique['tld_swap']} other suffixes "
            "(incl. Arab ccTLDs) would read as the same name; registration "
            "status was not checked offline"
        )

    if online:
        resolving = [c for c in checks if c.resolves]
        live = [c for c in checks if c.http_responding]
        keyword_live = [c for c in resolving if c.technique == "keyword"]
        breakdown["confirmed_resolving"] = min(30, 6 * len(resolving))
        breakdown["live_http"] = min(15, 5 * len(live))
        breakdown["keyword_live"] = 10 if keyword_live else 0
        evidence.append(
            f"online: {len(resolving)} of {len(checks)} checked variants resolve in DNS"
            + (f" ({', '.join(c.domain for c in resolving[:5])})" if resolving else "")
        )
        evidence.append(
            f"online: {len(live)} checked variants answer HTTP/HTTPS"
            + (f" ({', '.join(c.domain for c in live[:5])})" if live else "")
        )
        if keyword_live:
            evidence.append(
                "online: credential-style keyword variant(s) resolve: "
                + ", ".join(c.domain for c in keyword_live[:5])
            )
        evidence.append(
            "resolving/answering proves a host exists, not that it impersonates "
            "the brand; content was not inspected"
        )
    else:
        evidence.append(
            f"offline run: score is impersonation surface only and is capped at "
            f"{OFFLINE_CAP}/100; re-run with --online to confirm what exists"
        )

    score = sum(breakdown.values())
    if not online:
        score = min(score, OFFLINE_CAP)
    score = max(0, min(100, score))

    return ExposureReport(
        domain=parsed.domain,
        ascii_domain=parsed.ascii_domain,
        brand=parsed.brand,
        tld=parsed.tld,
        online=online,
        score=score,
        level=exposure_level(score),
        variant_count=len(variants),
        counts_by_technique=dict(sorted(by_technique.items())),
        counts_by_level=dict(sorted(by_level.items())),
        score_breakdown=breakdown,
        evidence=tuple(evidence),
        top_variants=tuple(variants[:top]),
        checks=tuple(checks),
    )

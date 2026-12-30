"""Deterministic risk ranking for lookalike variants.

The score answers one narrow question: *if this variant were registered and
pointed at a lookalike page, how convincing would the name alone be?* It is
not a claim that the variant exists. Scores are 0-100; every point is
explained in the returned ``reasons`` so a report can show its evidence.
"""

from __future__ import annotations

BASE_SCORES = {
    "homoglyph": 88,
    "keyword": 74,
    "tld_swap": 82,
    "omission": 79,
    "transposition": 79,
    "substitution": 75,
    "insertion": 71,
    "hyphenation": 63,
}

# Keywords that signal a credential or money page when glued to a brand.
HIGH_RISK_KEYWORDS = frozenset(
    {
        "login", "secure", "verify", "signin", "account", "auth",
        "billing", "payment", "wallet", "reset", "confirm", "security",
        "دخول", "تسجيل", "حساب", "تحقق", "آمن", "دفع", "محفظة",
        "dukhul", "tasjil", "hisab", "tahqiq", "amin", "mahfaza",
    }
)

# Cheap, frequently abused suffixes add a little weight.
RISKY_TLDS = frozenset({"xyz", "top", "click", "online", "site", "live", "icu", "buzz"})


def levenshtein(a: str, b: str) -> int:
    """Classic edit distance (insert/delete/substitute, cost 1 each)."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(
                min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb))
            )
        previous = current
    return previous[-1]


def risk_level(score: int) -> str:
    if score >= 85:
        return "critical"
    if score >= 70:
        return "high"
    if score >= 50:
        return "medium"
    if score >= 30:
        return "low"
    return "minimal"


def score_variant(
    *,
    brand: str,
    variant_label: str,
    tld: str,
    original_tld: str,
    technique: str,
    keyword: str | None = None,
) -> tuple[int, str, tuple[str, ...]]:
    """Score one variant; returns ``(score, level, reasons)``."""
    if technique not in BASE_SCORES:
        raise ValueError(f"unknown technique: {technique!r}")
    score = BASE_SCORES[technique]
    reasons: list[str] = [f"{technique} variant of '{brand}' (base {score})"]

    if technique == "keyword" and keyword:
        if keyword in HIGH_RISK_KEYWORDS:
            score += 10
            reasons.append(f"credential/money keyword '{keyword}' (+10)")
        else:
            reasons.append(f"brand keyword '{keyword}'")

    if brand in variant_label and variant_label != brand:
        score += 6
        reasons.append("contains the exact brand string (+6)")

    distance = levenshtein(brand, variant_label)
    if distance == 1 and technique not in {"keyword", "tld_swap"}:
        score += 5
        reasons.append("one edit from the brand (+5)")

    if tld != original_tld:
        if tld in RISKY_TLDS:
            score += 3
            reasons.append(f"cheap/abused TLD .{tld} (+3)")
        else:
            reasons.append(f"same brand on .{tld} instead of .{original_tld}")

    if len(variant_label) > len(brand) + 12:
        score -= 5
        reasons.append("much longer than the brand (-5)")

    score = max(0, min(100, score))
    return score, risk_level(score), tuple(reasons)

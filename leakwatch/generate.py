"""Lookalike-domain generation.

Techniques (each variant is tagged with exactly one):

- ``omission``      one character dropped        ``exmple.com``
- ``transposition`` two neighbours swapped       ``exmaple.com``
- ``substitution``  a key replaced by a neighbour on a QWERTY keyboard
- ``insertion``     a character doubled, or a keyboard neighbour inserted
- ``homoglyph``     lookalike characters: ``o``->``0``, ``m``->``rn`` and
  Unicode confusables (Cyrillic ``а``/``е``/``о`` ...) that render like
  Latin letters but register as a different, punycode domain
- ``hyphenation``   a hyphen inserted inside the brand
- ``tld_swap``      the exact brand on another suffix, incl. Arab ccTLDs
- ``keyword``       brand + keyword combos (``example-login.com``,
  ``login-example.com``, ``examplelogin.com``) with English keywords,
  Arabic keywords, and romanised Arabic keywords. Note: IDNA bidi rules
  forbid mixing Latin and Arabic script in one label, so Arabic-script
  keywords combine with Arabic-script brands, while romanised Arabic
  (``example-dukhul.com``) is the registrable form against a Latin brand.
  Invalid mixed-script names are dropped, never emitted as fake variants.

Generation is pure and deterministic: no network, no randomness, same input
-> same ranked output. Variants are de-duplicated by their IDNA form,
keeping the highest-risk reading of a name that two techniques produce.
"""

from __future__ import annotations

from dataclasses import dataclass

from .domains import ParsedDomain, is_valid_label, parse_domain, to_ascii_domain
from .risk import score_variant

TECHNIQUES = (
    "homoglyph",
    "keyword",
    "tld_swap",
    "omission",
    "transposition",
    "substitution",
    "insertion",
    "hyphenation",
)

KEYWORDS_EN = (
    "login", "secure", "verify", "signin", "account", "auth", "support",
    "help", "update", "confirm", "billing", "payment", "wallet", "reset",
    "security", "official", "portal", "online", "app", "service",
)
KEYWORDS_AR = ("دخول", "تسجيل", "حساب", "تحقق", "آمن", "دعم", "دفع", "محفظة", "رسمي", "بوابة")
# Romanised Arabic, as it is actually typed into domain names.
KEYWORDS_AR_ROMANISED = (
    "dukhul", "tasjil", "hisab", "tahqiq", "amin", "daam", "mahfaza", "rasmi",
)
KEYWORDS = KEYWORDS_EN + KEYWORDS_AR + KEYWORDS_AR_ROMANISED

TLD_SWAPS = (
    "com", "net", "org", "io", "co", "info", "online", "site", "xyz",
    "top", "click", "app", "dev", "me", "biz", "cc", "tv", "live",
    "sa", "ae", "eg", "jo", "kw", "qa", "bh", "om", "lb", "iq", "sy",
)

# ASCII lookalikes, including the classic multi-character ones.
HOMOGLYPH_ASCII: dict[str, tuple[str, ...]] = {
    "o": ("0",), "l": ("1", "i"), "i": ("1", "l"), "e": ("3",),
    "a": ("4",), "s": ("5",), "t": ("7",), "g": ("9",), "b": ("8",),
    "m": ("rn",), "w": ("vv",), "d": ("cl",), "u": ("v",), "v": ("u",),
    "c": ("e",), "n": ("m",),
}
HOMOGLYPH_SEQUENCES: dict[str, str] = {"rn": "m", "vv": "w", "cl": "d"}

# Unicode confusables that render like Latin letters in most fonts.
HOMOGLYPH_UNICODE: dict[str, str] = {
    "a": "а",  # Cyrillic small a
    "e": "е",  # Cyrillic small ie
    "o": "о",  # Cyrillic small o
    "p": "р",  # Cyrillic small er
    "c": "с",  # Cyrillic small es
    "x": "х",  # Cyrillic small ha
    "y": "у",  # Cyrillic small u
    "i": "і",  # Ukrainian small i
    "s": "ѕ",  # Cyrillic small dze
    "h": "һ",  # Cyrillic small shha
    "d": "ԁ",  # Cyrillic small komi de
    "j": "ј",  # Cyrillic small je
    "k": "к",  # Cyrillic small ka
    "m": "м",  # Cyrillic small em
    "t": "т",  # Cyrillic small te
    "b": "в",  # Cyrillic small ve
    "n": "п",  # Cyrillic small pe (close in some fonts)
}

_KEYBOARD_ROWS = ("1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm")


def _keyboard_neighbours() -> dict[str, tuple[str, ...]]:
    neighbours: dict[str, set[str]] = {}
    for row in _KEYBOARD_ROWS:
        for i, ch in enumerate(row):
            found = neighbours.setdefault(ch, set())
            if i > 0:
                found.add(row[i - 1])
            if i + 1 < len(row):
                found.add(row[i + 1])
    # Vertical neighbours between the letter rows.
    for upper, lower in (("qwertyuiop", "asdfghjkl"), ("asdfghjkl", "zxcvbnm")):
        for i, ch in enumerate(upper):
            for j in (i - 1, i):
                if 0 <= j < len(lower):
                    neighbours.setdefault(ch, set()).add(lower[j])
                    neighbours.setdefault(lower[j], set()).add(ch)
    return {ch: tuple(sorted(ns)) for ch, ns in neighbours.items()}


KEYBOARD_NEIGHBOURS = _keyboard_neighbours()


@dataclass(frozen=True)
class Variant:
    """One lookalike candidate, ranked."""

    domain: str  # Unicode display form
    ascii_domain: str  # IDNA form (what DNS/registration sees)
    technique: str
    detail: str
    risk_score: int
    risk_level: str
    reasons: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "domain": self.domain,
            "ascii_domain": self.ascii_domain,
            "technique": self.technique,
            "detail": self.detail,
            "risk_score": self.risk_score,
            "risk_level": self.risk_level,
            "reasons": list(self.reasons),
        }


def _candidates(parsed: ParsedDomain):
    """Yield ``(label, tld, technique, detail, keyword)`` in priority order."""
    brand, tld = parsed.brand, parsed.tld

    # Homoglyphs first: the most convincing names win de-duplication ties.
    for i, ch in enumerate(brand):
        for repl in HOMOGLYPH_ASCII.get(ch, ()):
            yield brand[:i] + repl + brand[i + 1:], tld, "homoglyph", f"'{ch}' -> '{repl}' at position {i + 1}", None
        uni = HOMOGLYPH_UNICODE.get(ch)
        if uni:
            yield brand[:i] + uni + brand[i + 1:], tld, "homoglyph", f"'{ch}' -> Unicode lookalike U+{ord(uni):04X} at position {i + 1}", None
    for seq, repl in HOMOGLYPH_SEQUENCES.items():
        start = 0
        while (idx := brand.find(seq, start)) != -1:
            yield brand[:idx] + repl + brand[idx + len(seq):], tld, "homoglyph", f"'{seq}' -> '{repl}'", None
            start = idx + 1

    # Brand + keyword combos.
    for keyword in KEYWORDS:
        yield f"{brand}-{keyword}", tld, "keyword", f"brand + '-{keyword}'", keyword
        yield f"{keyword}-{brand}", tld, "keyword", f"'{keyword}-' + brand", keyword
        yield f"{brand}{keyword}", tld, "keyword", f"brand + '{keyword}' glued", keyword

    # Exact brand, other suffixes.
    for other in TLD_SWAPS:
        if other != tld:
            yield brand, other, "tld_swap", f"exact brand on .{other}", None

    # Omission.
    if len(brand) > 2:
        for i, ch in enumerate(brand):
            yield brand[:i] + brand[i + 1:], tld, "omission", f"dropped '{ch}' at position {i + 1}", None

    # Transposition.
    for i in range(len(brand) - 1):
        if brand[i] != brand[i + 1]:
            yield (
                brand[:i] + brand[i + 1] + brand[i] + brand[i + 2:],
                tld, "transposition",
                f"swapped '{brand[i]}' and '{brand[i + 1]}' at positions {i + 1}-{i + 2}",
                None,
            )

    # Keyboard substitution.
    for i, ch in enumerate(brand):
        for repl in KEYBOARD_NEIGHBOURS.get(ch, ()):
            if repl.isalpha():
                yield brand[:i] + repl + brand[i + 1:], tld, "substitution", f"'{ch}' -> neighbouring key '{repl}' at position {i + 1}", None

    # Insertion: doubled letter, then a neighbouring key typed extra.
    for i, ch in enumerate(brand):
        yield brand[: i + 1] + ch + brand[i + 1:], tld, "insertion", f"doubled '{ch}' at position {i + 1}", None
    for i, ch in enumerate(brand):
        for extra in KEYBOARD_NEIGHBOURS.get(ch, ()):
            if extra.isalpha():
                yield brand[: i + 1] + extra + brand[i + 1:], tld, "insertion", f"extra neighbouring key '{extra}' after position {i + 1}", None

    # Hyphenation inside the brand.
    for i in range(1, len(brand)):
        yield f"{brand[:i]}-{brand[i:]}", tld, "hyphenation", f"hyphen after position {i}", None


def generate_variants(
    domain: str | ParsedDomain,
    *,
    techniques: tuple[str, ...] | None = None,
    min_risk: int = 0,
    limit: int | None = None,
) -> list[Variant]:
    """Generate ranked lookalike variants for *domain*.

    Sorted by risk score descending, then domain, so output is stable.
    ``limit`` keeps only the top N after ranking; ``min_risk`` drops
    variants below a score. The original domain is never included.
    """
    parsed = domain if isinstance(domain, ParsedDomain) else parse_domain(domain)
    wanted = set(techniques) if techniques else set(TECHNIQUES)
    unknown = wanted - set(TECHNIQUES)
    if unknown:
        raise ValueError(f"unknown technique(s): {', '.join(sorted(unknown))}")
    if limit is not None and limit < 0:
        raise ValueError("limit must be >= 0")

    best: dict[str, Variant] = {}
    for label, tld, technique, detail, keyword in _candidates(parsed):
        if technique not in wanted or not is_valid_label(label):
            continue
        display = f"{label}.{tld}"
        try:
            ascii_domain = to_ascii_domain(display)
        except UnicodeError:
            continue
        if ascii_domain == parsed.ascii_domain or len(ascii_domain) > 253:
            continue
        score, level, reasons = score_variant(
            brand=parsed.brand,
            variant_label=label,
            tld=tld,
            original_tld=parsed.tld,
            technique=technique,
            keyword=keyword,
        )
        if score < min_risk:
            continue
        variant = Variant(display, ascii_domain, technique, detail, score, level, reasons)
        current = best.get(ascii_domain)
        if current is None or variant.risk_score > current.risk_score:
            best[ascii_domain] = variant

    ranked = sorted(best.values(), key=lambda v: (-v.risk_score, v.ascii_domain, v.technique))
    return ranked[:limit] if limit is not None else ranked

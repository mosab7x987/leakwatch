"""Domain parsing and validation.

Only the registrable brand label plus its suffix are kept: ``www.`` and any
other subdomain are stripped, because lookalike generation works on the
brand itself (``login.example.com`` -> brand ``example``, suffix ``com``).
A small set of well-known two-part public suffixes (``co.uk``, ``com.sa``,
...) is recognised so the brand is not mistaken for ``co``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Two-part public suffixes relevant to the markets this tool targets first,
# plus other common ones. This is deliberately a short list, not a copy of
# the full Public Suffix List.
TWO_PART_SUFFIXES = frozenset(
    {
        "co.uk", "org.uk", "com.sa", "com.ae", "com.eg", "com.jo",
        "com.kw", "com.qa", "com.bh", "com.om", "com.lb", "com.iq",
        "com.tr", "com.br", "com.au", "co.nz", "com.sg", "com.my",
        "co.in", "com.pk", "com.ng", "com.mx", "com.ar", "com.co",
        "com.pe", "com.ua", "com.vn", "com.ph", "com.hk", "com.tw",
        "com.cn", "com.bd", "com.np", "com.lk", "com.et", "com.gh",
        "com.ke", "co.za", "co.il", "co.kr", "co.jp", "com.pl",
    }
)

_LABEL_RE = re.compile(r"^[^\s._-]+(?:-[^\s._-]+)*$")


class InvalidDomain(ValueError):
    """Raised when the input cannot be read as a registrable domain."""


@dataclass(frozen=True)
class ParsedDomain:
    """A normalised registrable domain."""

    brand: str  # Unicode brand label, e.g. "example"
    tld: str  # Suffix, e.g. "com" or "co.uk"
    domain: str  # Unicode display form, e.g. "example.com"
    ascii_domain: str  # IDNA/punycode form used for DNS and HTTP

    @property
    def brand_ascii(self) -> str:
        return self.ascii_domain.rsplit(".", len(self.tld.split(".")))[0]


def to_ascii_domain(domain: str) -> str:
    """Return the IDNA (punycode) form of a Unicode domain."""
    return domain.encode("idna").decode("ascii")


def _validate_label(label: str) -> None:
    if not label:
        raise InvalidDomain("domain contains an empty label")
    if len(label) > 63:
        raise InvalidDomain(f"label {label!r} is longer than 63 characters")
    if label.startswith("-") or label.endswith("-"):
        raise InvalidDomain(f"label {label!r} starts or ends with a hyphen")
    if not _LABEL_RE.match(label):
        raise InvalidDomain(f"label {label!r} contains invalid characters")
    if label.isdigit():
        raise InvalidDomain(f"label {label!r} is all digits")


def parse_domain(raw: str) -> ParsedDomain:
    """Parse user input into a :class:`ParsedDomain`.

    Accepts a bare domain, a URL, a host with a port, a trailing dot, and
    punycode input. Raises :class:`InvalidDomain` for anything else.
    """
    if raw is None or not str(raw).strip():
        raise InvalidDomain("empty domain")

    text = str(raw).strip().lower()
    # Strip scheme, credentials, path/query/fragment, and port.
    if "://" in text:
        text = text.split("://", 1)[1]
    text = text.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if "@" in text:
        text = text.rsplit("@", 1)[1]
    if ":" in text:
        text = text.split(":", 1)[0]
    text = text.rstrip(".")
    if not text or " " in text or "_" in text:
        raise InvalidDomain(f"not a valid domain: {raw!r}")
    if len(text) > 253:
        raise InvalidDomain("domain is longer than 253 characters")

    labels = text.split(".")
    if len(labels) < 2:
        raise InvalidDomain(f"domain needs a brand and a TLD: {raw!r}")

    # Decode punycode labels so generation works on the real characters.
    decoded: list[str] = []
    for label in labels:
        if label.startswith("xn--"):
            try:
                decoded.append(label.encode("ascii").decode("idna"))
            except (UnicodeError, ValueError) as exc:
                raise InvalidDomain(f"invalid punycode label: {label!r}") from exc
        else:
            decoded.append(label)
    labels = decoded

    if len(labels) >= 3 and ".".join(labels[-2:]) in TWO_PART_SUFFIXES:
        tld = ".".join(labels[-2:])
        brand = labels[-3]
    else:
        tld = labels[-1]
        brand = labels[-2]

    _validate_label(brand)
    for part in tld.split("."):
        if len(part) < 2 or not part.isalpha():
            raise InvalidDomain(f"invalid TLD: {tld!r}")
        _validate_label(part)

    domain = f"{brand}.{tld}"
    try:
        ascii_domain = to_ascii_domain(domain)
    except UnicodeError as exc:
        raise InvalidDomain(f"domain cannot be IDNA-encoded: {raw!r}") from exc
    if len(ascii_domain) > 253:
        raise InvalidDomain("IDNA form is longer than 253 characters")
    return ParsedDomain(brand=brand, tld=tld, domain=domain, ascii_domain=ascii_domain)


def is_valid_label(label: str) -> bool:
    """True when *label* is a syntactically valid single DNS label."""
    try:
        _validate_label(label)
        label.encode("idna")
    except (InvalidDomain, UnicodeError):
        return False
    return True

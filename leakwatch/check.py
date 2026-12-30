"""Optional online checks. Nothing here runs unless explicitly requested.

A check is two steps, in order:

1. DNS resolution via :func:`socket.getaddrinfo`. A variant that does not
   resolve is not probed further.
2. An HTTP/HTTPS ``HEAD /`` probe via :mod:`http.client` for variants that
   do resolve, recording the status code and ``Server`` header.

Resolving or answering HTTP proves only that *something* is there. It does
not prove the owner is impersonating anyone; the report says so in its
evidence instead of quietly implying it.
"""

from __future__ import annotations

import http.client
import socket
import ssl
from dataclasses import dataclass
from typing import Callable

from .generate import Variant

USER_AGENT = "leakwatch/0.1 (+brand-exposure check)"


@dataclass(frozen=True)
class CheckResult:
    domain: str
    ascii_domain: str
    technique: str
    risk_score: int
    resolves: bool
    addresses: tuple[str, ...] = ()
    https_status: int | None = None
    http_status: int | None = None
    server: str | None = None
    error: str | None = None

    @property
    def http_responding(self) -> bool:
        return self.https_status is not None or self.http_status is not None

    def to_dict(self) -> dict:
        return {
            "domain": self.domain,
            "ascii_domain": self.ascii_domain,
            "technique": self.technique,
            "risk_score": self.risk_score,
            "resolves": self.resolves,
            "addresses": list(self.addresses),
            "https_status": self.https_status,
            "http_status": self.http_status,
            "server": self.server,
            "error": self.error,
        }


def resolve_domain(ascii_domain: str) -> tuple[str, ...]:
    """Return the sorted unique addresses for *ascii_domain* (may be empty)."""
    try:
        infos = socket.getaddrinfo(ascii_domain, 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        return ()
    return tuple(sorted({info[4][0] for info in infos}))


def probe_http(ascii_domain: str, *, timeout: float = 3.0, use_https: bool = True):
    """``HEAD /`` probe. Returns ``(status, server)`` or ``(None, None)``."""
    conn_cls = http.client.HTTPSConnection if use_https else http.client.HTTPConnection
    kwargs = {"timeout": timeout}
    if use_https:
        kwargs["context"] = ssl.create_default_context()
    conn = None
    try:
        conn = conn_cls(ascii_domain, **kwargs)
        conn.request("HEAD", "/", headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
        response = conn.getresponse()
        response.read()
        return response.status, response.getheader("Server")
    except (OSError, http.client.HTTPException):
        return None, None
    finally:
        if conn is not None:
            conn.close()


Resolver = Callable[[str], tuple[str, ...]]
Prober = Callable[..., tuple[int | None, str | None]]


def check_variants(
    variants: list[Variant],
    *,
    online: bool = False,
    max_checks: int = 50,
    timeout: float = 3.0,
    resolver: Resolver | None = None,
    prober: Prober | None = None,
) -> list[CheckResult]:
    """Check the top ``max_checks`` ranked variants, only when ``online``.

    Offline (the default) returns an empty list and touches no network.
    ``resolver``/``prober`` are injectable so tests never need the network.
    """
    if not online:
        return []
    if max_checks < 0:
        raise ValueError("max_checks must be >= 0")
    resolve = resolver or resolve_domain
    probe = prober or probe_http

    results: list[CheckResult] = []
    for variant in variants[:max_checks]:
        try:
            addresses = tuple(resolve(variant.ascii_domain))
        except Exception as exc:  # a resolver failure is data, not a crash
            results.append(
                CheckResult(
                    variant.domain, variant.ascii_domain, variant.technique,
                    variant.risk_score, resolves=False,
                    error=f"dns: {type(exc).__name__}: {exc}",
                )
            )
            continue
        if not addresses:
            results.append(
                CheckResult(
                    variant.domain, variant.ascii_domain, variant.technique,
                    variant.risk_score, resolves=False, error="dns: no addresses",
                )
            )
            continue
        https_status, server = probe(variant.ascii_domain, timeout=timeout, use_https=True)
        http_status, http_server = probe(variant.ascii_domain, timeout=timeout, use_https=False)
        results.append(
            CheckResult(
                variant.domain, variant.ascii_domain, variant.technique,
                variant.risk_score, resolves=True, addresses=addresses,
                https_status=https_status, http_status=http_status,
                server=server or http_server,
            )
        )
    return results

"""leakwatch: brand exposure / lookalike-domain watcher.

Stdlib only, offline by default. Online DNS/HTTP checks run only when
explicitly requested (``--online`` on the CLI, ``online=True`` in code).
"""

from .check import CheckResult, check_variants
from .domains import InvalidDomain, ParsedDomain, parse_domain
from .generate import Variant, generate_variants
from .report import ExposureReport, build_report

__version__ = "0.1.0"

__all__ = [
    "CheckResult",
    "ExposureReport",
    "InvalidDomain",
    "ParsedDomain",
    "Variant",
    "__version__",
    "build_report",
    "check_variants",
    "generate_variants",
    "parse_domain",
]

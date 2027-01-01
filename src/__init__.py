"""Domain-to-IP lookup using public DNS / DoH resolvers."""

import sys
from pathlib import Path

_wheel = (
    Path(__file__).resolve().parent.parent
    / "vendor"
    / "dnspython-2.8.0-py3-none-any.whl"
)
if __package__ == "src" and _wheel.exists():
    sys.path.insert(0, str(_wheel))

from .lookup import LookupResult, query_domain, query_domains
from .speed import measure_tcp_latency

__all__ = [
    "LookupResult",
    "measure_tcp_latency",
    "query_domain",
    "query_domains",
]
__version__ = "0.2.0"

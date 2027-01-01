from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass, field
from time import monotonic
from typing import Literal

import dns.exception
import dns.resolver

from .resolvers import (
    DEFAULT_DOH_RESOLVERS,
    DnsResolver,
    DohResolver,
    get_dns_resolvers,
)
from .validator import normalize, valid_ip

RECORD_TYPES = ("A", "AAAA")
FALLBACK_TIMEOUT = 2.0


JobKind = Literal["classic", "doh", "system", "os"]


@dataclass
class AddressHit:
    ip: str
    record_type: str
    source: str
    ttl: int = 0


@dataclass
class LookupResult:
    domain: str
    hits: list[AddressHit] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ipv4(self) -> list[str]:
        return unique_ips(hit.ip for hit in self.hits if hit.record_type == "A")

    @property
    def ipv6(self) -> list[str]:
        return unique_ips(hit.ip for hit in self.hits if hit.record_type == "AAAA")

    @property
    def ips(self) -> list[str]:
        return unique_ips(hit.ip for hit in self.hits)


def unique_ips(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            ordered.append(value)
    return ordered


def _classic_resolver(address: str, timeout: float) -> dns.resolver.Resolver:
    stub = dns.resolver.Resolver(configure=False)
    stub.nameservers = [address]
    stub.lifetime = timeout
    stub.timeout = timeout
    return stub


def _query_classic(
    domain: str,
    resolver: DnsResolver,
    record_type: str,
    timeout: float,
) -> list[AddressHit]:
    stub = _classic_resolver(resolver.address, timeout)
    answers = stub.resolve(domain, record_type)
    return [
        AddressHit(
            ip=rdata.address,
            record_type=record_type,
            source=resolver.name,
            ttl=answers.chaining_result.minimum_ttl,
        )
        for rdata in answers
    ]


def _query_doh(
    domain: str,
    resolver: DohResolver,
    record_type: str,
    timeout: float,
) -> list[AddressHit]:
    separator = "&" if "?" in resolver.url else "?"
    url = f"{resolver.url}{separator}name={domain}&type={record_type}"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/dns-json",
            "User-Agent": "dns-query/0.2",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))

    hits: list[AddressHit] = []
    answers = payload.get("Answer") or []
    ttl = min((int(answer.get("TTL", 0)) for answer in answers), default=0)
    for answer in answers:
        if answer.get("type") in (1, 28) and answer.get("data"):
            record = "A" if answer["type"] == 1 else "AAAA"
            if record == record_type and valid_ip(answer["data"], record):
                hits.append(
                    AddressHit(
                        ip=answer["data"],
                        record_type=record,
                        source=resolver.name,
                        ttl=ttl,
                    )
                )
    return hits


def _query_system(
    domain: str,
    record_type: str,
    timeout: float,
) -> list[AddressHit]:
    stub = dns.resolver.Resolver(configure=True)
    stub.lifetime = timeout
    stub.timeout = timeout
    answers = stub.resolve(domain, record_type)
    return [
        AddressHit(
            ip=rdata.address,
            record_type=record_type,
            source="system DNS",
            ttl=answers.chaining_result.minimum_ttl,
        )
        for rdata in answers
    ]


def _query_os_resolver(domain: str, record_type: str) -> list[AddressHit]:
    """Use the OS native resolver (reliable on Windows when UDP DNS to public servers is blocked)."""
    if record_type == "A":
        family = socket.AF_INET
    elif record_type == "AAAA":
        family = socket.AF_INET6
    else:
        return []

    infos = socket.getaddrinfo(domain, None, family, socket.SOCK_STREAM)
    ips = unique_ips(info[4][0] for info in infos)
    return [
        AddressHit(ip=ip, record_type=record_type, source="OS resolver") for ip in ips
    ]


def _run_job(
    kind: JobKind,
    domain: str,
    record_type: str,
    timeout: float,
    resolver: DnsResolver | DohResolver | None,
) -> tuple[list[AddressHit], str | None]:
    label = resolver.name if resolver is not None else kind
    try:
        if kind == "classic" and isinstance(resolver, DnsResolver):
            return _query_classic(domain, resolver, record_type, timeout), None
        if kind == "doh" and isinstance(resolver, DohResolver):
            return _query_doh(domain, resolver, record_type, timeout), None
        if kind == "system":
            return _query_system(domain, record_type, timeout), None
        if kind == "os":
            return _query_os_resolver(domain, record_type), None
    except (
        dns.resolver.NXDOMAIN,
        dns.resolver.NoAnswer,
        dns.resolver.NoNameservers,
        dns.exception.Timeout,
        urllib.error.URLError,
        TimeoutError,
        json.JSONDecodeError,
        OSError,
    ) as exc:
        return [], f"{label} {record_type}: {exc.__class__.__name__}"
    except Exception as exc:  # noqa: BLE001 - keep the CLI running
        return [], f"{label} {record_type}: {exc}"
    return [], f"{label} {record_type}: unknown job"


def provider(source):
    return (
        "local"
        if source in ("system DNS", "OS resolver")
        else source.removesuffix(" DoH")
    )


def _should_stop(result, types, fast):
    if fast:
        return bool(result.hits)
    return all(
        len({provider(h.source) for h in result.hits if h.record_type == kind}) >= 2
        for kind in types
    )


def _timed_job(*args):
    start = monotonic()
    hits, error = _run_job(*args)
    return hits, error, monotonic() - start


def _resolve(
    domain,
    pool,
    *,
    dns_servers=None,
    use_doh=True,
    record_types=RECORD_TYPES,
    timeout=3.0,
    fast=False,
    fallback_timeout=FALLBACK_TIMEOUT,
    full=False,
    strict=False,
    cache=None,
    budget=None,
):
    result = LookupResult(domain)
    types = tuple(record_types)
    jobs = [("classic", r, timeout) for r in get_dns_resolvers(dns_servers, fast=fast)]
    if use_doh and not fast:
        jobs.extend(("doh", r, timeout) for r in DEFAULT_DOH_RESOLVERS)
    jobs.extend([("system", None, fallback_timeout), ("os", None, fallback_timeout)])
    if cache:

        def score(job):
            kind, r, _ = job
            return cache.get(("speed", r.name if r else kind)) or 0.25

        jobs.sort(key=score)
    pending = {}
    missing = []
    for kind, r, limit in jobs:
        label = r.name if r else kind
        for record in types:
            key = ("dns", domain, kind, label, record, limit)
            saved = cache.get(key) if cache and kind != "os" else None
            if saved is None:
                missing.append((kind, r, limit, label, record, key))
            elif saved["error"]:
                result.errors.append(saved["error"])
            else:
                result.hits.extend(
                    AddressHit(ip, record, saved["source"])
                    for ip in saved["ips"]
                    if valid_ip(ip, record)
                )

    def done():
        return not (full or strict) and _should_stop(result, types, fast)

    if not done():
        for kind, r, limit, label, record, key in missing:
            job = pool.submit(
                _timed_job, kind, domain, record, min(limit, budget or limit), r
            )
            pending[job] = (kind, label, key)
        try:
            for future in as_completed(pending, timeout=budget):
                kind, label, key = pending[future]
                hits, error, duration = future.result()
                result.hits.extend(hits)
                if error:
                    result.errors.append(error)
                if cache:
                    cache.put(("speed", label), duration if hits else 10, 300)
                    if kind != "os":
                        ttl = min([300] + [h.ttl for h in hits]) if hits else 15
                        cache.put(
                            key,
                            {
                                "ips": [h.ip for h in hits],
                                "source": hits[0].source if hits else label,
                                "error": error,
                            },
                            ttl,
                        )
                if done():
                    break
        except FuturesTimeout:
            result.errors.append("DNS budget exceeded")
        finally:
            for future in pending:
                future.cancel()
    if strict:
        trusted = {
            ip
            for ip in result.ips
            if len({provider(h.source) for h in result.hits if h.ip == ip}) >= 2
        }
        result.hits = [h for h in result.hits if h.ip in trusted]
        if not trusted:
            result.errors.append("no agreement between providers")
    return result


def query_domain(
    domain,
    dns_servers=None,
    use_doh=True,
    record_types=RECORD_TYPES,
    timeout=3.0,
    workers=12,
    *,
    fast=False,
    fallback_timeout=FALLBACK_TIMEOUT,
    **kwargs,
):
    return query_domains(
        [domain],
        dns_servers=dns_servers,
        use_doh=use_doh,
        record_types=record_types,
        timeout=timeout,
        workers=workers,
        fast=fast,
        fallback_timeout=fallback_timeout,
        **kwargs,
    )[0]


def query_domains(
    domains: Iterable[str], *, domain_workers=8, workers=32, progress=None, **kwargs
):
    ordered = [normalize(d) for d in domains]
    unique = dict.fromkeys(ordered)
    if "record_types" in kwargs:
        kwargs["record_types"] = tuple(kwargs["record_types"])
    pool = ThreadPoolExecutor(max_workers=workers)
    results = {}
    try:
        with ThreadPoolExecutor(max_workers=domain_workers) as coordinators:
            futures = [coordinators.submit(_resolve, d, pool, **kwargs) for d in unique]
            for future in as_completed(futures):
                result = future.result()
                results[result.domain] = result
                if progress:
                    progress(f"DNS {len(results)}/{len(unique)} {result.domain}")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return [results[d] for d in ordered]

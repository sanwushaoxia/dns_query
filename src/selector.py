"""Share DNS and probe results across all output modes."""

import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from statistics import median, pstdev
from time import monotonic

from .cache import Cache
from .lookup import provider, query_domains
from .speed import IpPick, _probe_ip
from .validator import verify


@dataclass
class Selection:
    ranked: list[IpPick]
    selected: IpPick | None
    rejected: list[str]


def select(
    results,
    *,
    check="tcp",
    probes=3,
    workers=16,
    timeout=2.0,
    cache=None,
    progress=None,
    force=False,
):
    samples = {}
    unique = dict.fromkeys(ip for result in results for ip in result.ipv4)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {}
        for ip in unique:
            key = ("tcp", ip, 443, timeout, probes)
            saved = cache.get(key) if cache else None
            if saved:
                samples[ip] = saved
            else:
                pending[pool.submit(_probe_ip, ip, 443, timeout, probes)] = key
        for job in as_completed(pending):
            ip, times = job.result()
            samples[ip] = times
            if cache and times:
                cache.put(pending[job], times, 60)
            if progress:
                progress(f"TCP {len(samples)}/{len(unique)} {ip}")

        def choose(result):
            def rank(ip):
                times = samples[ip]
                sources = {provider(h.source) for h in result.hits if h.ip == ip}
                return (
                    -len(times),
                    -len(sources),
                    median(times) if times else float("inf"),
                    pstdev(times) if times else 0,
                    ip,
                )

            ranked = [
                IpPick(
                    ip,
                    median(samples[ip]) if samples[ip] else None,
                    len(samples[ip]),
                    probes,
                )
                for ip in sorted(result.ipv4, key=rank)
            ]
            rejected = []
            for pick in ranked:
                if not pick.probes_ok:
                    break
                if check == "tcp" or verify(result.domain, pick.ip, check, timeout):
                    return Selection(ranked, pick, rejected)
                rejected.append(pick.ip)
            fallback = (
                IpPick(result.ipv4[0], None, 0, probes)
                if force and ranked and not rejected
                else None
            )
            return Selection(ranked, fallback, rejected)

        choices = {}
        tasks = {pool.submit(choose, r): r.domain for r in results}
        for job in as_completed(tasks):
            domain = tasks[job]
            choices[domain] = job.result()
            if progress:
                progress(f"{check} {len(choices)}/{len(results)} {domain}")
        return choices


def run(domains, args, types, check):
    def log(msg):
        print(msg, file=sys.stderr, flush=True)

    progress = log if args.progress else None
    start = monotonic()
    cache = None
    if not args.no_cache:
        try:
            cache = Cache(args.refresh)
        except (OSError, sqlite3.Error) as exc:
            log(f"Cache unavailable: {exc}")
    try:
        results = query_domains(
            domains,
            dns_servers=args.dns_servers,
            use_doh=not args.no_doh,
            record_types=types,
            timeout=args.timeout,
            domain_workers=args.workers,
            workers=args.dns_workers,
            fast=args.fast,
            full=args.full,
            strict=args.strict,
            budget=args.budget,
            cache=cache,
            progress=progress,
        )
        resolved = monotonic()
        choices = (
            select(
                results,
                check=check,
                probes=args.probes
                or (1 if args.fast and hasattr(args, "action") else 3),
                workers=args.probe_workers,
                timeout=args.probe_timeout,
                cache=cache,
                progress=progress,
                force=getattr(args, "force", False),
            )
            if check
            else {}
        )
        if args.stats:
            log(
                f"DNS {resolved - start:.2f}s, probes {monotonic() - resolved:.2f}s, {len({ip for r in results for ip in r.ipv4})} unique IPv4, {cache.hits if cache else 0} cache hits"
            )
        return results, choices
    finally:
        if cache:
            try:
                cache.close()
            except sqlite3.Error as exc:
                log(f"Cannot save cache: {exc}")

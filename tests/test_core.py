import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import apply, cli, lookup, selector
from src import hostsfile as hosts
from src.cache import Cache
from src.lookup import AddressHit, LookupResult
from src.validator import normalize, valid_ip

A = "192.0.2.1"
B = "192.0.2.2"


def result(name="a.test"):
    return LookupResult(name, [AddressHit(A, "A", "one"), AddressHit(B, "A", "two")])


class HostsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test hosts"
        self.original = (
            b"127.0.0.1 localhost # a.test\r\n192.0.2.2 a.test b.test # note\r\n"
        )
        self.path.write_bytes(self.original)

    def test_roundtrip(self):
        entries = [(A, "a.test")]
        text, removed, bak = hosts.apply_entries(self.path, entries)
        self.assertEqual(bak.read_bytes(), self.original)
        self.assertIn("b.test # note\r\n", text)
        self.assertIn("localhost # a.test", text)
        self.assertEqual(len(removed), 1)
        self.assertEqual(self.path.read_bytes(), text.encode())
        self.assertIsNone(hosts.apply_entries(self.path, entries)[2])
        self.assertTrue(hosts.remove_managed(self.path))
        self.assertFalse(hosts.remove_managed(self.path))
        hosts.restore_hosts(self.path)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_incremental(self):
        block = hosts.render_managed_block([(A, "a.test"), (B, "b.test")])
        text, _ = hosts.merge_hosts(block, [(B, "a.test")])
        self.assertIn("b.test", text)
        self.assertNotIn(A, text)

    def test_markers(self):
        b, e = hosts.BEGIN_MARK, hosts.END_MARK
        for marks in [[b], [e], [e, b], [b, b, e], [b, e, b, e]]:
            with self.subTest(marks=marks), self.assertRaises(ValueError):
                hosts.merge_hosts("\n".join(marks) + "\nkeep", [(A, "a.test")])

    def test_invalid_ip(self):
        with self.assertRaises(ValueError):
            hosts.merge_hosts("", [(A + "\n", "a.test")])

    def test_preview_never_writes(self):
        with (
            patch.object(apply, "resolve_entries", return_value=[(A, "a.test")]),
            patch("sys.stdout"),
            patch("sys.stderr"),
        ):
            self.assertEqual(
                apply.main(["preview", "-y", "--hosts-file", str(self.path), "--diff"]),
                0,
            )
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_failed_update(self):
        with (
            patch.object(apply, "resolve_entries", return_value=[]),
            patch("sys.stderr"),
        ):
            self.assertEqual(
                apply.main(["apply", "-y", "--hosts-file", str(self.path)]), 1
            )
        self.assertEqual(self.path.read_bytes(), self.original)


class LookupTests(unittest.TestCase):
    def test_stop(self):
        r = result()
        r.errors = ["timeout"] * 8
        self.assertFalse(lookup._should_stop(r, ("A", "AAAA"), False))
        self.assertTrue(lookup._should_stop(r, ("A",), False))
        self.assertTrue(lookup._should_stop(r, ("A", "AAAA"), True))
        r.hits.pop()
        self.assertFalse(lookup._should_stop(r, ("A",), False))

    def test_normalize(self):
        self.assertEqual(normalize("EXAMPLE.Com."), "example.com")
        for name in ("a b", "x/", "a..b", "bad\nx", "-foo"):
            with self.assertRaises(ValueError):
                normalize(name)
        self.assertFalse(valid_ip("::1", "A"))
        self.assertTrue(valid_ip("::1", "AAAA"))

    def test_strict(self):
        def fake(kind, domain, record, timeout, resolver):
            return [
                AddressHit(
                    A if kind == "classic" else B,
                    record,
                    resolver.name if resolver else "system DNS",
                )
            ], None

        with patch.object(lookup, "_run_job", side_effect=fake):
            results = lookup.query_domains(
                ["z.test", "a.test", "Z.TEST"],
                strict=True,
                use_doh=False,
                record_types=["A"],
            )
        self.assertEqual([r.domain for r in results], ["z.test", "a.test", "z.test"])
        self.assertEqual(results[0].ips, [A])

    def test_no_shared_resolver(self):
        a = lookup._classic_resolver(A, 1)
        lookup._classic_resolver(A, 4)
        self.assertEqual(a.timeout, 1)

    def test_cache(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch("src.cache.network", return_value=["one"]) as route,
        ):
            path = Path(d) / "db"
            cache = Cache(path=path)
            cache.put("a", 42, 60)
            cache.put("b", 2, 0)
            cache.close()
            cache = Cache(path=path)
            self.assertEqual(cache.get("a"), 42)
            self.assertIsNone(cache.get("b"))
            cache.close()
            route.return_value = ["two"]
            cache = Cache(path=path)
            self.assertIsNone(cache.get("a"))
            cache.close()


class ProbeTests(unittest.TestCase):
    def test_shared(self):
        results = [result(), result("b.test")]
        with patch.object(
            selector,
            "_probe_ip",
            side_effect=lambda ip, *_: (ip, [4, 5, 7] if ip == A else [1]),
        ) as probe:
            choices = selector.select(results)
            self.assertEqual(
                json.loads(cli.render_json(results, choices))[0]["fastest_ipv4"], A
            )
            self.assertIn(A, cli.render_hosts(results, choices))
            self.assertIn("[selected]", cli.render_table(results, choices))
            self.assertEqual(probe.call_count, 2)

    def test_no_fallback(self):
        with patch("src.speed._tcp_handshake", side_effect=TimeoutError):
            self.assertIsNone(selector.select([result()])["a.test"].selected)
            self.assertEqual(
                selector.select([result()], force=True)["a.test"].selected.probes_ok, 0
            )

    def test_domain_specific_tls(self):
        with (
            patch("src.speed._tcp_handshake", return_value=5),
            patch.object(
                selector,
                "verify",
                side_effect=lambda d, ip, *_: d == "a.test" and ip == B,
            ),
        ):
            choices = selector.select(
                [result(), result("b.test")], check="tls", force=True
            )
            self.assertEqual(choices["a.test"].selected.ip, B)
            self.assertIsNone(choices["b.test"].selected)


class RegressionTests(unittest.TestCase):
    def test_bom_and_comment(self):
        text = "\ufeff" + A + " a.test # c\r\n"
        updated, _ = hosts.merge_hosts(text, [(B, "a.test")])
        self.assertTrue(updated.startswith("\ufeff# c\r\n"))
        self.assertEqual(hosts.merge_hosts(updated, [(B, "a.test")])[0], updated)

    def test_full_and_cached_dns(self):
        def fake(kind, domain, record, timeout, resolver):
            if kind == "classic":
                return [AddressHit(A, record, resolver.name, 60)], None
            return [], "timeout"

        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(lookup, "_run_job", side_effect=fake) as job,
        ):
            cache = Cache(path=Path(d) / "test")
            try:
                first = lookup.query_domain(
                    "a.test", use_doh=False, record_types=["A"], cache=cache, full=True
                )
                self.assertEqual(job.call_count, 8)
                job.reset_mock()
                second = lookup.query_domain(
                    "a.test", use_doh=False, record_types=["A"], cache=cache
                )
                self.assertEqual(first.ips, second.ips)
                job.assert_not_called()
            finally:
                cache.close()

    def test_doh_filter(self):
        with patch("src.lookup.urllib.request.urlopen") as request:
            request.return_value.__enter__.return_value.read.return_value = json.dumps(
                {
                    "Answer": [
                        {"type": 1, "data": A, "TTL": 42},
                        {"type": 1, "data": "::1", "TTL": 55},
                        {"type": 28, "data": "::1", "TTL": 55},
                    ]
                }
            ).encode()
            hits = lookup._query_doh(
                "example.org", lookup.DEFAULT_DOH_RESOLVERS[0], "A", 1
            )
            self.assertEqual([(h.ip, h.ttl) for h in hits], [(A, 42)])

    def test_deadline(self):
        with (
            patch("src.lookup.as_completed", side_effect=lookup.FuturesTimeout),
            patch("src.lookup._run_job", return_value=([], None)),
            lookup.ThreadPoolExecutor(max_workers=1) as pool,
        ):
            r = lookup._resolve("a.test", pool, budget=0.01)
        self.assertIn("DNS budget exceeded", r.errors)

    def test_cached_probe_reuse(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch("src.speed._tcp_handshake", return_value=2) as measure,
        ):
            cache = Cache(path=Path(d) / "db")
            try:
                selector.select([result()], cache=cache)
                selector.select([result("b.test")], cache=cache)
                self.assertEqual(measure.call_count, 6)
            finally:
                cache.close()

"""Online-check and CLI tests. No network: socket/HTTP are always mocked."""

import contextlib
import io
import json
import socket
import unittest
from unittest import mock

from leakwatch import check as check_mod
from leakwatch.check import check_variants, probe_http, resolve_domain
from leakwatch.cli import main
from leakwatch.generate import generate_variants


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class CheckVariantsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.variants = generate_variants("example.com", limit=10)

    def test_offline_returns_empty_and_never_resolves(self):
        resolver = mock.Mock(side_effect=AssertionError("network touched"))
        self.assertEqual(check_variants(self.variants, resolver=resolver), [])
        resolver.assert_not_called()

    def test_online_resolving_variant_is_probed(self):
        resolver = mock.Mock(return_value=("203.0.113.7",))
        prober = mock.Mock(side_effect=[(200, "nginx"), (301, None)])
        results = check_variants(
            self.variants[:1], online=True, resolver=resolver, prober=prober
        )
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].resolves)
        self.assertEqual(results[0].addresses, ("203.0.113.7",))
        self.assertEqual(results[0].https_status, 200)
        self.assertEqual(results[0].http_status, 301)
        self.assertEqual(results[0].server, "nginx")
        self.assertTrue(results[0].http_responding)
        self.assertEqual(prober.call_count, 2)

    def test_online_non_resolving_variant_is_not_probed(self):
        resolver = mock.Mock(return_value=())
        prober = mock.Mock(side_effect=AssertionError("probed a dead name"))
        results = check_variants(
            self.variants[:3], online=True, resolver=resolver, prober=prober
        )
        self.assertEqual(len(results), 3)
        self.assertTrue(all(not r.resolves for r in results))
        prober.assert_not_called()

    def test_max_checks_respected(self):
        resolver = mock.Mock(return_value=())
        results = check_variants(
            self.variants, online=True, max_checks=4, resolver=resolver,
            prober=mock.Mock(),
        )
        self.assertEqual(len(results), 4)
        self.assertEqual(resolver.call_count, 4)

    def test_resolver_exception_is_recorded_not_raised(self):
        resolver = mock.Mock(side_effect=OSError("boom"))
        results = check_variants(
            self.variants[:1], online=True, resolver=resolver, prober=mock.Mock()
        )
        self.assertFalse(results[0].resolves)
        self.assertIn("boom", results[0].error)


class ResolveAndProbeTests(unittest.TestCase):
    def test_resolve_domain_collects_unique_sorted_addresses(self):
        infos = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("203.0.113.9", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("203.0.113.7", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("203.0.113.7", 443)),
        ]
        with mock.patch.object(check_mod.socket, "getaddrinfo", return_value=infos) as gai:
            self.assertEqual(resolve_domain("example-login.com"),
                             ("203.0.113.7", "203.0.113.9"))
        gai.assert_called_once()

    def test_resolve_domain_dns_failure_is_empty(self):
        with mock.patch.object(
            check_mod.socket, "getaddrinfo",
            side_effect=socket.gaierror("Name or service not known"),
        ):
            self.assertEqual(resolve_domain("nope.invalid"), ())

    def test_probe_http_https(self):
        response = mock.Mock(status=200)
        response.getheader.return_value = "nginx"
        conn = mock.Mock()
        conn.getresponse.return_value = response
        with mock.patch("http.client.HTTPSConnection", return_value=conn) as cls:
            status, server = probe_http("example-login.com", timeout=1.5, use_https=True)
        self.assertEqual((status, server), (200, "nginx"))
        cls.assert_called_once()
        conn.request.assert_called_once()
        self.assertEqual(conn.request.call_args.args[:2], ("HEAD", "/"))
        conn.close.assert_called_once()

    def test_probe_http_failure_is_none(self):
        with mock.patch("http.client.HTTPConnection", side_effect=OSError("refused")):
            self.assertEqual(
                probe_http("example-login.com", use_https=False), (None, None)
            )


class CliTests(unittest.TestCase):
    def test_generate_human_output(self):
        code, out, _ = run_cli(["generate", "example.com", "--limit", "5"])
        self.assertEqual(code, 0)
        self.assertIn("Lookalike variants for example.com", out)
        self.assertIn("RISK", out)

    def test_generate_json_output(self):
        code, out, _ = run_cli(["generate", "example.com", "--limit", "5", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["domain"], "example.com")
        self.assertEqual(data["count"], 5)
        self.assertIn("risk_score", data["variants"][0])

    def test_generate_technique_and_min_risk_flags(self):
        code, out, _ = run_cli(
            ["generate", "example.com", "--technique", "keyword",
             "--min-risk", "90", "--json"]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertTrue(data["variants"])
        self.assertTrue(all(v["technique"] == "keyword" for v in data["variants"]))

    def test_check_offline_json(self):
        code, out, _ = run_cli(["check", "example.com", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertFalse(data["online"])
        self.assertLessEqual(data["score"], 45)
        self.assertEqual(data["checks"], [])
        self.assertTrue(data["evidence"])

    def test_check_offline_touches_no_network(self):
        with mock.patch.object(
            check_mod.socket, "getaddrinfo",
            side_effect=AssertionError("network touched"),
        ):
            code, out, _ = run_cli(["check", "example.com"])
        self.assertEqual(code, 0)
        self.assertIn("[offline]", out)
        self.assertIn("Evidence:", out)

    def test_check_online_flag_is_passed_through(self):
        with mock.patch("leakwatch.cli.check_variants", return_value=[]) as checker:
            code, out, _ = run_cli(["check", "example.com", "--online", "--max-checks", "7"])
        self.assertEqual(code, 0)
        self.assertIn("[online]", out)
        self.assertTrue(checker.call_args.kwargs["online"])
        self.assertEqual(checker.call_args.kwargs["max_checks"], 7)

    def test_invalid_domain_exit_code_2(self):
        code, _, err = run_cli(["generate", "not a domain"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)

    def test_version_flag(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as ctx:
                main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("leakwatch", out.getvalue())


if __name__ == "__main__":
    unittest.main()

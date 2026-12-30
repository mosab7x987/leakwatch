import unittest

from leakwatch.check import CheckResult
from leakwatch.domains import parse_domain
from leakwatch.generate import generate_variants
from leakwatch.report import OFFLINE_CAP, build_report, exposure_level
from leakwatch.risk import levenshtein, risk_level, score_variant


class RiskTests(unittest.TestCase):
    def test_levenshtein(self):
        self.assertEqual(levenshtein("example", "example"), 0)
        self.assertEqual(levenshtein("example", "exmple"), 1)
        self.assertEqual(levenshtein("", "abc"), 3)
        self.assertEqual(levenshtein("kitten", "sitting"), 3)

    def test_risk_level_boundaries(self):
        self.assertEqual(risk_level(85), "critical")
        self.assertEqual(risk_level(84), "high")
        self.assertEqual(risk_level(70), "high")
        self.assertEqual(risk_level(50), "medium")
        self.assertEqual(risk_level(30), "low")
        self.assertEqual(risk_level(29), "minimal")

    def test_credential_keyword_scores_above_plain_keyword(self):
        login, _, _ = score_variant(
            brand="example", variant_label="example-login", tld="com",
            original_tld="com", technique="keyword", keyword="login",
        )
        support, _, _ = score_variant(
            brand="example", variant_label="example-support", tld="com",
            original_tld="com", technique="keyword", keyword="support",
        )
        self.assertGreater(login, support)

    def test_risky_tld_scores_above_plain_tld(self):
        xyz, _, reasons = score_variant(
            brand="example", variant_label="example", tld="xyz",
            original_tld="com", technique="tld_swap",
        )
        net, _, _ = score_variant(
            brand="example", variant_label="example", tld="net",
            original_tld="com", technique="tld_swap",
        )
        self.assertGreater(xyz, net)
        self.assertTrue(any("xyz" in r for r in reasons))

    def test_score_capped_and_explained(self):
        score, level, reasons = score_variant(
            brand="example", variant_label="example-login", tld="xyz",
            original_tld="com", technique="keyword", keyword="login",
        )
        self.assertLessEqual(score, 100)
        self.assertEqual(level, "critical")
        self.assertGreaterEqual(len(reasons), 2)

    def test_unknown_technique_raises(self):
        with self.assertRaises(ValueError):
            score_variant(
                brand="example", variant_label="x", tld="com",
                original_tld="com", technique="nope",
            )


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parsed = parse_domain("example.com")
        cls.variants = generate_variants(cls.parsed)

    def test_offline_score_is_capped(self):
        report = build_report(self.parsed, self.variants)
        self.assertLessEqual(report.score, OFFLINE_CAP)
        self.assertEqual(report.level, "medium")
        self.assertFalse(report.online)

    def test_offline_evidence_says_capped(self):
        report = build_report(self.parsed, self.variants)
        self.assertTrue(any("offline" in e and "capped" in e for e in report.evidence))

    def test_counts_add_up(self):
        report = build_report(self.parsed, self.variants)
        self.assertEqual(sum(report.counts_by_technique.values()), report.variant_count)
        self.assertEqual(sum(report.counts_by_level.values()), report.variant_count)

    def test_top_variants_are_the_highest_risk(self):
        report = build_report(self.parsed, self.variants, top=5)
        self.assertEqual(len(report.top_variants), 5)
        self.assertEqual(report.top_variants[0].risk_score, self.variants[0].risk_score)

    def test_online_live_keyword_raises_score(self):
        checks = [
            CheckResult(
                domain="example-login.com", ascii_domain="example-login.com",
                technique="keyword", risk_score=90, resolves=True,
                addresses=("203.0.113.7",), https_status=200, http_status=200,
                server="nginx",
            ),
            CheckResult(
                domain="example-secure.com", ascii_domain="example-secure.com",
                technique="keyword", risk_score=90, resolves=True,
                addresses=("203.0.113.8",), https_status=200,
            ),
        ]
        offline = build_report(self.parsed, self.variants)
        online = build_report(self.parsed, self.variants, checks, online=True)
        self.assertGreater(online.score, offline.score)
        self.assertEqual(online.score_breakdown["keyword_live"], 10)
        self.assertTrue(any("resolve" in e for e in online.evidence))

    def test_online_nothing_resolving_adds_nothing(self):
        checks = [
            CheckResult(
                domain="example-login.com", ascii_domain="example-login.com",
                technique="keyword", risk_score=90, resolves=False,
                error="dns: no addresses",
            )
        ]
        online = build_report(self.parsed, self.variants, checks, online=True)
        self.assertEqual(online.score_breakdown["confirmed_resolving"], 0)
        self.assertEqual(online.score_breakdown["live_http"], 0)
        self.assertEqual(online.score_breakdown["keyword_live"], 0)

    def test_empty_variant_report(self):
        report = build_report(self.parsed, [])
        self.assertEqual(report.score, 0)
        self.assertEqual(report.level, "minimal")

    def test_exposure_level_boundaries(self):
        self.assertEqual(exposure_level(75), "critical")
        self.assertEqual(exposure_level(55), "high")
        self.assertEqual(exposure_level(35), "medium")
        self.assertEqual(exposure_level(15), "low")
        self.assertEqual(exposure_level(14), "minimal")

    def test_report_to_dict_is_json_shaped(self):
        d = build_report(self.parsed, self.variants).to_dict()
        for key in ("domain", "score", "level", "score_breakdown",
                    "evidence", "top_variants", "checks"):
            self.assertIn(key, d)


if __name__ == "__main__":
    unittest.main()

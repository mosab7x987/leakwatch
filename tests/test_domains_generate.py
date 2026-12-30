import unittest

from leakwatch.domains import InvalidDomain, parse_domain
from leakwatch.generate import TECHNIQUES, generate_variants


def domains(variants):
    return {v.domain for v in variants}


class ParseDomainTests(unittest.TestCase):
    def test_bare_domain(self):
        p = parse_domain("example.com")
        self.assertEqual((p.brand, p.tld, p.domain), ("example", "com", "example.com"))

    def test_url_with_path_and_port(self):
        p = parse_domain("https://www.example.com:8443/login?next=/")
        self.assertEqual(p.domain, "example.com")

    def test_subdomain_stripped(self):
        self.assertEqual(parse_domain("login.secure.example.com").brand, "example")

    def test_uppercase_and_trailing_dot(self):
        self.assertEqual(parse_domain("EXAMPLE.COM.").domain, "example.com")

    def test_two_part_suffix_uk(self):
        p = parse_domain("www.example.co.uk")
        self.assertEqual((p.brand, p.tld), ("example", "co.uk"))

    def test_two_part_suffix_saudi(self):
        p = parse_domain("example.com.sa")
        self.assertEqual((p.brand, p.tld), ("example", "com.sa"))

    def test_punycode_decoded(self):
        p = parse_domain("xn--eample-bsf.com")  # e + Cyrillic ha + ample
        self.assertEqual(p.ascii_domain, "xn--eample-bsf.com")
        self.assertNotEqual(p.brand, "example")

    def test_arabic_brand(self):
        p = parse_domain("مثال.com")
        self.assertEqual(p.brand, "مثال")
        self.assertTrue(p.ascii_domain.startswith("xn--"))

    def test_invalid_inputs(self):
        for raw in ("", "example", "exa mple.com", "exa_mple.com", "-example.com",
                    "example-.com", "example.123", "12345.com", "example.c"):
            with self.subTest(raw=raw):
                with self.assertRaises(InvalidDomain):
                    parse_domain(raw)


class GenerateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.variants = generate_variants("example.com")
        cls.domains = domains(cls.variants)

    def test_original_excluded(self):
        self.assertNotIn("example.com", self.domains)

    def test_deterministic(self):
        again = generate_variants("example.com")
        self.assertEqual(
            [(v.ascii_domain, v.risk_score) for v in self.variants],
            [(v.ascii_domain, v.risk_score) for v in again],
        )

    def test_no_duplicate_ascii_domains(self):
        ascii_domains = [v.ascii_domain for v in self.variants]
        self.assertEqual(len(ascii_domains), len(set(ascii_domains)))

    def test_ranked_by_risk_descending(self):
        scores = [v.risk_score for v in self.variants]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_all_techniques_present(self):
        self.assertEqual({v.technique for v in self.variants}, set(TECHNIQUES))

    def test_omission(self):
        self.assertIn("exmple.com", self.domains)

    def test_transposition(self):
        self.assertIn("exmaple.com", self.domains)

    def test_keyboard_substitution(self):
        self.assertIn("rxample.com", self.domains)  # e -> neighbouring r

    def test_insertion_doubled_letter(self):
        self.assertIn("exxample.com", self.domains)

    def test_homoglyph_ascii(self):
        self.assertIn("examp1e.com", self.domains)  # l -> 1

    def test_homoglyph_unicode_has_punycode(self):
        unicode_variants = [v for v in self.variants if v.ascii_domain.startswith("xn--")]
        self.assertTrue(unicode_variants)
        self.assertTrue(all(v.technique == "homoglyph" for v in unicode_variants))

    def test_homoglyph_sequence_rn_to_m(self):
        self.assertIn("modem.com", domains(generate_variants("modern.com")))

    def test_hyphenation(self):
        self.assertIn("ex-ample.com", self.domains)

    def test_tld_swaps_including_arab_cctld(self):
        for expected in ("example.net", "example.io", "example.sa", "example.xyz"):
            self.assertIn(expected, self.domains)

    def test_keyword_patterns(self):
        for expected in ("example-login.com", "login-example.com", "examplelogin.com",
                         "example-secure.com", "example-verify.com"):
            self.assertIn(expected, self.domains)

    def test_romanised_arabic_keyword_for_latin_brand(self):
        self.assertIn("example-dukhul.com", self.domains)
        self.assertIn("example-hisab.com", self.domains)

    def test_no_mixed_script_keyword_labels(self):
        # IDNA bidi rules forbid Latin+Arabic in one label; such names must
        # never be emitted as if they were registrable.
        keyword = [v for v in self.variants if v.technique == "keyword"]
        self.assertTrue(all(v.ascii_domain == v.domain for v in keyword))

    def test_arabic_keyword_for_arabic_brand(self):
        arabic = domains(generate_variants("مثال.com"))
        self.assertIn("مثال-دخول.com", arabic)
        self.assertIn("مثال-حساب.com", arabic)

    def test_technique_filter(self):
        only = generate_variants("example.com", techniques=("omission",))
        self.assertTrue(only)
        self.assertTrue(all(v.technique == "omission" for v in only))

    def test_unknown_technique_raises(self):
        with self.assertRaises(ValueError):
            generate_variants("example.com", techniques=("nope",))

    def test_limit_and_min_risk(self):
        self.assertEqual(len(generate_variants("example.com", limit=5)), 5)
        high = generate_variants("example.com", min_risk=90)
        self.assertTrue(high)
        self.assertTrue(all(v.risk_score >= 90 for v in high))

    def test_short_brands_do_not_crash(self):
        self.assertTrue(generate_variants("ab.com"))
        self.assertTrue(generate_variants("a.com"))

    def test_variant_to_dict_shape(self):
        d = self.variants[0].to_dict()
        self.assertEqual(
            set(d),
            {"domain", "ascii_domain", "technique", "detail",
             "risk_score", "risk_level", "reasons"},
        )
        self.assertTrue(d["reasons"])


if __name__ == "__main__":
    unittest.main()

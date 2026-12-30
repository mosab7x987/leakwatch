![leakwatch](cover.webp)

# leakwatch

مراقب تعرّض العلامة التجارية والنطاقات المقلِّدة: يولّد النطاقات الشبيهة
بنطاقك (أخطاء إملائية، أحرف متشابهة بصرياً، تركيبات مثل `example-login`،
وكلمات عربية ومعرّبة مثل `example-dukhul` و`مثال-دخول`)، يرتّبها حسب
الخطورة، ويعطيك تقرير تعرّض بدرجة وأدلة واضحة. يعمل دون إنترنت افتراضياً،
ولا يفحص DNS أو HTTP إلا إذا طلبت ذلك صراحةً بـ `--online`. مكتبة قياسية
فقط، بدون أي اعتماديات.

Brand exposure / lookalike-domain watcher. It generates the domains an
impersonator would plausibly register against a brand — typosquats,
homoglyphs, brand+keyword combos in English, Arabic, and romanised Arabic —
ranks them by risk with a reason for every score, and produces an exposure
report whose evidence is printed next to the number. Offline by default;
DNS/HTTP checks run only behind an explicit `--online` flag. Python 3.10+,
standard library only, zero dependencies.

This is the domain layer of brand monitoring: it answers "which lookalike
names exist or could exist, and how convincing are they?" It does not search
leak sites or the dark web.

## Quick start

```bash
git clone <this-repo> && cd leakwatch
python -m leakwatch generate example.com
python -m leakwatch check example.com            # offline report
python -m leakwatch check example.com --online   # + DNS resolution and HTTP probe
python -m leakwatch check example.com --json     # machine-readable
```

No install step is needed to run it from the repo. `pip install .` also
works and provides a `leakwatch` command.

## Sample output (real run)

```text
$ python -m leakwatch generate example.com --limit 12
Lookalike variants for example.com (top 12 by risk)
RISK  LEVEL     TECHNIQUE      DOMAIN
  93  critical  homoglyph      3xample.com
  93  critical  homoglyph      ex4mple.com
  93  critical  homoglyph      examp1e.com
  93  critical  homoglyph      exampie.com
  93  critical  homoglyph      exampl3.com
  93  critical  homoglyph      eхample.com  (xn--eample-bsf.com)
  93  critical  homoglyph      examрle.com  (xn--examle-erf.com)
  93  critical  homoglyph      examplе.com  (xn--exampl-8of.com)
  93  critical  homoglyph      exaмple.com  (xn--exaple-kqf.com)
  93  critical  homoglyph      exаmple.com  (xn--exmple-4nf.com)
  93  critical  homoglyph      еxample.com  (xn--xample-2of.com)
  90  critical  keyword        account-example.com
```

```text
$ python -m leakwatch check example.com --top 5
Exposure report for example.com [offline]
Score: 45/100 (medium)
Breakdown: critical_variants=20, keyword_surface=10, homoglyph_surface=10, tld_surface=5
Variants generated: 197 (homoglyph=12, hyphenation=6, insertion=30, keyword=84, omission=7, substitution=24, tld_swap=28, transposition=6)

Evidence:
  - 72 of 197 variants score >= 85 (critical) on name alone; top: 3xample.com (93)
  - 84 brand+keyword combos (login/secure/verify, romanised Arabic, and Arabic-script where the brand's script allows it); top: account-example.com (90)
  - 12 homoglyph variants render like the brand; e.g. eхample.com -> xn--eample-bsf.com
  - the exact brand on 28 other suffixes (incl. Arab ccTLDs) would read as the same name; registration status was not checked offline
  - offline run: score is impersonation surface only and is capped at 45/100; re-run with --online to confirm what exists

Top 5 variants by risk:
RISK  LEVEL     TECHNIQUE      DOMAIN
  93  critical  homoglyph      3xample.com
  93  critical  homoglyph      ex4mple.com
  93  critical  homoglyph      examp1e.com
  93  critical  homoglyph      exampie.com
  93  critical  homoglyph      exampl3.com
```

## What it generates

| Technique | Example for `example.com` |
|---|---|
| omission | `exmple.com` |
| transposition | `exmaple.com` |
| substitution (QWERTY neighbour keys) | `rxample.com` |
| insertion (doubled letter / extra neighbour key) | `exxample.com` |
| homoglyph (ASCII `l→1`, `m→rn`; Unicode Cyrillic lookalikes with punycode) | `examp1e.com`, `eхample.com` |
| hyphenation | `ex-ample.com` |
| TLD swaps (incl. Arab ccTLDs `.sa .ae .eg .jo .kw .qa …`) | `example.net`, `example.sa`, `example.xyz` |
| brand+keyword (English, Arabic, romanised Arabic) | `example-login.com`, `login-example.com`, `examplelogin.com`, `example-dukhul.com`, `مثال-دخول.com` |

Input can be a bare domain, a URL, or a host with subdomains/port —
`https://www.example.com:8443/login` is read as brand `example`, suffix
`com`. Two-part suffixes such as `co.uk` and `com.sa` are recognised, and
punycode input is decoded before generation.

One real constraint worth knowing: IDNA bidi rules forbid mixing Latin and
Arabic script in a single label, so `example-دخول.com` cannot be registered
at all. Against a Latin brand the registrable form is romanised Arabic
(`example-dukhul.com`); Arabic-script keywords combine with Arabic-script
brands (`مثال-دخول.com`). leakwatch drops invalid mixed-script names instead
of emitting them as fake variants.

## Risk ranking

Each variant scores 0–100 for one narrow question: *if this name were
registered and pointed at a lookalike page, how convincing would the name
alone be?* The score is built from a per-technique base (homoglyph 88,
TLD swap 82, omission/transposition 79, substitution 75, keyword 74,
insertion 71, hyphenation 63) plus explained adjustments: credential/money
keywords (`login`, `verify`, `حساب`, `hisab`, …) +10, containing the exact
brand string +6, one edit from the brand +5, cheap/abused TLDs
(`.xyz`, `.top`, `.click`, …) +3. Every variant carries its `reasons`, so
the ranking can be audited line by line. Levels: critical ≥85, high ≥70,
medium ≥50, low ≥30.

## Exposure score

The report separates two measurements and shows both:

- **Impersonation surface** (offline, always available): critical-variant
  count, keyword surface, homoglyph surface, TLD surface. This part caps
  the total at **45/100** — an offline run can never claim more than
  "medium", because nothing has been confirmed to exist.
- **Confirmed presence** (only with `--online`): variants that actually
  resolve in DNS (up to +30), answer HTTP/HTTPS `HEAD /` (up to +15), and
  credential-keyword variants that resolve (+10). Only this part can push a
  report into high/critical.

`--online` checks the top 50 ranked variants by default
(`--max-checks N`, `--timeout SECONDS`). A variant that does not resolve is
not probed further. Resolving or answering HTTP proves a host exists; it
does not prove impersonation, and page content is not inspected — the
report states this in its evidence rather than implying otherwise.

## CLI reference

```text
python -m leakwatch generate DOMAIN [--limit N] [--min-risk N]
                                    [--technique NAME ...] [--json]
python -m leakwatch check DOMAIN [--online] [--max-checks N]
                                 [--timeout SECONDS] [--top N] [--json]
```

`--limit 0` means all variants. Exit code 0 on success, 2 on invalid input.

## Library use

```python
from leakwatch import parse_domain, generate_variants, check_variants, build_report

parsed = parse_domain("https://www.example.com/login")
variants = generate_variants(parsed)                 # ranked, offline
checks = check_variants(variants, online=False)      # [] — no network
report = build_report(parsed, variants, checks, online=False)
print(report.score, report.level)
for line in report.evidence:
    print("-", line)
```

## Honest limits

- The variant list is a strong candidate set, not an exhaustive one. It
  does not generate subdomain tricks (`example.com.evil-host.tld`), path
  tricks, bitsquatting, or combos of two techniques at once
  (`examp1e-login.com`).
- Keyboard substitution/insertion models a QWERTY layout only.
- The two-part suffix list (`co.uk`, `com.sa`, …) is a short built-in set,
  not the full Public Suffix List; an unlisted two-part suffix will be read
  as brand + TLD.
- Offline mode knows nothing about registration status. `--online` checks
  DNS resolution and an HTTP `HEAD`, not WHOIS/registration, TLS
  certificates, page content, or mail records (MX/SPF) — a registered but
  non-resolving lookalike will look absent.
- DNS resolution uses the system resolver; its timeout is the resolver's,
  not `--timeout` (which bounds the HTTP probe).
- Scores are a transparent heuristic for triage, calibrated by the rules
  above — not a measured probability of attack.

## Tests

64 unit tests, no network (socket and HTTP are mocked):

```bash
python -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Mosab Ammar Al Ahmed.

#!/usr/bin/env python3
"""Pre-review audit for slidevaulte.com.

Run from anywhere:
    python3 tools/preflight-adsense.py

The script is read-only. It is meant to catch the issues we can detect locally
BEFORE Google tells us about them: policy-page accuracy, ad/ads.txt setup,
duplicate or thin pages, broken structured data, near-duplicate templates,
literal unicode escapes, and navigation consistency.
"""

from __future__ import annotations

import itertools
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUB_ID = "pub-6730005742175239"

PUBLIC_DIRS = ["templates", "blog", "tools", "about", "contact", "privacy", "license"]
EXCLUDE_PARTS = {"marketing", "__pycache__", ".git"}


def public_html_files() -> list[Path]:
    files = [ROOT / "index.html"]
    for d in PUBLIC_DIRS:
        base = ROOT / d
        if not base.exists():
            continue
        files.extend(p for p in base.rglob("index.html") if not (set(p.parts) & EXCLUDE_PARTS))
    return sorted(p for p in files if p.is_file() and p.name != "404.html")


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def visible_text(path: Path) -> str:
    p = VisibleText()
    p.feed(path.read_text(encoding="utf-8", errors="replace"))
    return " ".join(" ".join(p.parts).split())


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+", text.lower())


def ngrams(tokens: list[str], n: int = 5) -> set[tuple[str, ...]]:
    if len(tokens) < n:
        return set()
    return set(zip(*[tokens[i:] for i in range(n)]))


def title_meta(html: str) -> tuple[str, str]:
    t = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    d = re.search(r'<meta\s+name="description"\s+content="(.*?)"', html, re.I | re.S)
    clean = lambda s: " ".join(re.sub(r"<[^>]+>", "", s or "").split())
    return clean(t.group(1) if t else ""), clean(d.group(1) if d else "")


def fail(msg: str) -> None:
    print(f"[FAIL] {msg}")


def warn(msg: str) -> None:
    print(f"[WARN] {msg}")


def ok(msg: str) -> None:
    print(f"[PASS] {msg}")


def main() -> int:
    files = public_html_files()
    issues = 0
    print(f"Public HTML pages scanned: {len(files)}")
    print("-" * 72)

    # 1. ads.txt
    ads = ROOT / "ads.txt"
    if not ads.exists():
        fail("ads.txt missing")
        issues += 1
    else:
        line = ads.read_text(encoding="utf-8").strip()
        if line == f"google.com, {PUB_ID}, DIRECT, f08c47fec0942fa0":
            ok("ads.txt has the correct publisher entry")
        else:
            fail(f"ads.txt content unexpected: {line}")
            issues += 1

    # 2. Ad code ONLY on content pages, never on navigation/utility screens.
    # Google Inventory Value policy forbids ads on navigation, alerts, dead-end
    # and low-value screens. The old check ("ad code on every page") was wrong.
    ad_script = "adsbygoogle.js"
    utility = {
        "about/index.html", "contact/index.html", "privacy/index.html",
        "license/index.html", "blog/index.html", "tools/index.html",
        "templates/business/index.html", "templates/marketing/index.html",
        "templates/startup/index.html", "templates/sales/index.html",
        "templates/education/index.html", "templates/healthcare/index.html",
        "404.html",
    }
    utility_with_ads: list[str] = []
    content_missing: list[str] = []
    for p in files:
        rel = p.relative_to(ROOT).as_posix()
        has_ad = ad_script in p.read_text(encoding="utf-8")
        if rel in utility:
            if has_ad:
                utility_with_ads.append(rel)
        elif not has_ad:
            content_missing.append(rel)
    not_found = ROOT / "404.html"
    if not_found.exists() and ad_script in not_found.read_text(encoding="utf-8"):
        utility_with_ads.append("404.html")
    if utility_with_ads:
        fail("ad code found on navigation/utility screen(s): "
             + ", ".join(sorted(set(utility_with_ads))))
        issues += 1
    else:
        ok(f"no ad code on {len(utility)} navigation/utility screens")
    if content_missing:
        fail("ad code missing on content page(s): "
             + ", ".join(sorted(content_missing)[:8]))
        issues += 1
    else:
        ok(f"ad code present on all {len(files) - len(utility) + 1} content pages")

    # 3. robots.txt
    robots = (ROOT / "robots.txt").read_text(encoding="utf-8") if (ROOT / "robots.txt").exists() else ""
    if "Sitemap: https://slidevaulte.com/sitemap.xml" not in robots:
        warn("robots.txt does not declare the main sitemap")
    if any(p in robots for p in ["Disallow: /templates", "Disallow: /blog", "Disallow: /tools"]):
        fail("robots.txt blocks content pages")
        issues += 1
    else:
        ok("robots.txt does not block templates / blog / tools")

    # 4. sitemap vs files
    sm = ROOT / "sitemap.xml"
    locs = re.findall(r"<loc>(.*?)</loc>", sm.read_text(encoding="utf-8")) if sm.exists() else []
    if len(locs) != len(set(locs)):
        fail("sitemap.xml has duplicate URLs")
        issues += 1
    else:
        ok(f"sitemap.xml has {len(locs)} unique URLs")

    # 5. duplicate title / description
    seen: dict[tuple[str, str], str] = {}
    dupes = []
    for p in files:
        key = title_meta(p.read_text(encoding="utf-8", errors="replace"))
        if key in seen:
            dupes.append((seen[key], p.relative_to(ROOT), key))
        else:
            seen[key] = str(p.relative_to(ROOT))
    if dupes:
        fail(f"{len(dupes)} duplicate title/description pair(s)")
        for a, b, key in dupes[:5]:
            print(f"       {a} <-> {b}: {key[0][:60]}")
        issues += 1
    else:
        ok("no duplicate title/description pairs")

    # 6. thin content
    thin = []
    for p in files:
        n = len(words(visible_text(p)))
        if p.name == "index.html" and p.parent == ROOT:
            continue  # homepage is checked separately in the ledger
        if n < 250:
            thin.append((p.relative_to(ROOT), n))
    if thin:
        warn(f"{len(thin)} page(s) under 250 visible words: {', '.join(f'{p} ({n})' for p, n in thin[:12])}")
    else:
        ok("all checked pages have at least 250 visible words")

    # 7. literal unicode escapes (a real 11-30 regression on 4 template pages)
    escaped = []
    for p in files:
        if re.search(r"\\u[0-9a-fA-F]{4}", p.read_text(encoding="utf-8", errors="replace")):
            escaped.append(str(p.relative_to(ROOT)))
    if escaped:
        fail(f"literal \\uXXXX escapes in {len(escaped)} page(s): {', '.join(escaped[:8])}")
        issues += 1
    else:
        ok("no literal \\uXXXX escapes in HTML")

    # 8. structured data
    bad_json = []
    blocks = 0
    for p in files:
        html = p.read_text(encoding="utf-8", errors="replace")
        for i, m in enumerate(re.findall(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', html, re.I | re.S), 1):
            blocks += 1
            try:
                json.loads(m)
            except Exception as e:
                bad_json.append((p.relative_to(ROOT), i, str(e)[:80]))
    if bad_json:
        fail(f"{len(bad_json)} invalid JSON-LD block(s) out of {blocks}")
        for item in bad_json[:5]:
            print("       ", item)
        issues += 1
    else:
        ok(f"{blocks} JSON-LD blocks parse cleanly")

    # 9. privacy claims vs actual stack
    privacy = (ROOT / "privacy" / "index.html").read_text(encoding="utf-8")
    uses_brevo = "api.brevo.com" in (ROOT / "functions" / "_lib" / "welcome.js").read_text(encoding="utf-8")
    false_claims = []
    if uses_brevo and "no third-party email service sees them" in privacy:
        false_claims.append("privacy says no third-party email service sees addresses")
    if uses_brevo and "one thing only" in privacy:
        false_claims.append("privacy says email is used for one thing only")
    if uses_brevo:
        gen = (ROOT / "tools" / "gen_pages.py").read_text(encoding="utf-8")
        if "Cloudflare account only" in gen:
            false_claims.append("template pages say data stays only in Cloudflare")
    if false_claims:
        fail("privacy/consent copy is inaccurate: " + "; ".join(false_claims))
        issues += 1
    else:
        ok("privacy copy matches Brevo + D1 email flow")

    # 10. affiliate disclosure consistency
    cfg = json.loads((ROOT / "site_config.json").read_text(encoding="utf-8"))
    aff = cfg.get("affiliate", {})
    has_aff = bool((aff.get("canva_url") or "").strip() or (aff.get("envato_url") or "").strip())
    about = (ROOT / "about" / "index.html").read_text(encoding="utf-8")
    if not has_aff and "may be an affiliate link" in about:
        fail("About claims affiliate links exist while no affiliate URL is configured")
        issues += 1
    else:
        ok("affiliate disclosure matches configured links")

    # 11. navigation consistency
    nav_bad = []
    for p in files:
        html = p.read_text(encoding="utf-8")
        head = html.split("</header>", 1)[0]
        for label in ["Categories", "Blog", "PPT Tools", "About", "Subscribe"]:
            if label not in head:
                nav_bad.append((str(p.relative_to(ROOT)), label))
                break
        if re.search(r'<a[^>]+href="/#templates"[^>]*>\s*Templates\s*</a>', head):
            nav_bad.append((str(p.relative_to(ROOT)), "duplicate Templates item"))
    if nav_bad:
        fail(f"{len(nav_bad)} page(s) have navigation drift: {nav_bad[:8]}")
        issues += 1
    else:
        ok("header navigation is consistent")

    # 12. near-duplicate templates (Google says: expand or consolidate)
    tpl = []
    for p in sorted((ROOT / "templates").glob("*/index.html")):
        toks = words(visible_text(p))
        tpl.append((p.parent.name, ngrams(toks)))
    pairs = []
    for (a, ga), (b, gb) in itertools.combinations(tpl, 2):
        if not ga or not gb:
            continue
        score = len(ga & gb) / len(ga | gb)
        if score >= 0.65:
            pairs.append((score, a, b))
    if pairs:
        warn(f"{len(pairs)} template pair(s) have >=0.65 5-gram overlap; top pairs:")
        for score, a, b in sorted(pairs, reverse=True)[:8]:
            print(f"       {score:.3f}  {a}  <->  {b}")
    else:
        ok("no template pair has >=0.65 5-gram overlap")

    print("-" * 72)
    if issues:
        print(f"RESULT: {issues} blocking issue(s) found")
        return 1
    print("RESULT: PASS (warnings, if any, are strategic not blocking)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

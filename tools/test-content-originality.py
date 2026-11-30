#!/usr/bin/env python3
"""Quantify cross-page text duplication across template detail pages.

AdSense "Content quality issues" calls out auto-generated pages with little
original content. This script measures two things that matter for that review:

  * original ratio  - share of sentences that appear on exactly one page
  * repeated lines  - sentences copied verbatim onto >= N pages (default 50)

Run before and after a generator change to prove the fix moved the needle.
"""
import os
import re
import sys
import collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = os.path.join(ROOT, "templates")
THRESHOLD = int(sys.argv[1]) if len(sys.argv) > 1 else 50


def sentences(path):
    s = open(path, encoding="utf-8", errors="ignore").read()
    s = re.sub(r"<script.*?</script>|<style.*?</style>", "", s, flags=re.S)
    m = re.search(r"<main.*?</main>", s, re.S)
    if m:
        s = m.group(0)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s)
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", s) if len(x.strip()) > 25]


def main():
    pages = []
    for dp, ds, fs in os.walk(TPL):
        for f in fs:
            if f == "index.html":
                pages.append(os.path.join(dp, f))
    pages.sort()

    per_page = [(p, sentences(p)) for p in pages]
    counts = collections.Counter()
    for _, ss in per_page:
        for x in set(ss):
            counts[x] += 1

    originals = []
    ratios = []
    for p, ss in per_page:
        uniq = [x for x in ss if counts[x] == 1]
        originals.append(len(uniq))
        ratios.append(len(uniq) / max(1, len(ss)))

    repeated = [(v, k) for k, v in counts.items() if v >= THRESHOLD]
    repeated.sort(reverse=True)

    avg = sum(ratios) / len(ratios) if ratios else 0
    print("pages: %d" % len(pages))
    print("original ratio (avg): %.1f%%" % (avg * 100))
    print("original ratio (min): %.1f%%" % (min(ratios) * 100 if ratios else 0))
    print("sentences on >=%d pages: %d" % (THRESHOLD, len(repeated)))
    print("distinct sentences: %d" % len(counts))
    if "--top" in sys.argv:
        for v, k in repeated[:15]:
            print("  %3d pages | %s" % (v, k[:110]))

    ok = avg >= 0.60 and len(repeated) < 5
    print("RESULT: %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

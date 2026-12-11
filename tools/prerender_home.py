#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pre-render the homepage template grids into static HTML.

The homepage cards (popular / kits / all templates) are normally injected by
assets/app.js. Without JavaScript the raw HTML therefore showed no cards and
no images — which is what non-JS crawlers and AdSense reviewers fetching the
source see.

This tool runs the real app.js under Node with a tiny stub DOM, captures the
exact markup it produces for the three grids, and writes it into index.html
between anchor comments. app.js replaces the grid contents on load with the
same string, so the page looks identical and gains no duplicate cards.

Re-run whenever assets/templates.js or assets/kits.js changes:

  python3 tools/prerender_home.py
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.join(ROOT, "index.html")
GRIDS = ("popular-grid", "kit-grid", "template-grid")

NODE = r"""
const fs = require("fs"), vm = require("vm");
// `node -e` has no script path in argv: argv[1] = repo root, argv[2..] = grid ids
const root = process.argv[1];
const nodes = {};
const ctx = {
  URLSearchParams, encodeURIComponent,
  document: {
    getElementById: id => (nodes[id] = nodes[id] || { innerHTML: "", dataset: {} }),
    querySelectorAll: () => [],
  },
};
ctx.window = ctx;
vm.createContext(ctx);
for (const f of ["assets/templates.js", "assets/kits.js", "assets/app.js"]) {
  vm.runInContext(fs.readFileSync(root + "/" + f, "utf8"), ctx, { filename: f });
}
process.stdout.write(JSON.stringify(Object.fromEntries(
  process.argv.slice(2).map(id => [id, (nodes[id] || {}).innerHTML || ""]))));
"""


def render():
    out = subprocess.check_output(
        ["node", "-e", NODE, ROOT] + list(GRIDS), cwd=ROOT)
    html = json.loads(out.decode("utf-8"))
    for gid in GRIDS:
        if not html.get(gid):
            sys.exit("!! app.js produced nothing for #%s" % gid)
    return html


START = "<!-- prerendered by tools/prerender_home.py -->"
END = "<!-- /prerender -->"


def inject(src, gid, markup):
    """Replace the contents of the grid container, whatever they are now.

    The markup itself contains </div>, so the container is closed by an
    explicit end marker instead of the first following </div>.
    """
    if "\n" in markup:
        sys.exit("!! markup for #%s contains newlines" % gid)
    # container content is either the original single-line placeholder, or
    # the three-line block this tool wrote on a previous run
    pat = re.compile(
        r'(<div class="[\w-]+" id="%s">)'
        r'(?:[^\n]*?|%s\n[^\n]*\n%s)'
        r'(</div>)' % (re.escape(gid), re.escape(START), re.escape(END)))
    body = START + "\n" + markup + "\n" + END
    new, n = pat.subn(lambda m: m.group(1) + body + m.group(2), src, count=1)
    if n != 1:
        sys.exit("!! container #%s not found in index.html" % gid)
    return new


def main():
    src = open(HOME, encoding="utf-8").read()
    html = render()
    new = src
    for gid in GRIDS:
        new = inject(new, gid, html[gid])
    if new == src:
        print("index.html already up to date")
        return
    open(HOME, "w", encoding="utf-8").write(new)
    n_cards = html["template-grid"].count("<article")
    n_pop = html["popular-grid"].count("<article")
    n_kits = html["kit-grid"].count("<article")
    n_img = sum(h.count("<img") for h in html.values())
    print("index.html pre-rendered: %d popular + %d kit + %d template cards, "
          "%d images (+%d KB)"
          % (n_pop, n_kits, n_cards, n_img, (len(new) - len(src)) // 1024))


if __name__ == "__main__":
    main()

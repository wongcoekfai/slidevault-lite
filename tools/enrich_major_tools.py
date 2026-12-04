#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Enrich the three high-traffic tool pages (compress / merge / split).

Adds, idempotently:
  1. a HowTo JSON-LD block (steps mirror the visible "How it works" list)
  2. a "When you need this" prose block covering the query variants that
     already get impressions but rank 55-75 (see GSC 2026-12-01 export)
  3. 3 extra FAQ entries, added to BOTH the visible FAQ list and the
     existing FAQPage JSON-LD

The three pages are hand-maintained static HTML (not generator output), so
this script uses comment anchors and skips pages that are already enriched.

  python3 tools/enrich_major_tools.py
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ANCHOR_START = "<!-- ENRICH:TOOL:v1:start -->"
ANCHOR_END = "<!-- ENRICH:TOOL:v1:end -->"
HOWT_MARK = "<!-- ENRICH:HOWTOSCHEMA:v1 -->"

# ---------------------------------------------------------------- content --
CONFIG = {
    "compress-ppt": {
        "howto_name": "How to compress a PowerPoint (.pptx) file in your browser",
        "howto_steps": [
            "Open the Compress PowerPoint tool and choose a .pptx file to upload from your device.",
            "Select a compression level: Basic for near-original quality, or Strong for the smallest file size.",
            "Press Compress and wait a few seconds while the images are optimized locally in your browser.",
            "Download the compressed .pptx file and send or upload it — the slides and design are unchanged.",
        ],
        "prose": """
  <h2>When you need to make a PowerPoint file smaller</h2>
  <p>The fastest way to <b>compress a PowerPoint</b> is to fix what makes it heavy in the first place. Almost every oversized <b>.pptx</b> comes down to a handful of full-resolution photos pasted straight from a phone or camera, plus screenshots saved as PNG. This tool <b>reduces PPTX file size</b> by rescaling those images to a sensible resolution, re-encoding them efficiently and repacking the archive — no PowerPoint installation, no upload, no watermark.</p>
  <p>People usually arrive here with one of a few concrete problems: an email server that rejects attachments over 10 MB or 20 MB; a learning platform (Canvas, Moodle, Blackboard) with a strict upload cap; a shared drive or Slack/Teams channel that throttles large files; or a client who needs a <b>smaller PowerPoint file</b> they can open on a slow connection. If you need to <b>compress a PPTX to under 10 MB</b>, choose <i>Strong</i> and check the reported size before sending — photo-heavy decks often drop by 40–90%.</p>
  <p>Because everything runs locally, a <b>PPT compressor</b> like this one is also the safe choice for confidential decks: the presentation is never uploaded to a server, so internal numbers and client data stay on your machine. If you only want to shrink the embedded pictures rather than the whole deck, start with our <a href="/tools/extract-images/" style="color:var(--accent-2);">Extract Images</a> tool; if you want to avoid the problem next time, pick a lighter design from our <a href="/#templates" style="color:var(--accent-2);">free PowerPoint templates</a>.</p>
""",
        "faqs": [
            ("How do I compress a PowerPoint to under 10 MB?",
             "Choose Strong compression and run the deck through the tool. Photo-heavy presentations typically fall well below 10 MB; if yours is still large, the remaining weight is usually embedded video or audio, which image compression cannot reduce."),
            ("Will compressing remove animations, video or audio?",
             "No. The tool only touches oversized images and the way the archive is packed. Animations, transitions, embedded video, audio, charts and text are preserved exactly as they are."),
            ("Is there a way to reduce a PPTX file size without PowerPoint?",
             "Yes — that is exactly what this page does. It runs in your browser, so you can shrink a deck on a Chromebook, a locked-down work computer, or a phone without installing any software or uploading the file."),
        ],
    },
    "merge-ppt": {
        "howto_name": "How to merge two or more PowerPoint files into one deck",
        "howto_steps": [
            "Open the Merge PowerPoint tool and choose two or more .pptx files, or drag them onto the page.",
            "Put the files in the order you want their slides to appear — use the arrows to move a deck up or down.",
            "Press Merge and wait a few seconds while the presentations are combined locally in your browser.",
            "Download the single merged .pptx file; each deck keeps its original slide master, fonts and colours.",
        ],
        "prose": """
  <h2>When you need a PowerPoint merger</h2>
  <p>The common reason to <b>merge PowerPoint presentations</b> is that work arrives in pieces: a quarterly report split across teams, a training course assembled from separate modules, a pitch deck plus an appendix from finance, or slides a colleague sent as their own file. Instead of copying slides between windows and losing the formatting, a <b>PPTX merger</b> joins the files directly and carries each deck's slide master across — so slides from deck B still look like deck B.</p>
  <p>Most free online tools upload your files to a server to do this. This one is a <b>PowerPoint combiner</b> that works entirely in your browser: nothing is transmitted, there is no queue, no sign-up and no watermark. That matters for internal reports and client work you would rather not hand to a third party. If the combined file ends up too big to email, run it through our <a href="/tools/compress-ppt/" style="color:var(--accent-2);">Compress PPT</a> tool next; if you need only selected slides from each deck, use <a href="/tools/split-ppt/" style="color:var(--accent-2);">Split PPT</a> first and merge just the parts you want.</p>
  <p>Looking for slides worth combining? Our <a href="/#templates" style="color:var(--accent-2);">free PowerPoint templates</a> include matching business, marketing and startup decks that share a visual style — far easier to merge cleanly than unrelated files. For the full walkthrough, see <a href="/blog/how-to-merge-powerpoint-presentations/" style="color:var(--accent-2);">how to merge PowerPoint presentations without losing the design</a>.</p>
""",
        "faqs": [
            ("Can I merge presentations with different slide sizes?",
             "Yes. The tool keeps each source deck's own slide master and dimensions, so a 4:3 deck and a 16:9 deck can be combined. The result opens normally; slides simply retain their original aspect ratio."),
            ("Is there a limit to how many files I can merge?",
             "No hard limit is imposed by the tool — your device's memory is the practical ceiling. Merging a handful of decks works on any modern browser; for very large batches, combine them in groups and merge the results."),
            ("How do I combine PowerPoint slides from different authors?",
             "Add each author's file, arrange them in the order you want, and press Merge. Because each slide master is imported, styling from different authors is preserved instead of being restyled to one theme."),
        ],
    },
    "split-ppt": {
        "howto_name": "How to split a PowerPoint presentation into separate slide files",
        "howto_steps": [
            "Open the Split PowerPoint tool and choose the .pptx deck you want to break apart.",
            "Pick a mode: One file per slide, or Every N slides to create fixed-size parts.",
            "Press Split and wait a few seconds while the deck is divided locally in your browser.",
            "Download the ZIP containing all the split .pptx files; each keeps the original theme and design.",
        ],
        "prose": """
  <h2>When you need to split a presentation</h2>
  <p>A <b>PPTX splitter</b> is useful far more often than people expect. You may need to <b>extract a single slide</b> from a big deck and send only that slide to a colleague; break a long workshop into separate files for each session; share only the relevant section of a client deck; or prepare handouts where one slide per file is easier to print. This tool handles all of those cases without installing PowerPoint or uploading anything.</p>
  <p>Choose <i>One file per slide</i> to <b>split PowerPoint slides</b> into individual presentations, or <i>Every N slides</i> to cut a long deck into fixed-size parts — handy when an email or upload limit makes a single large file impractical. Every output file keeps the original slide master, layouts and theme, so the result looks exactly like the source. Everything happens locally in your browser: a private, free alternative to the servers behind most online splitters.</p>
  <p>Each part still carries the deck's shared theme media, so splitting a photo-heavy deck produces parts that are almost as large as the original. Follow up with our <a href="/tools/compress-ppt/" style="color:var(--accent-2);">Compress PPT</a> tool to shrink them, or use <a href="/tools/merge-ppt/" style="color:var(--accent-2);">Merge PPT</a> to recombine selected slides afterwards. For a step-by-step guide see <a href="/blog/how-to-split-a-powerpoint-presentation/" style="color:var(--accent-2);">how to split a PowerPoint into separate slide files</a>.</p>
""",
        "faqs": [
            ("Can I split a deck into groups of slides instead of one per slide?",
             "Yes. Choose 'Every N slides' and set the part size — for example 10 produces files of 10 slides each. This is the quickest way to share a long deck in manageable chunks."),
            ("Will the split slides keep the original theme and fonts?",
             "Yes. Each output file is built from the source deck's slide masters and layouts, so fonts, colours, backgrounds and animations stay exactly as they were."),
            ("How do I pull out just one slide for a handout?",
             "Choose 'One file per slide' and split, then keep only the file you need. Because each slide is a valid .pptx on its own, you can print, email or further edit that single slide."),
        ],
    },
}


def enrich(slug, cfg):
    path = os.path.join(ROOT, "tools", slug, "index.html")
    src = open(path, encoding="utf-8").read()
    if ANCHOR_START in src:
        print("  skip (already enriched): /tools/%s/" % slug)
        return False
    original = src

    # 1. append extra questions to the existing FAQPage JSON-LD
    m = re.search(r'(<script type="application/ld\+json">)\s*(\{.*?\})\s*(</script>)',
                  src, re.S)
    if not m:
        raise SystemExit("!! no FAQPage JSON-LD in %s" % path)
    data = json.loads(m.group(2))
    existing = {q["name"] for q in data.get("mainEntity", [])}
    for q, a in cfg["faqs"]:
        if q not in existing:
            data["mainEntity"].append({
                "@type": "Question", "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            })
    new_json = json.dumps(data, ensure_ascii=False, indent=1)
    src = src[:m.start(2)] + new_json + src[m.end(2):]

    # 2. insert HowTo schema right before the AdSense comment
    steps = ",\n".join(
        '    {"@type":"HowToStep","name":"Step %d","text":%s}'
        % (i, json.dumps(s, ensure_ascii=False))
        for i, s in enumerate(cfg["howto_steps"], 1))
    howto = (
        HOWT_MARK + "\n"
        '<script type="application/ld+json">\n'
        '{"@context":"https://schema.org","@type":"HowTo",'
        '"name":%s,"description":%s,"step":[\n%s\n  ]}\n'
        '</script>\n'
        % (json.dumps(cfg["howto_name"], ensure_ascii=False),
           json.dumps("Free, private guide that runs entirely in your browser; "
                      "no upload, no sign-up.", ensure_ascii=False),
           steps))
    adsense = "<!-- ===== Monetization: Google AdSense ===== -->"
    if adsense not in src:
        raise SystemExit("!! no AdSense anchor in %s" % path)
    src = src.replace(adsense, howto + adsense, 1)

    # 3. insert prose before the visible FAQ heading
    faq_heading = "  <h2>FAQ</h2>"
    if faq_heading not in src:
        raise SystemExit("!! no FAQ heading in %s" % path)
    block = (ANCHOR_START + "\n" + cfg["prose"].strip() + "\n"
             + ANCHOR_END + "\n")
    src = src.replace(faq_heading, block + faq_heading, 1)

    # 4. add the same 3 questions to the visible FAQ list
    faq_close = "  </div>\n\n  <h2>"
    idx = src.index(faq_heading)
    close = src.index(faq_close, idx)
    extra = "".join("\n    <h3>%s</h3>\n    <p>%s</p>" % (q, a)
                    for q, a in cfg["faqs"])
    src = src[:close] + extra + "\n" + src[close:]

    if src == original:
        raise SystemExit("!! no change made to %s" % path)
    open(path, "w", encoding="utf-8").write(src)
    print("  enriched /tools/%s/  (+1 HowTo schema, +%d FAQ, +prose)"
          % (slug, len(cfg["faqs"])))
    return True


def main():
    changed = sum(enrich(s, c) for s, c in CONFIG.items())
    print("\n%d page(s) changed." % changed)


if __name__ == "__main__":
    main()

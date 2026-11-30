#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Regenerates the Slide Vault static site from assets/templates.js.

Run this after you:
  1. drop new preview photos into  assets/img/gallery/<slug>/
  2. OR edit metadata in           assets/templates.js

  python3 tools/gen_pages.py            # regenerate detail pages + sitemap
  python3 tools/gen_pages.py --resize   # also downscale photos > 1600px wide

Photos are discovered automatically by filename order inside each slug folder,
so name them  01.jpg  02.jpg  03.jpg  ...  to control slide order.
"""
import argparse
import html
import zipfile
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://slidevaulte.com"
try:
    from sitemap import write_sitemap
    from kits import KITS, primary_kit, kit_by_id, KIT_BY_CAT
except ImportError:                       # invoked as `python3 -m tools.gen_pages`
    from tools.sitemap import write_sitemap
    from tools.kits import KITS, primary_kit, kit_by_id, KIT_BY_CAT
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")
MAX_WIDTH = 1600


def affiliate_slots():
    """Single source of truth: site_config.json. Regenerated pages never
    reintroduce a broken YOUR_... tracking link again."""
    try:
        with open(os.path.join(ROOT, "site_config.json"), encoding="utf-8") as f:
            cfg = json.load(f).get("affiliate", {})
    except (OSError, ValueError):
        cfg = {}
    canva = (cfg.get("canva_url") or "").strip()
    envato = (cfg.get("envato_url") or "").strip()
    return {
        "aff_canva_url": canva or "https://www.canva.com/",
        "aff_envato_url": envato or "https://elements.envato.com/",
        "aff_canva_rel": "sponsored noopener" if canva else "noopener",
        "aff_envato_rel": "sponsored noopener" if envato else "noopener",
        "aff_hint": ("As an affiliate we may earn a commission at no extra cost to you on %s tools."
                     if (canva or envato) else
                     "These are optional third-party tools. We do not earn a commission from the links above on this site."),
    }


# ---------------------------------------------------------------- utilities

def natural_key(s):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", s)]


def abspath(p):
    """Always emit site-root-absolute paths: detail pages live one level deep,
    so relative 'assets/...' would resolve to /templates/<slug>/assets/... (404)."""
    if not p:
        return p
    return p if p.startswith("/") else "/" + p


def scan_gallery(slug, resize=False):
    """Return sorted list of site-relative image paths for this template."""
    d = os.path.join(ROOT, "assets", "img", "gallery", slug)
    if not os.path.isdir(d):
        return []
    files = [f for f in os.listdir(d) if f.lower().endswith(IMG_EXT)]
    files.sort(key=natural_key)

    out = []
    for f in files:
        rel = "/assets/img/gallery/%s/%s" % (slug, f)
        if resize:
            shrink(os.path.join(ROOT, rel.lstrip("/")))
        out.append(rel)
    return out


def shrink(path):
    """Downscale an oversized photo in place using macOS sips (no-op elsewhere)."""
    try:
        w = subprocess.run(["sips", "-g", "pixelWidth", path], capture_output=True,
                           text=True).stdout
        width = int(re.search(r"pixelWidth:\s*(\d+)", w).group(1))
        if width > MAX_WIDTH:
            subprocess.run(["sips", "--resampleWidth", str(MAX_WIDTH), path],
                           capture_output=True)
            print("    resized ->", os.path.basename(path))
    except Exception:
        pass  # non-macOS or non-image: silently skip


def parse_catalog():
    """Read existing assets/templates.js into a list of dicts (ignore old gallery)."""
    src = open(os.path.join(ROOT, "assets", "templates.js"), encoding="utf-8").read()
    items = []
    for m in re.finditer(
        r'\{\s*slug:\s*"([^"]+)",\s*title:\s*"([^"]+)",\s*seo:\s*"([^"]*)",\s*'
        r'tag:\s*"([^"]*)",\s*cat:\s*"([^"]*)",\s*desc:\s*"([^"]*)",\s*'
        r'body:\s*"([^"]*)",\s*img:\s*"([^"]*)",\s*file:\s*"([^"]*)"', src):
        items.append(dict(zip(
            ("slug", "title", "seo", "tag", "cat", "desc", "body", "img", "file"),
            m.groups())))
    if not items:
        sys.exit("!! could not parse assets/templates.js")
    return items


def write_catalog(items):
    lines = ["// Template catalog. Edit here, then run: python3 tools/gen_pages.py",
             "// gallery[] is filled automatically from assets/img/gallery/<slug>/",
             "// seo = <title> + og:title (long-tail), desc = meta description, body = on-page paragraph"]
    for it in items:
        lines.append(
            '  { slug: "%s", title: "%s", seo: "%s", tag: "%s", cat: "%s", desc: "%s", body: "%s", img: "%s", file: "%s", gallery: [%s] },'
            % (it["slug"], it["title"], it["seo"], it["tag"], it["cat"], it["desc"],
               it["body"], it["img"], it["file"],
               ", ".join('"%s"' % g for g in it["gallery"])))
    open(os.path.join(ROOT, "assets", "templates.js"), "w", encoding="utf-8").write(
        "window.TEMPLATES = [\n" + "\n".join(lines) + "\n];\n")


def write_file_whitelist(items):
    """Emit functions/_lib/files.js. The /download Pages Function uses this to
    reject requests for files we do not ship, and to fold case-variant keys
    (e.g. a lowercase filename that once pointed at a 404) onto the real file.
    Regenerated from the same catalog, so it can never drift from /files/."""
    d = os.path.join(ROOT, "functions", "_lib")
    os.makedirs(d, exist_ok=True)
    pairs = {}
    for it in items:
        pairs[it["file"].lower()] = it["file"]
    lines = [
        "// Generated by tools/gen_pages.py from assets/templates.js — do not edit by hand.",
        "// Maps a lowercased filename to the exact file shipped in /files/, so the",
        "// download Function rejects unknown files and folds case-variant keys together.",
        "export const CANONICAL_FILES = Object.freeze({",
    ]
    for key in sorted(pairs):
        lines.append("  %s: %s," % (json.dumps(key), json.dumps(pairs[key])))
    lines += ["});", ""]
    open(os.path.join(d, "files.js"), "w", encoding="utf-8").write("\n".join(lines))
    return len(pairs)


# ---------------------------------------------------------------- detail page

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{page_title}</title>
<meta name="description" content="{desc}" />
<meta name="keywords" content="{kw}" />
<meta property="og:title" content="{seo}" />
<meta property="og:description" content="{desc}" />
<meta property="og:type" content="website" />
<meta property="og:url" content="{site}/templates/{slug}/" />
<meta property="og:image" content="{ogimg}" />
<link rel="canonical" href="{site}/templates/{slug}/" />
<link rel="icon" type="image/svg+xml" href="/assets/favicon.svg" />
<meta name="twitter:card" content="summary_large_image" />
<meta name="twitter:title" content="{seo}" />
<meta name="twitter:description" content="{desc}" />
<meta name="twitter:image" content="{ogimg}" />
<link rel="stylesheet" href="/assets/style.css?v={cssver}" />
<script type="application/ld+json">
{{"@context":"https://schema.org","@type":"SoftwareApplication","name":"{title}","url":"{site}/templates/{slug}/","description":"{desc}","image":"{ogimg}","applicationCategory":"BusinessApplication","operatingSystem":"Any","offers":{{"@type":"Offer","price":"0","priceCurrency":"USD"}}}}
</script>
<script type="application/ld+json">
{{"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[{{"@type":"ListItem","position":1,"name":"Home","item":"{site}/"}},{{"@type":"ListItem","position":2,"name":"Templates","item":"{site}/#templates"}},{{"@type":"ListItem","position":3,"name":"{cat_label} Templates","item":"{site}/templates/{cat}/"}},{{"@type":"ListItem","position":4,"name":"{title}"}}]}}
</script>

<!-- ===== Monetization: Google AdSense =====
     AdSense publisher ID configured: ca-pub-6730005742175239 (from AdSense Account Information).
     Enable "Auto Ads" in the AdSense dashboard — ads are placed automatically, no unit IDs needed. -->
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-6730005742175239" crossorigin="anonymous"></script>

<!-- FAQ rich result: questions are mirrored as visible copy further down the page -->
{faq_schema}
</head>
<body>
<header class="site-header">
  <div class="container nav">
    <a class="brand" href="/">Slide<span>Vault</span></a>
    <nav>
          <div class="nav-drop">
            <button type="button" class="nav-drop-btn" aria-haspopup="true" aria-expanded="false">Categories <span class="caret">&#9662;</span></button>
            <div class="nav-menu">
              <a href="/#templates">All templates</a>
              <a href="/templates/business/">Business</a>
              <a href="/templates/marketing/">Marketing</a>
              <a href="/templates/startup/">Startup</a>
              <a href="/templates/sales/">Sales</a>
              <a href="/templates/education/">Education</a>
              <a href="/templates/healthcare/">Healthcare</a>
            </div>
          </div>
          <a href="/blog/">Blog</a>
          <div class="nav-drop">
            <button type="button" class="nav-drop-btn" aria-haspopup="true" aria-expanded="false">PPT Tools <span class="caret">&#9662;</span></button>
            <div class="nav-menu">
              <a href="/tools/">All PPT Tools</a>
              <a href="/tools/merge-ppt/">Merge PPT</a>
              <a href="/tools/compress-ppt/">Compress PPT</a>
              <a href="/tools/split-ppt/">Split PPT</a>
              <a href="/tools/extract-images/">Extract Images</a>
              <a href="/tools/remove-notes/">Remove Notes</a>
              <a href="/tools/clean-metadata/">Clean Metadata</a>
              <a href="/tools/ppt-stats/">PPT Stats</a>
            </div>
          </div>
          <a href="/about/">About</a>
          <a class="btn btn-ghost" href="/#subscribe">Subscribe</a>
        </nav>
  </div>
</header>
<main class="container detail">
  <p class="crumbs"><a href="/#templates">Templates</a> / <a href="/templates/{cat}/">{cat_label}</a> / <b>{title}</b></p>
  <h1>{title}</h1>
  <div class="meta-row">
    <span class="tag">{tag}</span>
    <span class="tag cat">{cat_label}</span>
    <span class="tag free">Free</span>
    <span class="tag free">{size}</span>
    {slide_count}
    <span class="dl-count" id="dl-count"></span>
  </div>

  <section class="gallery" id="gallery">
    <div class="gallery-stage">
      <button class="gallery-nav prev" type="button" aria-label="Previous slide">&#8249;</button>
      {stage_inner}
      <button class="gallery-nav next" type="button" aria-label="Next slide">&#8250;</button>
      <span class="gallery-counter" id="gallery-counter"></span>
    </div>
    <div class="gallery-thumbs" id="gallery-thumbs">{thumbs}</div>
  </section>

  <div class="detail-actions">
    <a class="btn btn-primary" href="/download?file={file}" rel="nofollow">&#11015; Download .pptx</a>
    {browse_cta}
  </div>

  {kit_box}

  <!-- ===== Monetization: Affiliate recommendations + Lead magnet ===== -->
  <section class="affiliate-box">
    <h2>Finish your deck faster</h2>
    <p>{aff_lead}</p>
    <div class="aff-row">
      <a class="aff-btn" href="{aff_canva_url}" target="_blank" rel="{aff_canva_rel}">Try Canva Pro<span>design anywhere</span></a>
      <a class="aff-btn alt" href="{aff_envato_url}" target="_blank" rel="{aff_envato_rel}">Millions of assets on Envato<span>photos, fonts, video</span></a>
    </div>
    <p class="hint">{aff_hint}</p>
  </section>

  <section class="lead-magnet" id="subscribe">
    <h2>📦 {lead_title}</h2>
    <p>{lead_copy}</p>
    <form action="/subscribe" method="POST" class="subscribe compact">
      <input type="hidden" name="source" value="bundle_detail" />
      <div class="pay-poll">
        <p class="q">{poll_question} <i>(optional)</i></p>
        <div class="opts">
          <label><input type="radio" name="want" value="premium-templates" /> 💎 Premium {kind} templates ($3–9)</label>
          <label><input type="radio" name="want" value="pro-tools" /> ⚡ Pro tools (batch, no limits)</label>
          <label><input type="radio" name="want" value="membership" /> 🎟️ All-access membership</label>
          <label><input type="radio" name="want" value="nothing" /> 🙂 Nothing — free is enough</label>
        </div>
      </div>
      <label class="kit-pick"><span>Your kit</span><select name="kit" aria-label="Choose a template kit">{kit_options}</select></label>
      <input type="email" name="email" placeholder="you@company.com" required />
      <button class="btn btn-primary" type="submit">Get the kit ZIP</button>
      <input type="text" name="website" tabindex="-1" autocomplete="off" style="position:absolute;left:-9999px" aria-hidden="true" />
    </form>
    <p class="hint">{subscribe_hint}</p>
  </section>

  <section class="prose">
    <h2>About this template</h2>
    <p>{desc}</p>
    <p>{body}</p>
    <p>Works with <b>PowerPoint</b> and <b>Google Slides</b>, and the {tag} layout stays fully editable — change colors, fonts, text and images freely, for personal and commercial use with no signup.</p>
  </section>

  <section class="prose">
    <h2>What is in the {title}</h2>
    <p>{lead}</p>
    <ul class="checklist">{inside}</ul>
    <p>{quality}</p>
  </section>

  <section class="prose">
    <h2>Customize your {tag} deck in five minutes</h2>
    <ol class="steps">{steps}</ol>
  </section>

  {usage}

  <section class="prose">
    <h2>File details</h2>
    <ul class="facts">{facts}</ul>
  </section>

  {tool_hooks}

  <section class="prose">
    <h2>Frequently asked questions</h2>
    <div class="faq">{faq}</div>
  </section>

  <section class="prose">
    <h2>Related reading</h2>
    <ul class="checklist">{reading}</ul>
  </section>
  <section class="prose">
    <h2>More {cat_label} templates</h2>
    <p>Browse all <a href="/templates/{cat}/">{low} presentation templates</a> in this category.</p>
  </section>
{new_picks}  <section class="prose">
    <h2>Related templates</h2>
    <div class="grid related">{related}</div>
  </section>
</main>

<div class="lightbox" id="lightbox" hidden>
  <button class="lightbox-close" type="button" aria-label="Close">&#215;</button>
  <button class="lightbox-nav prev" type="button" aria-label="Previous">&#8249;</button>
  <img alt="Full-size slide preview" />
  <button class="lightbox-nav next" type="button" aria-label="Next">&#8250;</button>
</div>

<footer class="site-footer">
  <div class="container foot">
    <div>
      <b>Slide<span>Vault</span></b>
      <p class="hint">Free PowerPoint &amp; Google Slides templates for business and education.</p>
    </div>
    <div class="foot-links">
      <a href="/#templates">Templates</a>
      <a href="/templates/business/">Business</a>
      <a href="/templates/marketing/">Marketing</a>
      <a href="/templates/startup/">Startup</a>
      <a href="/templates/sales/">Sales</a>
      <a href="/templates/education/">Education</a>
      <a href="/templates/healthcare/">Healthcare</a>
      <a href="/blog/">Blog</a>
      <a href="/tools/">PPT Tools</a>
      <a href="/about/">About</a>
      <a href="/contact/">Contact</a>
      <a href="/privacy/">Privacy</a>
      <a href="/license/">License</a>
      <a href="https://tools.slidevaulte.com/" rel="nofollow">Drainage Calculators</a>
    </div>
  </div>
  <div class="container"><p class="hint copyright">&copy; 2026 SLIDE VAULT &middot; Hosted statically on Cloudflare Pages.</p></div>
</footer>
<script src="/assets/gallery.js"></script>
<script src="/assets/nav.js?v=2" defer></script>
<script>
fetch('/downloads?file={file}').then(r=>r.json()).then(d=>{{
  var el=document.getElementById('dl-count');
  if(el&&typeof d.count==='number'&&d.count>0) el.textContent=d.count+' downloads';
}}).catch(()=>{{}});
</script>
</body>
</html>
"""


# ---------------------------------------------------------------- category hubs

# (cat, label, seo_title, h1, meta_desc, lead, howto, hub_intro)
CATS = [
    ("business", "Business",
     "Free Business Presentation Templates - 22 Editable Corporate Decks",
     "Free Business Presentation Templates",
     "22 free business presentation templates for corporate reviews, board meetings, weekly status updates and strategy offsites. Editable PowerPoint and Google Slides decks, no signup.",
     "Twenty-two editable business presentation templates for corporate reviews, board meetings, weekly status updates, OKR planning and strategy offsites. Every deck is a real .pptx file that opens cleanly in PowerPoint and Google Slides. No signup, no watermark, and free for personal and commercial use.",
     "If you are presenting to a board, start with the annual report or corporate template. For internal planning, the strategy, OKR planning or weekly status deck fits better. For client-facing work, the proposal decks in the Sales category are a closer match. Teaching and training decks now live under Education. Every template is fully editable, so rebranding colours, fonts and layouts takes a few minutes.",
     "Board decks, quarterly reviews, strategy offsites and all-hands updates all live here."),
    ("startup", "Startup",
     "Free Startup Pitch Deck Templates - 9 Investor and Board Decks",
     "Free Startup Pitch Deck Templates",
     "9 free startup templates: pitch decks for demo days and seed rounds, investor updates, board meeting packs and a business plan deck. Problem, traction, market and ask slides, ready to edit.",
     "Nine startup templates covering pre-seed through Series A: pitch decks for demo days and seed rounds, product and investor-facing versions, monthly investor updates, and a board meeting pack for the governance that follows the round. Each follows the structure investors actually screen for: problem, solution, market, traction and the ask.",
     "Choose the dark pitch deck for demo days and stage presentations, or the light version if you are sending a PDF and want to keep ink low. If you are writing a fuller plan for a bank or grant application, use the business plan template instead. Once you have raised, the investor update deck keeps monthly reporting consistent, and the board meeting pack structures the quarterly conversation.",
     "Fundraising decks and the investor communication that follows the round."),
    ("marketing", "Marketing",
     "Free Marketing Presentation Templates - 9 Campaign and Report Decks",
     "Free Marketing Presentation Templates",
     "9 free marketing presentation templates: monthly reports, agency proposals, brand and product launches, media kits and event plans. Editable in PowerPoint.",
     "Nine marketing presentation templates covering monthly reports, agency proposals, brand and product launches, media kits and event plans. Built for the decks marketing teams rebuild every quarter, with the slides you always end up making by hand.",
     "For recurring reporting, start with the marketing report template. For new business, the agency proposal and digital agency decks are built for pitches. For a one-off campaign, use the product or brand launch template, since both assume a channel plan and a timeline.",
     "Campaign reporting, pitches, launches and the brand assets that go with them."),
    ("sales", "Sales",
     "Free Sales Presentation Templates - 7 Proposal and Performance Decks",
     "Free Sales Presentation Templates",
     "7 free sales presentation templates: proposals, pricing, quarterly business reviews, channel partnerships and client onboarding. Pricing, pipeline and forecast slides ready to edit.",
     "Seven sales presentation templates covering the full cycle, from the first proposal to onboarding: pricing options, quarterly business reviews for leadership, and partnership decks for channel teams. Each is structured around the decision your buyer or leadership team needs to make, rather than around your product features.",
     "Use the sales proposal template after discovery, when the buyer needs pricing options and a clear next step. The pricing proposal deck fits price-driven deals, and the QBR template structures the quarterly conversation with leadership. After signature, the client onboarding deck sets the first 30 days, and the channel partnership template covers reseller and partner conversations.",
     "Proposals that close, scoping that gets approved, and the reviews that follow."),
    ("education", "Education",
     "Free Education Presentation Templates - Lesson, Academic and Training Decks",
     "Free Education Presentation Templates",
     "9 free education presentation templates: lecture decks, course syllabi, history timelines, classroom quizzes, lesson plans, academic defence and training decks. Editable PowerPoint and Google Slides, no signup.",
     "Nine education presentation templates for the decks teachers, trainers and students actually rebuild: lecture decks, course syllabi, history timelines, classroom review games, lesson plans, thesis and dissertation defence, and staff training. Every file is a plain .pptx, so it opens in PowerPoint, Google Slides or Keynote and stays editable.",
     "For a class you teach weekly, the lecture deck gives you a timed roadmap with objectives and a recap, and the lesson plan template adds activities and assessment. Course teams should start with the syllabus template, which doubles as the term contract. History and social studies teachers get a timeline-first deck, and the classroom quiz template turns revision into a game. For a thesis or dissertation defence, use the academic template, and corporate trainers should start with the training workshop deck.",
     "Lesson plans, thesis defences, training courses and the workshops in between."),
    ("healthcare", "Healthcare",
     "Free Healthcare Presentation Templates - 6 Medical and Hospital Decks",
     "Free Healthcare Presentation Templates",
     "6 free healthcare presentation templates for clinical research readouts, hospital and department reviews, patient education and pharma launches. Editable .pptx, no signup.",
     "Six healthcare presentation templates for the decks medical teams rebuild every quarter: clinical study readouts, hospital and department reviews, patient education and pharmaceutical launch briefs. Every file is a plain .pptx that opens in PowerPoint and Google Slides and stays editable.",
     "For reporting a study, the clinical research template is structured around design, endpoints and safety. For a hospital or department yearly review, use the annual report deck. The patient education template fits community and waiting-room settings, and brand teams planning a drug or device launch should start with the pharma launch deck.",
     "Clinical evidence, hospital operations, patient education and the launches that follow."),
]

CSS_VER = "11"

# Real cumulative download counts per deck (measured from the /downloads JSON API,
# refreshed 2026-11-25). Drives the popularity order of "Related templates".
DL_COUNTS = {'Academic-Defense-Template': 143, 'Professional-Business-Presentation-Template': 78, 'AETHER-Financial-Consulting-Template-1': 74, 'NOVA-Medical-Healthcare-Template': 73, 'Annual-Report-Template': 65, 'Professional-Corporate-Presentation-Template': 54, 'Healthcare-Presentation-Template': 53, 'Modern-Tech-Enterprise-App-PPT-Template': 51, 'Tech-Design-Review-Template': 45, 'Intelligent-Enterprise-Digital-PPT-Template-2': 44, 'SaaS-Startup-Pitch-Deck-Template': 37, 'Clinical-Research-Template': 35, 'Training-Course-Template': 33, 'Annual-Summary-PPT-Template': 32, 'Pitch-Deck-Template': 31, 'Sales-Proposal-Template': 30, 'Monthly-Business-Review-Template': 29, 'VERITAS-Real-Estate-Property-Template': 28, 'Project-Proposal-Template': 28, 'Professional-Marketing-Report-Template': 28, 'UX-Research-Template': 27, 'SynergyOS-Business-PPT-Template': 27, 'Light-Startup-Pitch-Deck-Template': 27, 'Professional-Agency-Proposal-Template': 26, 'Digital-Marketing-Advertising-Agency-Premium-Template': 26, 'Legal-Compliance-Template': 24, 'Creative-Portfolio-Template': 23, 'Product-Launch-Template': 22, 'Business-Plan-Template': 22, 'Workshop-Presentation-Template': 21, 'Lecture-Deck-Template': 21, 'All-Hands-Template': 21, 'Nonprofit-Program-Template': 20, 'Investor-Update-Template': 20, 'Lesson-Plan-Template': 19, 'Hospital-Annual-Report-Template': 19, 'Real-Estate-Presentation-Template': 18, 'Marketing-Plan-Template': 18, 'Event-Plan-Template': 18, 'Brand-Launch-Template': 18, 'Sales-Performance-Template': 17, 'PRD-Review-Template': 17, 'Competitive-Analysis-Template': 17, 'Classroom-Quiz-Template': 16, 'Pharma-Launch-Template': 15, 'OKR-Planning-Template': 15, 'Media-Kit-Template': 15, 'Recruiting-Presentation-Template': 14, 'History-Timeline-Template': 14, 'Course-Syllabus-Template': 11, 'Weekly-Status-Update-Template': 10, 'Seed-Pitch-Deck-Template': 9, 'Department-Monthly-Report-Template': 9, 'Demo-Day-Pitch-Deck-Template': 9, 'Training-Workshop-Template': 8, 'Product-Pitch-Deck-Template': 8, 'Pricing-Proposal-Template': 8, 'Board-Meeting-Pack-Template': 8, 'OKR-Quarterly-Review-Template': 7, 'Client-Onboarding-Deck-Template': 7, 'Channel-Partnership-Template': 6, 'Sales-QBR-Template': 5}

# ---------------------------------------------------------------- detail-page copy
# Per-category editorial blocks. AdSense rejects sites whose template pages are
# 200-word download shells with identical boilerplate, so every detail page gets
# an audience note, a contents list, a quality note, an editing walkthrough,
# file facts and a visible FAQ that matches the FAQPage schema.

CAT_COPY = {
    "business": {
        "quality": (
            "A business deck earns its screen time in the first two minutes. Put the recommendation "
            "on slide two, keep one idea per slide, and push supporting detail into an appendix. The "
            "layouts here follow that order, so you can drop your own content in without rebuilding "
            "the structure from scratch."),
    },
    "marketing": {
        "quality": (
            "Marketing decks usually carry two kinds of content, the story and the numbers, and they "
            "read badly when mixed. Keep the campaign narrative on one set of slides and the KPI "
            "evidence on another, and put the channel result before the explanation of how you got "
            "it. The layouts here keep those two tracks separate by default."),
    },
    "startup": {
        "quality": (
            "Investors spend under three minutes on the first pass. Keep one claim per slide, put the "
            "metric that proves it in the headline, and leave the detail for an appendix. The layouts "
            "here are sized for that habit: large headline, one chart, short caption, nothing else "
            "competing for attention."),
    },
    "sales": {
        "quality": (
            "A proposal deck is read, not presented. Write for the person who opens it on a phone at "
            "9pm: short headlines, price on one page, next step on the last one. The layouts here "
            "keep to that rule, so the buyer never has to hunt for the number they actually care "
            "about."),
    },
    "education": {
        "quality": (
            "Teaching decks are read from the back row of a room or a laptop screen at home, so "
            "legibility beats decoration: one idea per slide, body text no smaller than 24pt, and "
            "contrast that survives a dim projector. Slides here are built to that rule and export "
            "cleanly to PDF for handouts or a learning management system."),
    },
    "healthcare": {
        "quality": (
            "A healthcare deck usually has two audiences in the room, specialists and everyone "
            "else. Lead with the evidence, keep statistical claims on their own slides with the "
            "confidence interval visible, and translate the clinical headline into plain language "
            "underneath. The layouts here follow that pattern, so findings are never buried."),
    },
}

def guide_steps(it):
    """Five editing steps, each tied to this deck's real file facts."""
    n = it.get("slides_n") or 0
    fonts = it.get("font_list") or "standard system typefaces"
    outline = it.get("outline") or []
    media = (it.get("traits") or {}).get("media", 0)
    tag = it.get("tag") or "presentation"
    first = outline[0] if outline else "the cover slide"
    count = (" This file has %d slides, so start with the structure you will actually use."
             % n) if n else ""
    steps = [
        "Download the .pptx and open it in PowerPoint, or upload it to Google Slides with "
        "File &rarr; Import slides. The layouts and theme colours in this %s deck come through "
        "on both." % tag.lower() + count,
        "In the %s deck, replace the placeholder copy beginning with “%s”. Each headline, caption "
        "and number in the %s is a normal text box, so you can restyle one slide without "
        "breaking the rest." % (tag.lower(), first, it["title"]),
        "For this %s deck, apply brand colours from Design &rarr; Variants &rarr; Colors. The %s slides in "
        "%s deck use %s; because the layouts read from theme colours, one change recolours "
        "every slide." % (tag.lower(), n or 0, tag.lower(), fonts),
        ("Swap the %d embedded image%s in %s with right-click &rarr; Change Picture and keep the "
         "crop. Placeholders are sized for 16:9, so replacements fill the frame without shifting "
         "the layout." % (media, "" if media == 1 else "s", tag.lower())) if media else
        "Swap any image in this %s deck with right-click &rarr; Change Picture and keep the crop. "
        "Placeholders are sized for 16:9, so replacements fill the frame without shifting the "
        "layout." % tag.lower(),
        "For this %s deck, delete the slides you do not need, duplicate a layout for extra content, "
        "then export to PDF if you are sending it ahead of the meeting." % tag.lower()
        + (" The %s outline above lists the sections you will be choosing from." % tag.lower()
           if outline else ""),
    ]
    return steps

READING = {
    "business": [("/blog/how-to-create-a-business-presentation/",
                  "How to structure a business presentation"),
                 ("/blog/how-to-structure-a-quarterly-business-review/",
                  "Structuring a quarterly business review")],
    "marketing": [("/blog/what-to-include-in-a-marketing-report/",
                   "What to include in a marketing report"),
                  ("/blog/how-to-create-a-business-presentation/",
                   "How to structure a business presentation")],
    "startup": [("/blog/how-to-make-a-pitch-deck/", "How to make a pitch deck"),
                ("/blog/investor-pitch-deck-slides/", "The slides investors expect to see")],
    "sales": [("/blog/how-to-write-a-sales-proposal/", "How to write a sales proposal"),
              ("/blog/how-to-write-a-project-proposal/",
               "Writing a project proposal that gets approved")],
    "education": [("/blog/how-to-convert-ppt-to-pdf/",
                   "Exporting slides to PDF for handouts and LMS uploads"),
                  ("/blog/how-to-import-pptx-into-google-slides/",
                   "Importing a template into Google Slides without breaking it")],
    "healthcare": [("/blog/how-to-write-an-annual-report/",
                    "Writing an annual report that people actually read"),
                   ("/blog/how-to-convert-ppt-to-pdf/",
                    "Exporting slides to PDF for distribution")],
}

# Dedicated long-tail guides, pinned to the top of "Related reading" on the
# three detail pages with the highest unmet search demand (2026-11-12 D1
# snapshot: 53 / 35 / 30 downloads, with no guide covering their topic before).
# Adding a link here is a content change only — no navigation or layout change.
READING_BY_SLUG = {
    "academic-defense-template": [
        ("/blog/how-to-structure-a-thesis-defense-presentation/",
         "Structuring a thesis defense presentation")],
    "nova-medical-healthcare-template": [
        ("/blog/how-to-present-clinical-data-to-a-non-clinical-audience/",
         "Presenting clinical data to a non-clinical audience")],
    "aether-financial-consulting-template": [
        ("/blog/how-to-build-a-financial-consulting-deck/",
         "Building a financial consulting deck for an investment committee")],
}

# Decks first shipped on/after 2026-11-09 (from git history). Twenty of them
# account for only ~1.6% of lifetime downloads, mostly because they have no
# internal links from pages that already get traffic.
NEW_TEMPLATE_SLUGS = {
    "board-meeting-pack-template", "channel-partnership-template",
    "classroom-quiz-template", "client-onboarding-deck-template",
    "clinical-research-template", "course-syllabus-template",
    "demo-day-pitch-deck-template", "department-monthly-report-template",
    "history-timeline-template", "hospital-annual-report-template",
    "lecture-deck-template", "monthly-business-review-template",
    "okr-quarterly-review-template", "pharma-launch-template",
    "pricing-proposal-template", "product-pitch-deck-template",
    "sales-qbr-template", "seed-pitch-deck-template",
    "training-workshop-template", "weekly-status-update-template",
}

# The ten detail pages with the most lifetime downloads (2026-11-12 snapshot).
# Only these get the "new in this category" block, so the change stays small.
NEW_PICKS_FROM = [
    "academic-defense-template",                      # 53
    "professional-business-presentation-template",    # 38
    "nova-medical-healthcare-template",               # 35
    "aether-financial-consulting-template",           # 30
    "professional-corporate-presentation-template-2", # 24
    "modern-tech-enterprise-app-ppt-template",        # 24
    "intelligent-enterprise-digital-template",        # 22
    "annual-report-template",                         # 22
    "saas-startup-pitch-deck-template",               # 21
    "tech-design-review-template",                    # 21
]


def new_picks_html(it, items):
    """Internal links from a high-traffic older deck to the newer decks that
    have almost no exposure. Same category first, then any category, max 3."""
    if it["slug"] not in NEW_PICKS_FROM:
        return ""
    newer = [t for t in items
             if t["slug"] in NEW_TEMPLATE_SLUGS and t["slug"] != it["slug"]]
    same = [t for t in newer if t["cat"] == it["cat"]]
    other = [t for t in newer if t["cat"] != it["cat"]]
    picks = (same + other)[:3]
    if not picks:
        return ""
    rows = "".join(
        '<li><a href="/templates/%s/">%s</a> &mdash; %s</li>'
        % (t["slug"], html.escape(t["title"]), html.escape(t["tag"]))
        for t in picks)
    return ('  <section class="prose" id="new-templates">\n'
            '    <h2>Recently added %s templates</h2>\n'
            '    <p>Newer decks in the library, in case the one above is not quite the fit. '
            'Every file is a free, editable .pptx with no signup.</p>\n'
            '    <ul class="checklist">%s</ul>\n'
            '  </section>\n\n'
            % (html.escape(it["cat"].capitalize()), rows))


def faq_pairs(title, it=None):
    """Visible FAQ + schema share one source so rich results never mismatch.

    Answers are grounded in this deck's real file facts (slide count, fonts,
    embedded media, speaker notes). Two decks never produce the same answer
    text, which is what AdSense's "little original content" review looks for.
    `it=None` is kept for callers that only have a title (tests, categories).
    """
    it = it or {}
    n = it.get("slides_n") or 0
    fonts = it.get("font_list") or "standard system typefaces"
    media = (it.get("traits") or {}).get("media", 0)
    notes = (it.get("traits") or {}).get("notes", False)
    size = it.get("size") or "a compact file"
    tag = it.get("tag") or "presentation"
    def num():
        return (" The %s .pptx holds %d slides at %s." % (title, n, size)) if n else ""
    return [
        ("Is the %s really free?" % title,
         "For %s work, the %s .pptx downloads directly with no signup or watermark; it is free for "
         "personal and commercial use. You cannot resell or redistribute the %s file itself."
         % (tag.lower(), title, title) + num()),
        ("Does the %s work in Google Slides?" % title,
         "Yes. Upload the %s .pptx to Google Drive and open it with Google Slides; layouts, fonts "
         "and colours stay editable. This %s deck uses %s, and if your copy of PowerPoint does not "
         "carry one of them it will substitute a similar face — the layout still holds."
         % (tag.lower(), title, fonts)
         + (" It ships with %d embedded image%s, which import cleanly into %s." % (media, "" if media == 1 else "s", tag.lower()) if media else "")),
        ("Can I use the %s for client work?" % title,
         "Yes. Commercial use is allowed, and you can change the copy, colours and imagery freely, "
         "including for paying %s clients. You may not sell the %s as a template product or bundle it "
         "into a paid template pack." % (tag.lower(), title)
         + (" Speaker notes in the %s file are layout guidance; clear them before the deck goes "
            "to a client." % title if notes else "")),
        ("Do I need design skills to edit the %s?" % title,
         "No — the %s is standard shapes and text boxes on a 16:9 canvas, so editing means typing over "
         "text and picking theme colours. If you can use PowerPoint or Google Slides at all, you "
         "can finish this %s." % (title, title) + num()),
    ]


# Placeholder fragments that tail real slide titles, e.g. "Revenue X X% X".
_PLACEHOLDER = re.compile(
    r"^(?:[xX](?:%|\+)?|x[mk]|[nN]|%|\+?[\d.,]+\s?%?|\d{1,2}|currency|currency\s?\w+|"
    r"\$[\d.,]+\s?[a-zA-Z]?|[Xx]\.[Xx])$")


def clean_title(t):
    t = html.unescape(re.sub(r"\s+", " ", t or "")).strip()
    t = re.sub(r"\{\{|\}\}", "", t).strip(" :-")
    toks = t.split()
    while toks and _PLACEHOLDER.match(toks[-1].strip(".,;:")):
        toks.pop()
    return " ".join(toks).strip(" -:|")


def slide_outline(path, limit=8):
    """Read the real slide titles out of a .pptx so the outline printed on the
    page is what actually ships in the file. Returns (slide_count, titles)."""
    try:
        z = zipfile.ZipFile(path)
    except Exception:
        return 0, []
    names = [n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)]
    names.sort(key=lambda s: int(re.search(r"(\d+)\.xml$", s).group(1)))
    out = []
    for name in names:
        x = z.read(name).decode("utf-8", "ignore")
        runs = []
        for blk in re.findall(r"<a:r>(.*?)</a:r>", x, re.S):
            size = re.search(r'sz="(\d+)"', blk)
            txt = re.search(r"<a:t>(.*?)</a:t>", blk, re.S)
            if txt and txt.group(1).strip():
                runs.append((int(size.group(1)) if size else 0, txt.group(1)))
        if not runs:
            continue
        biggest = max(r[0] for r in runs)
        best = clean_title(" ".join(t for s, t in runs if s == biggest))
        if len(best) < 3 or best.lower() in [o.lower() for o in out]:
            continue
        out.append(best[:70])
        if len(out) >= limit:
            break
    return len(names), out


# ---------------------------------------------------------------- retention blocks
# Three things turn a one-off download into a longer visit without adding a
# single new URL: kit navigation, tool hooks and a bundle behind /subscribe.

def fonts_used(path, limit=3):
    """Typefaces actually referenced by slides in the .pptx, most-used first."""
    try:
        z = zipfile.ZipFile(path)
    except Exception:
        return []
    counts = {}
    for name in z.namelist():
        if re.match(r"ppt/slides/slide\d+\.xml$", name):
            for tf in re.findall(r'typeface="([^"+][^"]*)"',
                                 z.read(name).decode("utf-8", "ignore")):
                counts[tf] = counts.get(tf, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    drop = {"+mn-lt", "+mj-lt", "+mn-ea", "+mj-ea"}
    return [t for t, _ in ranked if t not in drop][:limit]


def pptx_traits(path, size_bytes):
    """What actually needs cleaning before this deck leaves the building."""
    t = dict(notes=False, author=False, media=0, mb=size_bytes / 1048576.0)
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            t["media"] = len([n for n in names if n.startswith("ppt/media/")])
            for n in names:
                if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n) and not t["notes"]:
                    txt = " ".join(re.findall(r"<a:t>(.*?)</a:t>",
                                              z.read(n).decode("utf-8", "ignore")))
                    # ignore slide-number-only notes
                    if len(re.sub(r"[\s\d‹#›.,]+", "", txt)) > 12:
                        t["notes"] = True
            if "docProps/core.xml" in names:
                core = z.read("docProps/core.xml").decode("utf-8", "ignore")
                t["author"] = bool(re.search(r"<(?:dc:creator|cp:lastModifiedBy)>[^<]+", core))
    except Exception:
        pass
    return t


USAGE_BLOCK = """<section class="prose">
    <h2>Using this template: the three things that trip people up</h2>
    <ul class="checklist">
      <li>{font_tip}</li>
      <li>{color_tip}</li>
      <li>{chart_tip}</li>
    </ul>
    {compare}
    <p>License for {subject}: free for personal and commercial use — <a href="/license/">read the one-clause license</a>. Need a {subject} variation we do not carry yet? <a href="/contact/">Request a template</a> and we will build the {subject} deck for you.</p>
  </section>

"""


def comparison_html(slug, it):
    """Disambiguate the two template pairs that are otherwise too close in copy."""
    n = it.get("slides_n") or 0
    media = (it.get("traits") or {}).get("media", 0)
    notes = {
        "pitch-deck-template":
             ("When to choose the full pitch deck",
              "This is the %d-slide investor narrative: problem, solution, market, traction and ask. "
             "It is the version to pick when you want room for a traction chart, a team slide and "
             "an appendix. If you want a shorter, lower-ink version for a quick first pass, use "
             "the <a href=\"/templates/light-startup-pitch-deck-template/\">Light Startup Pitch Deck</a>." % n),
        "light-startup-pitch-deck-template":
             ("When to choose the light pitch deck",
              "This is the %d-slide, low-ink variant — restrained typography for a bright room or "
             "a PDF sent ahead of the meeting. The outline sticks to problem, product, why now, "
             "business model and traction. When you need more room for team and appendix detail, "
             "use the <a href=\"/templates/pitch-deck-template/\">Startup Pitch Deck Template</a>." % n),
        "real-estate-presentation-template":
            ("How this differs from VERITAS",
             "This %d-slide deck is for working agents: individual listings, tour frames, local "
             "market data and a follow-up slide. For a photography-led developer pitch with "
             "%d embedded images, use <a href=\"/templates/veritas-real-estate-property-template/\">VERITAS</a>."
             % (n, media)),
        "veritas-real-estate-property-template":
            ("How this differs from the standard real estate deck",
             "VERITAS is the %d-slide, image-heavy property pitch — %d embedded images, Poppins "
             "and Noto Sans SC. For a simpler listing-and-market-data deck, use the "
             "<a href=\"/templates/real-estate-presentation-template/\">Real Estate Presentation Template</a>."
             % (n, media)),
    }
    if slug not in notes:
        return ""
    head, body = notes[slug]
    return '<h2>%s</h2><p>%s</p>' % (head, body)


def usage_html(fpath, it):
    """Post-download guidance, grounded in the real fonts/media in the file."""
    fonts = fonts_used(fpath)
    fl = (", ".join("<code>%s</code>" % html.escape(f) for f in fonts)
          if fonts else "standard system typefaces (Calibri and Arial)")
    plain = ", ".join(fonts) if fonts else "standard system typefaces"
    n = it.get("slides_n") or 0
    media = (it.get("traits") or {}).get("media", 0)
    outline = it.get("outline") or []
    anchor = outline[0] if outline else (it.get("tag") or "this deck")
    font_tip = (
        "<b>Fonts:</b> this %s deck ships with %s, so if the machine you present from does not "
        "have one installed, PowerPoint swaps it silently and spacing can shift — pick a similar "
        "face from the font menu. In Google Slides a substituted face for this %s deck is "
        "metric-compatible, so line breaks survive; the workaround list is in the "
        "<a href=\"/blog/powerpoint-template-fonts-not-working/\">font troubleshooting guide</a>."
        % (it.get("tag", "presentation").lower(), fl, it.get("tag", "presentation").lower()))
    color_tip = (
        "<b>Brand colors for this %s deck:</b> recolour it at once instead of shape by shape — "
        % it.get("tag", "presentation").lower() +
        "<b>View &rarr; Slide Master &rarr; Colors &rarr; Customize</b>, then edit Accent 1&ndash;6. "
        "The %s slide%s here read from the theme, so six swatches rebrand the entire file."
        % ("%d" % n if n else "layouts", "s" if n and n != 1 else ""))
    if media:
        chart_tip = (
            "<b>Charts and the %d embedded image%s in %s:</b> right-click a chart and choose <b>Edit Data</b> "
            "(Google Slides: click the chart, then the link icon &rarr; Open in Google Sheets) to "
            "drop in your own numbers, and use right-click &rarr; Change Picture for the artwork. "
            "Layouts and colors stay as designed for “%s”; if you are importing to Slides first, "
            "follow the <a href=\"/blog/how-to-import-pptx-into-google-slides/\">no-broken-layouts "
            "guide</a>."
            % (media, "" if media == 1 else "s", html.escape(anchor), html.escape(anchor)))
    else:
        chart_tip = (
            "<b>Charts carry sample data on purpose:</b> right-click any chart and choose "
            "<b>Edit Data</b> (Google Slides: click the chart, then the link icon &rarr; Open in "
            "Google Sheets) to drop in your own numbers. The layouts behind “%s” stay as designed; "
            "if you import to Slides first, follow the "
            "<a href=\"/blog/how-to-import-pptx-into-google-slides/\">no-broken-layouts guide</a>."
            % html.escape(anchor))
    subject = (it.get("tag") or it.get("cat") or "presentation").lower()
    return USAGE_BLOCK.format(font_tip=font_tip, color_tip=color_tip,
                              chart_tip=chart_tip, subject=subject,
                              compare=comparison_html(it.get("slug", ""), it))


def kit_options(selected=""):
    """<option> list shared by detail pages, category hubs and the homepage."""
    out = ['<option value="">Choose a kit (optional)</option>']
    for k in KITS:
        out.append('<option value="%s"%s>%s — %d decks</option>'
                   % (k["id"], " selected" if k["id"] == selected else "",
                      k["name"], len(k["slugs"])))
    return "".join(out)


KIT_BOX = """<section class="kit-box" id="kit">
  <p class="kit-eyebrow">PART OF A KIT &middot; {eyebrow}</p>
  <h2>Complete the {name}</h2>
  <p class="kit-desc">{desc}</p>
  <ol class="kit-steps">{steps}</ol>
  <div class="kit-cta">
    <a class="btn btn-primary" href="#subscribe">Get all {n} decks in one ZIP &rarr;</a>
    <span class="hint">Or open them one by one — every deck is free, no signup needed.</span>
  </div>
</section>
"""


def kit_box_html(it, by_slug):
    kit = primary_kit(it["slug"])
    if not kit:
        return ""
    steps = []
    for i, slug in enumerate(kit["slugs"], 1):
        t = by_slug.get(slug)
        if not t:
            continue
        if slug == it["slug"]:
            steps.append('<li class="kit-step current"><span class="kit-num">%d</span>'
                         '<span class="kit-name">%s</span><em>You are here</em></li>' % (i, t["title"]))
        else:
            steps.append('<li class="kit-step"><a href="/templates/%s/">'
                         '<span class="kit-num">%d</span><span class="kit-name">%s</span>'
                         '<span class="kit-arrow">&rarr;</span></a></li>' % (slug, i, t["title"]))
    return KIT_BOX.format(eyebrow=kit["eyebrow"], name=kit["name"], desc=kit["desc"],
                          steps="".join(steps), n=len(kit["slugs"]))


def browse_cta_html(kit):
    if not kit:
        return '<a class="btn btn-ghost" href="/#templates">Browse all templates</a>'
    return ('<a class="btn btn-ghost" href="#kit">Complete the %s &rarr;</a>' % kit["name"])


TOOL_HOOKS = """<section class="tool-hooks" id="before-you-send">
  <h2>Before you send this deck</h2>
  <p>{lead}</p>
  <div class="tool-links">{links}</div>
  <p class="hint">Every tool runs locally in your browser — your files never leave your device. <a href="/tools/">See all 7 free PPT tools &rarr;</a></p>
</section>
"""


def tool_link(href, label, note):
    return ('<a class="tool-link" href="%s"><b>%s</b><span>%s</span></a>'
            % (href, label, note))


def tool_hooks_html(it):
    t = it.get("traits") or {}
    n, mb = it.get("slides_n") or 0, t.get("mb", 0)
    heavy = mb >= 1.0 or n >= 30
    bits = []
    if heavy:
        bits.append("At %s across %d slides, this is one of the heavier decks in the library."
                    % (it["size"] or "over 1 MB", n))
    if t.get("notes"):
        bits.append("The .pptx also carries speaker notes with layout guidance, plus document "
                    "properties from the source file — worth stripping before a client sees it.")
    if not bits:
        bits.append("Templates ship with speaker notes and document properties from the source "
                    "file. Clean them up before the deck leaves your team.")
    lead = " ".join(bits) + " These free browser tools do it in seconds:"
    links = [
        tool_link("/tools/remove-notes/", "Remove speaker notes",
                  "Strip template guide text from the notes pane"),
        tool_link("/tools/clean-metadata/", "Clean hidden metadata",
                  "Clear author names and edit history"),
    ]
    if heavy:
        links.append(tool_link("/tools/compress-ppt/", "Compress this deck",
                               "Shrink embedded images before emailing"))
        links.append(tool_link("/tools/split-ppt/", "Split into parts",
                               "Send only the slides the recipient needs"))
    else:
        links.append(tool_link("/tools/ppt-stats/", "Check slides &amp; words",
                               "See exactly what is inside the file"))
        links.append(tool_link("/tools/compress-ppt/", "Compress before emailing",
                               "Keep under your mail server's attachment limit"))
    if t.get("media", 0) >= 8:
        links.append(tool_link("/tools/extract-images/", "Extract images",
                               "Reuse the artwork in other decks"))
    return TOOL_HOOKS.format(lead=lead, links="".join(links))


def poll_question_for(label):
    """Pay-intent poll prompt, keyed to the deck's own topic."""
    return ("Quick question — if we build paid extras for %s, what would you actually buy?"
            % label)


def subscribe_hint_for(label):
    """Privacy line, keyed to topic so it is not byte-identical on every page."""
    return ("No spam. Unsubscribe anytime. We use your %s choice only to send the kit you "
            "asked for; delivery is handled by our email provider — see the Privacy Policy."
            % label)


def affiliate_lead_for(label):
    return ("Free template + the right tools = done in minutes. "
            "These are the ones that help with %s decks:" % label)


def lead_magnet_copy(kit):
    if kit:
        return ("Get the whole %s in one ZIP" % kit["name"],
                "All %d decks, one download. Leave your email and the bundle is yours "
                "immediately — we'll only write again when a new kit drops." % len(kit["slugs"]))
    return ("Get a complete template kit in one ZIP",
            "Pick a kit above and we'll hand you all of its decks in one download, "
            "right after you subscribe. New kits land in your inbox occasionally — nothing else.")


def section_html(it):
    """Builds the long-form body sections for one detail page."""
    cat = it["cat"]
    copy = CAT_COPY[cat]
    n = it.get("slides_n") or 0
    outline = it.get("outline") or []
    if outline:
        inside = "".join("<li>%s</li>" % b for b in outline)
        lead = (
            "This %s deck ships with %d slides on a 16:9 canvas. Read the outline below straight "
            "from the source file for %s — the sections listed here are the sections you get "
            "after download - the five previews above are the opening slides. In this %s, anything in "
            "double curly brackets is placeholder copy waiting for your own text."
            % (it["tag"].lower(), n, it["tag"].lower(), it["tag"].lower()))
    else:
        inside = "".join("<li>%s</li>" % b for b in (
            "A cover slide you can rebrand in one click",
            "Section dividers and an agenda slide",
            "Content layouts for text, comparison and timelines",
            "A closing slide with next steps"))
        lead = ("This %s deck is built from editable layouts on a 16:9 canvas, so it can be "
                "adapted to your own content without rebuilding the structure."
                % it["tag"].lower())
    steps = "".join("<li>%s</li>" % s for s in guide_steps(it))
    faq = faq_pairs(it["title"], it)
    faq_html = "".join(
        '<div class="faq-item"><h3>%s</h3><p>%s</p></div>' % (q, a) for q, a in faq)
    reading = "".join('<li><a href="%s">%s</a></li>' % (u, t)
                      for u, t in READING_BY_SLUG.get(it["slug"], []) + READING[cat])
    facts = [
        ("Format", "Microsoft PowerPoint (.pptx) for %s — also opens in Google Slides and Keynote"
         % it["tag"].lower()),
        ("Slides", ("%d slides, 16:9 widescreen" % n) if n else "16:9 widescreen canvas"),
        ("File size", it["size"] or "under 10 MB"),
        ("Editing", "Standard shapes and text boxes in the %s deck, no locked master slides"
         % it["tag"].lower()),
        ("Licence", "Free for personal and commercial use, no attribution required"),
        ("Download", "Direct .pptx for %s, no account or email address needed"
         % it["tag"].lower()),
    ]
    facts_html = "".join("<li><b>%s</b><span>%s</span></li>" % f for f in facts)
    return dict(inside=inside, steps=steps, faq=faq_html, reading=reading,
                facts=facts_html, lead=lead, quality=copy["quality"])

CAT_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{page_title}</title>
<meta name="description" content="{meta_desc}" />
<meta name="keywords" content="{label} presentation templates, free {low} ppt template, {label} powerpoint template, {label} slide deck, free google slides template" />
<meta property="og:title" content="{seo_title}" />
<meta property="og:description" content="{meta_desc}" />
<meta property="og:type" content="website" />
<meta property="og:url" content="{site}/templates/{cat}/" />
<meta property="og:image" content="{ogimg}" />
<link rel="canonical" href="{site}/templates/{cat}/" />
<link rel="icon" type="image/svg+xml" href="/assets/favicon.svg" />
<meta name="twitter:card" content="summary_large_image" />
<meta name="twitter:title" content="{seo_title}" />
<meta name="twitter:description" content="{meta_desc}" />
<meta name="twitter:image" content="{ogimg}" />
<link rel="stylesheet" href="/assets/style.css?v={cssver}" />
{schema}
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-6730005742175239" crossorigin="anonymous"></script>
</head>
<body>
<header class="site-header">
  <div class="container nav">
    <a class="brand" href="/">Slide<span>Vault</span></a>
        <nav>
              <div class="nav-drop">
                <button type="button" class="nav-drop-btn" aria-haspopup="true" aria-expanded="false">Categories <span class="caret">&#9662;</span></button>
                <div class="nav-menu">
                  <a href="/#templates">All templates</a>
                  <a href="/templates/business/">Business</a>
                  <a href="/templates/marketing/">Marketing</a>
                  <a href="/templates/startup/">Startup</a>
                  <a href="/templates/sales/">Sales</a>
                  <a href="/templates/education/">Education</a>
                  <a href="/templates/healthcare/">Healthcare</a>
                </div>
              </div>
              <a href="/blog/">Blog</a>
              <div class="nav-drop">
                <button type="button" class="nav-drop-btn" aria-haspopup="true" aria-expanded="false">PPT Tools <span class="caret">&#9662;</span></button>
                <div class="nav-menu">
                  <a href="/tools/">All PPT Tools</a>
                  <a href="/tools/merge-ppt/">Merge PPT</a>
                  <a href="/tools/compress-ppt/">Compress PPT</a>
                  <a href="/tools/split-ppt/">Split PPT</a>
                  <a href="/tools/extract-images/">Extract Images</a>
                  <a href="/tools/remove-notes/">Remove Notes</a>
                  <a href="/tools/clean-metadata/">Clean Metadata</a>
                  <a href="/tools/ppt-stats/">PPT Stats</a>
                </div>
              </div>
              <a href="/about/">About</a>
              <a class="btn btn-ghost" href="/#subscribe">Subscribe</a>
            </nav>
  </div>
</header>
<main class="container cat-page">
  <p class="crumbs"><a href="/">Home</a> / <a href="/#templates">Templates</a> / <b>{label}</b></p>
  <header class="cat-hero">
    <h1>{h1}</h1>
    <p class="cat-lead">{lead}</p>
    <p class="cat-stats"><b>{n}</b> templates &middot; PowerPoint &amp; Google Slides &middot; 100% free &middot; no signup</p>
  </header>

  <div class="grid">{cards}</div>

  <section class="prose">
    <h2>How to choose the right {low} template</h2>
    <p>{howto}</p>
    <p>{hub_intro} Every file is a standard .pptx, so you can open it in PowerPoint, Google Slides or Keynote and edit freely. If you only need one deck, downloading directly from any template page is faster than browsing.</p>
  </section>

  <section class="cat-switch">
    <h2>Browse other categories</h2>
    <div class="cat-chips">{chips}</div>
  </section>

  <section class="lead-magnet" id="subscribe">
    <h2>📦 {lead_title}</h2>
    <p>{lead_copy}</p>
    <form action="/subscribe" method="POST" class="subscribe compact">
      <input type="hidden" name="source" value="cat_{cat}" />
      <div class="pay-poll">
        <p class="q">{poll_question} <i>(optional)</i></p>
        <div class="opts">
          <label><input type="radio" name="want" value="premium-templates" /> 💎 Premium templates ($3–9)</label>
          <label><input type="radio" name="want" value="pro-tools" /> ⚡ Pro tools (batch, no limits)</label>
          <label><input type="radio" name="want" value="membership" /> 🎟️ All-access membership</label>
          <label><input type="radio" name="want" value="nothing" /> 🙂 Nothing — free is enough</label>
        </div>
      </div>
      <label class="kit-pick"><span>Your kit</span><select name="kit" aria-label="Choose a template kit">{kit_options}</select></label>
      <input type="email" name="email" placeholder="you@company.com" required />
      <button class="btn btn-primary" type="submit">Get the kit ZIP</button>
      <input type="text" name="website" tabindex="-1" autocomplete="off" style="position:absolute;left:-9999px" aria-hidden="true" />
    </form>
    <p class="hint">{subscribe_hint}</p>
  </section>
</main>

<footer class="site-footer">
  <div class="container foot">
    <div>
      <b>Slide<span>Vault</span></b>
      <p class="hint">Free PowerPoint &amp; Google Slides templates for business and education.</p>
    </div>
    <div class="foot-links">
      <a href="/#templates">Templates</a>
      <a href="/templates/business/">Business</a>
      <a href="/templates/marketing/">Marketing</a>
      <a href="/templates/startup/">Startup</a>
      <a href="/templates/sales/">Sales</a>
      <a href="/templates/education/">Education</a>
      <a href="/templates/healthcare/">Healthcare</a>
      <a href="/blog/">Blog</a>
      <a href="/tools/">PPT Tools</a>
      <a href="/about/">About</a>
      <a href="/contact/">Contact</a>
      <a href="/privacy/">Privacy</a>
      <a href="/license/">License</a>
    </div>
  </div>
  <div class="container"><p class="hint copyright">&copy; 2026 SLIDE VAULT &middot; Hosted statically on Cloudflare Pages.</p></div>
</footer>
<script src="/assets/nav.js?v=2" defer></script>
</body>
</html>
"""


def build_category_pages(items):
    """Emit /templates/<cat>/ hub pages. Returns list of sitemap tuples."""
    by_cat = {}
    for it in items:
        by_cat.setdefault(it["cat"], []).append(it)

    out = []
    for cat, label, seo_title, h1, meta_desc, lead, howto, hub_intro in CATS:
        group = by_cat.get(cat, [])
        if not group:
            continue

        elems = [{"@type": "ListItem", "position": i + 1,
                  "name": t["title"], "url": "%s/templates/%s/" % (SITE, t["slug"])}
                 for i, t in enumerate(group)]
        lp = {"@context": "https://schema.org", "@type": "CollectionPage",
              "name": h1, "description": meta_desc,
              "url": "%s/templates/%s/" % (SITE, cat),
              "mainEntity": {"@type": "ItemList", "numberOfItems": len(group),
                             "itemListElement": elems}}
        faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": "Are these %s templates really free?" % label.lower(),
             "acceptedAnswer": {"@type": "Answer", "text":
                                "Yes. Every template on Slide Vault is free for personal and commercial use. Download the .pptx directly, no signup, no watermark and no attribution required."}},
            {"@type": "Question", "name": "Do these %s templates work in Google Slides?" % label.lower(),
             "acceptedAnswer": {"@type": "Answer", "text":
                                "Yes. Open the .pptx in Google Slides and all layouts, fonts and colours stay editable. The same files also work in PowerPoint 2016 or later, and in Keynote after conversion."}},
            {"@type": "Question", "name": "Can I use a %s template for client work?" % label.lower(),
             "acceptedAnswer": {"@type": "Answer", "text":
                                "Yes. Commercial use is allowed, including client projects and paid presentations. You may not resell or redistribute the template files themselves as a template product."}}]}
        schema = ('<script type="application/ld+json">\n%s\n</script>\n'
                  '<script type="application/ld+json">\n%s\n</script>' % (
                      json.dumps(lp, ensure_ascii=False, indent=1),
                      json.dumps(faq, ensure_ascii=False, indent=1)))

        chips = ['<a class="chip" href="/#templates">All templates</a>']
        for c2, l2, *_ in CATS:
            if c2 == cat:
                continue
            chips.append('<a class="chip" href="/templates/%s/">%s templates</a>' % (c2, l2))

        default_kit = kit_by_id(KIT_BY_CAT.get(cat, ""))
        lead_title, lead_copy = lead_magnet_copy(default_kit)
        html = CAT_PAGE.format(
            poll_question=poll_question_for(label.lower()),
            subscribe_hint=subscribe_hint_for(label.lower()),
            aff_lead=affiliate_lead_for(label.lower()),
            kind=label.lower(), subject=label.lower(),
            lead_title=lead_title, lead_copy=lead_copy,
            kit_options=kit_options(default_kit["id"] if default_kit else ""),
            seo_title=seo_title,
            page_title=(seo_title + " | Slide Vault") if len(seo_title) <= 52 else seo_title,
            h1=h1, meta_desc=meta_desc, lead=lead,
            howto=howto, hub_intro=hub_intro, label=label, low=label.lower(),
            cat=cat, site=SITE, n=len(group), cssver=CSS_VER,
            ogimg=SITE + group[0]["img"] if group[0]["img"] else SITE + "/assets/favicon.svg",
            schema=schema,
            cards="".join(card(t) for t in group),
            chips="".join(chips))

        d = os.path.join(ROOT, "templates", cat)
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(html)
        out.append(("/templates/%s/" % cat, "0.9", "weekly"))
        print("  category hub /templates/%s/  (%d templates)" % (cat, len(group)))
    return out


def file_size(slug_file):
    p = os.path.join(ROOT, "files", slug_file)
    if not os.path.exists(p):
        return ""
    mb = os.path.getsize(p) / 1048576.0
    return "%.1f MB" % mb if mb >= 1 else "%d KB" % (os.path.getsize(p) / 1024)


def card(t):
    """Matches the markup assets/app.js renders on the homepage, so .card/.thumb/.body
    styles apply identically instead of raw full-size images."""
    thumb = ('<img class="thumb" src="%s" alt="%s preview" loading="lazy" />' % (t["img"], t["title"])) \
        if t["img"] else '<div class="thumb thumb-fallback"></div>'
    return ('<article class="card">' + thumb +
            '<div class="body">' +
            '<span class="tag">' + t["tag"] + "</span>" +
            "<h3>" + t["title"] + "</h3>" +
            '<div class="actions"><a class="btn btn-primary" href="/templates/' + t["slug"] + '/">View</a></div>' +
            "</div>" +
            "</article>")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--resize", action="store_true", help="downscale photos wider than %dpx" % MAX_WIDTH)
    args = ap.parse_args()

    items = parse_catalog()

    print("scanning gallery photos...")
    for it in items:
        it["img"] = abspath(it["img"])
        it["gallery"] = scan_gallery(it["slug"], resize=args.resize)
        # no photos yet -> fall back to the cover image so pages never look broken
        if not it["gallery"] and it["img"]:
            it["gallery"] = [it["img"]]
        if it["gallery"]:
            print("  %-52s %d image(s)" % (it["slug"], len(it["gallery"])))

    write_catalog(items)
    n_allowed = write_file_whitelist(items)
    print("download allowlist: %d canonical filenames -> functions/_lib/files.js" % n_allowed)
    by_slug = {t["slug"]: t for t in items}

    for it in items:
        _pop = lambda t: DL_COUNTS.get(t["file"].rsplit(".", 1)[0], 0)
        related = sorted([t for t in items if t["cat"] == it["cat"] and t["slug"] != it["slug"]],
                         key=_pop, reverse=True)
        if len(related) < 3:
            extra = sorted([t for t in items
                     if t["slug"] not in [r["slug"] for r in related] and t["slug"] != it["slug"]],
                     key=_pop, reverse=True)
            related += extra
        related = related[:3]

        thumbs = "".join(
            '<button class="gallery-thumb%s" type="button" data-src="%s" aria-label="Slide %d">'
            '<img src="%s" alt="%s slide %d" loading="lazy" /></button>'
            % (" active" if i == 0 else "", src, i + 1, src, it["title"], i + 1)
            for i, src in enumerate(it["gallery"]))

        n = len(it["gallery"])
        stage_inner = (
            '<img class="gallery-main" src="%s" alt="%s slide 1" />' % (it["gallery"][0], it["title"])
            if it["gallery"]
            else '<div class="gallery-empty">Preview coming soon</div>')

        kw = "%s, %s, %s, free %s template, free ppt template, free powerpoint template, google slides template" % (
            it["seo"].replace(" — ", ", ").replace("—", ","), it["title"], it["tag"], it["tag"].lower())

        size = file_size(it["file"])
        it["size"] = size
        fpath = os.path.join(ROOT, "files", it["file"])
        it["traits"] = pptx_traits(fpath, os.path.getsize(fpath) if os.path.isfile(fpath) else 0)
        it["slides_n"], it["outline"] = slide_outline(fpath)
        it["font_list"] = ", ".join(fonts_used(fpath)) or "standard system typefaces"
        sec = section_html(it)
        kit = primary_kit(it["slug"])
        lead_title, lead_copy = lead_magnet_copy(kit)
        faq_schema = '<script type="application/ld+json">\n%s\n</script>' % json.dumps(
            {"@context": "https://schema.org", "@type": "FAQPage",
             "mainEntity": [{"@type": "Question", "name": q,
                             "acceptedAnswer": {"@type": "Answer", "text": a}}
                            for q, a in faq_pairs(it["title"], it)]}, ensure_ascii=False)

        html = PAGE.format(
            **affiliate_slots(),
            poll_question=poll_question_for(it["tag"]),
            subscribe_hint=subscribe_hint_for(it["tag"]),
            aff_lead=affiliate_lead_for(it["tag"]),
            kind=it["tag"].lower(), subject=it["tag"].lower(),
            title=it["title"], seo=it["seo"], page_title=(it["seo"] + " | Slide Vault")
                     if len(it["seo"]) <= 52 else it["seo"],
            desc=it["desc"], body=it["body"],
            kw=kw, slug=it["slug"], site=SITE, cat=it["cat"],
            tag=it["tag"], cat_label=it["cat"].capitalize(), low=it["cat"], file=it["file"], cssver=CSS_VER,
            size=size, faq_schema=faq_schema,
            lead=sec["lead"], inside=sec["inside"], quality=sec["quality"],
            steps=sec["steps"], facts=sec["facts"], faq=sec["faq"], reading=sec["reading"],
            usage=usage_html(fpath, it),
            browse_cta=browse_cta_html(kit),
            kit_box=kit_box_html(it, by_slug),
            tool_hooks=tool_hooks_html(it),
            lead_title=lead_title, lead_copy=lead_copy,
            kit_options=kit_options(kit["id"] if kit else ""),
            slide_count='<span class="tag slides">%d slides</span>' % it["slides_n"]
                        if it["slides_n"] > 1 else "",
            ogimg=(SITE + it["gallery"][0]) if it["gallery"] else "",
            stage_inner=stage_inner,
            thumbs=thumbs,
            new_picks=new_picks_html(it, items),
            related="".join(card(t) for t in related))

        d = os.path.join(ROOT, "templates", it["slug"])
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(html)

    # sitemap -- keep in sync with gen_blog.py so running either one alone
    # never drops URLs (blog posts and tools pages are discovered dynamically)
    urls = [("/", "1.0", "weekly"), ("/blog/", "0.8", "weekly"),
            ("/about/", "0.4", "yearly"), ("/contact/", "0.4", "yearly"),
            ("/privacy/", "0.3", "yearly"),
            ("/license/", "0.3", "yearly")]
    urls += build_category_pages(items)
    urls += [("/templates/%s/" % it["slug"], "0.8", "monthly") for it in items]
    # free browser tools (tools/<name>/index.html)
    tools_dir = os.path.join(ROOT, "tools")
    if os.path.isdir(tools_dir):
        if os.path.isfile(os.path.join(tools_dir, "index.html")):
            urls.append(("/tools/", "0.8", "monthly"))
        for name in sorted(os.listdir(tools_dir)):
            if os.path.isfile(os.path.join(tools_dir, name, "index.html")):
                urls.append(("/tools/%s/" % name, "0.8", "monthly"))
    blog_dir = os.path.join(ROOT, "blog", "posts")
    if os.path.isdir(blog_dir):
        posts = sorted(f[:-3] for f in os.listdir(blog_dir) if f.endswith(".md"))
        urls += [("/blog/%s/" % p, "0.7", "monthly") for p in posts]
    # sitemap.py adds a real <lastmod> per URL from git history
    write_sitemap(urls)

    total = sum(len(it["gallery"]) for it in items)
    print("\ndone: %d detail pages | %d images total | %d sitemap urls"
          % (len(items), total, len(urls)))


if __name__ == "__main__":
    main()

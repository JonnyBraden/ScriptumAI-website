#!/usr/bin/env python3
"""
Scriptum AI - search and AI-assistant discoverability build step.

Run from the repo root after adding or editing a blog post:

    python3 scripts/seo_build.py

Stdlib only, idempotent (safe to run any number of times). It:
  1. writes sitemap.xml (every real page + every post in blog/posts.json)
  2. writes the "Latest posts" section of llms.txt
  3. refreshes the static post list inside blog/index.html (so crawlers that
     don't run JavaScript still see every post)
  4. adds/refreshes JSON-LD structured data (<script ... data-seo="scriptum">)
     and missing canonical / Open Graph tags on key pages and every post
  5. inserts the printable checklist offer above each post's "Book a demo" block

Facts used below come from the live site (tryscriptum.ai). If pricing or
positioning changes on /pricing, update OFFERS / ORG_DESCRIPTION here.
"""
import html, json, os, re, subprocess, sys
from datetime import date

ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.getcwd()
SITE = "https://tryscriptum.ai"
ORG_ID = SITE + "/#organization"
WEBSITE_ID = SITE + "/#website"
APP_ID = SITE + "/#software"

# Add official profile URLs here once they exist (LinkedIn company page,
# Crunchbase, G2, Capterra, Legaltech Hub, Product Hunt, Microsoft AppSource,
# Wikidata). Only list profiles that belong to THIS Scriptum AI.
SAME_AS = ["https://www.g2.com/products/scriptum-ai/reviews", "https://www.capterra.com/p/10282044/Scriptum-AI/"]

ORG_DESCRIPTION = ("Scriptum AI is the operating system for transactional legal teams: "
    "AI-assisted drafting inside Microsoft Word from a firm's own precedents, a secure "
    "matter workspace for the client and the other side, negotiation support, and a "
    "clause library that belongs to the firm.")

# (path, file, changefreq, priority, kind)
PAGES = [
    ("/", "index.html", "weekly", "1.0", "home"),
    ("/pricing", "pricing.html", "monthly", "0.9", "pricing"),
    ("/product/draft", "product/draft.html", "monthly", "0.8", "product"),
    ("/product/collaborate", "product/collaborate.html", "monthly", "0.8", "product"),
    ("/product/negotiate", "product/negotiate.html", "monthly", "0.8", "product"),
    ("/product/clause-library", "product/clause-library.html", "monthly", "0.8", "product"),
    ("/blog/", "blog/index.html", "daily", "0.8", "blogindex"),
    ("/guides", "guides.html", "monthly", "0.4", "page"),
    ("/security", "security.html", "monthly", "0.6", "page"),
    ("/legal-ai-evaluation-checklist", "legal-ai-evaluation-checklist.html", "monthly", "0.6", "page"),
    ("/ai-policy", "ai-policy.html", "monthly", "0.5", "page"),
    ("/sub-processors", "sub-processors.html", "monthly", "0.4", "page"),
    ("/privacy", "privacy.html", "yearly", "0.3", "page"),
    ("/terms", "terms.html", "yearly", "0.3", "page"),
    ("/data-protection", "data-protection.html", "yearly", "0.3", "page"),
]

OFFERS = [
    ("Starter", "79", "Drafting agent, review agent with partner sign-off, Word add-in, matter workspace, instant redline, firm clause library."),
    ("Pro", "119", "Everything in Starter plus the negotiation agent, collaboration agent, firm playbook and counterparty history, and a running issues list."),
]

FEATURES = [
    "Microsoft Word add-in for AI-assisted drafting from the firm's own precedents and house style",
    "Drafting agent: first drafts from template, term sheet and email chain",
    "Review agent: reviews the other side's markup against the firm's playbook for partner sign-off",
    "Negotiation agent working inside limits set by the partner",
    "Collaboration agent for client and partner questions",
    "Secure matter workspace for the team, the client and opposing counsel, with approval flows",
    "Instant redlines and running issues lists across negotiation rounds",
    "Firm-owned clause library captured automatically as lawyers work",
    "No training on customer documents; firm-level data isolation; EU data hosting",
]

FAQ_PRICING = [  # visible, answered questions on /pricing only
    ("Do you train AI models on our documents?",
     "No. Your data is never used to train models, and each firm's data is kept separate from every other firm's."),
    ("Who owns the clause library?",
     "Your firm does, on every plan. It stays with the firm when people leave."),
    ("Where is our data stored?", "In the EU."),
]


# Blog posts are attributed to the organisation. A posts.json "author" that names
# the founder is ignored, so a later build cannot put that name back on a card
# or into JSON-LD.
def founder_author(name):
    return bool(re.search(r"braden|jonny|jonathan", name or "", re.I))


def strip_tags(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def faq_from_html(doc):
    """Read the visible FAQ (<section class="faq">, each question an <h3> or a <summary>) so the
    FAQPage schema always matches what readers see on the page."""
    m = re.search(r'<section[^>]*class="[^"]*\bfaq\b[^"]*"[^>]*>(.*?)</section>', doc, re.S)
    if not m:
        return []
    parts = re.split(r"<(?:h3|summary)[^>]*>(.*?)</(?:h3|summary)>", m.group(1), flags=re.S)
    out = []
    for i in range(1, len(parts) - 1, 2):
        q, a = strip_tags(parts[i]), strip_tags(parts[i + 1])
        if q and a:
            out.append((q, a))
    return out


def faq_node(url, qa):
    return {"@type": "FAQPage", "@id": url + "#faq", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
        for q, a in qa]}


def rd(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return f.read()


def wr(p, s):
    full = os.path.join(ROOT, p)
    os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
    old = open(full, encoding="utf-8").read() if os.path.exists(full) else None
    if old != s:
        with open(full, "w", encoding="utf-8") as f:
            f.write(s)
        print("updated", p)


def git_date(p):
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cs", "--", p], cwd=ROOT,
                             capture_output=True, text=True).stdout.strip()
        return out or None
    except Exception:
        return None


def meta(doc, name, attr="name"):
    m = re.search(r'<meta\s+%s="%s"\s+content="([^"]*)"' % (attr, re.escape(name)), doc, re.I)
    return html.unescape(m.group(1)) if m else None


def title_of(doc):
    m = re.search(r"<title>(.*?)</title>", doc, re.S | re.I)
    t = html.unescape(m.group(1).strip()) if m else ""
    return re.sub(r"\s*\|\s*Scriptum AI\s*$", "", t)


def org_node(full=False):
    n = {"@type": "Organization", "@id": ORG_ID, "name": "Scriptum AI", "url": SITE + "/",
         "logo": {"@type": "ImageObject", "url": LOGO_URL, "width": 512, "height": 512}}
    if full:
        n.update({
            "alternateName": "Scriptum",
            "description": ORG_DESCRIPTION,
            "disambiguatingDescription": "Legal technology company based in Northern Ireland behind tryscriptum.ai, building AI drafting and negotiation tools for transactional lawyers. Not connected with other companies or apps called Scriptum.",
            "image": LOGO_URL,
            "email": CONTACT_EMAIL,
            "contactPoint": {"@type": "ContactPoint", "contactType": "sales", "email": CONTACT_EMAIL,
                             "areaServed": ["GB", "IE", "US", "CA"], "availableLanguage": "en"},
            "address": {"@type": "PostalAddress", "addressRegion": "Northern Ireland", "addressCountry": "GB"},
            "areaServed": [{"@type": "Country", "name": "United Kingdom"}, {"@type": "Country", "name": "Ireland"},
                           {"@type": "Country", "name": "United States"}, {"@type": "Country", "name": "Canada"}],
            "funder": [{"@type": "Organization", "name": "TechStart"},
                       {"@type": "Organization", "name": "Invest Northern Ireland"}],
            "knowsAbout": ["Legal AI", "AI-assisted contract drafting", "Transactional law",
                           "Contract negotiation", "Legal knowledge management", "Clause library software",
                           "Microsoft Word add-ins for lawyers"],
        })
        if SAME_AS:
            n["sameAs"] = SAME_AS
    return n


def app_node():
    offers = []
    for cur, starter, pro, note in PRICES:
        for name, price, desc in (("Starter", starter, OFFERS[0][2]), ("Pro", pro, OFFERS[1][2])):
            offers.append({
                "@type": "Offer", "name": "%s (%s)" % (name, cur), "description": desc + " " + note,
                "price": price, "priceCurrency": cur, "url": SITE + "/pricing",
                "eligibleRegion": {"GBP": "GB", "EUR": "IE", "USD": "US", "CAD": "CA"}[cur],
                "priceSpecification": {"@type": "UnitPriceSpecification", "price": price, "priceCurrency": cur,
                                       "unitText": "per user per month", "billingDuration": "P1M",
                                       "valueAddedTaxIncluded": False},
            })
    return {
        "@type": "SoftwareApplication", "@id": APP_ID, "name": "Scriptum AI",
        "applicationCategory": "BusinessApplication",
        "applicationSubCategory": "Legal AI contract drafting and negotiation",
        "operatingSystem": "Microsoft Word (add-in), Web",
        "url": SITE + "/", "image": LOGO_URL, "description": ORG_DESCRIPTION,
        "publisher": {"@id": ORG_ID}, "provider": {"@id": ORG_ID},
        "audience": {"@type": "BusinessAudience",
                     "audienceType": "Transactional lawyers in mid-sized law firms with between 5 and 500 fee earners in the UK, Ireland, the USA and Canada, and in-house legal teams"},
        "featureList": FEATURES, "offers": offers,
    }


def crumbs(items):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": SITE + u}
        for i, (n, u) in enumerate(items)]}


def ld_block(graph):
    body = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, indent=2)
    body = body.replace("</", "<\\/")
    return '<script type="application/ld+json" data-seo="scriptum">\n' + body + "\n</script>\n"


def set_ld(doc, graph, drop_plain=False):
    doc = re.sub(r'<script type="application/ld\+json" data-seo="scriptum">.*?</script>\n?', "", doc, flags=re.S)
    if drop_plain:  # remove the old hand-written Article block in posts
        doc = re.sub(r'<script type="application/ld\+json">\s*\{[^<]*?"@type":\s*"(?:Article|BlogPosting)".*?</script>\n?', "", doc, flags=re.S)
    return doc.replace("</head>", ld_block(graph) + "</head>", 1)


def ensure_head_tags(doc, url, title, desc, og_type):
    add = []
    if 'rel="canonical"' not in doc:
        add.append('<link rel="canonical" href="%s">' % url)
    if 'property="og:type"' not in doc:
        add.append('<meta property="og:type" content="%s">' % og_type)
    if 'property="og:url"' not in doc:
        add.append('<meta property="og:url" content="%s">' % url)
    if 'property="og:title"' not in doc and title:
        add.append('<meta property="og:title" content="%s | Scriptum AI">' % html.escape(title))
    if 'property="og:description"' not in doc and desc:
        add.append('<meta property="og:description" content="%s">' % html.escape(desc))
    if 'property="og:site_name"' not in doc:
        add.append('<meta property="og:site_name" content="Scriptum AI">')
    if 'property="og:locale"' not in doc:
        add.append('<meta property="og:locale" content="en_GB">')
    if not add:
        return doc
    block = "\n".join(add) + "\n"
    m = re.search(r'<meta name="description"[^>]*>\n?', doc)
    if m:
        return doc[:m.end()] + block + doc[m.end():]
    return doc.replace("</head>", block + "</head>", 1)


# ===================== ADDITIONS FOR scripts/seo_build.py =====================
# Paste below the existing helper functions (after ensure_head_tags) and wire
# them in as described in spec.md section 3. Stdlib only.
import hashlib

LOGO_URL = SITE + "/assets/brand/scriptum-logo-512.png"
OG_DEFAULT = SITE + "/assets/brand/og-default.png"
CONTACT_EMAIL = "info@scriptumai.co"

# Pages with Search Console impressions. Every post links to two of these
# (rotated by slug), so each one gets roughly 30 contextual internal links.
PRIORITY_POSTS = [
    "best-ai-drafting-tool-for-in-house-legal-teams",
    "best-legal-ai-for-mid-sized-uk-law-firms",
    "building-a-clause-library-lawyers-will-use",
    "does-a-mid-sized-firm-need-enterprise-legal-ai",
    "how-ai-drafting-increases-law-firm-capacity",
]

# One money-page link per post, chosen by tag.
MONEY_BY_TAG = {
    "Knowledge": ("/product/clause-library", "Clause library software for law firms"),
    "Drafting": ("/product/draft", "AI drafting in Microsoft Word"),
    "Capacity": ("/product/draft", "AI drafting in Microsoft Word"),
    "Negotiate": ("/product/negotiate", "AI contract negotiation and redlining"),
    "Negotiation": ("/product/negotiate", "AI contract negotiation and redlining"),
    "Compliance": ("/security", "How Scriptum keeps client data secure"),
    "Comparison": ("/pricing", "Scriptum pricing: from £79 per user per month"),
    "Pricing": ("/pricing", "Scriptum pricing: from £79 per user per month"),
    "Guide": ("/pricing", "Scriptum pricing: from £79 per user per month"),
}
MONEY_DEFAULT = ("/product/draft", "AI drafting in Microsoft Word")

# "Further reading" on product pages (file -> slugs). Only slugs that exist are used.
PRODUCT_READING = {
    "product/clause-library.html": ["building-a-clause-library-lawyers-will-use",
                                    "scriptum-clause-library-how-it-differs",
                                    "precedent-bank-for-small-law-firms",
                                    "who-owns-the-knowledge-your-ai-creates"],
    "product/draft.html": ["what-is-ai-assisted-contract-drafting",
                           "best-ai-drafting-tool-for-in-house-legal-teams",
                           "best-ai-tool-for-drafting-contracts-in-microsoft-word",
                           "how-ai-drafting-increases-law-firm-capacity"],
    "product/negotiate.html": ["ai-contract-negotiation-software-uk",
                               "fallback-ladders-in-contract-negotiation",
                               "tracking-negotiation-positions-round-over-round",
                               "best-ai-tool-for-reviewing-a-contract-markup"],
    "product/collaborate.html": ["keeping-client-data-confidential-with-ai",
                                 "legal-ai-security-questions-for-law-firms",
                                 "the-client-experience-edge-in-transactional-law"],
    "pricing.html": ["legal-ai-pricing-uk-2026",
                     "best-legal-ai-for-mid-sized-uk-law-firms",
                     "does-a-mid-sized-firm-need-enterprise-legal-ai"],
    "index.html": ["best-legal-ai-for-mid-sized-uk-law-firms",
                   "best-ai-drafting-tool-for-in-house-legal-teams",
                   "building-a-clause-library-lawyers-will-use",
                   "harvey-alternative-for-uk-law-firms",
                   "legal-ai-pricing-uk-2026"],
}

# Prices by jurisdiction. Must match assets/pricing.js exactly.
PRICES = [("GBP", "79", "119", "Prices exclude VAT."), ("EUR", "95", "139", "Prices exclude VAT."),
          ("USD", "105", "159", "Prices exclude applicable taxes."), ("CAD", "149", "225", "Prices exclude applicable taxes.")]

FAVICON_TAGS = ('<link rel="icon" href="/favicon.ico" sizes="48x48">\n'
                '<link rel="icon" href="/favicon.svg" type="image/svg+xml">\n'
                '<link rel="apple-touch-icon" href="/apple-touch-icon.png">')


def _rot(slug, seq, n):
    """Deterministic rotation so links spread evenly and builds stay idempotent."""
    if not seq:
        return []
    k = int(hashlib.md5(slug.encode("utf-8")).hexdigest(), 16) % len(seq)
    return (seq[k:] + seq[:k])[:n]


def _linked_slugs(doc):
    return set(re.findall(r'href=["\'](?:https://tryscriptum\.ai)?/blog/([a-z0-9-]+)["\']', doc))


def related_block(p, posts, doc):
    by_slug = {q["slug"]: q for q in posts}
    already = _linked_slugs(re.sub(r"<!-- RELATED:START.*?<!-- RELATED:END -->", "", doc, flags=re.S))
    # UK-focus rule: never suggest US/Canada posts as related reading
    already |= {"best-legal-ai-for-mid-sized-law-firms-in-the-us", "can-canadian-lawyers-use-ai-to-draft-contracts", "can-us-lawyers-use-ai-to-draft-contracts"}
    pool_pri = [s for s in PRIORITY_POSTS if s in by_slug and s != p["slug"] and s not in already]
    picks = _rot(p["slug"], pool_pri, 2)
    # Neighbours in date order (next older, next newer, cyclic): first within the
    # same tag, then across all posts. Guarantees every post is linked from others.
    def neighbours(seq):
        if p["slug"] not in seq:
            return []
        i = seq.index(p["slug"])
        order = []
        for step in range(1, len(seq)):
            for j in (i + step, i - step):
                s2 = seq[j % len(seq)]
                if s2 not in order:
                    order.append(s2)
        return order
    tag_seq = [q["slug"] for q in posts if q.get("tag") == p.get("tag")]
    all_seq = [q["slug"] for q in posts]
    for s2 in neighbours(tag_seq) + neighbours(all_seq):
        if len(picks) >= 4:
            break
        if s2 != p["slug"] and s2 not in already and s2 not in picks:
            picks.append(s2)
    href, label = MONEY_BY_TAG.get(p.get("tag", ""), MONEY_DEFAULT)
    items = "\n".join('    <li><a href="/blog/%s">%s</a></li>' % (s, html.escape(by_slug[s]["title"])) for s in picks)
    return ('<!-- RELATED:START (generated by scripts/seo_build.py) -->\n'
            '<aside class="related-reading" aria-labelledby="related-reading-h">\n'
            '  <h2 id="related-reading-h">Related reading</h2>\n'
            '  <ul>\n%s\n  </ul>\n'
            '  <p class="related-product">Product: <a href="%s">%s</a></p>\n'
            '</aside>\n<!-- RELATED:END -->' % (items, href, html.escape(label)))


def set_related(doc, block):
    doc = re.sub(r"<!-- RELATED:START.*?<!-- RELATED:END -->\n[ \t]*", "", doc, flags=re.S)
    i = doc.find("<!-- CHECKLIST:START")
    if i == -1:
        i = doc.find('<aside class="checklist-offer">')
    if i == -1:
        i = doc.find('<div class="article-cta">')
    if i == -1:
        i = doc.find("</article>")
    if i == -1:
        return doc
    return doc[:i] + block + "\n  " + doc[i:]


CHECKLIST_OFFER = (
    '<!-- CHECKLIST:START (generated by scripts/seo_build.py) -->\n'
    '<aside class="checklist-offer">\n'
    '  <p><strong>Evaluating legal AI for your firm?</strong> Use our printable '
    '<a href="/legal-ai-evaluation-checklist">legal AI evaluation checklist for UK firms</a> '
    'to compare every tool on your shortlist on the same questions.</p>\n'
    '</aside>\n<!-- CHECKLIST:END -->'
)


def set_checklist_offer(doc):
    """Keep a short checklist offer directly above the Book a demo block."""
    doc = re.sub(r"<!-- CHECKLIST:START.*?<!-- CHECKLIST:END -->\n[ \t]*", "", doc, flags=re.S)
    doc = re.sub(r'<aside class="checklist-offer">.*?</aside>\n[ \t]*', "", doc, flags=re.S)
    i = doc.find('<div class="article-cta">')
    if i == -1:
        return doc
    return doc[:i] + CHECKLIST_OFFER + "\n  " + doc[i:]


def product_reading_block(f, posts):
    by_slug = {q["slug"]: q for q in posts}
    slugs = [s for s in PRODUCT_READING.get(f, []) if s in by_slug]
    if not slugs:
        return ""
    items = "\n".join('      <li><a href="/blog/%s">%s</a></li>' % (s, html.escape(by_slug[s]["title"])) for s in slugs)
    return ('<!-- READING:START (generated by scripts/seo_build.py) -->\n'
            '<section class="pad related-reading-section"><div class="wrap related-reading">\n'
            '    <h2>Further reading</h2>\n    <ul>\n%s\n    </ul>\n'
            '</div></section>\n<!-- READING:END -->\n' % items)


def set_product_reading(doc, block):
    doc = re.sub(r"<!-- READING:START.*?<!-- READING:END -->\n?", "", doc, flags=re.S)
    if not block:
        return doc
    i = doc.find("<footer")
    return doc if i == -1 else doc[:i] + block + doc[i:]


def first_article_image(doc, page_url):
    from urllib.parse import urljoin
    m = re.search(r'<article.*?<img[^>]+src="([^"]+)"', doc, re.S)
    return urljoin(page_url, m.group(1)) if m else None


def ensure_social_and_icons(doc, image):
    """og:image, twitter tags, crawlable favicons, en-GB lang. Idempotent."""
    if 'property="og:image"' not in doc:
        tags = ['<meta property="og:image" content="%s">' % image]
        if image == OG_DEFAULT:
            tags += ['<meta property="og:image:width" content="1200">',
                     '<meta property="og:image:height" content="630">']
        tags.append('<meta property="og:image:alt" content="Scriptum AI">')
        doc = doc.replace("</head>", "\n".join(tags) + "\n</head>", 1)
    if 'name="twitter:card"' not in doc:
        doc = doc.replace("</head>", '<meta name="twitter:card" content="summary_large_image">\n</head>', 1)
    if 'name="twitter:image"' not in doc:
        doc = doc.replace("</head>", '<meta name="twitter:image" content="%s">\n</head>' % image, 1)
    doc = re.sub(r'<link rel="icon" href="data:image/svg\+xml[^"]*">', FAVICON_TAGS, doc, count=1)
    if 'href="/favicon.ico"' not in doc:
        doc = doc.replace("</head>", FAVICON_TAGS + "\n</head>", 1)
    doc = re.sub(r'<html lang="en">', '<html lang="en-GB">', doc, count=1)
    return doc


def lint(path, doc):
    t = re.search(r"<title>(.*?)</title>", doc, re.S)
    d = re.search(r'<meta\s+name="description"\s+content="([^"]*)"', doc)
    t = html.unescape(t.group(1).strip()) if t else ""
    d = html.unescape(d.group(1)) if d else ""
    warn = []
    if not t or len(t) > 60: warn.append("title %d chars" % len(t))
    if not d or len(d) > 160 or len(d) < 70: warn.append("description %d chars" % len(d))
    if len(re.findall(r"<h1[\s>]", doc)) != 1: warn.append("needs exactly one <h1>")
    if re.search(r"braden|jonny|jonathan", doc, re.I): warn.append("FOUNDER NAME PRESENT")
    if warn:
        print("LINT %s: %s" % (path, "; ".join(warn)))

def load_posts():
    posts = json.loads(rd("blog/posts.json"))
    posts.sort(key=lambda p: p["date"], reverse=True)
    return posts


def post_ld_info(doc):
    m = re.search(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', doc, re.S)
    info = {}
    if m:
        try:
            j = json.loads(m.group(1))
            j = j.get("@graph", [j])[0] if isinstance(j, dict) else {}
            info = {k: j.get(k) for k in ("datePublished", "dateModified", "author")}
        except Exception:
            pass
    return info


def do_posts(posts):
    out = []
    for p in posts:
        path = "blog/%s.html" % p["slug"]
        if not os.path.exists(os.path.join(ROOT, path)):
            print("WARNING: posts.json lists missing file", path)
            continue
        doc = rd(path)
        url = "%s/blog/%s" % (SITE, p["slug"])
        doc = set_related(doc, related_block(p, posts, doc))
        doc = set_checklist_offer(doc)
        image = first_article_image(doc, url) or OG_DEFAULT
        info = post_ld_info(doc)
        published = info.get("datePublished") or p["date"]
        modified = info.get("dateModified") or published
        if modified < p["date"]:
            modified = p["date"]
        if p.get("updated") and p["updated"] > modified:
            modified = p["updated"]
        desc = meta(doc, "description") or p.get("excerpt", "")
        author_name = (p.get("author") or "").strip()
        if founder_author(author_name):
            author_name = ""
        if not author_name and isinstance(info.get("author"), dict):
            existing = info["author"]
            author_name = (existing.get("name") or "").strip()
            if founder_author(author_name) or founder_author(existing.get("@id") or ""):
                author_name = ""
        if author_name and "[[" not in author_name:
            author = {"@type": "Person", "name": author_name}
        else:
            author = {"@id": ORG_ID}
        graph = [
            {"@type": "BlogPosting", "@id": url + "#article", "headline": p["title"],
             "description": desc, "url": url, "mainEntityOfPage": url, "image": [image],
             "datePublished": published, "dateModified": modified,
             "author": author, "publisher": {"@id": ORG_ID}, "inLanguage": "en-GB",
             "articleSection": p.get("tag", ""), "isPartOf": {"@id": SITE + "/blog/#blog"},
             "about": {"@id": APP_ID} if "scriptum" in (p["title"] + p["slug"]).lower() else None},
            crumbs([("Home", "/"), ("Blog", "/blog/"), (p["title"], "/blog/" + p["slug"])]),
            org_node(),
        ]
        qa = faq_from_html(doc)
        if qa:
            graph.append(faq_node(url, qa))
        graph[0] = {k: v for k, v in graph[0].items() if v not in (None, "")}
        doc = ensure_head_tags(doc, url, p["title"], desc, "article")
        doc = ensure_social_and_icons(doc, image)
        doc = set_ld(doc, graph, drop_plain=True)
        lint(path, doc)
        wr(path, doc)
        out.append((p, modified))
    return out


def do_pages(posts):
    for path_url, f, _, _, kind in PAGES:
        if not os.path.exists(os.path.join(ROOT, f)):
            continue
        doc = rd(f)
        doc = set_product_reading(doc, product_reading_block(f, posts))
        url = SITE + path_url
        title = title_of(doc)
        desc = meta(doc, "description")
        page = {"@type": "WebPage", "@id": url + "#webpage", "url": url, "name": title or "Scriptum AI",
                "description": desc, "isPartOf": {"@id": WEBSITE_ID}, "publisher": {"@id": ORG_ID},
                "inLanguage": "en-GB"}
        if kind == "home":
            graph = [org_node(full=True),
                     {"@type": "WebSite", "@id": WEBSITE_ID, "url": SITE + "/", "name": "Scriptum AI",
                      "publisher": {"@id": ORG_ID}, "inLanguage": "en-GB"},
                     app_node(), dict(page, about={"@id": APP_ID})]
            if faq_from_html(doc):
                graph.append(faq_node(url, faq_from_html(doc)))
        elif kind == "pricing":
            graph = [org_node(), app_node(), dict(page, about={"@id": APP_ID}),
                     {"@type": "FAQPage", "@id": url + "#faq", "mainEntity": [
                         {"@type": "Question", "name": q,
                          "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in FAQ_PRICING]},
                     crumbs([("Home", "/"), ("Pricing", "/pricing")])]
        elif kind == "product":
            graph = [org_node(), dict(page, about={"@id": APP_ID}),
                     crumbs([("Home", "/"), (title, path_url)])]
            if faq_from_html(doc):
                graph.append(faq_node(url, faq_from_html(doc)))
        elif kind == "blogindex":
            graph = [org_node(),
                     {"@type": "Blog", "@id": SITE + "/blog/#blog", "url": url, "name": "Scriptum AI blog: legal AI for transactional lawyers",
                      "description": desc, "publisher": {"@id": ORG_ID}, "inLanguage": "en-GB",
                      "blogPost": [{"@type": "BlogPosting", "headline": p["title"],
                                    "url": "%s/blog/%s" % (SITE, p["slug"]), "datePublished": p["date"]}
                                   for p in posts]},
                     crumbs([("Home", "/"), ("Blog", "/blog/")])]
        else:
            graph = [org_node(), page, crumbs([("Home", "/"), (title, path_url)])]
            if faq_from_html(doc):
                graph.append(faq_node(url, faq_from_html(doc)))
        graph = [{k: v for k, v in n.items() if v is not None} for n in graph]
        doc = ensure_head_tags(doc, url, title, desc, "website")
        doc = ensure_social_and_icons(doc, OG_DEFAULT)
        doc = set_ld(doc, graph)
        if kind == "blogindex":
            doc = static_blog_list(doc, posts)
        lint(f, doc)
        wr(f, doc)


def static_blog_list(doc, posts):
    def fmt(d):
        y, m, dd = d.split("-")
        months = ["January", "February", "March", "April", "May", "June", "July", "August",
                  "September", "October", "November", "December"]
        return "%d %s %s" % (int(dd), months[int(m) - 1], y)
    cards = []
    for p in posts:
        meta_bits = [fmt(p["date"]), p.get("readingTime", "")]
        if p.get("author") and not founder_author(p.get("author")):
            meta_bits.append(p["author"])
        cards.append('    <a class="post-card" href="/blog/%s"><span class="post-tag">%s</span><h3>%s</h3><p>%s</p>'
                     '<div class="post-meta">%s</div></a>' % (
                         p["slug"], html.escape(p.get("tag", "")), html.escape(p["title"]),
                         html.escape(p.get("excerpt", "")), " &middot; ".join(html.escape(b) for b in meta_bits if b)))
    block = "<!-- POSTS:START (generated by scripts/seo_build.py, do not edit by hand) -->\n" + "\n".join(cards) + "\n    <!-- POSTS:END -->"
    if "<!-- POSTS:START" in doc:
        doc = re.sub(r"<!-- POSTS:START.*?<!-- POSTS:END -->", lambda _: block, doc, flags=re.S)
    else:
        doc = doc.replace('<p style="color:var(--text-dim)">Loading posts...</p>', block, 1)
    # if the fetch fails, keep the static list instead of replacing it with an error
    doc = doc.replace(
        "    .catch(function(){\n      document.getElementById('blogGrid').innerHTML =\n"
        "        '<p style=\"color:var(--text-dim)\">No posts found yet. Add your first entry to posts.json to see it here.</p>';\n    });",
        "    .catch(function(){ /* keep the static list rendered by scripts/seo_build.py */ });")
    return doc


def do_sitemap(post_dates):
    rows = []
    newest = max((m for _, m in post_dates), default=None)
    for path_url, f, freq, prio, kind in PAGES:
        if not os.path.exists(os.path.join(ROOT, f)):
            continue
        lm = git_date(f) or date.today().isoformat()
        if kind == "blogindex" and newest and newest > lm:
            lm = newest
        rows.append((SITE + path_url, lm, freq, prio))
    for p, mod in post_dates:
        rows.append(("%s/blog/%s" % (SITE, p["slug"]), mod, "monthly", "0.7"))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lm, freq, prio in rows:
        xml.append("  <url><loc>%s</loc><lastmod>%s</lastmod><changefreq>%s</changefreq><priority>%s</priority></url>"
                   % (loc, lm, freq, prio))
    xml.append("</urlset>\n")
    wr("sitemap.xml", "\n".join(xml))
    return len(rows)


def do_llms(posts):
    if not os.path.exists(os.path.join(ROOT, "llms.txt")):
        return
    doc = rd("llms.txt")
    lines = ["<!-- LATEST:START (generated by scripts/seo_build.py) -->"]
    for p in posts[:15]:
        lines.append("- [%s](%s/blog/%s): %s" % (p["title"], SITE, p["slug"], p.get("excerpt", "")))
    lines.append("<!-- LATEST:END -->")
    doc = re.sub(r"<!-- LATEST:START.*?<!-- LATEST:END -->", lambda _: "\n".join(lines), doc, flags=re.S)
    wr("llms.txt", doc)


if __name__ == "__main__":
    posts = load_posts()
    pd = do_posts(posts)
    do_pages(posts)
    n = do_sitemap(pd)
    do_llms(posts)
    print("sitemap.xml: %d URLs" % n)

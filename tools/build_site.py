# SPDX-License-Identifier: GPL-3.0-or-later
"""Render the NicBim site: Markdown in web/ to HTML in build/site.

The docs and the blog are plain GitHub-flavoured Markdown with relative images, so the same files
read correctly in the repository and on the site. Nothing generated here is committed: build/site
is the folder to upload to the S3 origin behind the CDN.

Sources:

    web/docs/*.md    one page per file; index.md is /docs/
    web/blog/*.md    one post per file; the date comes from the front matter
    web/*.html       hand-written pages, copied as they are

Every page starts with a short front matter block, then a single "# Title" heading. The title is the
same one GitHub shows. Links to other .md files are rewritten to .html on the way out.

Usage:
    python tools/build_site.py      # write build/site
    pixi run site                   # render, then serve build/site on port 8090
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from string import Template
from xml.sax.saxutils import escape as xml_escape

from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.tasklists import tasklists_plugin

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "web"
OUT = ROOT / "build" / "site"
SITE = "https://nicbim.com"
BLOG_DESCRIPTION = (
    "Notes from the build: design decisions, release notes, and what it takes to give a building "
    "a real history."
)
DEFAULT_DESCRIPTION = (
    "NicBim is open-source native BIM for architects, with version control built in. Model in IFC "
    "and keep the history in Git."
)

HEAD = Template("""  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>$title</title>
  <meta name="description" content="$description">
  <meta name="theme-color" content="#12232b">
  <meta name="color-scheme" content="light">
  <link rel="canonical" href="$url">
  <link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="/assets/styles.css">
  <link rel="alternate" type="application/rss+xml" title="NicBim blog" href="/blog/feed.xml">
  <noscript>
    <style>
      @media (max-width: 820px) {
        .site-nav { position: static; display: flex; flex-direction: row; flex-wrap: wrap; padding: 0; border: 0; background: transparent; box-shadow: none; }
        .nav-toggle { display: none; }
        .header-inner { flex-wrap: wrap; padding: 12px 0; }
      }
    </style>
  </noscript>
$extra""")

PAGE = Template("""<!doctype html>
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<html lang="en">
<head>
$head
</head>
<body>
  <a class="skip-link" href="#main">Skip to content</a>

  <header class="site-header">
    <div class="wrap header-inner">
      <a class="brand" href="/" aria-label="NicBim home">
        <svg class="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
          <rect width="32" height="32" rx="8" fill="currentColor"/>
          <path d="M9 22V10h3.2l7.6 8.1V10H23v12h-3.1L12.2 14v8H9Z" fill="#fbf8f1"/>
          <circle cx="25" cy="7" r="3" fill="#d65a38"/>
        </svg>
        <span class="brand-word">NicBim</span>
      </a>

      <button class="nav-toggle" type="button" data-nav-toggle aria-expanded="false" aria-controls="site-nav">
        <span></span>
        <span></span>
        <span></span>
        <span class="sr-only">Menu</span>
      </button>

      <nav class="site-nav" id="site-nav" data-nav aria-label="Main navigation">
$nav
        <a class="nav-github" href="https://github.com/Spiculo/nicbim">
          GitHub
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
            <path d="M3 9 9 3M4 3h5v5" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
        </a>
      </nav>
    </div>
  </header>

  <main id="main">
$body
  </main>

  <footer class="site-footer">
    <div class="wrap footer-grid">
      <div class="footer-brand">
        <a class="brand" href="/" aria-label="NicBim home">
          <svg class="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
            <rect width="32" height="32" rx="8" fill="currentColor"/>
            <path d="M9 22V10h3.2l7.6 8.1V10H23v12h-3.1L12.2 14v8H9Z" fill="#12232b"/>
            <circle cx="25" cy="7" r="3" fill="#d65a38"/>
          </svg>
          <span class="brand-word">NicBim</span>
        </a>
        <p>Open-source native BIM for architects. Model in IFC. Keep the history in Git.</p>
      </div>

      <div class="footer-col">
        <h3>Product</h3>
        <a href="/#features">Features</a>
        <a href="/#git">Git workflow</a>
        <a href="/download.html">Download</a>
      </div>

      <div class="footer-col">
        <h3>Learn</h3>
        <a href="/docs/">Documentation</a>
        <a href="/blog/">Blog</a>
        <a href="/releases.html">Releases</a>
      </div>

      <div class="footer-col">
        <h3>Community</h3>
        <a href="https://github.com/Spiculo/nicbim">GitHub</a>
        <a href="https://github.com/Spiculo/nicgit">NicGit</a>
        <a href="https://github.com/Spiculo/nicbim/blob/main/LICENSE">License</a>
      </div>
    </div>

    <div class="wrap footer-bottom">
      <span>© <span data-year></span> NicBim</span>
      <span>Built with IFC · GPL-3.0-or-later · Pre-1.0</span>
    </div>
  </footer>

  <script src="/assets/site.js" defer></script>
</body>
</html>
""")

NAV_ITEMS = [
    ("/#features", "Features", "features"),
    ("/#git", "Git", "git"),
    ("/download.html", "Download", "download"),
    ("/docs/", "Docs", "docs"),
    ("/blog/", "Blog", "blog"),
]

MD_LINK = re.compile(r'href="([^"#:]+)\.md(#[^"]*)?"')
TITLE_LINE = re.compile(r"#\s+(.+?)\s*$")


def nav(current: str) -> str:
    rows = []
    for href, label, key in NAV_ITEMS:
        marker = ' aria-current="page"' if key == current else ""
        rows.append(f'        <a href="{href}"{marker}>{label}</a>')
    return "\n".join(rows)


def page_html(
    *,
    title: str,
    description: str,
    url: str,
    current: str,
    body: str,
    article_date: str | None = None,
    jsonld: dict | None = None,
) -> str:
    extra = []
    og_type = "article" if article_date else "website"
    extra.append(f'  <meta property="og:type" content="{og_type}">')
    extra.append('  <meta property="og:site_name" content="NicBim">')
    extra.append(f'  <meta property="og:title" content="{html.escape(title, quote=True)}">')
    extra.append(f'  <meta property="og:description" content="{html.escape(description, quote=True)}">')
    extra.append(f'  <meta property="og:url" content="{SITE}{url}">')
    if article_date:
        extra.append(f'  <meta property="article:published_time" content="{article_date}">')
    extra.append('  <meta name="twitter:card" content="summary">')
    if jsonld is not None:
        extra.append("")
        extra.append('  <script type="application/ld+json">')
        extra.append(_indent(json.dumps(jsonld, indent=2), 2))
        extra.append("  </script>")

    head = HEAD.substitute(
        title=html.escape(title, quote=True),
        description=html.escape(description, quote=True),
        url=f"{SITE}{url}",
        extra="\n".join(extra),
    )
    return PAGE.substitute(head=head, nav=nav(current), body=body)


def _indent(text: str, spaces: int) -> str:
    pad = " " * spaces
    return "\n".join(pad + line if line else line for line in text.splitlines())


def split_front_matter(text: str, path: Path) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        raise SystemExit(f"{path}: expected a front matter block starting with ---")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise SystemExit(f"{path}: front matter block is not closed")
    meta: dict[str, str] = {}
    for number, line in enumerate(text[4:end].splitlines(), start=2):
        if not line.strip():
            continue
        key, colon, value = line.partition(":")
        if not colon:
            raise SystemExit(f"{path}:{number}: expected 'key: value'")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        meta[key.strip()] = value
    return meta, text[end + 5 :]


def take_title(body: str, path: Path) -> tuple[str, str]:
    lines = body.splitlines()
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        match = TITLE_LINE.match(line)
        if not match:
            break
        return match.group(1), "\n".join(lines[index + 1 :]).lstrip("\n")
    raise SystemExit(f"{path}: the page must start with a '# Title' heading")


def make_markdown() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": True, "linkify": True})
    md.enable("table")
    md.enable("strikethrough")
    md.use(tasklists_plugin, enabled=True)
    md.use(footnote_plugin)
    md.use(anchors_plugin, min_level=2, max_level=3)
    return md


def render_markdown(md: MarkdownIt, body: str) -> str:
    rendered = md.render(body)
    return MD_LINK.sub(lambda m: f'href="{m.group(1)}.html{m.group(2) or ""}"', rendered)


def reading_minutes(body: str) -> int:
    words = len(re.sub(r"<[^>]+>", " ", body).split())
    return max(1, (words + 199) // 200)


def read_pages(directory: Path, kind: str) -> list[dict]:
    if not directory.is_dir():
        return []
    pages = []
    for path in sorted(directory.glob("*.md")):
        meta, body = split_front_matter(path.read_text(encoding="utf-8"), path)
        title, body = take_title(body, path)
        slug = path.stem
        try:
            order = int(meta.get("order", "100"))
        except ValueError:
            raise SystemExit(f"{path}: order must be a number") from None
        page = {
            "path": path,
            "slug": slug,
            "title": title,
            "body": body,
            "description": meta.get("description", DEFAULT_DESCRIPTION),
            "lede": meta.get("lede", ""),
            "date": meta.get("date", ""),
            "section": meta.get("section", ""),
            "more": meta.get("more", ""),
            "order": order,
        }
        if kind == "docs":
            page["url"] = "/docs/" if slug == "index" else f"/docs/{slug}.html"
        else:
            if not page["date"]:
                raise SystemExit(f"{path}: a blog post needs a date in the front matter")
            try:
                date.fromisoformat(page["date"])
            except ValueError:
                raise SystemExit(f"{path}: date must be YYYY-MM-DD") from None
            page["url"] = f"/blog/{slug}.html"
        pages.append(page)
    if kind == "docs":
        pages.sort(key=lambda p: (p["order"], p["slug"]))
    else:
        pages.sort(key=lambda p: (p["date"], p["slug"]), reverse=True)
    return pages


def doc_nav(page: dict, pages: list[dict]) -> str:
    """The sidebar: pages in order, under a heading per `section`. Pages without one come first."""
    rows = []
    section = ""
    seen: set[str] = set()
    for other in pages:
        if other["section"] != section:
            section = other["section"]
            if section in seen:
                raise SystemExit(f"{other['path']}: the pages of section '{section}' are not next to each other: check `order`")
            seen.add(section)
            if section:
                rows.append(f'          <p class="doc-nav-section">{html.escape(section)}</p>')
        marker = ' aria-current="page"' if other["slug"] == page["slug"] else ""
        label = "Overview" if other["slug"] == "index" else other["title"]
        rows.append(f'          <a href="{other["url"]}"{marker}>{html.escape(label)}</a>')
    return "\n".join(rows)


def doc_body(page: dict, pages: list[dict], content: str) -> str:
    index = pages.index(page)

    lede = ""
    if page["lede"]:
        lede = f'\n        <p class="article-lede">{html.escape(page["lede"])}</p>'

    pager = []
    if index > 0:
        previous = pages[index - 1]
        pager.append(
            f'        <a class="doc-pager-previous" href="{previous["url"]}">'
            f'<span>Previous</span>{html.escape(previous["title"])}</a>'
        )
    if index + 1 < len(pages):
        following = pages[index + 1]
        pager.append(
            f'        <a class="doc-pager-next" href="{following["url"]}">'
            f'<span>Next</span>{html.escape(following["title"])}</a>'
        )
    pager_html = ""
    if pager:
        pager_html = (
            '\n      <nav class="doc-pager" aria-label="Documentation pages">\n'
            + "\n".join(pager)
            + "\n      </nav>"
        )

    return f"""    <div class="wrap doc">
      <aside class="doc-nav" data-doc-nav>
        <button class="doc-nav-toggle" type="button" data-doc-nav-toggle aria-expanded="false" aria-controls="doc-nav-list">
          All pages
        </button>
        <nav class="doc-nav-list" id="doc-nav-list" aria-label="Documentation">
{doc_nav(page, pages)}
        </nav>
      </aside>

      <article class="doc-body">
        <header class="doc-header">
          <h1>{html.escape(page["title"])}</h1>{lede}
        </header>
        <div class="article-body">
{content}
        </div>{pager_html}
      </article>
    </div>"""


def post_body(page: dict, content: str, minutes: int) -> str:
    meta = [html.escape(page["date"])]
    if page["section"]:
        meta.append(html.escape(page["section"]))
    meta.append(f"{minutes} min read")
    meta_html = f'<span>{meta[0]}</span>' + "".join(
        f"<span>{item}</span>" for item in meta[1:]
    )

    lede = ""
    if page["lede"]:
        lede = f'\n        <p class="article-lede">{html.escape(page["lede"])}</p>'

    more = ""
    if page["more"]:
        label, _, href = page["more"].partition("|")
        if href.strip():
            more = f'\n          <a href="{html.escape(href.strip(), quote=True)}">{html.escape(label.strip())}</a>'

    return f"""    <article class="article">
      <header class="article-header">
        <div class="article-meta">
          {meta_html}
        </div>
        <h1>{html.escape(page["title"])}</h1>{lede}
      </header>

      <div class="article-body">
{content}

        <div class="article-footer">
          <a href="/blog/">← All posts</a>{more}
        </div>
      </div>
    </article>"""


def blog_index(posts: list[dict]) -> str:
    cards = []
    for post in posts:
        cards.append(
            f"""          <a class="post-card" href="{post["url"]}">
            <span class="post-date">{html.escape(post["date"])}</span>
            <div>
              <h2>{html.escape(post["title"])}</h2>
              <p>{html.escape(post["description"])}</p>
            </div>
            <span class="post-arrow" aria-hidden="true">↗</span>
          </a>"""
        )
    cards_html = "\n".join(cards)
    return f"""    <section class="page-hero">
      <div class="wrap">
        <p class="eyebrow"><span class="dot"></span>Blog</p>
        <h1>Notes from the <em>build.</em></h1>
        <p class="lede">Design decisions, release notes, and what it takes to give a building a real history.</p>
      </div>
    </section>

    <section class="page-section page-section--tight">
      <div class="wrap">
        <div class="post-list">
{cards_html}
        </div>

        <a class="feed-link" href="/blog/feed.xml">
          RSS feed
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
            <path d="M3 9 9 3M4 3h5v5" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
        </a>
      </div>
    </section>"""


def rss(posts: list[dict]) -> str:
    items = []
    for post in posts:
        published = date.fromisoformat(post["date"])
        items.append(
            f"""    <item>
      <title>{xml_escape(post["title"])}</title>
      <link>{SITE}{post["url"]}</link>
      <guid isPermaLink="true">{SITE}{post["url"]}</guid>
      <pubDate>{_rfc822(published)}</pubDate>
      <description>{xml_escape(post["description"])}</description>
    </item>"""
        )
    built = _rfc822(datetime.now(timezone.utc))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>NicBim blog</title>
    <link>{SITE}/blog/</link>
    <description>{xml_escape(BLOG_DESCRIPTION)}</description>
    <language>en</language>
    <lastBuildDate>{built}</lastBuildDate>
{chr(10).join(items)}
  </channel>
</rss>
"""


def _rfc822(moment: date | datetime) -> str:
    return moment.strftime("%a, %d %b %Y %H:%M:%S +0000")


def sitemap(entries: list[tuple[str, str]]) -> str:
    urls = [
        f"""  <url>
    <loc>{SITE}{url}</loc>
    <lastmod>{lastmod}</lastmod>
  </url>"""
        for url, lastmod in entries
    ]
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{chr(10).join(urls)}
</urlset>
"""


def copy_sources() -> None:
    """Copy web/ to build/site, leaving out the Markdown and the files we generate."""
    generated = {SRC / "sitemap.xml", SRC / "blog" / "index.html", SRC / "blog" / "feed.xml"}

    def ignore(directory: str, names: list[str]) -> set[str]:
        skipped = set()
        for name in names:
            path = Path(directory) / name
            if name.endswith(".md") or name.startswith("_") or path in generated:
                skipped.add(name)
        return skipped

    shutil.copytree(SRC, OUT, ignore=ignore)


def check_links() -> None:
    """Fail the build on a link that points at a file the site does not have."""
    missing = []
    for page in OUT.rglob("*.html"):
        for match in re.finditer(r'(?:href|src)="([^"]+)"', page.read_text(encoding="utf-8")):
            url = match.group(1)
            if url.startswith(("http://", "https://", "mailto:", "#", "data:")):
                continue
            path = url.split("#")[0].split("?")[0]
            if not path:
                continue
            target = OUT / path.lstrip("/") if path.startswith("/") else page.parent / path
            if path.endswith("/"):
                target = target / "index.html"
            if not target.exists():
                missing.append(f"{page.relative_to(OUT)}: {url}")
    if missing:
        raise SystemExit("broken links:\n  " + "\n  ".join(sorted(missing)))


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    copy_sources()

    md = make_markdown()
    docs = read_pages(SRC / "docs", "docs")
    posts = read_pages(SRC / "blog", "blog")

    for page in docs:
        content = render_markdown(md, page["body"])
        target = OUT / "docs" / page["path"].with_suffix(".html").name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            page_html(
                title=page["title"] if page["slug"] == "index" else f'{page["title"]} — NicBim',
                description=page["description"],
                url=page["url"],
                current="docs",
                body=doc_body(page, docs, content),
            ),
            encoding="utf-8",
        )

    for post in posts:
        content = render_markdown(md, post["body"])
        minutes = reading_minutes(post["body"])
        target = OUT / "blog" / post["path"].with_suffix(".html").name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            page_html(
                title=f'{post["title"]} — NicBim',
                description=post["description"],
                url=post["url"],
                current="blog",
                body=post_body(post, content, minutes),
                article_date=post["date"],
                jsonld={
                    "@context": "https://schema.org",
                    "@type": "BlogPosting",
                    "headline": post["title"],
                    "description": post["description"],
                    "datePublished": post["date"],
                    "author": {"@type": "Organization", "name": "NicBim"},
                    "mainEntityOfPage": f"{SITE}{post['url']}",
                },
            ),
            encoding="utf-8",
        )

    (OUT / "blog" / "index.html").write_text(
        page_html(
            title="Blog — NicBim",
            description=BLOG_DESCRIPTION,
            url="/blog/",
            current="blog",
            body=blog_index(posts),
        ),
        encoding="utf-8",
    )
    (OUT / "blog" / "feed.xml").write_text(rss(posts), encoding="utf-8")

    today = date.today().isoformat()
    entries = [
        ("/", today),
        ("/download.html", today),
        ("/releases.html", today),
        ("/docs/", today),
        *((page["url"], today) for page in docs if page["slug"] != "index"),
        ("/blog/", today),
        *((post["url"], post["date"]) for post in posts),
    ]
    (OUT / "sitemap.xml").write_text(sitemap(entries), encoding="utf-8")

    check_links()

    pages = len(docs) + len(posts) + 1
    print(f"{pages} page(s) from Markdown, {len(posts)} post(s). Output: {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

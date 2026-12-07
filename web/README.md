# nicbim.com

The public NicBim website. Plain HTML, CSS and JavaScript. No build step.

## Preview

From the repository root:

```bash
pixi run site
```

Or, without pixi:

```bash
python3 -m http.server 8090 --directory web
```

Open <http://localhost:8090/>. If that port is busy, choose another one. Use a local server, not `file://`, because the site uses root-relative links and fetches `releases.json`.

## Pages

| Path | Purpose |
|---|---|
| `index.html` | Landing page |
| `download.html` | Download and source build |
| `releases.html` | Release status, channels and planned artifacts |
| `blog/` | Blog index |
| `blog/design-options-are-branches.html` | First post |
| `404.html` | Not found page |
| `releases.json` | Release list used by `download.html` |
| `sitemap.xml`, `robots.txt` | Search engine files |

## Structure

```text
web/
  assets/
    styles.css      # design tokens, layout and responsive rules
    site.js         # mobile nav, year, copy buttons, release list
    favicon.svg
  blog/
    index.html
    design-options-are-branches.html
    feed.xml
  index.html
  download.html
  releases.html
  404.html
  releases.json
  robots.txt
  sitemap.xml
```

## Add a blog post

1. Copy an existing post in `blog/` and change the title, description, canonical URL, date and article body.
2. Add a card to `blog/index.html`.
3. Add the post to `blog/feed.xml`.
4. Add the post to `sitemap.xml`.

Keep the same header and footer as the other pages. There is no template engine, so those blocks are duplicated on purpose.

## Update releases

`download.html` starts with a static "no packaged release yet" message. When a release exists, add it to `releases.json`:

```json
{
  "releases": [
    {
      "name": "NicBim 0.1.0",
      "version": "0.1.0",
      "date": "2026-12-04",
      "notes": "Windows x64 · unsigned",
      "links": [
        { "label": "Download", "href": "https://github.com/Spiculo/nicbim/releases/download/v0.1.0/NicBim-0.1.0-windows-x64.zip" },
        { "label": "SHA-256", "href": "https://github.com/Spiculo/nicbim/releases/download/v0.1.0/SHA256SUMS" }
      ]
    }
  ]
}
```

Only add a release after the artifact exists. The page must not offer a download that is not there.

## Deploy

The site is a folder of static files. Upload `web/` to any static host:

- Cloudflare Pages
- GitHub Pages
- Netlify
- S3 + CloudFront
- nginx on a VPS

Set the site root to `web/`. Do not put the future live gateway in this folder; it is a separate service. The planned split is:

```text
nicbim.com        static site
live.nicbim.com   live session gateway (future)
nicgit.com        Git hosting, proposals and checks
```

## Content rules

- The product is pre-1.0. Say so.
- Do not promise signed installers, live co-editing or packaged macOS/Linux builds until they exist.
- Internal design docs in `../docs/` are not public documentation. Curate public pages separately.
- Use the product name **NicBim**. Commands still use `kimbim` until the code rename lands.

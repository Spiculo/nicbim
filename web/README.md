# nicbim.com

The public NicBim website. The docs and the blog are Markdown. The rest is plain HTML, CSS and
JavaScript.

## Preview

From the repository root:

```bash
pixi run site
```

This renders `web/` into `build/site/` and serves it at <http://localhost:8090/>. To render without
serving:

```bash
pixi run site-build
```

`build/site/` is not committed. Upload that folder to the S3 bucket that sits behind the CDN. Do not
upload `web/`: it holds the Markdown sources and the unbuilt pages.

## Pages

| Path | Source |
|---|---|
| `/` | `index.html` |
| `/download.html` | `download.html` |
| `/releases.html` | `releases.html` |
| `/docs/` and `/docs/<page>.html` | `docs/*.md` |
| `/blog/` and `/blog/<post>.html` | `blog/*.md` |
| `/blog/feed.xml`, `/sitemap.xml` | Generated from the Markdown |
| `/404.html` | `404.html` |
| `releases.json` | Read by `download.html` |

## Structure

```text
web/
  docs/
    index.md                  # /docs/
    getting-started.md
    projects-and-versions.md
    img/                      # images used by the docs
  blog/
    design-options-are-branches.md
    img/                      # images used by the posts
  assets/
    styles.css
    site.js
    favicon.svg
  index.html
  download.html
  releases.html
  404.html
  releases.json
  robots.txt
  README.md
```

`tools/build_site.py` copies everything except `*.md` and the generated files, renders the Markdown
into the same folders, and writes the blog index, the feed and the sitemap. The header and footer
for generated pages live in that script. The hand-written pages carry their own copy.

## Write a doc page

1. Create `web/docs/<slug>.md`.
2. Start with a front matter block, then a single `# Title` line:

   ```markdown
   ---
   description: What the page covers, for search results and link previews.
   order: 10
   ---

   # Getting started
   ```

3. Link to other pages with the `.md` name. The build rewrites the link to `.html`:

   ```markdown
   See [Projects and versions](projects-and-versions.md).
   ```

4. Put images in `web/docs/img/` and reference them by relative path. GitHub and the site both
   resolve it:

   ```markdown
   ![South elevation](img/south-elevation.png)
   ```

The sidebar and the previous/next links come from `order`. Lower numbers come first. `index.md` is
the overview and comes first.

## Write a blog post

1. Create `web/blog/<slug>.md`. The file name becomes the URL.
2. Front matter:

   ```markdown
   ---
   description: One or two sentences for the index, the feed and search results.
   date: 2026-12-04
   section: Versioning
   lede: The larger line under the title.
   more: Read the versioning design | https://github.com/Spiculo/nicbim/blob/main/docs/03-versioning.md
   ---
   ```

   `date` is required. `section`, `lede` and `more` are optional. The reading time is computed.
3. Start with `# Title`. Do not repeat the title in the front matter.
4. Add the post. The blog index, the feed, the sitemap and the previous/next links update on the
   next build. There is no list to edit by hand.

## Markdown

GitHub-flavoured Markdown: tables, task lists, footnotes, strikethrough and raw HTML. Relative
images work on github.com and on the site. Bare URLs become links.

Videos: GitHub removes a raw `<video>` tag, and it only plays video uploaded to its own asset store.
For a small clip, commit the MP4 and write `<video>` with a poster image. The site plays it and
GitHub shows a download link. For a large clip, host it outside the repository and link to it.

## Deploy

`.github/workflows/site.yml` publishes the site. It only runs for changes under `web/` or in
`tools/build_site.py`, separately from the test matrix in `ci.yml`. A pull request renders the site
and fails on a broken internal link. A push to `main` also uploads `build/site/` to the S3 origin
and invalidates the CDN.

The workflow reads these repository variables (Settings › Secrets and variables › Actions ›
Variables):

| Variable | Required | Use |
|---|---|---|
| `AWS_ROLE_ARN` | yes | The role the job assumes through GitHub OIDC |
| `AWS_REGION` | yes | The bucket's region |
| `S3_BUCKET` | yes | The bucket that is the origin |
| `SITE_S3_PREFIX` | no | A key prefix, if the site is not at the bucket root |
| `CDN_DISTRIBUTION_ID` | no | The CloudFront distribution to invalidate. Omit it to rely on the five-minute cache |

No AWS keys are stored. The sync uses `--delete`, so the bucket or prefix must hold the site and
nothing else: a page that no longer exists is removed from the origin.

### One-time AWS setup

1. Add GitHub as an OIDC provider in IAM (`token.actions.githubusercontent.com`, audience
   `sts.amazonaws.com`). An account usually has one already.
2. Create a role with this trust policy. Replace `ACCOUNT_ID`:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Principal": {
           "Federated": "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com"
         },
         "Action": "sts:AssumeRoleWithWebIdentity",
         "Condition": {
           "StringEquals": {
             "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
             "token.actions.githubusercontent.com:sub": "repo:Spiculo/nicbim:ref:refs/heads/main"
           }
         }
       }
     ]
   }
   ```

3. Attach this policy. Replace `BUCKET` and `ACCOUNT_ID`. Drop the CloudFront statement if the CDN
   is not CloudFront:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": "s3:ListBucket",
         "Resource": "arn:aws:s3:::BUCKET"
       },
       {
         "Effect": "Allow",
         "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
         "Resource": "arn:aws:s3:::BUCKET/*"
       },
       {
         "Effect": "Allow",
         "Action": "cloudfront:CreateInvalidation",
         "Resource": "arn:aws:cloudfront::ACCOUNT_ID:distribution/DISTRIBUTION_ID"
       }
     ]
   }
   ```

### Caching

The workflow sets the headers per file class:

| Files | `Cache-Control` | Why |
|---|---|---|
| HTML, feed, sitemap | `public, max-age=300` | A page keeps its URL when it changes |
| `assets/*` | `public, max-age=3600` | The file names are not content-hashed |
| `releases.json` | `no-cache` | `download.html` fetches it at runtime |

### Routing

A trailing-slash URL (`/docs/`, `/blog/`) must serve that folder's `index.html`. Set it as the
default document in the S3 website configuration or in the CDN behaviour.

The build output can go to any static host. For a manual upload:

```bash
pixi run site-build
aws s3 sync build/site/ s3://BUCKET/ --delete
```

Other hosts also work: GitHub Pages, Netlify, or nginx. Set the site root to `build/site/`.

The planned host split is:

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

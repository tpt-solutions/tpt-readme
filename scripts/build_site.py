#!/usr/bin/env python3
"""Assemble the GitHub Pages site into a deployable folder.

Usage:  python scripts/build_site.py [--data data/repos.json] [--out _site]
Env:    GITHUB_REPOSITORY (set by Actions, "owner/name") picks the base URL.

Output:
  index.html            the interactive page, with a static repo list injected for crawlers
  repos/<name>.html     one static page per repo (SEO landing page with JSON-LD)
  data/repos.json       copied so the page can load it
  sitemap.xml, robots.txt, .nojekyll
Standard library only.
"""
import argparse
import datetime
import html
import json
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SITE_SRC = os.path.join(ROOT, "site", "index.html")


def ld_json(obj):
    """Serialise JSON-LD so it cannot close its <script> tag."""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def base_url():
    repo = os.environ.get("GITHUB_REPOSITORY", "tpt-solutions/tpt-readme")
    owner, name = repo.split("/", 1)
    return f"https://{owner.lower()}.github.io/{name}/"


def status_of(r):
    done, left = r.get("done"), r.get("left")
    if done is None:
        return "no-todo"
    if done + left == 0:
        return "no-boxes"
    return "complete" if left == 0 else "in-progress"


def progress_text(r):
    done, left = r.get("done"), r.get("left")
    if done is None or done + left == 0:
        return "No task list yet"
    pct = round(100 * done / (done + left))
    return f"{done} of {done + left} tasks complete ({pct}%)"


def repo_page(r, org, base):
    name = html.escape(r["name"])
    desc = r["description"] or f"Open-source repository from {org}."
    summary = f"{r['name']}: {desc} {progress_text(r)}."
    ld = {
        "@context": "https://schema.org",
        "@type": "SoftwareSourceCode",
        "name": r["name"],
        "description": desc,
        "codeRepository": r["url"],
        "url": f"{base}repos/{r['name']}.html",
        "author": {"@type": "Organization", "name": "TPT Solutions", "url": f"https://github.com/{org}"},
    }
    if r.get("language"):
        ld["programmingLanguage"] = r["language"]
    topics = "".join(f"<li>{html.escape(t)}</li>" for t in r.get("topics", []))
    lang = html.escape(r.get("language") or "Not specified")
    pushed = (r.get("pushed_at") or "")[:10] or "unknown"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} | {html.escape(org)} open source</title>
<meta name="description" content="{html.escape(summary[:300], quote=True)}">
<link rel="canonical" href="{base}repos/{name}.html">
<meta property="og:title" content="{name} | {html.escape(org)}">
<meta property="og:description" content="{html.escape(summary[:300], quote=True)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{base}repos/{name}.html">
<script type="application/ld+json">{ld_json(ld)}</script>
<style>
body {{ font: 16px/1.5 system-ui, sans-serif; max-width: 720px; margin: 2rem auto; padding: 0 1rem; color: #1b1f24; background: #fff; }}
@media (prefers-color-scheme: dark) {{ body {{ color: #e6edf3; background: #0d1117; }} a {{ color: #58a6ff; }} }}
dl {{ display: grid; grid-template-columns: max-content 1fr; gap: .25rem 1rem; }}
dt {{ font-weight: 600; }} dd {{ margin: 0; }}
ul.topics {{ list-style: none; padding: 0; display: flex; flex-wrap: wrap; gap: .4rem; }}
ul.topics li {{ border: 1px solid #8884; border-radius: 999px; padding: .1rem .6rem; font-size: .85rem; }}
</style>
</head>
<body>
<p><a href="../">&larr; All {html.escape(org)} repositories</a></p>
<h1>{name}</h1>
<p>{html.escape(desc)}</p>
<dl>
<dt>Progress</dt><dd>{html.escape(progress_text(r))}</dd>
<dt>Language</dt><dd>{lang}</dd>
<dt>Stars</dt><dd>{r.get("stars", 0)}</dd>
<dt>Last push</dt><dd>{html.escape(pushed)}</dd>
</dl>
{f'<ul class="topics">{topics}</ul>' if topics else ''}
<p><a href="{html.escape(r['url'], quote=True)}">View the source on GitHub</a></p>
</body>
</html>
"""


def index_page(template, data, base):
    org = data["org"]
    items = "\n".join(
        f'<li><a href="repos/{html.escape(r["name"])}.html">{html.escape(r["name"])}</a>'
        + (f" &ndash; {html.escape(r['description'])}" if r["description"] else "")
        + f" <small>({html.escape(progress_text(r))})</small></li>"
        for r in data["repos"])
    static = f'<section id="static-list"><h2>All repositories</h2><ul>\n{items}\n</ul></section>'
    ld = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"{org} open-source repositories",
        "numberOfItems": len(data["repos"]),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "url": f"{base}repos/{r['name']}.html", "name": r["name"]}
            for i, r in enumerate(data["repos"])],
    }
    out = template.replace("<!-- STATIC_REPOS -->", static)
    out = out.replace("<!-- JSONLD -->",
                      f'<script type="application/ld+json">{ld_json(ld)}</script>')
    return out.replace("{{BASE_URL}}", base)


def sitemap(data, base):
    lastmod = data["updated"][:10]
    urls = [base] + [f"{base}repos/{r['name']}.html" for r in data["repos"]]
    body = "\n".join(f"  <url><loc>{html.escape(u)}</loc><lastmod>{lastmod}</lastmod></url>" for u in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{body}\n</urlset>\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(ROOT, "data", "repos.json"))
    ap.add_argument("--out", default=os.path.join(ROOT, "_site"))
    args = ap.parse_args()

    with open(args.data, encoding="utf-8") as f:
        data = json.load(f)
    with open(SITE_SRC, encoding="utf-8") as f:
        template = f.read()
    base = base_url()

    if os.path.isdir(args.out):
        shutil.rmtree(args.out)
    os.makedirs(os.path.join(args.out, "repos"))
    os.makedirs(os.path.join(args.out, "data"))

    with open(os.path.join(args.out, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(index_page(template, data, base))
    for r in data["repos"]:
        with open(os.path.join(args.out, "repos", f"{r['name']}.html"), "w", encoding="utf-8", newline="\n") as f:
            f.write(repo_page(r, data["org"], base))
    shutil.copy(args.data, os.path.join(args.out, "data", "repos.json"))
    with open(os.path.join(args.out, "sitemap.xml"), "w", encoding="utf-8", newline="\n") as f:
        f.write(sitemap(data, base))
    with open(os.path.join(args.out, "robots.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"User-agent: *\nAllow: /\n\nSitemap: {base}sitemap.xml\n")
    open(os.path.join(args.out, ".nojekyll"), "w").close()
    print(f"Built {len(data['repos']) + 1} pages into {args.out} (base {base})")


if __name__ == "__main__":
    main()

# /// script
# dependencies = ["html5lib==1.1"]
# ///
"""Check the published site offline with uv run scripts/check_site.py."""

import json
import os
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree

import html5lib

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://craftcamp1.github.io/geminineon-jetbrains-plugins/"
files = set()
for folder, dirs, names in os.walk(ROOT):
    dirs[:] = [d for d in dirs if not d.startswith(".") and d != "node_modules"]
    relative = Path(folder).relative_to(ROOT)
    files.update((relative / name).as_posix() for name in names)

urls = {name: SITE if name == "index.html" else SITE + name
        for name in sorted(files) if name.endswith(".html")}
pages = {name: set() for name in urls}
links = []
errors = []

for name, url in urls.items():
    ids = pages[name]
    parser = html5lib.HTMLParser(namespaceHTMLElements=False)
    doc = parser.parse((ROOT / name).read_text(encoding="utf-8"))
    for (line, col), code, _ in parser.errors:
        errors.append(f"{name}:{line}:{col}: {code}")

    for el in doc.iter():
        if "id" in el.attrib:
            if el.get("id") in ids:
                errors.append(f"{name}: duplicate id {el.get('id')}")
            ids.add(el.get("id"))
        for attr in ("href", "src"):
            if attr in el.attrib:
                links.append((name, el.get(attr)))
        if el.tag == "img" and "alt" not in el.attrib:
            errors.append(f"{name}: missing alt for {el.get('src')}")

    head = doc.find("head")
    if not head.findtext("title") or len(doc.findall(".//h1")) != 1:
        errors.append(f"{name}: expected a title and one h1")
    canonical = [el.get("href") for el in head.findall("link[@rel='canonical']")]
    meta = {el.get("property") or el.get("name"): el.get("content") for el in head.findall("meta")}
    if canonical != [url] or meta.get("og:url") != url:
        errors.append(f"{name}: expected canonical and og:url to be {url}")
    for key in ("description", "og:title", "og:type", "og:description", "og:image",
                "og:image:alt", "twitter:image", "twitter:image:alt"):
        if not meta.get(key):
            errors.append(f"{name}: missing {key}")
    for key in ("og:image", "twitter:image"):
        links.append((name, meta.get(key)))

    scripts = head.findall("script[@type='application/ld+json']")
    if not scripts:
        errors.append(f"{name}: missing JSON-LD")
    for script in scripts:
        try:
            graph = json.loads(script.text or "")["@graph"]
            if url not in [node.get("url") for node in graph]:
                errors.append(f"{name}: missing page URL in JSON-LD")
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            errors.append(f"{name}: invalid JSON-LD: {error}")

sitemap = ElementTree.parse(ROOT / "sitemap.xml")
locations = {el.text for el in sitemap.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")}
links.extend(("sitemap.xml", loc) for loc in locations)
for url in set(urls.values()) - locations:
    errors.append(f"sitemap.xml: missing {url}")
if f"Sitemap: {SITE}sitemap.xml" not in (ROOT / "robots.txt").read_text(encoding="utf-8").splitlines():
    errors.append("robots.txt: missing sitemap URL")

for name, link in links:
    if not link:
        errors.append(f"{name}: empty URL")
        continue
    target = urljoin(SITE + name, link)
    if not target.startswith(SITE):
        if name == "sitemap.xml" or not (urlsplit(link).scheme or link.startswith("//")):
            errors.append(f"{name}: link outside site: {link}")
        continue
    parts = urlsplit(target[len(SITE):])
    path = unquote(parts.path) or "index.html"
    if path not in files or (parts.fragment and unquote(parts.fragment) not in pages.get(path, set())):
        errors.append(f"{name}: broken link: {link}")

if errors:
    raise SystemExit("\n".join(errors))
print(f"Checked {len(pages)} pages, internal links, metadata, sitemap and robots.txt.")

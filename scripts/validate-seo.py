#!/usr/bin/env python3
"""Reject conflicting canonical signals in BandStand Media's public sitemap."""
import json
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from urllib.parse import urljoin, urlsplit
import xml.etree.ElementTree as ET

ORIGIN = "https://bandstandmedia.org"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
ROBOTS = {"robots", "googlebot"}

class HeadTags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.canonicals = []
        self.directives = []
        self.links = set()
        self.json_ld = []
        self.in_json_ld = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and attrs.get("href"):
            self.links.add(attrs["href"])
        if tag == "script" and attrs.get("type") == "application/ld+json":
            self.in_json_ld = True
            self.json_ld.append("")
        if tag == "link" and "canonical" in (attrs.get("rel") or "").lower().split():
            self.canonicals.append(attrs.get("href"))
        if tag == "meta" and (attrs.get("name") or "").lower() in ROBOTS:
            self.directives.extend(re.split(r"[\s,]+", (attrs.get("content") or "").lower()))

    def handle_data(self, data):
        if self.in_json_ld:
            self.json_ld[-1] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_json_ld = False

def validate_collection(url, tags):
    try:
        schemas = [json.loads(value) for value in tags.json_ld]
        collections = [s for s in schemas if isinstance(s, dict) and s.get("@type") == "CollectionPage"]
        if len(collections) != 1:
            return [f"{url} must have one CollectionPage"]
        items = collections[0]["mainEntity"]["itemListElement"]
        if not items:
            return [f"{url} must have a nonempty ItemList"]
        links = {urljoin(url, href) for href in tags.links}
        return [
            f"{url} has an unlinked or out-of-order ItemList entry: {item.get('url')!r}"
            for position, item in enumerate(items, 1)
            if item.get("position") != position or item.get("url") not in links
        ]
    except (ValueError, KeyError, TypeError, AttributeError):
        return [f"{url} has invalid CollectionPage JSON-LD"]

def main(root):
    errors = []
    sitemap = ET.parse(root / "sitemap.xml").getroot()
    urls = [entry.findtext(NS + "loc") or "" for entry in sitemap.findall(NS + "url")]
    if sitemap.tag != NS + "urlset" or not urls:
        errors.append("sitemap.xml must contain a nonempty URL set")
    seen_urls = set()
    seen_pages = set()
    for url in urls:
        p = urlsplit(url)
        path = p.path
        parts = path[1:].rstrip("/").split("/")
        valid_path = path == "/" or (
            bool(re.fullmatch(r"/[a-zA-Z0-9_./-]+", path))
            and all(part not in ("", ".", "..") for part in parts)
            and (path.endswith("/") or path.endswith(".html"))
            and not path.lower().endswith("/index.html")
        )
        if not valid_path or url != ORIGIN + path or p.query or p.fragment:
            errors.append(f"Use a clean non-www HTTPS URL in sitemap.xml, not {url!r}")
            continue
        if url in seen_urls:
            errors.append(f"Duplicate sitemap URL: {url}")
            continue
        seen_urls.add(url)
        file = root / (path[1:] + ("index.html" if path.endswith("/") else ""))
        if file in seen_pages:
            errors.append(f"Multiple sitemap URLs refer to {file.relative_to(root)}")
        seen_pages.add(file)
        if not file.is_file():
            errors.append(f"Missing public page for {url}: {file.relative_to(root)}")
            continue
        tags = HeadTags()
        tags.feed(file.read_text(encoding="utf-8"))
        if tags.canonicals != [url]:
            errors.append(f"{url} must declare one canonical matching the sitemap; got {tags.canonicals!r}")
        if {"none", "noindex"}.intersection(tags.directives):
            errors.append(f"{url} is in the sitemap but has a noindex directive")
        if path in {"/blog/", "/blog.html"}:
            errors.extend(validate_collection(url, tags))
    sitemap_lines = [
        line.split(":", 1)[1].strip()
        for line in (root / "robots.txt").read_text(encoding="utf-8").splitlines()
        if line.lower().startswith("sitemap:")
    ]
    if sitemap_lines != [ORIGIN + "/sitemap.xml"]:
        errors.append("robots.txt must advertise only the non-www sitemap")
    if errors:
        for error in errors:
            print(f"SEO: {error}", file=sys.stderr)
        return 1
    print(f"Verified one preferred, indexable URL for each of {len(urls)} sitemap pages.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main(Path(__file__).resolve().parents[1]))

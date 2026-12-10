#!/usr/bin/env python3
"""Submit all canonical sitemap URLs for vergedocs.com to IndexNow (Bing / Yandex / ecosystem).

Zero login or KYC required: verifies that https://vergedocs.com/<key>.txt is
served live with HTTP 200 matching scripts/indexnow_key.txt, fetches all <loc>
entries from https://vergedocs.com/sitemap.xml, and POSTs them to
https://api.indexnow.org/indexnow.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

BASE_URL = "https://vergedocs.com"
INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"
USER_AGENT = "VergeDocs-QA/1.0"
DEFAULT_KEY_FILE = pathlib.Path(__file__).resolve().parent / "indexnow_key.txt"


def load_key(key_file: pathlib.Path) -> str:
    key = key_file.read_text(encoding="utf-8").strip()
    if len(key) < 8 or not all(c.isalnum() or c == "-" for c in key):
        raise ValueError(f"Invalid IndexNow key in {key_file}: {key!r}")
    return key


def fetch_text(url: str) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.status, resp.read().decode("utf-8")


def fetch_sitemap_urls(sitemap_url: str) -> list[str]:
    status, body = fetch_text(sitemap_url)
    if status != 200:
        raise RuntimeError(f"Unexpected status {status} fetching {sitemap_url}")
    root = ET.fromstring(body)
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [el.text.strip() for el in root.findall(".//s:loc", ns) if el.text]
    if not urls:
        raise RuntimeError(f"No <loc> entries found in {sitemap_url}")
    return urls


def submit_indexnow(host: str, key: str, key_location: str, url_list: list[str]) -> tuple[int, str]:
    payload = json.dumps(
        {
            "host": host,
            "key": key,
            "keyLocation": key_location,
            "urlList": url_list,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        INDEXNOW_ENDPOINT,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        return exc.code, err_body


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ping IndexNow with live vergedocs.com sitemap URLs.")
    parser.add_argument("--key-file", type=pathlib.Path, default=DEFAULT_KEY_FILE)
    parser.add_argument("--sitemap-url", default=f"{BASE_URL}/sitemap.xml")
    parser.add_argument("--dry-run", action="store_true", help="Verify key file and sitemap without POSTing.")
    args = parser.parse_args(argv)

    key = load_key(args.key_file)
    key_location = f"{BASE_URL}/{key}.txt"

    status, live_key = fetch_text(key_location)
    if status != 200 or live_key.strip() != key:
        print(
            f"ERROR: Key verification failed at {key_location}: HTTP {status}, body={live_key.strip()!r}",
            file=sys.stderr,
        )
        return 1
    print(f"Verified IndexNow key file live: {key_location} (HTTP {status})")

    urls = fetch_sitemap_urls(args.sitemap_url)
    print(f"Fetched {len(urls)} URLs from {args.sitemap_url}")

    if args.dry_run:
        print("Dry-run mode: skipping IndexNow POST.")
        return 0

    post_status, post_body = submit_indexnow("vergedocs.com", key, key_location, urls)
    print(f"IndexNow POST HTTP {post_status} for {len(urls)} URLs: {post_body or '(empty body)'}")
    if post_status not in (200, 202):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Check the public install contracts without signing in or installing anything."""

from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import json
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

DIRECTORY = "https://cabildocompanies.com"
# Preserve the install ID even when a launch URL changes. Portage's ID is
# shared with the TV tab, while its installed window launches on Travel.
APPS = {
    "resilience": ("resiliencelearning.app", "/"),
    "veyay": ("veyay.app", "/"),
    "books": ("dudleyreads.com", "/"),
    "college-search": ("portagecollegeguides.com", "/"),
    "dudley": ("mydudley.app", "/"),
    "cour": ("courvirtues.com", "/"),
    "portage": ("myportage.app", "/frame"),
}


class ManifestLink(HTMLParser):
    href = None

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        if tag == "link" and "manifest" in (attributes.get("rel") or "").split():
            self.href = attributes.get("href")


def get(url, accept):
    return urlopen(Request(url, headers={"Accept": accept}), timeout=15)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def same_origin(url, host):
    address = urlsplit(url)
    return address.scheme == "https" and address.netloc == host


def check_install(app):
    slug, (host, identity) = app
    with get(f"{DIRECTORY}/get/{slug}", "text/html") as page:
        location = page.geturl()
        require(same_origin(location, host), "Directory link reached an unexpected product")
        link = ManifestLink()
        link.feed(page.read().decode("utf-8"))
    require(link.href, "Product homepage has no manifest link")
    manifest_url = urljoin(location, link.href)
    require(same_origin(manifest_url, host), "Manifest moved off the product origin")
    with get(manifest_url, "application/manifest+json, application/json") as reply:
        require(same_origin(reply.geturl(), host), "Manifest redirected off the product origin")
        manifest = json.load(reply)
    require(manifest.get("display") == "standalone", "Manifest no longer launches standalone")
    start = urljoin(manifest_url, manifest["start_url"])
    app_id = urljoin(start, manifest.get("id") or start)
    require(app_id == f"https://{host}{identity}", "Existing install ID changed")
    require(same_origin(start, host), "Start URL moved off the product origin")
    with get(start, "text/html") as page:
        require(same_origin(page.geturl(), host), "Launch redirected off the product origin")
        require(page.headers.get_content_type() == "text/html", "Launch did not return HTML")
    for size in ("192x192", "512x512"):
        icons = [
            icon for icon in manifest.get("icons", [])
            if size in icon.get("sizes", "").split() and "any" in icon.get("purpose", "any").split()
        ]
        require(icons, f"No {size} install icon")
        icon_url = urljoin(manifest_url, icons[0]["src"])
        require(same_origin(icon_url, host), "Install icon moved off the product origin")
        with get(icon_url, "image/*") as icon:
            require(icon.headers.get_content_type().startswith("image/"), f"{size} install icon did not return an image")
    return f"{slug} ok — {start}"


def main():
    errors = []
    with ThreadPoolExecutor(max_workers=len(APPS)) as workers:
        pending = {slug: workers.submit(check_install, (slug, spec)) for slug, spec in APPS.items()}
        for slug, check in pending.items():
            try:
                print(check.result())
            except (OSError, ValueError, KeyError) as error:
                errors.append(slug)
                print(f"{slug} failed — {error}")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())

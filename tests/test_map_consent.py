from html.parser import HTMLParser
import json
import unittest
from urllib.parse import urlsplit

import test_guests


class MapMarkup(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.templates = []
        self.frames = []
        self.links = []
        self.ids = set()
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "template":
            self.templates.append(attrs.get("id"))
        elif tag == "iframe":
            parent = self.templates[-1] if self.templates else None
            self.frames.append((parent, attrs))
        elif tag == "a":
            self.links.append(attrs.get("href", ""))

    def handle_endtag(self, tag):
        if tag == "template":
            self.templates.pop()


class MapConsentTests(unittest.TestCase):
    setUp = test_guests.GuestTests.setUp
    get = test_guests.GuestTests.get

    def test_map_is_inert_until_consent_in_both_languages(self):
        for language, label in (
            ("pl", "Zgadzam się i pokaż mapę Google"),
            ("en", "I agree and want to show Google Maps"),
        ):
            with self.subTest(language=language):
                page = self.get("/?lang=" + language)
                self.assertEqual(page.status_code, 200)
                self.assertEqual(page.headers["X-DNS-Prefetch-Control"], "off")
                self.assertIn(f">{label}</button>", page.text)
                markup = MapMarkup(page.text)
                self.assertEqual(len(markup.frames), 1)
                parent, attrs = markup.frames[0]
                self.assertEqual(parent, "ceremony-map-template")
                url = urlsplit(attrs["src"])
                self.assertEqual((url.scheme, url.hostname), ("https", "www.google.com"))
                self.assertEqual(attrs["referrerpolicy"], "no-referrer")
                self.assertIn("#prywatnosc-mapy", markup.links)
                self.assertTrue(any(link.startswith("https://www.google.com/maps/dir/?")
                                    for link in markup.links))

    def test_map_is_not_offered_without_an_address(self):
        path = self.root / "details.json"
        details = json.loads(path.read_text())
        details["ceremony"]["address"] = ""
        path.write_text(json.dumps(details))
        page = self.get("/")
        self.assertEqual(page.status_code, 200)
        markup = MapMarkup(page.text)
        self.assertFalse(markup.frames)
        self.assertNotIn("prywatnosc-mapy", markup.ids)
        self.assertNotIn("#prywatnosc-mapy", markup.links)

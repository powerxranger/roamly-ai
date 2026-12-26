"""Tests for destination image URL resolution (no network calls)."""

import unittest
from unittest.mock import patch

from src.clients.destination_images import (
    _file_page_url,
    _is_low_quality,
    _keywords,
    _page_image,
    _page_image_fallback,
    _primary_place,
    _stable_url,
)


class DestinationImageTests(unittest.TestCase):
    def test_primary_place_takes_first_named_place(self):
        self.assertEqual(_primary_place("Jaipur, Jodhpur & Udaipur"), "Jaipur")
        self.assertEqual(_primary_place("Tokyo and Kyoto"), "Tokyo and Kyoto")
        self.assertEqual(_primary_place("   "), "")

    def test_stable_url_strips_thumbnail_width_and_query(self):
        source = (
            "https://thumb.wikimedia.org/wikipedia/commons/thumb/4/41/"
            "Hawa_Mahal.jpg/960px-Hawa_Mahal.jpg?utm_source=en.wikipedia.org"
        )

        url = _stable_url(source)

        self.assertTrue(url.startswith("https://commons.wikimedia.org/wiki/Special:FilePath/"))
        self.assertIn("Hawa_Mahal.jpg", url)
        self.assertNotIn("960px-", url)
        self.assertTrue(url.endswith("?width=800"))

    def test_stable_url_keeps_encoded_characters_single_encoded(self):
        source = (
            "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ae/"
            "Kiyomizu-dera%2C_Kyoto.jpg/800px-Kiyomizu-dera%2C_Kyoto.jpg"
        )

        url = _stable_url(source)

        self.assertIn("Kiyomizu-dera%2C_Kyoto.jpg", url)
        self.assertNotIn("%252C", url)

    def test_file_page_url_uses_underlying_filename(self):
        source = (
            "https://thumb.wikimedia.org/wikipedia/commons/thumb/4/41/"
            "Hawa_Mahal.jpg/960px-Hawa_Mahal.jpg"
        )

        url = _file_page_url(source)

        self.assertEqual(
            url,
            "https://commons.wikimedia.org/wiki/File:Hawa_Mahal.jpg",
        )

    def test_rejects_flags_maps_and_logos(self):
        self.assertTrue(_is_low_quality("https://x/Flag_of_Japan.svg"))
        self.assertTrue(_is_low_quality("https://x/Map_of_Tokyo.png"))
        self.assertTrue(_is_low_quality("https://x/City_logo.jpg"))
        self.assertTrue(_is_low_quality("https://x/Bali_marker.png"))
        self.assertFalse(_is_low_quality("https://x/Tokyo_skyline.jpg"))
        self.assertFalse(_is_low_quality("https://x/Seal_Beach.jpg"))
        self.assertFalse(_is_low_quality("https://x/Banner_Peak.jpg"))

    def test_rejects_svg_derived_thumbnails(self):
        # Wikipedia's pageimage for "Bali" is this locator marker, served as a
        # double-extension thumbnail that Special:FilePath cannot resolve.
        self.assertTrue(
            _is_low_quality(
                "https://thumb.wikimedia.org/wikipedia/commons/thumb/4/47/"
                "Bali_in_Indonesia_%28special_marker%29.svg/"
                "960px-Bali_in_Indonesia_%28special_marker%29.svg.png"
            )
        )
        self.assertTrue(_is_low_quality("https://x/Bali_in_Indonesia_(special_marker).svg"))
        self.assertTrue(_is_low_quality("https://x/Flag_of_Japan.svg.png"))
        self.assertFalse(_is_low_quality("https://x/Bali_panorama.jpg"))

    def test_keywords_keep_meaningful_topic_words(self):
        ramen = _keywords("Best ramen in Shinjuku")
        self.assertIn("ramen", ramen)
        self.assertIn("shinjuku", ramen)
        self.assertNotIn("in", ramen)

        self.assertEqual(_keywords("Marine Drive Mumbai"), {"marine", "drive", "mumbai"})

    def test_page_image_rejects_low_quality_and_uses_page_title(self):
        self.assertIsNone(
            _page_image(
                {"thumbnail": {"source": "https://x/Flag_of_Japan.svg"}},
                "Japan",
            )
        )

        image = _page_image(
            {
                "title": "Tsukiji fish market",
                "thumbnail": {"source": "https://x/Tsukiji_market.jpg"},
            },
            "Tsukiji Outer Market",
        )
        self.assertIsNotNone(image)
        assert image is not None
        self.assertEqual(image["alt"], "Tsukiji fish market")

    def test_page_image_fallback_skips_flags_maps_and_uses_article_photo(self):
        data = {
            "query": {
                "pages": [
                    {
                        "title": "File:Flag of Maldives.svg",
                        "imageinfo": [{"width": 1000, "height": 600, "mime": "image/svg+xml"}],
                    },
                    {
                        "title": "File:Maldives location map.svg",
                        "imageinfo": [{"width": 1000, "height": 600, "mime": "image/svg+xml"}],
                    },
                    {
                        "title": "File:Addu City, Maldives (Unsplash UWCIzF2gkdg).jpg",
                        "imageinfo": [{"width": 1600, "height": 1067, "mime": "image/jpeg"}],
                    },
                ]
            }
        }
        with patch(
            "src.clients.destination_images._wiki_get", return_value=data
        ) as wiki_get:
            image = _page_image_fallback("Maldives")

        wiki_get.assert_called_once()
        self.assertIsNotNone(image)
        assert image is not None
        self.assertIn("Special:FilePath/Addu_City", image["url"])
        self.assertTrue(image["url"].endswith("?width=800"))
        self.assertNotIn("Conf", image["url"].replace("FilePath", ""))
        self.assertEqual(image["alt"], "Maldives")
        self.assertEqual(image["credit"], "Wikimedia Commons")
        self.assertIn("File:Addu_City", image["credit_url"])

    def test_page_image_fallback_prefers_landscape_photo(self):
        data = {
            "query": {
                "pages": [
                    {
                        "title": "File:Portrait view.jpg",
                        "imageinfo": [{"width": 900, "height": 1400, "mime": "image/jpeg"}],
                    },
                    {
                        "title": "File:Small landscape.jpg",
                        "imageinfo": [{"width": 500, "height": 300, "mime": "image/jpeg"}],
                    },
                    {
                        "title": "File:Wide landscape.jpg",
                        "imageinfo": [{"width": 1600, "height": 900, "mime": "image/jpeg"}],
                    },
                ]
            }
        }
        with patch("src.clients.destination_images._wiki_get", return_value=data):
            image = _page_image_fallback("Example")

        self.assertIsNotNone(image)
        assert image is not None
        self.assertIn("Wide_landscape.jpg", image["url"])

    def test_page_image_fallback_uses_portrait_when_no_landscape_available(self):
        data = {
            "query": {
                "pages": [
                    {
                        "title": "File:Tall monument.jpg",
                        "imageinfo": [{"width": 900, "height": 1400, "mime": "image/jpeg"}],
                    },
                ]
            }
        }
        with patch("src.clients.destination_images._wiki_get", return_value=data):
            image = _page_image_fallback("Example")

        self.assertIsNotNone(image)
        assert image is not None
        self.assertIn("Tall_monument.jpg", image["url"])

    def test_page_image_fallback_returns_none_when_only_low_quality_images(self):
        data = {
            "query": {
                "pages": [
                    {
                        "title": "File:Flag of Example.svg",
                        "imageinfo": [{"width": 1000, "height": 600, "mime": "image/svg+xml"}],
                    },
                    {
                        "title": "File:Example logo.png",
                        "imageinfo": [{"width": 800, "height": 400, "mime": "image/png"}],
                    },
                    {
                        "title": "File:Tiny icon.jpg",
                        "imageinfo": [{"width": 200, "height": 150, "mime": "image/jpeg"}],
                    },
                ]
            }
        }
        with patch("src.clients.destination_images._wiki_get", return_value=data):
            self.assertIsNone(_page_image_fallback("Example"))


if __name__ == "__main__":
    unittest.main()

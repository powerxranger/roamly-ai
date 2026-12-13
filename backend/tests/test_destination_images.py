"""Tests for destination image URL resolution (no network calls)."""

import unittest

from src.clients.destination_images import (
    _file_page_url,
    _is_low_quality,
    _keywords,
    _page_image,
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
        self.assertFalse(_is_low_quality("https://x/Tokyo_skyline.jpg"))
        self.assertFalse(_is_low_quality("https://x/Seal_Beach.jpg"))
        self.assertFalse(_is_low_quality("https://x/Banner_Peak.jpg"))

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


if __name__ == "__main__":
    unittest.main()

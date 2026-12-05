"""Tests for destination image URL resolution (no network calls)."""

import unittest

from src.clients.destination_images import _primary_place, _stable_url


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


if __name__ == "__main__":
    unittest.main()

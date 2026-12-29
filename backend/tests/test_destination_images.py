"""Tests for destination image URL resolution (no network calls)."""

import unittest
from unittest.mock import patch

from src.clients.destination_images import (
    _cache,
    _negative_cache,
    _fetch_sync,
    _file_page_url,
    _is_low_quality,
    _keywords,
    _ordered_page_image,
    _page_image,
    _page_image_fallback,
    _parse_images,
    _primary_place,
    _stable_url,
    fetch_destination_image_details,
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

    def test_parse_images_returns_empty_on_http_error(self):
        class Response:
            status_code = 429

            def json(self):
                raise AssertionError("should not parse a failed response")

        with patch(
            "src.clients.destination_images.requests.get", return_value=Response()
        ):
            self.assertEqual(_parse_images("Visakhapatnam"), [])

    def test_ordered_page_image_picks_first_article_photo_over_pageimage(self):
        # Wikipedia's pageimages lead for Visakhapatnam is a shipyard photo,
        # while the first photo in the article is the city skyline panorama.
        data = {
            "query": {
                "pages": [
                    {
                        "title": "File:What_is_Shipyard.jpg",
                        "imageinfo": [
                            {"width": 3008, "height": 2000, "mime": "image/jpeg"}
                        ],
                    },
                    {
                        "title": "File:Vizag_View_from_Kailasagiri.jpg",
                        "imageinfo": [
                            {"width": 4592, "height": 1658, "mime": "image/jpeg"}
                        ],
                    },
                ]
            }
        }
        with patch(
            "src.clients.destination_images._parse_images",
            return_value=[
                "Semi-protection-shackle.svg",
                "Vizag_View_from_Kailasagiri.jpg",
                "What_is_Shipyard.jpg",
            ],
        ), patch("src.clients.destination_images._wiki_get", return_value=data) as wiki_get:
            image = _ordered_page_image("Visakhapatnam", "Visakhapatnam")

        self.assertIsNotNone(image)
        assert image is not None
        self.assertIn("Special:FilePath/Vizag_View_from_Kailasagiri.jpg", image["url"])
        self.assertTrue(image["url"].endswith("?width=800"))
        self.assertEqual(image["alt"], "Visakhapatnam")
        self.assertEqual(image["credit"], "Wikimedia Commons")
        self.assertIn("File:Vizag_View_from_Kailasagiri.jpg", image["credit_url"])
        titles = wiki_get.call_args.args[0]["titles"]
        self.assertNotIn("Semi-protection-shackle", titles)

    def test_ordered_page_image_skips_non_images_and_low_quality(self):
        data = {
            "query": {
                "pages": [
                    {
                        "title": "File:Pura_Penataran_Lempuyang_Bali.jpg",
                        "imageinfo": [
                            {"width": 1920, "height": 1280, "mime": "image/jpeg"}
                        ],
                    },
                    {
                        "title": "File:Official_seal_of_Bali.png",
                        "imageinfo": [
                            {"width": 1200, "height": 900, "mime": "image/png"}
                        ],
                    },
                ]
            }
        }
        with patch(
            "src.clients.destination_images._parse_images",
            return_value=[
                "LL-Q1860_(eng)-Vealhurl-Bali.wav",
                "Official_seal_of_Bali.png",
                "Pura_Penataran_Lempuyang_Bali.jpg",
            ],
        ), patch("src.clients.destination_images._wiki_get", return_value=data):
            image = _ordered_page_image("Bali", "Bali")

        self.assertIsNotNone(image)
        assert image is not None
        self.assertIn("Pura_Penataran_Lempuyang_Bali.jpg", image["url"])

    def test_fetch_sync_prefers_first_article_image_over_pageimage(self):
        page_data = {
            "query": {
                "pages": [
                    {
                        "title": "Visakhapatnam",
                        "thumbnail": {
                            "source": (
                                "https://thumb.wikimedia.org/wikipedia/commons/thumb/"
                                "5/55/What_is_Shipyard.jpg/960px-What_is_Shipyard.jpg"
                            )
                        },
                    }
                ]
            }
        }
        info_data = {
            "query": {
                "pages": [
                    {
                        "title": "File:Vizag_View_from_Kailasagiri.jpg",
                        "imageinfo": [
                            {"width": 4592, "height": 1658, "mime": "image/jpeg"}
                        ],
                    },
                    {
                        "title": "File:What_is_Shipyard.jpg",
                        "imageinfo": [
                            {"width": 3008, "height": 2000, "mime": "image/jpeg"}
                        ],
                    },
                ]
            }
        }
        with patch(
            "src.clients.destination_images._parse_images",
            return_value=[
                "Vizag_View_from_Kailasagiri.jpg",
                "What_is_Shipyard.jpg",
            ],
        ), patch(
            "src.clients.destination_images._wiki_get",
            side_effect=[page_data, info_data],
        ):
            image = _fetch_sync("Visakhapatnam")

        self.assertIsNotNone(image)
        assert image is not None
        self.assertIn("Vizag_View_from_Kailasagiri.jpg", image["url"])

    def test_fetch_sync_keeps_pageimage_when_parse_is_unavailable(self):
        page_data = {
            "query": {
                "pages": [
                    {
                        "title": "Visakhapatnam",
                        "thumbnail": {
                            "source": (
                                "https://thumb.wikimedia.org/wikipedia/commons/thumb/"
                                "5/55/What_is_Shipyard.jpg/960px-What_is_Shipyard.jpg"
                            )
                        },
                    }
                ]
            }
        }
        with patch(
            "src.clients.destination_images._parse_images", return_value=[]
        ), patch(
            "src.clients.destination_images._wiki_get", return_value=page_data
        ):
            image = _fetch_sync("Visakhapatnam")

        self.assertIsNotNone(image)
        assert image is not None
        self.assertIn("What_is_Shipyard.jpg", image["url"])


class DestinationImageCacheTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        _cache.clear()
        _negative_cache.clear()

    async def asyncTearDown(self):
        _cache.clear()
        _negative_cache.clear()

    async def test_failed_lookup_is_not_cached_after_short_negative_ttl(self):
        image = {
            "url": "https://commons.wikimedia.org/wiki/Special:FilePath/Jaipur.jpg?width=800",
            "alt": "Jaipur",
            "credit": "Wikimedia Commons",
            "credit_url": "https://commons.wikimedia.org/wiki/File:Jaipur.jpg",
        }
        with patch(
            "src.clients.destination_images.NEGATIVE_CACHE_TTL_SECONDS", 0.0
        ), patch(
            "src.clients.destination_images._fetch_sync",
            side_effect=[None, image],
        ) as fetch:
            first = await fetch_destination_image_details("Jaipur")
            second = await fetch_destination_image_details("Jaipur")

        self.assertIsNone(first)
        self.assertEqual(second, image)
        self.assertEqual(fetch.call_count, 2)

    async def test_successful_lookup_is_cached(self):
        image = {
            "url": "https://commons.wikimedia.org/wiki/Special:FilePath/Jaipur.jpg?width=800",
            "alt": "Jaipur",
            "credit": "Wikimedia Commons",
            "credit_url": "https://commons.wikimedia.org/wiki/File:Jaipur.jpg",
        }
        with patch(
            "src.clients.destination_images._fetch_sync", return_value=image
        ) as fetch:
            first = await fetch_destination_image_details("Jaipur")
            second = await fetch_destination_image_details("Jaipur")

        self.assertEqual(first, image)
        self.assertEqual(second, image)
        self.assertEqual(fetch.call_count, 1)


if __name__ == "__main__":
    unittest.main()

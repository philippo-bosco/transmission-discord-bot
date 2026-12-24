import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from utils.magnet import normalize_magnet

HEX = "0123456789abcdef0123456789abcdef01234567"
BASE32 = "AERUKZ4JVPG66AJDIVTYTK6N54ASGRLH"
MAGNET = f"magnet:?xt=urn:btih:{HEX}"
V2 = "xt=urn:btmh:1220" + "b" * 64


class MagnetTests(unittest.TestCase):
    def test_equivalent_v1_inputs(self):
        for value in (
            HEX,
            HEX.upper(),
            MAGNET,
            MAGNET.upper(),
            f"magnet:?xt=urn:btih:{BASE32}",
            f"magnet:?dn=Linux+ISO&xt=urn%3Abtih%3A{BASE32.lower()}",
            f"magnet:?tr=udp://tracker.invalid:80&%78%74=urn:btih:{HEX}",
            f"{MAGNET}&dn=Caf%C3%A9%20%26%20ISO&tr=https%3A%2F%2Ftracker.invalid",
            f"{MAGNET}&dn=note%26xt%3Durn%3Abtih%3A{'f' * 40}",
            f"{MAGNET}&{V2}",
            f"magnet:?{V2}&xt=urn:btih:{BASE32}",
        ):
            with self.subTest(value=value):
                self.assertEqual(normalize_magnet(value), MAGNET)

    def test_missing_ambiguous_or_malformed_topics(self):
        for query in (
            "",
            "xt=",
            "dn=Linux",
            "dn=Linux%26xt%3Durn%3Abtih%3A" + HEX,
            "xt=https://example.invalid",
            "xt=urn:sha1:" + HEX,
            V2,
            f"xt=urn:btih:{HEX}&xt=urn:btih:{BASE32}",
            f"xt=urn:btih:{HEX}&XT=urn:btih:{'b' * 40}",
            f"xt=urn:btih:{HEX}&%78t=",
            f"xt=urn:btih:{HEX}&xt=urn:btmh:bad",
            f"{V2}&xt=urn:btih:{HEX}&{V2}",
            f"xt=urn%253Abtih%253A{HEX}",
            f"xt=urn:btih:{HEX}%26tr%3Dignored",
        ):
            with self.subTest(query=query):
                self.assertIsNone(normalize_magnet("magnet:?" + query))

    def test_invalid_hashes(self):
        for digest in (
            HEX[:-1],
            HEX + "0",
            "g" * 40,
            BASE32[:-1],
            BASE32 + "=",
            BASE32[:-1] + "0",
            BASE32[:-1] + "1",
            BASE32[:-1] + "8",
            BASE32[:-1] + "=",
            BASE32[:-1] + "K",
        ):
            with self.subTest(digest=digest):
                self.assertIsNone(normalize_magnet(f"magnet:?xt=urn:btih:{digest}"))

    def test_invalid_uri_and_encoding(self):
        for value in (
            None,
            1,
            HEX.encode(),
            " " + HEX,
            f"https://example.invalid/?xt=urn:btih:{HEX}",
            f"magnet://example.invalid?xt=urn:btih:{HEX}",
            f"magnet:/file?xt=urn:btih:{HEX}",
            f"magnet://?xt=urn:btih:{HEX}",
            MAGNET + "#fragment",
            MAGNET + "&broken",
            MAGNET + "&=ignored",
            MAGNET + "&dn=broken%",
            MAGNET + "&tr=%XX",
            MAGNET + "&dn=%FF",
            MAGNET + "&dn=hidden%00",
            MAGNET + "&dn=a%0D%0Ab",
            MAGNET + "&dn=test\n",
            MAGNET + "&dn=test\t",
        ):
            with self.subTest(value=value):
                self.assertIsNone(normalize_magnet(value))

"""Offline tests using synthetic content only."""
from io import BytesIO
import unittest
from unittest.mock import patch

import access
from backups import pack, unpack, CHUNK
from protection import seal, unseal
from storage import pack_page
from pipeline import Extraction
from worker import run


class Security(unittest.TestCase):
    def test_rate_window(self):
        with patch("access.time.monotonic", side_effect=[1,2,3,62]):
            self.assertTrue(access.allowed("test",2))
            self.assertTrue(access.allowed("test",2))
            self.assertFalse(access.allowed("test",2))
            self.assertTrue(access.allowed("test",2))

    def test_protection_scope(self):
        secret = seal(b"test", "one")
        self.assertEqual(unseal(secret, "one"), b"test")
        with self.assertRaises(OSError):
            unseal(secret, "two")
        preview, ocr = pack_page("sample", 1, b"test", "hello", [])
        self.assertEqual(unseal(preview, "preview/sample/1"), b"test")
        self.assertIn(b"hello", unseal(ocr, "ocr/sample/1"))

    def test_backup_integrity(self):
        data = b"synthetic" * (CHUNK//8)
        archive = BytesIO()
        pack(BytesIO(data), archive)
        restored = BytesIO()
        unpack(BytesIO(archive.getvalue()), restored)
        self.assertEqual(restored.getvalue(), data)
        with self.assertRaises((OSError,ValueError)):
            unpack(BytesIO(archive.getvalue()[:-60]), BytesIO())

    def test_reject_unexpected_model_fields(self):
        with self.assertRaises(ValueError):
            Extraction.model_validate(dict(category="Invoice", fields=[], items=[], approved=True))

    def test_isolated_preview(self):
        from PIL import Image
        data = BytesIO()
        Image.new("RGB", (120, 80), "white").save(data, "PNG")
        preview = run(data.getvalue(), "preview", 90, True)
        self.assertEqual(Image.open(BytesIO(preview)).size, (80,120))


if __name__ == "__main__":
    unittest.main()

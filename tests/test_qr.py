import base64
import unittest

from wedding.qr import invitation_qr_data_uri


class TestQRGeneration(unittest.TestCase):
    code = "1234-5678-9012-3456-7890-1234-5678-9012-3456-7890-1234-5678"

    def test_qr_data_uri_structure(self):
        prefix, encoded = invitation_qr_data_uri(self.code).split(",", 1)
        self.assertEqual(prefix, "data:image/png;base64")
        self.assertTrue(base64.b64decode(encoded, validate=True).startswith(b"\x89PNG\r\n\x1a\n"))

    def test_qr_data_uri_consistency(self):
        self.assertEqual(invitation_qr_data_uri(self.code), invitation_qr_data_uri(self.code))

    def test_qr_data_uri_different_codes(self):
        other = self.code[::-1]
        self.assertNotEqual(invitation_qr_data_uri(self.code), invitation_qr_data_uri(other))


if __name__ == "__main__":
    unittest.main()

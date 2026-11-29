import unittest

from utils.phone import PhoneNumberError, normalize_indian_phone


class PhoneNormalizationTests(unittest.TestCase):
    def test_ten_digit_indian_mobile(self):
        self.assertEqual(normalize_indian_phone("9876543210"), "+919876543210")

    def test_e164_number(self):
        self.assertEqual(normalize_indian_phone("+91 98765 43210"), "+919876543210")

    def test_country_prefix_without_plus(self):
        self.assertEqual(normalize_indian_phone("919876543210"), "+919876543210")

    def test_rejects_invalid_number(self):
        for value in ("1234567890", "09876543210", "+14155552671", "98765"):
            with self.subTest(value=value):
                with self.assertRaises(PhoneNumberError):
                    normalize_indian_phone(value)


if __name__ == "__main__":
    unittest.main()

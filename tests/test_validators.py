import unittest

from payroll.validators import clean_iban, iban_error

VALID = "AE" + "1" * 21


class IbanTests(unittest.TestCase):
    def test_valid_iban(self):
        self.assertIsNone(iban_error(VALID))

    def test_spaces_and_lower_case_are_accepted(self):
        self.assertIsNone(iban_error("ae11 1111 1111 1111 1111 111"))
        self.assertEqual(clean_iban(" ae12 34 "), "AE1234")

    def test_missing(self):
        for value in (None, "", "   "):
            self.assertEqual(iban_error(value), "IBAN is missing.")

    def test_wrong_country(self):
        self.assertIn("start with AE", iban_error("GB" + "1" * 21))

    def test_wrong_length(self):
        self.assertIn("23 characters", iban_error(VALID[:-1]))
        self.assertIn("23 characters", iban_error(VALID + "1"))

    def test_letters_after_ae(self):
        self.assertIn("only digits", iban_error("AE" + "1" * 20 + "X"))


if __name__ == "__main__":
    unittest.main()

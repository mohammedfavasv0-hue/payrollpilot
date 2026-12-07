"""Every page opens, plus the default month and the probation count."""
import re
import tempfile
import unittest
from pathlib import Path

import db
import seed
from app import app

PAGES = ["/", "/employees", "/employees/new", "/employees/EMP001/edit", "/attendance",
         "/advances", "/advances/new", "/advances/1", "/payroll-run",
         "/payroll-run?emp=EMP001", "/incentives", "/incentives/new", "/incentives/1/slabs",
         "/payslips", "/payslips?month=2026-10", "/wps?month=2026-10", "/gratuity",
         "/gratuity?tab=new&id=1", "/gratuity?tab=provision", "/journal", "/settings",
         "/dashboard/summary.pdf"]


class PageTests(unittest.TestCase):
    """Uses a temporary database, never the real one."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.addClassCleanup(setattr, db, "DB_PATH", db.DB_PATH)
        db.DB_PATH = Path(folder.name) / "test.db"
        connection = db.connect()
        seed.run_all(connection)
        connection.close()
        cls.client = app.test_client()
        cls.client.post("/payroll-run/calculate")

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response.get_data(as_text=True)

    def test_every_page_opens_without_inline_styles(self):
        for url in PAGES:
            if url.endswith(".pdf"):
                self.page_status(url)
            else:
                self.assertNotIn("style=", self.page(url), url)

    def page_status(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        response.close()

    def test_default_month_is_the_latest_payroll_month(self):
        self.assertIn('<option value="2026-11" selected>November 2026</option>',
                      self.page("/employees"))

    def test_probation_count_uses_the_month_end(self):
        def count(url):
            return re.search(r'On probation</div>\s*<div class="card-value">(\d+)',
                             self.page(url)).group(1)

        self.assertEqual(count("/employees"), "2")  # Abdul Karim and Joseph Thomas
        self.assertEqual(count("/employees?month=2026-10"), "1")  # Joseph not joined yet


if __name__ == "__main__":
    unittest.main()

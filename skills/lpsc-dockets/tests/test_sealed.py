"""File names below are real, from LPSC dockets U-37425 (32146) and U-37853 (32689)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lpsc_docket import sealed  # noqa: E402

KEEP = [
    "Public Redacted Version of Laidley Generation and Transmission Project Quarterly Monitoring "
    "Report for 2026 for Entergy Louisiana, LLC (Confidential Version Filed Under Seal).pdf",
    "Public Version of Pre-Hearing Brief for Sierra Club (Confidential Version Filed Under Seal).pdf",
    "Public Version of Exhibit NDP-1, Exhibit NDP-2 (Confidential Filed Under Seal via CD), and "
    "Exhibit NDP-3 (Confidential Filed Under Seal via CD).pdf",
    "Rebuttal Testimony of Samrat Datta (Public Redacted Version).pdf",
    "Redacted Application for Entergy Louisiana  LLC. (Confidential Filed Under Seal).pdf",
    "Revised Public Redacted Direct Testimony of Laura K. Beauchamp (originally filed on 12-13-2024) "
    "for Entergy Louisiana, LLC (Confidential and Attorney Eyes Only Filed Under Seal)..pdf",
    "Redacted Direct Testimony of Phillip R. May (Confidential Documents were Filed Previously on "
    "10-30-2024).pdf",
    "U-37425 - REDACTED - 7-17-25.pdf",
    "U-37425 with Attachment A (Attachment B Confidential Filed Under Seal).pdf",
    "Original Pre-Hearing Brief for Alliance for Affordable Energy.pdf",
    "Exhibits CJL-1, CJL-2 (Confidential Filed Under Seal), CJL-3, and CJL-4.pdf",
]
DROP = [
    "Pre-Hearing Statement for Entergy Louisiana, LLC (Confidential Filed Under Seal).pdf",
    "Workpapers (Confidential Filed Under Seal via USB).pdf",
    "Staff Exhibit 4, in globo (Confidential Filed Under Seal).pdf",
    "Sierra Club Exhibit 1 (Confidential Filed Under Seal).pdf",
    "Rebuttal Testimony for Entergy Louisiana, LLC (Confidential Filed Under Seal).pdf",
    "Supplemental Direct Testimony of Laura K. Beauchamp for Entergy Louisiana  LLC "
    "(Confidential Filed Under Seal).pdf",
    "Exhibit HSPM-1.pdf",
    "Exhibits RLS-002 through RLS-007 & RLS-009 through RLS-018 (Confidential Filed Under Seal via USB).pdf",
    "Direct Testimony and Exhibits of Justin Barnes for Southern Renewable Energy Association "
    "(Confidential Filed Under Seal).pdf",
]


class SealedTest(unittest.TestCase):
    def test_public_versions_kept(self):
        for name in KEEP:
            self.assertFalse(sealed(name), name)

    def test_sealed_files_dropped(self):
        for name in DROP:
            self.assertTrue(sealed(name), name)


if __name__ == "__main__":
    unittest.main()

"""Tests for the documented RID detail CSV and its accounting semantics."""

from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("rid", ROOT / "custom_components/gse/rid.py")
assert spec and spec.loader
rid = module_from_spec(spec)
spec.loader.exec_module(rid)
SAMPLE = (ROOT / "tests/fixtures/rid_detail.csv").read_bytes()
NEW_REPORT = (ROOT / "tests/fixtures/rid_new.csv").read_bytes()


class RidTest(unittest.TestCase):
    def test_signed_balance_by_competence_and_multiple_contracts(self):
        self.assertEqual(rid.summarize(rid.parse_report(SAMPLE)), {
            "balance": Decimal("60"),
            "by_year": {"2025": Decimal("20"), "2026": Decimal("40")},
            "contracts": 2,
            "statements": 2,
        })

    def test_reimport_and_addition_do_not_duplicate_history(self):
        archive = rid.parse_report(SAMPLE)
        self.assertEqual(rid.merge_reports(archive, archive), archive)
        combined = rid.merge_reports(archive, rid.parse_report(NEW_REPORT))
        self.assertEqual(rid.summarize(combined)["balance"], Decimal("85"))

    def test_conflicting_import_preserves_original_report(self):
        archive = rid.parse_report(SAMPLE)
        changed = rid.parse_report(SAMPLE.replace(b"-42,50", b"-43,50"))
        with self.assertRaises(rid.ReportConflict):
            rid.merge_reports(archive, changed)
        self.assertEqual(rid.summarize(archive)["balance"], Decimal("60"))

    def test_invalid_upload_rejected_instead_of_skipping_a_line(self):
        for bad in (
            b"not,a,report",
            SAMPLE.replace(b"10/01/2026", b"31/02/2026"),
            SAMPLE.replace(b"-42,50", b"nan"),
            SAMPLE.replace(b"-42,50", b""),
        ):
            with self.subTest():
                with self.assertRaises(rid.InvalidReport):
                    rid.parse_report(bad)

    def test_bom_and_grouped_italian_amount(self):
        sample = b"\xef\xbb\xbfBenestare;Numero Pratica;Data;Importo\n"
        sample += b"DEMO-01;RIDDEMO1;2026-03-01;-1.234,56\n"
        self.assertEqual(rid.summarize(rid.parse_report(sample))["balance"], Decimal("1234.56"))

    def test_benestare_export_uses_original_name_period_and_accounting_sign(self):
        path = ROOT / "tests" / "fixtures" / "Dettaglio_Benestare_RID_00000000000001P_01-GEN-26.csv"
        report = rid.parse_report(path.read_bytes(), filename=path.name)
        self.assertEqual(report, [{
            "contract": "RIDDEMO1",
            "statement": "00000000000001P",
            "balances": {"2025": "0.25", "2026": "3"},
        }])
        self.assertEqual(rid.summarize(report)["balance"], Decimal("3.25"))

    def test_benestare_copy_keeps_identity_and_requires_a_valid_name(self):
        path = ROOT / "tests" / "fixtures" / "Dettaglio_Benestare_RID_00000000000001P_01-GEN-26.csv"
        data = path.read_bytes()
        original = rid.parse_report(data, filename=path.name)
        duplicate = rid.parse_report(data, filename=f"{path.stem} (1){path.suffix}")
        self.assertEqual(rid.merge_reports(original, duplicate), original)
        for filename in (None, "dettaglio.csv"):
            with self.subTest(filename=filename), self.assertRaises(rid.InvalidReportFilename):
                rid.parse_report(data, filename=filename)

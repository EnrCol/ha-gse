"""Tests for the lists read from the RID portal; all data is synthetic."""

from datetime import date
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest

spec = spec_from_file_location("archive", Path(__file__).resolve().parents[1] / "custom_components/gse/archive.py")
archive = module_from_spec(spec)
spec.loader.exec_module(archive)

INVOICES = [
    ["2026", "Corrispettivi Produttore", "Sotto Soglia", "", "20/03/2026", "", "5,50"],
    ["2026", "Corrispettivi Produttore", "Pagata", "P3", "10/03/2026", "30/04/2026", "1.040,00"],
    ["2026", "Fattura GSE", "Incassata", "9", "05/02/2026", "10/03/2026", "10,00"],
    ["2026", "Corrispettivi Produttore", "Pagata", "P2", "01/02/2026", "10/03/2026", "60,00"],
    ["2025", "Corrispettivi Produttore", "Pagata", "P1", "01/12/2025", "10/01/2026", "20,00"],
]
MONTHS = [
    ["2", "2026", "CESSIONE", "Primo Calcolo", "1.000,5000", "-100,05", "20/03/2026 10:00:00", "", "", ""],
    ["2", "2026", "PN_CES", "Primo Calcolo", "", "0", "20/03/2026 10:00:00", "", "", ""],
    ["12", "2025", "CESSIONE", "Primo Calcolo", "200,0000", "-20,000000", "20/01/2026 10:00:00", "Pagata", "P1", "10/01/2026 00:00:00"],
]
TODAY = date(2026, 4, 1)


def payload(invoices=INVOICES, months=MONTHS):
    return {"v": 1, "fatture": invoices, "mesi": months}


def build(old=None, **kwargs):
    return archive.merge(old or archive.empty(), archive.parse(payload(**kwargs)), "2026-04-01T10:00:00+00:00")


class ArchiveTest(unittest.TestCase):
    def test_future_payment_is_expected_not_received(self):
        data = archive.summarize(build()[0], TODAY)
        self.assertEqual((data["last"]["importo"], data["last"]["data"]), (60.0, "2026-03-10"))
        self.assertEqual((data["next"]["importo"], data["next"]["data"]), (1040.0, "2026-04-30"))
        self.assertEqual(data["received"], Decimal("80.00"))
        self.assertEqual(data["costs"], Decimal("10.00"))
        self.assertEqual(data["pending"], Decimal("1045.50"))
        later = archive.summarize(build()[0], date(2026, 4, 30))
        self.assertEqual((later["received"], later["next"]), (Decimal("1120.00"), None))

    def test_energy_and_price_by_competence_year(self):
        data = archive.summarize(build()[0], TODAY)
        self.assertEqual((data["energy"], data["price"]), (Decimal("1000.5000"), 0.1))
        self.assertEqual(data["energy_years"]["2025"], {"kwh": 200.0, "importo": 20.0, "prezzo": 0.1})
        self.assertEqual([m["mese"] for m in data["months"]], ["2026-02", "2025-12"])

    def test_reimport_does_not_duplicate_and_updates_status(self):
        first, added = build()
        self.assertEqual(added, 4)
        again, added = build(first)
        self.assertEqual((added, again), (0, first))
        # The below-threshold row becomes part of a numbered payment.
        rows = [["2026", "Corrispettivi Produttore", "Pagata", "P4", "20/04/2026", "20/05/2026", "9,00"], *INVOICES[1:]]
        updated, added = build(first, invoices=rows)
        self.assertEqual((added, len(updated["invoices"])), (1, 5))
        self.assertEqual(archive.summarize(updated, TODAY)["waiting"], [])

    def test_history_dropped_by_the_portal_is_kept(self):
        first, _ = build()
        later, _ = build(first, invoices=INVOICES[:4], months=MONTHS[:2])
        self.assertEqual(len(later["invoices"]), 5)
        self.assertEqual(len(later["months"]), 3)

    def test_same_number_in_another_year_is_another_invoice(self):
        rows = [*INVOICES, ["2025", "Fattura GSE", "Incassata", "9", "05/02/2025", "10/03/2025", "7,00"]]
        self.assertEqual(len(build(build(invoices=rows)[0], invoices=rows)[0]["invoices"]), 6)

    def test_unexpected_data_is_rejected(self):
        def changed(index, value):
            row = list(INVOICES[1])
            row[index] = value
            return payload(invoices=[row])

        for bad in (
            None, {}, {"v": 2, "fatture": INVOICES, "mesi": MONTHS}, payload(invoices=[]), payload(months=[]),
            payload(invoices=[["x"]]), payload(invoices=[[1, 2, 3, 4, 5, 6, 7]]),
            changed(1, "Altro"), changed(4, "31/02/2026"), changed(6, "nan"), changed(6, "12.5"), changed(6, ""),
            changed(0, "99"), payload(months=[["13", *MONTHS[0][1:]]]),
        ):
            with self.subTest(bad=bad), self.assertRaises(archive.InvalidImport):
                archive.parse(bad)

    def test_empty_archive(self):
        data = archive.summarize(archive.empty(), TODAY)
        self.assertEqual((data["last"], data["received"], data["energy"], data["price"]), (None, Decimal(0), None, None))


if __name__ == "__main__":
    unittest.main()

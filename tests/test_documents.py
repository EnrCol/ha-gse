"""Documents: download from the synthetic portal, names, duplicates and writing."""

from datetime import date
from importlib import import_module
import json
from pathlib import Path
import tempfile
import unittest

from tests.fake_portal import FakePortal
from tests.test_portal import portal

documents = import_module("gse_portal.documents")
archive = import_module("gse_portal.archive")
invoice_archive = import_module("gse_portal.invoice_archive")
MONTHS = 2 * 12 * 2


class DocumentsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = documents.Folder(self.root / "gse", None)

    async def read(self, mode=""):
        fake = FakePortal(mode)
        gse = portal.Portal(fake)
        payload = await gse.read("utente", "giusta", date(2026, 12, 31))
        return fake, gse, payload

    async def save(self, gse):
        wanted, present = documents.missing(self.folder, gse.documents)
        saved = 0
        for document in wanted:
            saved += documents.store(self.folder, document, *await gse.download(document))
        return saved, present

    async def test_everything_once(self):
        fake, gse, _ = await self.read()
        self.assertEqual(await self.save(gse), (MONTHS + 3, 0))
        self.assertEqual((self.root / "gse/2026/2026-01-20-fattura-gse-202601.pdf").read_bytes(), b"%PDF-1.4 202601")
        self.assertTrue((self.root / "gse/2026/2026-01-20-fattura-gse-202601-imponibile.csv").is_file())
        self.assertTrue((self.root / "gse/2025/Dettaglio_corrispettivi"
                         / "2025-03_Dettaglio_Benestare_RID_20250003P_29-DIC-26.csv").is_file())
        fake, gse, _ = await self.read()
        self.assertEqual((await self.save(gse), fake.files), ((0, MONTHS + 3), []))

    async def test_archive_made_by_hand(self):
        """Same id downloaded on another day: not a new document. A new row of the same month is."""
        _, gse, _ = await self.read()
        folder = self.root / "gse/2026/Dettaglio_corrispettivi"
        folder.mkdir(parents=True)
        hand = folder / "2026-11_Dettaglio_Benestare_RID_20260011P_28-DIC-26.csv"
        hand.write_bytes(b"a mano")
        november = [d for d in gse.documents if d.kind == "dettaglio" and d.row[:3] == ["11", "2026", "CESSIONE"]]
        self.assertEqual(documents.missing(self.folder, november), ([], 1))
        self.assertEqual(documents.missing(self.folder, november * 2), (november * 2, 0))
        self.assertFalse(documents.store(self.folder, november[0], *await gse.download(november[0])))
        self.assertEqual([(item, item.read_bytes()) for item in folder.iterdir()], [(hand, b"a mano")])

    async def test_page_instead_of_file(self):
        _, gse, _ = await self.read("senza_file")
        with self.assertRaises(portal.NoFile) as caught:
            await gse.download(gse.documents[0])
        self.assertNotIn("SEGRETO", str(caught.exception.steps))

    async def test_nas_disconnected(self):
        nas = self.root / "nas"
        nas.mkdir()
        folder = documents.Folder(self.root, invoice_archive.InvoiceArchive(nas, "gse"))
        with self.assertRaises(invoice_archive.InvoiceArchiveUnavailable):
            folder.store("2026/a.pdf", b"%PDF-")
        (nas / ".ha-invoice-archive").write_text("gse")
        self.assertTrue(folder.store("2026/a.pdf", b"%PDF-1"))
        self.assertFalse(folder.store("2026/a.pdf", b"%PDF-2"))
        self.assertEqual((nas / "2026/a.pdf").read_bytes(), b"%PDF-1")
        self.assertEqual([item.name for item in (nas / "2026").iterdir()], ["a.pdf"])

    async def test_lists_and_history(self):
        _, _, payload = await self.read()
        data, _ = archive.merge(archive.empty(), archive.parse(payload), "2026-12-29T10:00:00+00:00")
        for _ in range(2):
            documents.store_lists(self.folder, data)
        rows = (self.root / "gse/elenco-fatture-e-pagamenti.csv").read_text("utf-8-sig").splitlines()
        self.assertEqual((len(rows), rows[1]), (
            25, "2026;Corrispettivi Produttore;Pagata;202612R;20/12/2026;28/12/2026;1050,00"))
        rows = (self.root / "gse/elenco-corrispettivi-mensili.csv").read_text("utf-8-sig").splitlines()
        self.assertEqual((len(rows), rows[1].split(";")[:6]), (
            49, ["12", "2026", "CESSIONE", "Primo Calcolo", "500,0000", "50,000000"]))
        history = json.loads(json.dumps(archive.history(data, date(2026, 12, 29))))
        self.assertEqual((len(history["fatture"]), len(history["mesi"])), (24, 24))
        self.assertEqual(history["mesi"][0], {"mese": "2025-01", "numero": "202501R", "kwh": 500.0, "importo": 50.0})

    def test_unsafe_names(self):
        for number in ("", "../1", "a/b", "x" * 41):
            self.assertIsNone(documents.invoice_name(number, "2026-01-20"))
        with self.assertRaises(OSError):
            self.folder.path("../fuori.pdf")


if __name__ == "__main__":
    unittest.main()

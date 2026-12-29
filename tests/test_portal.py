"""Login and reading against the synthetic portal. Needs aiohttp, not Home Assistant."""

from datetime import date
from importlib import import_module
from pathlib import Path
import sys
from types import ModuleType
import unittest

from tests.fake_portal import FakePortal
from tests.test_archive import archive

# Load the module with its relative imports, without the package's Home Assistant imports.
package = ModuleType("gse_portal")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/gse")]
sys.modules["gse_portal"] = package
portal = import_module("gse_portal.portal")


async def read(fake, password="giusta"):
    return await portal.Portal(fake).read("utente", password, date(2026, 12, 31))


class PortalTest(unittest.IsolatedAsyncioTestCase):
    async def test_reads_every_page(self):
        fake = FakePortal()
        payload = await read(fake)
        self.assertEqual((len(payload["fatture"]), len(payload["mesi"]), fake.logins), (24, 48, 1))
        data = archive.parse(payload)
        self.assertEqual(data["invoices"][0]["amount"], "1050.00")
        self.assertEqual(data["months"][0]["amount"], "50.000000")
        self.assertNotIn("SEGRETO", str(payload))

    async def test_failures(self):
        for mode, password, error in (
            ("", "errata", portal.LoginRefused), ("codice", "giusta", portal.CodeRequired),
            ("giu", "giusta", portal.PortalError), ("altro_sito", "giusta", portal.PortalChanged),
            ("due_soggetti", "giusta", portal.PortalChanged),
            ("scaduta", "giusta", portal.PortalError), ("colonne", "giusta", portal.PortalChanged),
        ):
            with self.subTest(mode=mode or "password errata"):
                fake = FakePortal(mode)
                with self.assertRaises(portal.PortalError) as caught:
                    await read(fake, password)
                self.assertIs(type(caught.exception), error)
                self.assertLessEqual(fake.logins, 1)
                told = str(caught.exception.steps)
                for secret in ("SEGRETO", "utente", password, "enc="):
                    self.assertNotIn(secret, told)


if __name__ == "__main__":
    unittest.main()

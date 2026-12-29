"""The archive of the GSE files: names, what is missing, safe writing. Blocking functions, no portal access.

Layout, below the archive folder:
  <year>/<date>-fattura-gse-<number>.pdf and -imponibile.csv
  <year>/Dettaglio_corrispettivi/<year>-<month>_<name given by the portal>.csv
  elenco-fatture-e-pagamenti.csv and elenco-corrispettivi-mensili.csv, rewritten at every reading
Existing documents are never overwritten.
"""

from collections import Counter, defaultdict
from contextlib import suppress
import csv
from datetime import date
from decimal import Decimal
import io
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from .archive import COST, InvalidImport, _date, _kind
from .invoice_archive import InvoiceArchive
from .portal import Document

NUMBER = re.compile(r"[A-Za-z0-9_-]{1,40}")
DETAILS = "Dettaglio_corrispettivi"
# Dettaglio_Benestare_RID_<id>_<day of the download>.csv: only the id identifies the document.
DETAIL_NAME = re.compile(r"(Dettaglio_Benestare_RID_([0-9]{6,20}[A-Z]))(?:_[A-Za-z0-9-]{1,20})?\.csv")
# Last letter of the id: energy sold and the separate line for negative prices.
LETTERS = {"CESSIONE": "P", "PN_CES": "A"}


def invoice_name(number: str, issued: str | None, extension: str = "pdf") -> str | None:
    """Relative name of a GSE invoice, or None when it cannot be archived safely."""
    if not issued or not NUMBER.fullmatch(number):
        return None
    return f"{issued[:4]}/{issued}-fattura-gse-{number}" + (".pdf" if extension == "pdf" else "-imponibile.csv")


class Folder:
    """The archive folder: the NAS share configured for the utilities, or the local media."""

    def __init__(self, local: Path, nas: InvoiceArchive | None) -> None:
        self.nas = nas
        self.root = nas.root if nas else local

    def path(self, relative: str) -> Path:
        """Resolve a name; on the NAS this also checks that the share is still connected."""
        path = self.nas.filename(relative) if self.nas else self.root / relative
        if not path.resolve().is_relative_to(self.root.resolve()):
            raise OSError("percorso non valido")
        return path

    def has(self, relative: str | None) -> bool:
        """Whether the document is archived."""
        return relative is not None and self.path(relative).is_file()

    def details(self, year: int, month: int) -> set[str]:
        """Ids of the monthly details already archived."""
        folder = self.path(f"{year}/{DETAILS}")
        if not folder.is_dir():
            return set()
        prefix = f"{year}-{month:02d}_"
        return {match[2] for item in folder.iterdir() if item.name.startswith(prefix)
                and (match := DETAIL_NAME.fullmatch(item.name.removeprefix(prefix)))}

    def store(self, relative: str, content: bytes, replace: bool = False) -> bool:
        """Write a complete file or nothing; a document already there wins."""
        path = self.path(relative)
        if path.exists() and not replace:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".gse-", suffix=".part", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as output:
                output.write(content)
                output.flush()
                os.fsync(output.fileno())
            with suppress(OSError):  # the NAS decides its own permissions
                os.chmod(temporary, 0o644)
            if path.exists() and not replace:
                return False
            os.replace(temporary, path)
        finally:
            with suppress(FileNotFoundError):
                os.unlink(temporary)
        return True


def missing(folder: Folder, offered: list[Document]) -> tuple[list[Document], int]:
    """Split what the portal offers into documents to download and number of those already archived."""
    wanted: list[Document] = []
    months: dict[tuple[int, int, str], list[Document]] = defaultdict(list)
    for document in offered:
        if document.kind == "dettaglio":
            month, year, nature = document.row[:3]
            months[int(year), int(month), nature].append(document)
        elif not folder.has(_invoice(document)):
            wanted.append(document)
    for (year, month, nature), documents in months.items():
        # The id is known only after the download: a month is complete when it has as many files as rows.
        letter = LETTERS.get(nature)
        count = Counter(name[-1] for name in folder.details(year, month))
        if letter is None or count[letter] < len(documents):
            wanted += documents
    return wanted, len(offered) - len(wanted)


def _invoice(document: Document) -> str | None:
    _, label, _, number, issued = document.row[:5]
    try:
        return invoice_name(number, _date(issued), document.kind) if _kind(label) == COST else None
    except InvalidImport:
        return None


def store(folder: Folder, document: Document, name: str, content: bytes) -> bool:
    """Archive a downloaded document; return False when it was already there."""
    if document.kind != "dettaglio":
        if (relative := _invoice(document)) is None:
            raise ValueError("fattura senza numero o data")
        return folder.store(relative, content)
    match = DETAIL_NAME.fullmatch(name)
    if match is None:
        raise ValueError("nome del dettaglio non riconosciuto")
    year, month = int(document.row[1]), int(document.row[0])
    if match[2] in folder.details(year, month):
        return False
    return folder.store(f"{year}/{DETAILS}/{year}-{month:02d}_{name}", content)


def _table(head: list[str], rows: list[list[Any]]) -> bytes:
    text = io.StringIO()
    writer = csv.writer(text, delimiter=";", lineterminator="\r\n")
    writer.writerows([head, *rows])
    return text.getvalue().encode("utf-8-sig")


def _amount(value: str | None, sign: int = 1) -> str:
    return "" if value is None else format(Decimal(value) * sign, "f").replace(".", ",")


def _day(value: str | None) -> str:
    return date.fromisoformat(value).strftime("%d/%m/%Y") if value else ""


def store_lists(folder: Folder, data: dict[str, Any]) -> None:
    """Rewrite the two lists with the whole archive."""
    folder.store("elenco-fatture-e-pagamenti.csv", _table(
        ["Anno", "Tipologia", "Stato", "Fattura N", "Data Emissione", "Data Pagamento", "Totale (EUR)"],
        [[i["year"], "Fattura GSE" if i["kind"] == COST else "Corrispettivi Produttore", i["status"], i["number"],
          _day(i["issued"]), _day(i["paid"]), _amount(i["amount"])] for i in data["invoices"]]), replace=True)
    folder.store("elenco-corrispettivi-mensili.csv", _table(
        ["Mese", "Anno", "Natura Economica", "Tipologia Operazione", "Energia Rem. Netta (kWh)",
         "Importo a favore (EUR)", "Data Pubblicazione", "Stato Fattura", "Numero Fattura", "Data Pagamento"],
        [[i["month"], i["year"], i["nature"], i["operation"], _amount(i["energy"]), _amount(i["amount"]),
          _day(i["published"]), i["status"], i["number"], _day(i["paid"])] for i in data["months"]]), replace=True)

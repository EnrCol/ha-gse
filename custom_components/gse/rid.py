"""Parse the published RID detail CSV format."""

from collections import defaultdict
import csv
from datetime import date
from decimal import Decimal
import io
import re
from typing import TypedDict

MAX_BYTES = 2 * 1024 * 1024
LEGACY_COLUMNS = ("numero pratica", "data", "importo")
BENESTARE_COLUMNS = ("codice contratto", "periodo", "corrispettivo - valore (euro)")
BENESTARE_FILENAME = re.compile(
    r"Dettaglio_Benestare_RID_(?P<statement>[0-9]{6,32}[AP])"
    r"_[0-9]{2}-[A-Z]{3}-[0-9]{2}(?: \([0-9]+\))?\.csv",
    re.IGNORECASE | re.ASCII,
)
ITALIAN_AMOUNT = re.compile(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)?,[0-9]{1,6}")
DOT_AMOUNT = re.compile(r"[+-]?[0-9]+(?:\.[0-9]{1,6})?")
COMPETENCE_DATE = re.compile(r"(?P<day>[0-9]{1,2})/(?P<month>[0-9]{1,2})/(?P<year>[0-9]{4})(?:[ T].*)?")


class InvalidReport(ValueError):
    """The file is not a supported RID detail report."""


class InvalidReportFilename(InvalidReport):
    """The original filename is needed to identify the benefit statement."""


class ReportConflict(ValueError):
    """A previously imported report differs from the submitted copy."""


class Report(TypedDict):
    """One benefit statement grouped by year of competence."""

    contract: str
    statement: str
    balances: dict[str, str]


class ArchiveSummary(TypedDict):
    """Aggregate values for Home Assistant entities."""

    balance: Decimal
    by_year: dict[str, Decimal]
    contracts: int
    statements: int


def _amount(raw: str) -> Decimal:
    value = raw.strip()
    if ITALIAN_AMOUNT.fullmatch(value):
        return Decimal(value.replace(".", "").replace(",", "."))
    if DOT_AMOUNT.fullmatch(value):
        return Decimal(value)
    raise InvalidReport


def _year(raw: str) -> str:
    value = raw.strip()
    match = COMPETENCE_DATE.fullmatch(value)
    if match:
        year = int(match["year"])
        date(year, int(match["month"]), int(match["day"]))
        return str(year)
    return str(date.fromisoformat(value.split("T", 1)[0].split(" ", 1)[0]).year)


def parse_report(data: bytes, *, filename: str | None = None) -> list[Report]:
    """Read an entire report and convert GSE accounting signs to producer signs."""
    if len(data) > MAX_BYTES or b"\x00" in data:
        raise InvalidReport
    try:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252")
        header, _, _ = text.lstrip().partition("\n")
        delimiter = max((";", "\t", ","), key=header.count)
        rows = csv.reader(io.StringIO(text.lstrip()), delimiter=delimiter, strict=True)
        headers = [" ".join(x.casefold().split()) for x in next(rows, [])]
        columns = set(headers)
        if len(columns) != len(headers):
            raise InvalidReport
        if {"benestare", *LEGACY_COLUMNS}.issubset(columns):
            contract_column, period_column, amount_column = LEGACY_COLUMNS
            file_statement = None
        elif set(BENESTARE_COLUMNS).issubset(columns):
            contract_column, period_column, amount_column = BENESTARE_COLUMNS
            match = BENESTARE_FILENAME.fullmatch(filename or "")
            if not match:
                raise InvalidReportFilename
            file_statement = match["statement"].upper()
        else:
            raise InvalidReport

        totals: dict[tuple[str, str], dict[str, Decimal]] = defaultdict(
            lambda: defaultdict(Decimal)
        )
        for row in rows:
            if not any(cell.strip() for cell in row):
                continue
            if len(row) != len(headers):
                raise InvalidReport
            values = dict(zip(headers, row, strict=True))
            contract = values[contract_column].strip().upper()
            statement = file_statement or values["benestare"].strip()
            if not re.fullmatch(r"RID[A-Z0-9-]{1,48}", contract) or not re.fullmatch(
                r"[A-Za-z0-9/_-]{1,64}", statement
            ):
                raise InvalidReport
            year = _year(values[period_column])
            totals[contract, statement][year] -= _amount(values[amount_column])
    except InvalidReport:
        raise
    except (ValueError, csv.Error) as err:
        raise InvalidReport from err
    if not totals:
        raise InvalidReport
    return [
        {"contract": contract, "statement": statement, "balances": {
            year: format(amount.normalize(), "f") for year, amount in sorted(balances.items())
        }}
        for (contract, statement), balances in sorted(totals.items())
    ]


def merge_reports(existing: list[Report], new: list[Report]) -> list[Report]:
    """Append reports without counting the same benefit statement twice."""
    archive = {(item["contract"], item["statement"]): item for item in existing}
    for item in new:
        key = (item["contract"], item["statement"])
        if key in archive and archive[key] != item:
            raise ReportConflict
        archive[key] = item
    return list(archive.values())


def summarize(reports: list[Report]) -> ArchiveSummary:
    """Aggregate the imported balances by year of competence."""
    by_year: dict[str, Decimal] = defaultdict(Decimal)
    for report in reports:
        for year, value in report["balances"].items():
            by_year[year] += Decimal(value)
    return {
        "balance": sum(by_year.values(), start=Decimal(0)),
        "by_year": dict(sorted(by_year.items())),
        "contracts": len({report["contract"] for report in reports}),
        "statements": len(reports),
    }

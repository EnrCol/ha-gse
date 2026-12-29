"""Validate, merge and summarize the lists read from the GSE Ritiro Dedicato portal.

Pure functions, no Home Assistant imports. Amounts are stored as decimal strings from the producer's
point of view; dates are ISO strings.
"""

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
import re
from typing import Any

FORMAT = 1
MAX_ROWS = 5000
MAX_TEXT = 120
INCOME = "incasso"
COST = "costo"
SALE = "CESSIONE"
NUMBER = re.compile(r"[+-]?(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]{1,6})?")


class InvalidImport(ValueError):
    """The submitted lists are not what the portal publishes."""


def empty() -> dict[str, Any]:
    """Return an archive with no data."""
    return {"imported": None, "invoices": [], "months": []}


def _number(raw: str) -> Decimal:
    if not NUMBER.fullmatch(raw):
        raise InvalidImport(f"importo o energia non riconosciuti: {raw[:20]!r}")
    return Decimal(raw.replace(".", "").replace(",", "."))


def _date(raw: str) -> str | None:
    if not raw:
        return None
    try:
        return datetime.strptime(raw.split(" ", 1)[0], "%d/%m/%Y").date().isoformat()
    except ValueError as err:
        raise InvalidImport(f"data non riconosciuta: {raw[:20]!r}") from err


def _integer(raw: str, low: int, high: int) -> int:
    if not re.fullmatch(r"[0-9]{1,4}", raw) or not low <= int(raw) <= high:
        raise InvalidImport(f"mese o anno non riconosciuti: {raw[:20]!r}")
    return int(raw)


def _rows(value: Any, width: int) -> list[list[str]]:
    if not isinstance(value, list) or not 0 < len(value) <= MAX_ROWS:
        raise InvalidImport("elenco vuoto o troppo lungo")
    for row in value:
        if not isinstance(row, list) or len(row) != width or not all(
            isinstance(cell, str) and len(cell) <= MAX_TEXT for cell in row
        ):
            raise InvalidImport("righe con un formato diverso dal previsto")
    return [[cell.strip() for cell in row] for row in value]


def _kind(label: str) -> str:
    text = label.casefold()
    if text.startswith("fattura gse"):
        return COST
    if text.startswith(("corrispettivi produttore", "fattura produttore")):
        return INCOME
    raise InvalidImport(f"tipologia di fattura sconosciuta: {label[:40]!r}")


def parse(payload: Any) -> dict[str, Any]:
    """Convert the bookmarklet payload; any unexpected cell rejects the whole import."""
    if not isinstance(payload, dict) or payload.get("v") != FORMAT:
        raise InvalidImport("versione del preferito diversa: trascinalo di nuovo da Home Assistant")
    invoices = []
    for year, label, status, number, issued, paid, total in _rows(payload.get("fatture"), 7):
        invoices.append({
            "year": _integer(year, 2000, 2100), "kind": _kind(label), "status": status, "number": number,
            "issued": _date(issued), "paid": _date(paid), "amount": str(_number(total)),
        })
    months = []
    for month, year, nature, operation, energy, amount, published, status, number, paid in _rows(
        payload.get("mesi"), 10
    ):
        months.append({
            "year": _integer(year, 2000, 2100), "month": _integer(month, 1, 12),
            "nature": nature, "operation": operation, "energy": str(_number(energy)) if energy else None,
            # GSE books its own payments as negative amounts.
            "amount": str(-_number(amount) + 0), "published": _date(published), "status": status,
            "number": number, "paid": _date(paid),
        })
    return {"invoices": invoices, "months": months}


def _key(item: dict[str, Any]) -> tuple:
    return item["kind"], item["number"], item["issued"]


def merge(old: dict[str, Any], new: dict[str, Any], imported: str) -> tuple[dict[str, Any], int]:
    """Replace the archive with the new full lists, keeping what the portal no longer shows."""
    fresh = {_key(item) for item in new["invoices"] if item["number"]}
    known = {_key(item) for item in old["invoices"] if item["number"]}
    kept = [item for item in old["invoices"] if item["number"] and _key(item) not in fresh]
    first = min((item["year"], item["month"]) for item in new["months"])
    kept_months = [item for item in old["months"] if (item["year"], item["month"]) < first]
    archive = {
        "imported": imported,
        "invoices": sorted(kept + new["invoices"], key=lambda item: item["issued"] or "", reverse=True),
        "months": sorted(kept_months + new["months"], key=lambda item: (item["year"], item["month"]), reverse=True),
    }
    return archive, len(fresh - known)


def summarize(archive: dict[str, Any], today: date) -> dict[str, Any]:
    """Compute what the sensors show. A payment dated in the future is expected, not received."""
    now = today.isoformat()
    income = [item for item in archive["invoices"] if item["kind"] == INCOME]
    received = sorted((i for i in income if i["paid"] and i["paid"] <= now), key=lambda i: i["paid"])
    expected = sorted((i for i in income if i["paid"] and i["paid"] > now), key=lambda i: i["paid"])
    waiting = [item for item in income if not item["paid"]]

    paid_years: dict[int, dict[str, Decimal]] = defaultdict(lambda: {INCOME: Decimal(0), COST: Decimal(0)})
    for item in archive["invoices"]:
        if item["paid"] and item["paid"] <= now:
            paid_years[int(item["paid"][:4])][item["kind"]] += Decimal(item["amount"])

    energy_years: dict[int, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    by_month: dict[tuple[int, int], list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for item in archive["months"]:
        if item["nature"] == SALE and item["energy"] is not None:
            for total in (energy_years[item["year"]], by_month[item["year"], item["month"]]):
                total[0] += Decimal(item["energy"])
                total[1] += Decimal(item["amount"])

    def price(energy: Decimal, amount: Decimal) -> float | None:
        return round(float(amount / energy), 4) if energy else None

    def brief(item: dict[str, Any]) -> dict[str, Any]:
        return {"data": item["paid"], "importo": float(item["amount"]), "numero": item["number"],
                "emissione": item["issued"], "stato": item["status"]}

    year = paid_years.get(today.year, {INCOME: Decimal(0), COST: Decimal(0)})
    energy = energy_years.get(today.year)
    return {
        "last": brief(received[-1]) if received else None,
        "next": brief(expected[0]) if expected else None,
        "payments": [brief(item) for item in reversed(received[-24:])],
        "received": year[INCOME],
        "costs": year[COST],
        "years": {str(y): {"incassato": float(v[INCOME]), "costi": float(v[COST]),
                           "netto": float(v[INCOME] - v[COST])} for y, v in sorted(paid_years.items())},
        "pending": sum((Decimal(i["amount"]) for i in expected + waiting), Decimal(0)),
        "expected": [brief(item) for item in expected],
        "waiting": [brief(item) for item in waiting],
        "energy": energy[0] if energy else None,
        "price": price(*energy) if energy else None,
        "energy_years": {str(y): {"kwh": round(float(e), 1), "importo": round(float(a), 2), "prezzo": price(e, a)}
                         for y, (e, a) in sorted(energy_years.items())},
        "months": [{"mese": f"{y}-{m:02d}", "kwh": round(float(e), 1), "importo": round(float(a), 2),
                    "prezzo": price(e, a)} for (y, m), (e, a) in sorted(by_month.items(), reverse=True)[:24]],
        "imported": archive["imported"],
        "invoices": len(archive["invoices"]),
        "documents": archive.get("documents"),
    }


def history(archive: dict[str, Any], today: date) -> dict[str, Any]:
    """The whole archive for the card: payments and costs, and the energy sold month by month."""
    months: dict[tuple[str, str], list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for item in archive["months"]:
        if item["nature"] == SALE and item["energy"] is not None:
            total = months[f"{item['year']}-{item['month']:02d}", item["number"]]
            total[0] += Decimal(item["energy"])
            total[1] += Decimal(item["amount"])
    return {
        "oggi": today.isoformat(),
        "fatture": [{"tipo": i["kind"], "numero": i["number"], "emissione": i["issued"], "pagamento": i["paid"],
                     "importo": float(i["amount"]), "stato": i["status"]} for i in archive["invoices"]],
        "mesi": [{"mese": month, "numero": number, "kwh": float(e), "importo": float(a)}
                 for (month, number), (e, a) in sorted(months.items())],
    }

"""Sign in to the GSE customer area and read the Ritiro Dedicato lists, as the bookmarklet does.

No Home Assistant imports. Credentials, cookies, page contents and query strings never reach a log or an
exception: only the steps (status, host, path) do.
"""

from datetime import date
from html import unescape
import logging
import re
from typing import Any

import aiohttp
from yarl import URL

from .page import Form, Page

_LOGGER = logging.getLogger(__name__)
AREA = "https://areaclienti.gse.it/"
LOGIN_HOST = "auth.gse.it"
LOGIN_PATH = "/oam/server/auth_cred_submit"
RID = "https://serviziweb.gse.it/RIDWEB_UI/"
TIMEOUT = aiohttp.ClientTimeout(total=60)
MAX_HOPS = 20
MAX_PAGES = 200
SEARCH = {"ctl00$mainCopy$btnRicerca": "Ricerca"}
INVOICES = {1: "anno", 2: "tipologia", 3: "stato", 4: "fattura", 5: "data emissione", 6: "data pagamento", 7: "totale"}
MONTHS = {
    1: "mese", 2: "anno", 10: "natura economica", 11: "tipologia operazione", 13: "energia rem. netta",
    15: "importo", 16: "data pubblicazione", 17: "stato fattura", 19: "numero fattura", 21: "data pagamento",
}
CODE_FIELD = re.compile(r"otp|passcode|totp|mfa|challenge", re.I)
CODE_TEXT = re.compile(r"codice (?:di verifica|temporaneo|otp|di sicurezza)|autenticazione (?:a due|multi)", re.I)


class PortalError(Exception):
    """The reading failed; steps says how far it got, without any private data."""

    key = "cannot_connect"

    def __init__(self, steps: list[str] | None = None) -> None:
        super().__init__(self.key)
        self.steps = steps or []


class LoginRefused(PortalError):
    """The portal showed the login form again."""

    key = "invalid_auth"


class CodeRequired(PortalError):
    """The portal asks for a one-time code."""

    key = "code_required"


class PasswordExpired(PortalError):
    """The portal asks for a new password."""

    key = "password_expired"


class PortalChanged(PortalError):
    """The portal does not answer as expected."""

    key = "portal_changed"


def _safe(url: URL) -> str:
    """Host and path only, without session ids or long numbers."""
    path = re.sub(r"[0-9]{4,}|[0-9a-fA-F]{12,}", "#", re.sub(r";[^/]*", "", url.path))
    return f"{url.host}{path}"


class Portal:
    """One reading: a fresh session, one login, the two lists."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session
        self.steps: list[str] = []

    def _fail(self, error: type[PortalError], note: str) -> PortalError:
        self.steps.append(note)
        return error(self.steps)

    async def _open(self, url: URL | str, data: dict[str, str] | None = None) -> tuple[Page, URL]:
        """Request a page following redirects and hidden relay forms, only inside gse.it."""
        url = URL(url) if isinstance(url, str) else url
        for _ in range(MAX_HOPS):
            if url.scheme != "https" or not (url.host or "").endswith(".gse.it"):
                raise self._fail(PortalChanged, "indirizzo fuori dal GSE")
            try:
                async with self._session.request(
                    "GET" if data is None else "POST", url, data=data, allow_redirects=False, timeout=TIMEOUT,
                ) as response:
                    self.steps.append(f"{response.status} {_safe(url)}")
                    _LOGGER.debug("%s", self.steps[-1])
                    if 300 <= response.status < 400 and "Location" in response.headers:
                        url = url.join(URL(response.headers["Location"], encoded=True))
                        data = None
                        continue
                    if response.status != 200:
                        raise PortalError(self.steps)
                    page = Page(await response.text(errors="replace"))
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise self._fail(PortalError, type(err).__name__) from None
            if (relay := _relay(page)) is None:
                return page, url
            url, data = url.join(URL(unescape(relay.action), encoded=True)), relay.fields
        raise self._fail(PortalChanged, "troppi passaggi")

    async def login(self, username: str, password: str) -> None:
        """Send the credentials once, only to the official login form."""
        page, url = await self._open(AREA)
        form = next((form for form in page.forms if form.types.get("password") == "password"), None)
        if form is None:
            raise self._fail(PortalChanged, "modulo di accesso non trovato")
        target = url.join(URL(form.action, encoded=True))
        if target.scheme != "https" or target.host != LOGIN_HOST or target.path != LOGIN_PATH:
            raise self._fail(PortalChanged, "modulo di accesso cambiato")
        page, _ = await self._open(target, {**form.fields, "username": username, "password": password})
        self._check(page)

    def _check(self, page: Page) -> None:
        """Stop on anything that is not a signed-in page."""
        names = {name: kind for form in page.forms for name, kind in form.types.items()}
        if "newPassword" in names:
            raise self._fail(PasswordExpired, "password scaduta")
        if any(kind != "hidden" and CODE_FIELD.search(name) for name, kind in names.items()):
            raise self._fail(CodeRequired, "codice di verifica richiesto")
        if names.get("password") == "password":
            raise self._fail(LoginRefused, "accesso rifiutato")
        if page.forms and CODE_TEXT.search(page.text):
            raise self._fail(CodeRequired, "codice di verifica richiesto")

    async def open_rid(self) -> tuple[Page, URL]:
        """Enter the Ritiro Dedicato portal with the session of the customer area."""
        page, url = await self._open(RID)
        if not str(url).startswith(RID):
            self._check(page)
        if not str(url).startswith(RID) or "GestStoGenFatt" not in page.html:
            raise self._fail(PortalChanged, "portale Ritiro Dedicato non aperto")
        return page, url

    async def _post(self, page: Page, url: URL, fields: dict[str, str]) -> tuple[Page, URL]:
        form = page.forms[0] if page.forms else None
        if form is None or "__VIEWSTATE" not in form.fields:
            raise self._fail(PortalError, "sessione scaduta")
        target = url.join(URL(form.action, encoded=True)) if form.action else url
        if not str(target).startswith(RID):
            raise self._fail(PortalChanged, "modulo del portale cambiato")
        result = await self._open(target, {**form.fields, **fields})
        if not str(result[1]).startswith(RID):
            raise self._fail(PortalError, "sessione scaduta")
        return result

    async def _menu(self, page: Page, url: URL, item: str) -> tuple[Page, URL]:
        return await self._post(page, url, {"__EVENTTARGET": "ctl00$MainMenu", "__EVENTARGUMENT": item})

    async def _list(self, page: Page, url: URL, grid_id: str, fields: dict[str, str],
                    columns: dict[int, str]) -> list[list[str]]:
        """Read every page of a grid; a different heading stops the reading."""
        rows: list[list[str]] = []
        page, url = await self._post(page, url, fields)
        for number in range(1, MAX_PAGES + 1):
            grid = page.table(grid_id)
            if grid is None:
                if number == 1:
                    return rows
                raise self._fail(PortalChanged, f"{grid_id}: manca la pagina {number}")
            if grid.header is not None:
                head = grid.rows[grid.header]
                if any(i >= len(head) or not head[i].lower().startswith(label) for i, label in columns.items()):
                    raise self._fail(PortalChanged, f"{grid_id}: colonne cambiate")
                rows += [[row[i] for i in columns] for n, row in enumerate(grid.rows)
                         if n != grid.header and len(row) == len(head)]
            name = grid.id.replace("_", "$")
            if f"'{name}','Page${number + 1}'" not in unescape(page.html):
                return rows
            page, url = await self._post(page, url, {"__EVENTTARGET": name, "__EVENTARGUMENT": f"Page${number + 1}"})
        raise self._fail(PortalChanged, "troppe pagine")

    async def read(self, username: str, password: str, today: date) -> dict[str, Any]:
        """Return the same payload the bookmarklet sends."""
        await self.login(username, password)
        home = await self.open_rid()
        invoices = await self._list(*await self._menu(*home, "GestStoGenFatt"), "gwlElencoFatture", SEARCH, INVOICES)
        if not invoices or not all(row[0].isdecimal() for row in invoices):
            raise self._fail(PortalChanged, "nessuna fattura leggibile")
        search = await self._menu(*home, "GestBenestareRid")
        months: list[list[str]] = []
        for year in range(today.year, min(int(row[0]) for row in invoices) - 1, -1):
            months += await self._list(*search, "gwlBenestareRid", {
                "ctl00$mainCopy$txtMeseAnnoInizio": f"01/{year}", "ctl00$mainCopy$txtMeseAnnoFine": f"12/{year}",
                **SEARCH,
            }, MONTHS)
        if not months:
            raise self._fail(PortalChanged, "nessun corrispettivo mensile")
        return {"v": 1, "fatture": invoices, "mesi": months}


def _relay(page: Page) -> Form | None:
    """The single sign-on passes through pages with one hidden form that submits itself."""
    if len(page.forms) != 1 or not re.search(r"\.submit\(\)", page.html):
        return None
    form = page.forms[0]
    hidden = form.types and all(kind == "hidden" for kind in form.types.values())
    return form if hidden and form.action and "__VIEWSTATE" not in form.fields else None

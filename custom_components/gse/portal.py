"""Sign in to the GSE customer area and read the Ritiro Dedicato lists, as the bookmarklet does.

No Home Assistant imports. Credentials, cookies, page contents and query strings never reach a log or an
exception: only the steps (status, host, path) do.
"""

from base64 import urlsafe_b64encode
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from html import unescape
import logging
import re
from secrets import token_urlsafe
from typing import Any

import aiohttp
from yarl import URL

from .page import Form, Page

_LOGGER = logging.getLogger(__name__)
AREA = "https://areaclienti.gse.it/"
LOGIN_HOST = "auth.gse.it"
LOGIN_PATH = "/oam/server/auth_cred_submit"
RID = "https://serviziweb.gse.it/RIDWEB_UI/"
RID_HOME = f"{RID}frmhome.aspx"
# The portal opens only from this page, which posts the account and the company it belongs to.
BRIDGE = "https://serviziweb.gse.it/pua-integration/paginaponte.jsp"
API = "https://api.gse.it"
CLIENT = {"client_id": "client-areaclienti", "redirect_uri": "https://areaclienti.gse.it"}
DOMAIN = "GseIdentityDomain"
AUTHORIZE = "https://auth.gse.it/oauth2/rest/authz"
TOKEN = "https://areaclienti.gse.it/oauth2/rest/token"
LOGOUT = "https://auth.gse.it/oam/server/logout?end_url=https://areaclienti.gse.it"
TIMEOUT = aiohttp.ClientTimeout(total=60)
MAX_HOPS = 20
MAX_PAGES = 200
SEARCH = {"ctl00$mainCopy$btnRicerca": "Ricerca"}
INVOICES = {1: "anno", 2: "tipologia", 3: "stato", 4: "fattura", 5: "data emissione", 6: "data pagamento", 7: "totale"}
MONTHS = {
    1: "mese", 2: "anno", 10: "natura economica", 11: "tipologia operazione", 13: "energia rem. netta",
    15: "importo", 16: "data pubblicazione", 17: "stato fattura", 19: "numero fattura", 21: "data pagamento",
}
# Image buttons of a row that answer with a file.
FILES = {"btnDPdf": "pdf", "bntDCsvSbilCna": "csv", "btnDownloadDettaglio": "dettaglio"}
MAX_FILE = 20 * 1024 * 1024
FILE_NAME = re.compile(r"""filename\*?=(?:UTF-8'')?"?([^";]+)""", re.I)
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


class NoFile(PortalError):
    """The portal answered a download with something else."""

    key = "no_file"


@dataclass(frozen=True, repr=False)
class Document:
    """A file offered in a row of a list, and how to ask for it."""

    kind: str
    row: list[str]
    page: Page
    url: URL
    button: str


def _safe(url: URL) -> str:
    """Host and path only, hiding session ids and any part that looks like an account id."""
    parts = re.sub(r";[^/]*", "", url.path).split("/")
    return f"{url.host}{'/'.join('#' if len(p) > 7 and re.search('[0-9]', p) else p for p in parts)}"


class Portal:
    """One reading: a fresh session, one login, the two lists."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session
        self.steps: list[str] = []
        self.documents: list[Document] = []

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
            url, data = url.join(URL(relay.action, encoded=True)), dict(relay.fields)
            if "act" in data:  # the customer area gives this consent to itself with a script
                data["act"] = "1"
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

    async def _json(self, method: str, url: str, **kwargs: Any) -> Any:
        try:
            async with self._session.request(
                method, URL(url), allow_redirects=False, timeout=TIMEOUT, **kwargs,
            ) as response:
                self.steps.append(f"{response.status} {_safe(URL(url))}")
                if response.status != 200:
                    raise PortalError(self.steps)
                return await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise self._fail(PortalError, type(err).__name__) from None

    async def _company(self) -> str:
        """Ask the customer area which company the account operates for, as its own page does."""
        verifier, state = token_urlsafe(48), token_urlsafe(16)
        challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        page, url = await self._open(URL(AUTHORIZE).with_query({
            **CLIENT, "response_type": "code", "scope": "openid api-areaclienti.basic", "domain": DOMAIN,
            "state": state, "nonce": token_urlsafe(16), "code_challenge": challenge, "code_challenge_method": "S256",
        }))
        self._check(page)
        if url.origin() != URL(AREA).origin() or url.query.get("state") != state or "code" not in url.query:
            raise self._fail(PortalChanged, "autorizzazione dell'Area Clienti non ottenuta")
        token = await self._json("POST", TOKEN, headers={"X-OAUTH-IDENTITY-DOMAIN-NAME": DOMAIN}, data={
            **CLIENT, "grant_type": "AUTHORIZATION_CODE", "code": url.query["code"], "code_verifier": verifier})
        try:
            headers = {"Authorization": f"{token['token_type']} {token['access_token']}"}
            user = await self._json("GET", f"{API}/user-api/utenti/recupera-identita", headers=headers)
            companies = await self._json(
                "GET", f"{API}/accordo-api/accordi-servizio/utenti/{user['id']}/operatori", headers=headers)
            ids = [company["gblId"] for company in companies]
        except (KeyError, TypeError):
            raise self._fail(PortalChanged, "dati dell'Area Clienti cambiati") from None
        if len(ids) != 1:
            raise self._fail(PortalChanged, f"soggetti associati: {len(ids)}, ne serve uno solo")
        return ids[0]

    async def open_rid(self) -> tuple[Page, URL]:
        """Enter the Ritiro Dedicato portal from the customer area."""
        page, url = await self._open(URL(BRIDGE).with_query(IdSocieta=await self._company(), successUrl=RID_HOME))
        if not str(url).startswith(RID):
            self._check(page)
        if not str(url).startswith(RID) or "GestStoGenFatt" not in page.html:
            raise self._fail(PortalChanged, "portale Ritiro Dedicato non aperto")
        return page, url

    async def logout(self) -> None:
        """Close the session on the portal; a failure here does not matter."""
        try:
            await self._open(LOGOUT)
        except PortalError:
            _LOGGER.debug("Uscita dal portale GSE non confermata")

    def _body(self, page: Page, url: URL, fields: dict[str, str]) -> tuple[URL, dict[str, str]]:
        form = page.forms[0] if page.forms else None
        if form is None or "__VIEWSTATE" not in form.fields:
            raise self._fail(PortalError, "sessione scaduta")
        target = url.join(URL(form.action, encoded=True)) if form.action else url
        if not str(target).startswith(RID):
            raise self._fail(PortalChanged, "modulo del portale cambiato")
        # Browsers send these two first; the portal never answers when a large __VIEWSTATE comes before them.
        return target, {"__EVENTTARGET": "", "__EVENTARGUMENT": "", **form.fields, **fields}

    async def _post(self, page: Page, url: URL, fields: dict[str, str]) -> tuple[Page, URL]:
        result = await self._open(*self._body(page, url, fields))
        if not str(result[1]).startswith(RID):
            raise self._fail(PortalError, "sessione scaduta")
        return result

    async def download(self, document: Document) -> tuple[str, bytes]:
        """Press the button of a row; return the name given by the portal and the content."""
        url, body = self._body(document.page, document.url, {f"{document.button}.x": "1", f"{document.button}.y": "1"})
        try:
            async with self._session.request(
                "POST", url, data=body, allow_redirects=False, timeout=TIMEOUT,
            ) as response:
                kind = response.headers.get("Content-Type", "").partition(";")[0]
                self.steps.append(f"{response.status} {_safe(url)} {document.kind} {kind}")
                if response.status != 200:
                    raise PortalError(self.steps)
                content = await response.content.read(MAX_FILE + 1)
                while len(content) <= MAX_FILE and (more := await response.content.read(MAX_FILE + 1 - len(content))):
                    content += more
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise self._fail(PortalError, type(err).__name__) from None
        start = content[:200].lstrip(b"\xef\xbb\xbf \r\n\t")
        good = start.startswith(b"%PDF-") if document.kind == "pdf" else b";" in content[:2000] and start[:1] != b"<"
        if not good or len(content) > MAX_FILE:
            raise self._fail(NoFile, "il portale non ha dato il file")
        name = FILE_NAME.search(response.headers.get("Content-Disposition", ""))
        return name[1].strip() if name else "", content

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
                for n, cells in enumerate(grid.rows):
                    if n == grid.header or len(cells) != len(head):
                        continue
                    row = [cells[i] for i in columns]
                    rows.append(row)
                    self.documents += [
                        Document(FILES[kind], row, page, url, button) for button in grid.buttons[n]
                        if (kind := button.rpartition("$")[2]) in FILES]
            name = grid.id.replace("_", "$")
            if f"'{name}','Page${number + 1}'" not in unescape(page.html):
                return rows
            page, url = await self._post(page, url, {"__EVENTTARGET": name, "__EVENTARGUMENT": f"Page${number + 1}"})
        raise self._fail(PortalChanged, "troppe pagine")

    async def read(self, username: str, password: str, today: date) -> dict[str, Any]:
        """Return the same payload the bookmarklet sends; documents keeps the files the lists offer."""
        self.documents = []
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

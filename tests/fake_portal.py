"""Synthetic GSE portal: login, single sign-on relay and the two paged lists. No real data."""

from base64 import urlsafe_b64encode
from hashlib import sha256
from html import escape
from io import BytesIO

from yarl import URL

AUTH = "https://auth.gse.it:443"
RID = "https://serviziweb.gse.it/RIDWEB_UI/"
HEAD1 = ["Contratto", "Anno", "Tipologia", "Stato", "Fattura N°", "Data Emissione", "Data Pagamento", "Totale (€)",
         "Motivo Scarto", "Dettaglio", "Fattura(*)", "Allegato CSV", "FascicoloElettronico"]
HEAD2 = ["Codice Contratto", "Mese", "Anno", "Stato Contratto", "Codice Impianto", "Censimp", "Iafr",
         "Tipologia Impianto", "Fonte Alimentazione", "Prezzo Ritiro Energia", "Natura Economica",
         "Tipologia Operazione", "Energia Util. (kWh)", "Energia Rem. Netta (kWh)", "Energia Rem. Lorda (kWh)",
         "Importo (€)", "Data Pubblicazione", "Stato Fattura", "Dettaglio Stato Fattura", "Numero Fattura",
         "Data Fatturazione", "Data Pagamento", "Vedi Fattura", "Download"]
LOGIN = """<html><form action="/oam/server/auth_cred_submit" method="post"><button name="loginWith" value="CIE">CIE</button></form>
<form action="/oam/server/auth_cred_submit" method="post" name="loginData"><input name="username" type="text"/>
<input name="password" type="password"/><button>Accedi</button></form>
<p>Dal 2025 è attiva l'autenticazione a due fattori</p></html>"""
SPA = "<!doctype html><html><div id=root></div><script src=/static/main.js></script></html>"


class Html(str):
    """A cell that is already markup."""


def button(grid, row, name):
    return Html(f'<input type="image" name="ctl00$mainCopy${grid}$ctl{row:02d}${name}" src="x.png">')


def invoices():
    rows = []
    for year in (2026, 2025):
        for month in range(12, 0, -1):
            cost, n = month == 1, len(rows) % 10 + 2
            files = [button("gwlElencoFatture", n, "btnDett"), button("gwlElencoFatture", n, "btnDPdf"),
                     button("gwlElencoFatture", n, "bntDCsvSbilCna") if year == 2026 else "", ""] if cost else [""] * 4
            rows.append(["SEGRETO", str(year), "Fattura GSE" if cost else "Corrispettivi Produttore", "Pagata",
                         f"{year}01" if cost else f"{year}{month:02d}R",
                         f"20/{month:02d}/{year}", f"28/{month:02d}/{year}", "1.050,00", "", *files])
    return rows


def months(year):
    return [["SEGRETO", str(month), year, "ATTIVA", "1", "IM", "", "FTV", "Sole", "PO", nature, "Primo Calcolo",
             "500,0", "500,0000", "510,0", "-50,000000" if nature == "CESSIONE" else "0", f"21/{month:02d}/{year} 14:22:27",
             "Pagata", "Pagata", f"{year}{month:02d}R", "", f"28/{month:02d}/{year} 00:00:00", "",
             button("gwlBenestareRid", ((12 - month) * 2 + (nature == "PN_CES")) % 10 + 2, "btnDownloadDettaglio")]
            for month in range(12, 0, -1) for nature in ("CESSIONE", "PN_CES") if int(year) < 2027]


def grid(name, head, rows, page):
    total = -(-len(rows) // 10)
    body = "".join("<tr>" + "".join(f"<td>{(cell if isinstance(cell, Html) else escape(cell)) or '&nbsp;'}</td>" for cell in row) + "</tr>"
                   for row in rows[(page - 1) * 10:page * 10])
    links = "".join(
        f"<td><span>{n}</span></td>" if n == page else
        f"""<td><a href="javascript:__doPostBack(&#39;ctl00$mainCopy${name}&#39;,&#39;Page${n}&#39;)">{n}</a></td>"""
        for n in range(1, total + 1))
    return (f'<table id="ctl00_mainCopy_{name}"><tr>' + "".join(f"<th scope=col>{escape(h)}</th>" for h in head)
            + f"</tr>{body}<tr><td colspan={len(head)}><table><tr>{links}</tr></table></td></tr></table>")


class Response:
    def __init__(self, status=200, body="", location=None, headers=None):
        self.status, self.body = status, body
        self.headers = headers or ({"Location": location} if location else {})
        self.content = BytesIO(body if isinstance(body, bytes) else str(body).encode())
        self.content.read = self._chunk(self.content.read)

    @staticmethod
    def _chunk(read):
        async def chunk(size):
            return read(min(size, 7))
        return chunk

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def text(self, errors=None):
        return self.body

    async def json(self, content_type=None):
        return self.body


class FakePortal:
    """Stands for the aiohttp session. mode changes what the portal does."""

    def __init__(self, mode=""):
        self.mode, self.signed, self.states, self.commands, self.logins = mode, False, {}, [], 0
        self.files = []
        self.challenge = self.state = None

    def detach(self):
        """Match the session API used by the integration."""

    def request(self, method, url, data=None, allow_redirects=True, timeout=None, headers=None):
        assert not allow_redirects
        url = URL(url)
        if url.path == "/oam/server/logout":
            self.signed = False
            return Response(302, location="https://areaclienti.gse.it")
        if url.path == "/oam/server/auth_cred_submit":
            return self._login(data)
        if url.path == "/oauth2/rest/token":
            assert urlsafe_b64encode(sha256(data["code_verifier"].encode()).digest()).decode().rstrip("=") == self.challenge
            assert headers and data["code"] == "SEGRETO"
            return Response(body={"token_type": "Bearer", "access_token": "SEGRETO"})
        if url.host == "api.gse.it":
            assert headers["Authorization"] == "Bearer SEGRETO"
            if url.name == "recupera-identita":
                return Response(body={"id": "SEGRETO1234", "nome": "SEGRETO"})
            return Response(body=[{"gblId": "ABC"}] * (2 if self.mode == "due_soggetti" else 1))
        if url.host == "areaclienti.gse.it":
            return Response(body=SPA) if self.signed else Response(302, location=f"{AUTH}/oam/server/obrareq.cgi?enc=a%2Bb")
        if not self.signed:
            return Response(503) if self.mode == "giu" else Response(body=LOGIN)
        if url.path == "/oauth2/rest/authz":
            self.challenge, self.state = url.query["code_challenge"], url.query["state"]
            return Response(302, location="/autoconsent/do.jsp?state=x")
        if url.path == "/autoconsent/do.jsp":
            return Response(body='<form id=consentform method=post action="/oauth2/rest/approval"><input type=hidden name=state '
                                 'value=x><input type=hidden name=act></form><script>act.value="1";frm.submit();</script>')
        if url.path == "/oauth2/rest/approval":
            assert data == {"state": "x", "act": "1"}
            return Response(302, location=f"https://areaclienti.gse.it?code=SEGRETO&state={self.state}")
        if url.name == "paginaponte.jsp":
            assert url.query["IdSocieta"] == "ABC"
            return Response(body=f"""<body onload="firstrun()"><form method=post action="{url.query['successUrl']}">
                <input type=hidden name=IdUtente value=SEGRETO><input type=hidden name=IdSocieta value=SEGRETO></form>
                <script>function firstrun() {{ document.forms[0].submit(); }}</script></body>""")
        return self._rid(url, data)

    def _login(self, data):
        self.logins += 1
        assert set(data) == {"username", "password"}
        if self.mode == "codice":
            return Response(body="<form action=/x method=post><input name=passcode type=text></form>Inserisci il codice")
        if self.mode == "altro_sito":
            return Response(302, location="https://example.com/?x=SEGRETO")
        if data["password"] != "giusta":
            return Response(302, location=f"{AUTH}/oam/server/obrareq.cgi?p_error_code=1")
        self.signed = True
        return Response(302, location="https://areaclienti.gse.it/")

    def _page(self, action, body, **state):
        key = f"VS{len(self.states)}"
        self.states[key] = state
        return Response(body=f"""<form method=post action="./{action}"><input type=hidden name=__VIEWSTATE value="{key}">
            <a href="javascript:__doPostBack('ctl00$MainMenu','GestStoGenFatt')">Gestione</a>{body}
            <input type=submit name="ctl00$mainCopy$btnElimina" value=X></form>""")

    def _file(self, state, pressed):
        """Answer the button of a row as the portal does: with a file."""
        row, kind = int(pressed.split("$ctl")[-1][:2]) - 2, pressed.rpartition("$")[2]
        rows = invoices() if state["page"] == "GestStoGenFatt" else months(state["year"])
        cells = rows[(state["n"] - 1) * 10 + row]
        assert pressed in "".join(cells), "a button of another page"
        self.files.append((kind, cells[4 if kind != "btnDownloadDettaglio" else 1]))
        if self.mode == "senza_file":
            return Response(body="<html>Errore</html>", headers={"Content-Type": "text/html"})
        if kind == "btnDPdf":
            return Response(body=b"%PDF-1.4 " + cells[4].encode(), headers={
                "Content-Type": "application/pdf", "Content-Disposition": "attachment; filename=Fattura.pdf"})
        name = "Imponibile.csv"
        if kind == "btnDownloadDettaglio":
            name = f"Dettaglio_Benestare_RID_{cells[2]}00{int(cells[1]):02d}{'P' if cells[10] == 'CESSIONE' else 'A'}_29-DIC-26.csv"
        return Response(body='"Codice";"Valore"\r\n"1";2\r\n'.encode("utf-8-sig"), headers={
            "Content-Type": "text/csv", "Content-Disposition": f'attachment; filename="{name}"'})

    def _rid(self, url, data):
        if data is None:
            return Response(body="<title>GSE RID - Errore applicazione</title>Accesso non autorizzato")
        if "IdSocieta" in data:
            return self._page("frmhome.aspx", "")
        assert "ctl00$mainCopy$btnElimina" not in data
        assert list(data)[:2] == ["__EVENTTARGET", "__EVENTARGUMENT"], "the real portal hangs on any other order"
        old = self.states[data["__VIEWSTATE"]]
        target, argument = data.get("__EVENTTARGET", ""), data.get("__EVENTARGUMENT", "")
        if pressed := next((name[:-2] for name in data if name.endswith(".x")), None):
            return self._file(old, pressed)
        self.commands.append(argument or "Ricerca")
        if self.mode == "scaduta":
            return Response(body="<title>Errore applicazione</title><form></form>")
        if target == "ctl00$MainMenu":
            state = {"page": argument}
        elif argument.startswith("Page$"):
            state = {**old, "n": int(argument[5:])}
        else:
            state = {**old, "n": 1, "year": data.get("ctl00$mainCopy$txtMeseAnnoInizio", "")[3:]}
        table = ""
        if state["page"] == "GestStoGenFatt":
            if "n" in state:
                head = ["Esito" if h == "Stato" else h for h in HEAD1] if self.mode == "colonne" else HEAD1
                table = grid("gwlElencoFatture", head, invoices(), state["n"])
            return self._page("frmStoricoGenFatture.aspx", table, **state)
        if "n" in state:
            table = grid("gwlBenestareRid", HEAD2, months(state["year"]), state["n"])
        return self._page("frmBenestareRID.aspx", table, **state)

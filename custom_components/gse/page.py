"""Minimal reader for the portal pages: forms, tables and nothing else. Standard library only."""

from dataclasses import dataclass, field
from html.parser import HTMLParser

NOT_SENT = {"submit", "button", "image", "reset", "file"}


@dataclass
class Form:
    """A form and what a browser would send without pressing any button."""

    action: str
    fields: dict[str, str] = field(default_factory=dict)
    types: dict[str, str] = field(default_factory=dict)


@dataclass
class Table:
    """A table, its own rows only: nested tables keep theirs. buttons holds the image buttons of each row."""

    id: str
    rows: list[list[str]] = field(default_factory=list)
    buttons: list[list[str]] = field(default_factory=list)
    header: int | None = None


class Page(HTMLParser):
    """Parse a page once and keep its forms, tables and visible text."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.html = html
        self.forms: list[Form] = []
        self.tables: list[Table] = []
        self.text = ""
        self._form: Form | None = None
        self._open: list[Table] = []
        self._cells: list[list[str] | None] = []
        self._skip = False
        self._select: str | None = None
        self._visible: list[str] = []
        self.feed(html)
        self.close()
        self.text = " ".join("".join(self._visible).split())

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {key: value or "" for key, value in attrs}
        if tag in ("script", "style"):
            self._skip = True
        elif tag == "form":
            self._form = Form(a.get("action", ""))
            self.forms.append(self._form)
        elif tag == "input" and self._form and a.get("name"):
            kind = a.get("type", "text").lower()
            if kind == "image" and "disabled" not in a and self._open and self._open[-1].rows:
                self._open[-1].buttons[-1].append(a["name"])
            self._form.types[a["name"]] = kind
            if kind not in NOT_SENT and "disabled" not in a and (kind not in ("checkbox", "radio") or "checked" in a):
                self._form.fields[a["name"]] = a.get("value", "on" if kind in ("checkbox", "radio") else "")
        elif tag == "select" and self._form and a.get("name") and "disabled" not in a:
            self._select = a["name"]
            self._form.types[a["name"]] = "select"
        elif tag == "option" and self._form and self._select:
            if self._select not in self._form.fields or "selected" in a:
                self._form.fields[self._select] = a.get("value", "")
        elif tag == "table":
            table = Table(a.get("id", ""))
            self.tables.append(table)
            self._open.append(table)
            self._cells.append(None)
        elif tag == "tr" and self._open:
            self._open[-1].rows.append([])
            self._open[-1].buttons.append([])
            self._cells[-1] = None
        elif tag in ("td", "th") and self._open and self._open[-1].rows:
            table = self._open[-1]
            if tag == "th" and table.header is None:
                table.header = len(table.rows) - 1
            table.rows[-1].append("")
            self._cells[-1] = []
        elif tag == "br":
            self.handle_data(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skip = False
        elif tag == "form":
            self._form = None
        elif tag == "select":
            self._select = None
        elif tag in ("td", "th") and self._open and self._cells[-1] is not None:
            self._open[-1].rows[-1][-1] = " ".join("".join(self._cells[-1]).split())
            self._cells[-1] = None
        elif tag == "table" and self._open:
            self._open.pop()
            self._cells.pop()
        if tag in ("td", "th", "tr", "p", "div", "li", "form"):
            self._visible.append(" ")

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        self._visible.append(data)
        for cell in self._cells:
            if cell is not None:
                cell.append(data)

    def table(self, suffix: str) -> Table | None:
        """Return the table whose id ends with suffix."""
        return next((table for table in self.tables if table.id.endswith(suffix)), None)

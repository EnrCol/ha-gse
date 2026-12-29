// GSE history: payments, costs with their PDF, and energy sold. The data comes from the gse/history command.
const MESI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];
const euro = (v, d = 2) => new Intl.NumberFormat("it-IT", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: "always" }).format(v);
const giorno = d => d ? d.slice(8, 10) + "/" + d.slice(5, 7) + "/" + d.slice(0, 4) : "—";
const CSS = `
:host{display:block;--gse-ora:#257de0;--gse-prima:#a8a8a8}
:host([scuro]){--gse-ora:#338ced;--gse-prima:#666}
.c{padding:0 16px 16px;color:var(--primary-text-color)}
.s{color:var(--secondary-text-color);font-size:.88em}
.tabs,.yr{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px}
.yr{gap:6px}.yr button{padding:7px 10px}
.tabs button,.yr button{background:transparent;color:var(--primary-text-color);border:1px solid var(--divider-color)}
button{font:inherit;cursor:pointer;min-height:38px;padding:7px 14px;border-radius:8px;border:0;background:var(--primary-color);color:var(--text-primary-color,#fff)}
.tabs button[aria-pressed=true],.yr button[aria-pressed=true]{border-color:var(--primary-color);background:color-mix(in srgb,var(--primary-color) 18%,transparent)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(100px,1fr));gap:12px;margin:0 0 14px}
.tiles b{display:block;font-size:1.25em;font-weight:600;line-height:1.3}
details{border-top:1px solid var(--divider-color);padding:10px 0}
summary{cursor:pointer;line-height:1.6}
summary b{font-weight:600}
.errore{color:var(--error-color)}.nota{min-height:0}.nota:empty{display:none}
button:disabled{opacity:.6;cursor:wait}
.r{display:flex;gap:4px 12px;justify-content:space-between;align-items:center;flex-wrap:wrap;border-top:1px solid var(--divider-color);padding:10px 0;line-height:1.5}
.r>div:first-child{flex:1;min-width:190px}
.a{font-variant-numeric:tabular-nums;font-weight:600;white-space:nowrap}
.p{display:flex;gap:8px;flex-basis:100%}
.k{display:flex;gap:16px;margin:4px 0 0}
.k i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--secondary-text-color);font-size:11px}
.tip{min-height:1.5em;margin:6px 0 0}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{padding:6px 4px;border-top:1px solid var(--divider-color);text-align:right;font-weight:400}
td:first-child,th:first-child{text-align:left}th{color:var(--secondary-text-color);font-size:.88em}`;

class GseHistoryCard extends HTMLElement {
  setConfig(config) {
    if (config.view !== undefined && !["payments", "energy"].includes(config.view)) throw new Error("GSE: view può essere payments o energy");
    this.c = config;
    this.vista = config.view === "energy" ? "energia" : "pagamenti";
    this.unita = "kwh";
    this.aperti = null;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    if (this.d) this.render();
  }
  set hass(hass) {
    this._hass = hass;
    this.toggleAttribute("scuro", !!hass.themes?.darkMode);
    // The import time changes at every reading: only then the history is asked again.
    this.sensore = this.sensore && hass.states[this.sensore] ? this.sensore :
      Object.values(hass.entities || {}).find(e => e.platform === "gse" && e.translation_key === "last_import")?.entity_id;
    const s = hass.states[this.sensore], firma = s ? JSON.stringify([s.state, s.attributes.documenti]) : "";
    if (firma !== this.firma) { this.firma = firma; void this.carica(); }
  }
  async carica() {
    try {
      this.d = await this._hass.callWS({ type: "gse/history" });
      this.errore = "";
    } catch (e) {
      this.errore = e?.code === "not_loaded" ? "L'integrazione GSE non è attiva." : "Storico GSE non disponibile.";
    }
    if (this.d) {
      this.anni = [...new Set(this.d.mesi.map(m => m.mese.slice(0, 4)))].sort().reverse();
      if (!this.anni.includes(this.anno)) this.anno = this.anni[0];
    }
    this.render();
  }
  connectedCallback() {
    this.larga = new ResizeObserver(() => {
      if (this.vista === "energia" && this.d && Math.abs(this.clientWidth - this.disegnata) > 20) this.render();
    });
    this.larga.observe(this);
  }
  disconnectedCallback() { this.larga?.disconnect(); }
  getCardSize() { return 8; }
  getGridOptions() { return { columns: "full", rows: "auto" }; }
  sezione(chiave, aperta) {
    const d = this.e("details");
    d.open = this.aperti ? this.aperti.has(chiave) : aperta;
    d.dataset.k = chiave;
    return d;
  }
  e(tag, cls, text, ...kids) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    if (text != null) x.textContent = text;
    x.append(...kids);
    return x;
  }
  bottone(testo, premuto, fn) {
    const b = this.e("button", "", testo);
    b.type = "button";
    if (premuto !== null) b.setAttribute("aria-pressed", premuto);
    b.onclick = fn;
    return b;
  }
  render() {
    if (!this.c) return;
    const prima = this.shadowRoot.querySelectorAll("details[data-k]");
    if (prima.length) {
      this.aperti ??= new Set();
      prima.forEach(x => this.aperti[x.open ? "add" : "delete"](x.dataset.k));
    }
    const card = this.e("ha-card");
    card.setAttribute("header", this.c.title || "Storico Ritiro Dedicato");
    const box = this.e("div", "c");
    const tabs = this.e("div", "tabs");
    for (const [k, t] of [["pagamenti", "Pagamenti e fatture"], ["energia", "Energia venduta"]])
      tabs.append(this.bottone(t, this.vista === k, () => { this.vista = k; this.render(); }));
    this._message = this.e("div", "s nota", this.errore || "");
    this._message.setAttribute("role", "status");
    this._message.classList.toggle("errore", !!this.errore);
    if (!this.d?.fatture.length) box.append(this._message, this.errore ? "" : this.e("div", "", "Nessun dato: importa lo storico dal portale GSE."));
    else box.append(tabs, this._message, ...(this.vista === "pagamenti" ? this.pagamenti() : this.energia()));
    card.append(box);
    this.shadowRoot.replaceChildren(this.e("style", "", CSS), card);
  }
  pagamenti() {
    const { oggi, fatture, mesi } = this.d, out = [];
    const attesi = fatture.filter(f => f.tipo === "incasso" && (!f.pagamento || f.pagamento > oggi));
    if (attesi.length) {
      const d = this.sezione("arrivo", true);
      d.append(this.e("summary", "", "", this.e("b", "", "In arrivo · " + euro(attesi.reduce((s, f) => s + f.importo, 0)) + " €")));
      attesi.forEach(f => d.append(this.riga(f, mesi)));
      out.push(d);
    }
    const pagate = fatture.filter(f => f.pagamento && f.pagamento <= oggi);
    [...new Set(pagate.map(f => f.pagamento.slice(0, 4)))].sort().reverse().forEach((anno, i) => {
      const righe = pagate.filter(f => f.pagamento.startsWith(anno));
      const somma = t => righe.filter(f => f.tipo === t).reduce((s, f) => s + f.importo, 0);
      const d = this.sezione(anno, i === 0);
      d.append(this.e("summary", "", "", this.e("b", "", anno + " · netto " + euro(somma("incasso") - somma("costo")) + " €"),
        this.e("div", "s", "Incassati " + euro(somma("incasso")) + " € · Costi GSE " + euro(somma("costo")) + " €")));
      righe.forEach(f => d.append(this.riga(f, mesi)));
      out.push(d);
    });
    return out;
  }
  // Months paid by a row. A payment still below the threshold has no number, its months a provisional one.
  mesiDi(f, mesi) {
    if (f.numero) return mesi.filter(x => x.numero === f.numero);
    const noti = new Set(this.d.fatture.map(x => x.numero)), liberi = mesi.filter(x => !x.numero || !noti.has(x.numero));
    const pari = l => Math.abs(l.reduce((s, x) => s + x.importo, 0) - f.importo) < 0.02;
    return pari(liberi) ? liberi : liberi.filter(x => pari([x])).slice(0, 1);
  }
  riga(f, mesi) {
    const r = this.e("div", "r"), testo = this.e("div"), costo = f.tipo === "costo";
    const m = costo ? [] : this.mesiDi(f, mesi);
    const kwh = m.reduce((s, x) => s + x.kwh, 0), nome = x => MESI[+x.mese.slice(5) - 1] + " " + x.mese.slice(0, 4);
    testo.append(this.e("div", "", costo ? "Fattura GSE n. " + f.numero : m.length ? "Energia di " + (m.length > 1 ? (m[0].mese.slice(0, 4) === m.at(-1).mese.slice(0, 4) ? nome(m[0]).slice(0, 3) : nome(m[0])) + " – " + nome(m.at(-1)) : nome(m[0])) : "Corrispettivo"));
    const quando = !f.pagamento ? (f.stato || "In attesa") + ", pagamento non ancora fissato" : f.pagamento > this.d.oggi ? "Accredito previsto il " + giorno(f.pagamento)
      : (costo ? "Incassata dal GSE il " : "Pagato il ") + giorno(f.pagamento);
    testo.append(this.e("div", "s", quando + (kwh > 0 ? " · " + euro(kwh, 0) + "\u00a0kWh · " + euro(m.reduce((s, x) => s + x.importo, 0) / kwh, 3) + "\u00a0€/kWh" : "")));
    r.append(testo, this.e("div", "a", (costo ? "−" : "+") + euro(f.importo) + " €"));
    if (f.pdf) {
      const apri = this.bottone("Apri PDF", null, () => this._openPdf(f, apri, false));
      const salva = this.bottone("Scarica PDF", null, () => this._openPdf(f, salva, true));
      r.append(this.e("div", "p", null, apri, salva));
    } else if (costo) r.append(this.e("div", "p s", this.d.archivio ? "PDF non ancora archiviato" : "Archivio dei PDF non raggiungibile"));
    return r;
  }
  energia() {
    if (!this.anni.length) return [this.e("div", "", "Nessun mese di energia venduta.")];
    this.disegnata = this.clientWidth;
    const y = this.anno, prima = String(y - 1), u = this.unita;
    const val = (a, n) => di(a).find(m => m.mese.endsWith("-" + String(n).padStart(2, "0")));
    const tutti = Object.values(this.d.mesi.reduce((o, m) => {
      const x = o[m.mese] ??= { mese: m.mese, kwh: 0, importo: 0 };
      x.kwh += m.kwh; x.importo += m.importo;
      return o;
    }, {}));
    const di = a => tutti.filter(m => m.mese.startsWith(a)), tot = (a, k) => di(a).reduce((s, m) => s + m[k], 0);
    const anni = this.e("div", "yr");
    [...this.anni].reverse().forEach(a => anni.append(this.bottone(a, a === y, () => { this.anno = a; this.render(); })));
    const tiles = this.e("div", "tiles");
    for (const [t, v] of [["Energia venduta", euro(tot(y, "kwh"), 0) + " kWh"], ["Valore", euro(tot(y, "importo")) + " €"], ["Prezzo medio", (tot(y, "kwh") ? euro(tot(y, "importo") / tot(y, "kwh"), 3) : "—") + " €/kWh"]])
      tiles.append(this.e("div", "", null, this.e("span", "s", t), this.e("b", "", v)));
    const scelta = this.e("div", "tabs");
    for (const [k, t] of [["kwh", "kWh"], ["importo", "€"]]) scelta.append(this.bottone(t, u === k, () => { this.unita = k; this.render(); }));
    // Colonne: anno scelto in evidenza, anno prima in grigio.
    const W = Math.max(300, Math.min(860, (this.clientWidth || 500) - 32)), H = 200, L = 42, B = 22, passo = (W - L) / 12;
    const alto = Math.max(1, ...tutti.map(m => m[u])), step = u === "kwh" ? 400 : 50, max = Math.ceil(alto / step) * step;
    const yy = v => H - B - v / max * (H - B - 10), ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg"); svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Valori mensili " + y + " e " + prima);
    const s = (n, a, t) => { const x = document.createElementNS(ns, n); for (const k in a) x.setAttribute(k, a[k]); if (t != null) x.textContent = t; svg.append(x); return x; };
    for (let v = 0; v <= max; v += step) {
      s("line", { x1: L, x2: W, y1: yy(v), y2: yy(v), stroke: "var(--divider-color)" });
      s("text", { x: L - 8, y: yy(v) + 4, "text-anchor": "end" }, euro(v, 0));
    }
    const tip = this.e("div", "tip s"), w = Math.min(16, (passo - 8) / 2), base = "Tocca un mese per i valori.";
    tip.textContent = base;
    const col = (x, v, fill) => { if (!(v > 0)) return; const h = yy(0) - yy(v), r = Math.min(4, h, w / 2), t = yy(v);
      s("path", { d: `M${x} ${yy(0)}V${t + r}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}V${yy(0)}z`, fill }); };
    MESI.forEach((nome, i) => {
      const cx = L + passo * (i + .5), a = val(y, i + 1), b = val(prima, i + 1);
      col(cx - w - 1, b?.[u], "var(--gse-prima)"); col(cx + 1, a?.[u], "var(--gse-ora)");
      s("text", { x: cx, y: H - 5, "text-anchor": "middle" }, passo < 30 ? nome[0].toUpperCase() : nome);
      const z = s("rect", { x: cx - passo / 2, y: 0, width: passo, height: H, fill: "transparent" });
      const f = (m, an) => an + ": " + (m ? euro(m.kwh, 0) + " kWh, " + euro(m.importo) + " €" : "nessun dato");
      z.onpointerenter = z.onclick = () => { tip.textContent = nome + " " + f(a, y) + " · " + f(b, prima); };
      z.onpointerleave = () => { tip.textContent = base; };
    });
    const leg = this.e("div", "k s"), voce = (c, t) => { const i = this.e("i"); i.style.background = c; const x = this.e("span", "", null, i); x.append(t); return x; };
    if (di(prima).length) leg.append(voce("var(--gse-prima)", prima));
    leg.append(voce("var(--gse-ora)", y));
    const tab = this.sezione("tabella", false), t = this.e("table"), tr = (tag, c) => this.e("tr", "", null, ...c.map(x => this.e(tag, "", x)));
    t.append(tr("th", ["Mese", "kWh", "€", "€/kWh"]), ...di(y).slice().reverse().map(m => tr("td", [MESI[+m.mese.slice(5) - 1], euro(m.kwh, 0), euro(m.importo), m.kwh ? euro(m.importo / m.kwh, 3) : "—"])));
    tab.append(this.e("summary", "", "Tabella " + y), t);
    return [anni, tiles, scelta, svg, leg, tip, tab];
  }
  // PDF: same viewer and download of the other utility cards.
  async _openPdf(f, button, download) {
    const label = button.textContent, name = f.emissione + "-fattura-gse-" + f.numero + ".pdf";
    const path = "/api/gse/invoice/" + encodeURIComponent(f.numero);
    button.disabled = true;
    button.textContent = download ? "Download..." : "Caricamento...";
    this._message.textContent = "";
    this._message.classList.remove("errore");
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 60000);
    let detail = "";
    try {
      if (download) {
        await this._downloadSigned(path, name);
        this._message.textContent = "Richiesta di download inviata.";
        return;
      }
      const response = await this._hass.fetchWithAuth(path, { cache: "no-store", signal: controller.signal });
      if (!response.ok) {
        detail = (await response.json().catch(() => ({}))).message || "";
        throw new Error("HTTP " + response.status);
      }
      const pdf = await response.blob();
      if (await pdf.slice(0, 5).text() !== "%PDF-") throw new Error("Contenuto PDF non valido");
      await this._viewPdfWithPdfJs(pdf, f.numero, name);
    } catch (error) {
      this._message.textContent = detail || this._pdfError(error, controller.signal.aborted);
      this._message.classList.add("errore");
    } finally {
      clearTimeout(timeout);
      button.disabled = false;
      button.textContent = label;
    }
  }

  async _downloadSigned(path, filename) {
    // HA signs this exact same-origin path using the current user's session.
    // Never log, persist or share the temporary signature.
    let timer;
    let result;
    try {
      result = await Promise.race([
        this._hass.callWS({type: "auth/sign_path", path: path + "?download=1", expires: 120}),
        new Promise((_, reject) => {
          timer = setTimeout(() => reject(new Error("Timeout firma URL")), 15000);
        })
      ]);
    } finally { clearTimeout(timer); }
    if (!result || typeof result.path !== "string" || !result.path.startsWith("/")) {
      throw new Error("URL firmato non valido");
    }
    const url = new URL(result.path, window.location.origin);
    if (url.origin !== window.location.origin || url.pathname !== path ||
        url.searchParams.get("download") !== "1" || !url.searchParams.get("authSig")) {
      throw new Error("URL firmato non valido");
    }
    const anchor = document.createElement("a");
    anchor.href = url.pathname + url.search;
    anchor.download = filename;
    anchor.rel = "noreferrer";
    anchor.referrerPolicy = "no-referrer";
    anchor.style.display = "none";
    this.shadowRoot.appendChild(anchor);
    try { anchor.click(); } finally { anchor.remove(); }
  }

  _pdfError(error, timedOut) {
    if (timedOut) return "Timeout durante il recupero del PDF. Controlla la connessione.";
    const message = String(error && error.message || "");
    const match = /^HTTP ([0-9]{3})$/.exec(message);
    if (match) {
      const status = match[1];
      const details = {"401": "Sessione HA non valida", "403": "Accesso negato",
        "404": "PDF non trovato", "409": "Sessione fornitore da rinnovare",
        "429": "Troppe richieste", "503": "Servizio non disponibile"};
      return "PDF: HTTP " + status + (details[status] ? " – " + details[status] : "");
    }
    if (message === "Risposta non PDF" || message === "Contenuto PDF non valido") {
      return message + ". Verifica anche eventuali redirect del proxy.";
    }
    return "PDF non riuscito. Controlla la connessione e riprova.";
  }

  async _loadPdfJs() {
    // pdf.js 4.10.38 (Apache-2.0) is bundled with the integration and served by
    // Home Assistant itself: no CDN, works offline, no third-party code in HA's origin.
    if (!GseHistoryCard._pdfJsPromise) {
      GseHistoryCard._pdfJsPromise = import(
        "/gse_static_pdfjs/pdf.min.mjs?v=4.10.38"
      ).then((pdfjs) => {
        pdfjs.GlobalWorkerOptions.workerSrc =
          "/gse_static_pdfjs/pdf.worker.min.mjs?v=4.10.38";
        return pdfjs;
      }).catch((error) => {
        GseHistoryCard._pdfJsPromise = null;
        throw error;
      });
    }
    return GseHistoryCard._pdfJsPromise;
  }

  async _viewPdfWithPdfJs(pdfBlob, invoiceNumber, fileName) {
    // Native dialog stays in the same Android WebView; no external browser,
    // no blob: navigation and no publicly accessible file URL.
    if (this._pdfViewerDialog && this._pdfViewerDialog.open) {
      this._pdfViewerDialog.close();
    }
    const host = document.createElement("div");
    const root = host.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = [
      "dialog{box-sizing:border-box;width:min(96vw,950px);height:min(94dvh,1050px);",
      "max-width:96vw;max-height:94vh;padding:0;border:1px solid var(--divider-color);",
      "border-radius:12px;background:var(--card-background-color,#fff);",
      "color:var(--primary-text-color,#222);box-shadow:0 12px 42px #0005}",
      "dialog::backdrop{background:#0009}",
      ".panel{height:100%;display:flex;flex-direction:column;min-height:0}",
      ".top{display:flex;align-items:center;justify-content:space-between;",
      "gap:12px;padding:11px 14px;border-bottom:1px solid var(--divider-color)}",
      ".heading{font-weight:600;font-size:1em;overflow-wrap:anywhere}",
      ".controls{display:flex;align-items:center;justify-content:center;gap:8px;",
      "padding:9px;border-bottom:1px solid var(--divider-color);flex-wrap:wrap}",
      "button{border:1px solid var(--divider-color);border-radius:8px;",
      "background:var(--secondary-background-color,#f5f5f5);",
      "color:var(--primary-text-color,#222);font:inherit;min-width:38px;",
      "min-height:40px;padding:6px 12px;cursor:pointer}",
      "button:disabled{opacity:.45;cursor:wait}",
      ".scroll{flex:1;min-height:0;overflow:auto;background:#7773;text-align:center;",
      "padding:10px;box-sizing:border-box}",
      "canvas{display:block;margin:0 auto;max-width:none;background:white;box-shadow:0 2px 8px #0003}",
      ".status{padding:7px 12px;font-size:.85em;color:var(--secondary-text-color)}",
      "@media(max-width:480px){.top{padding:7px 10px}.controls{gap:5px;padding:6px}",
      "button{padding:5px 9px;min-width:35px}.scroll{padding:4px}}"
    ].join("");
    const dialog = document.createElement("dialog");
    const panel = document.createElement("div");
    panel.className = "panel";
    const top = document.createElement("div");
    top.className = "top";
    const heading = document.createElement("div");
    heading.className = "heading";
    heading.textContent = fileName ? String(fileName).replace(/\.pdf$/i, "") : "Fattura GSE " + invoiceNumber;
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Chiudi";
    close.addEventListener("click", () => dialog.close());
    top.append(heading, close);

    const controls = document.createElement("div");
    controls.className = "controls";
    const makeButton = (text, handler) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = text;
      button.addEventListener("click", handler);
      return button;
    };
    const prev = makeButton("‹", () => { if (pageNumber > 1 && !busy) { pageNumber--; void render(); } });
    const indicator = document.createElement("span");
    indicator.textContent = "—";
    const next = makeButton("›", () => {
      if (pdfDocument && pageNumber < pdfDocument.numPages && !busy) {
        pageNumber++;
        void render();
      }
    });
    const minus = makeButton("−", () => {
      if (!busy && zoom > 0.6) { zoom = Math.max(0.6, zoom - 0.2); void render(); }
    });
    const plus = makeButton("+", () => {
      if (!busy && zoom < 2.4) { zoom = Math.min(2.4, zoom + 0.2); void render(); }
    });
    controls.append(prev, indicator, next, minus, plus);

    const scroll = document.createElement("div");
    scroll.className = "scroll";
    const canvas = document.createElement("canvas");
    scroll.appendChild(canvas);
    const status = document.createElement("div");
    status.className = "status";
    status.setAttribute("role", "status");
    status.textContent = "Caricamento visualizzatore PDF…";
    panel.append(top, controls, scroll, status);
    dialog.appendChild(panel);
    root.append(style, dialog);
    document.body.appendChild(host);
    this._pdfViewerDialog = dialog;

    let pdfDocument = null;
    let loadingTask = null;
    let pageNumber = 1;
    let zoom = 1;
    let busy = false;
    let closed = false;
    let renderTask = null;

    const render = async () => {
      if (closed || busy || !pdfDocument) return;
      busy = true;
      prev.disabled = next.disabled = minus.disabled = plus.disabled = true;
      status.textContent = "Rendering pagina…";
      try {
        const page = await pdfDocument.getPage(pageNumber);
        if (closed) return;
        const base = page.getViewport({ scale: 1 });
        const fit = Math.min(1.8, Math.max(0.4, (scroll.clientWidth - 18) / base.width));
        const viewport = page.getViewport({ scale: fit * zoom });
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = Math.ceil(viewport.width * ratio);
        canvas.height = Math.ceil(viewport.height * ratio);
        canvas.style.width = viewport.width + "px";
        canvas.style.height = viewport.height + "px";
        const context = canvas.getContext("2d", { alpha: false });
        if (!context) throw new Error("Canvas non disponibile");
        renderTask = page.render({
          canvasContext: context,
          viewport,
          transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0]
        });
        await renderTask.promise;
        if (!closed) {
          indicator.textContent = pageNumber + " / " + pdfDocument.numPages;
          status.textContent = "Zoom " + Math.round(zoom * 100) + "%";
          scroll.scrollTop = 0;
        }
      } catch (error) {
        if (!closed) status.textContent = "Errore di rendering. Usa Scarica PDF.";
      } finally {
        busy = false;
        if (!closed) {
          prev.disabled = pageNumber <= 1;
          next.disabled = !pdfDocument || pageNumber >= pdfDocument.numPages;
          minus.disabled = zoom <= 0.6;
          plus.disabled = zoom >= 2.4;
        }
      }
    };

    dialog.addEventListener("close", () => {
      closed = true;
      if (renderTask) renderTask.cancel();
      if (loadingTask) void loadingTask.destroy();
      host.remove();
      if (this._pdfViewerDialog === dialog) this._pdfViewerDialog = null;
    }, { once: true });
    dialog.showModal();

    try {
      const pdfjs = await this._loadPdfJs();
      if (closed) return;
      status.textContent = "Caricamento fattura…";
      loadingTask = pdfjs.getDocument({
        data: new Uint8Array(await pdfBlob.arrayBuffer()),
        isEvalSupported: false,      // never compile code from document content
        enableXfa: false,
        disableAutoFetch: true
      });
      pdfDocument = await loadingTask.promise;
      if (closed) return;
      await render();
    } catch (_error) {
      if (!closed) {
        status.textContent =
          "Visualizzatore non disponibile o documento non leggibile. Chiudi e usa Scarica PDF.";
        status.style.color = "var(--error-color,#c33)";
      }
    }
  }
}
// Same registration in every utility card. Up to HA 2026.10 the frontend swaps the element registry at
// start-up (scoped registry polyfill): define the card after the swap, or it is "not found" until a reload.
((type, cardClass, name, description) => {
  const define = () => {
    if (!customElements.get(type)) customElements.define(type, cardClass);
  };
  if (window.CustomElementRegistryPolyfill || customElements.get("home-assistant")) define();
  else customElements.whenDefined("home-assistant").then(define);
  window.customCards = window.customCards || [];
  if (!window.customCards.some((card) => card.type === type)) {
    window.customCards.push({ type, name, description, preview: false });
  }
})("gse-history-card", GseHistoryCard, "Storico GSE",
  "Pagamenti, fatture ed energia venduta del Ritiro Dedicato.");

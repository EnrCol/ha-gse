// Import page: gives the bookmark, then shows what the bookmark read and imports it only on confirmation.
const euro = n => n.toLocaleString('it-IT', { style: 'currency', currency: 'EUR' });
const day = s => (s ? s.split('-').reverse().join('/') : '');
const decode = hash => {
  try {
    const raw = atob(hash.replace(/-/g, '+').replace(/_/g, '/'));
    const data = JSON.parse(new TextDecoder().decode(Uint8Array.from(raw, c => c.charCodeAt(0))));
    return Array.isArray(data.fatture) && Array.isArray(data.mesi) ? data : null;
  } catch (e) { return null; }
};

class GseImportPanel extends HTMLElement {
  set hass(value) {
    this._hass = value;
    const bar = this.shadowRoot && this.shadowRoot.querySelector('ha-menu-button');
    if (bar) bar.hass = value;
  }
  set narrow(value) {
    this._narrow = value;
    const bar = this.shadowRoot && this.shadowRoot.querySelector('ha-menu-button');
    if (bar) bar.narrow = value;
  }
  set panel(value) { this._panel = value; if (this.isConnected) this._start(); }
  connectedCallback() {
    this._listen = () => this._read();
    window.addEventListener('hashchange', this._listen);
    if (this._panel) this._start();
  }
  disconnectedCallback() { window.removeEventListener('hashchange', this._listen); }

  _start() {
    if (this._started) return;
    this._started = true;
    this.attachShadow({ mode: 'open' }).innerHTML = `
      <style>
        :host{display:block;min-height:100%;background:var(--primary-background-color);color:var(--primary-text-color);font-family:var(--paper-font-body1_-_font-family,system-ui)}
        header{display:flex;align-items:center;height:56px;padding:0 12px;background:var(--app-header-background-color);color:var(--app-header-text-color,#fff);font-size:20px}
        main{max-width:640px;margin:16px auto;padding:0 16px;font-size:16px;line-height:1.5}
        section{background:var(--card-background-color);border-radius:12px;border:1px solid var(--divider-color);padding:16px 20px;margin-bottom:16px}
        h2{font-size:18px;margin:0 0 8px}li{margin:10px 0}ol{padding-left:22px;margin:8px 0}
        #bookmark{display:inline-block;padding:8px 16px;border:2px dashed var(--primary-color);border-radius:8px;color:var(--primary-color);font-weight:600;text-decoration:none;cursor:grab}
        button{font:inherit;padding:10px 18px;border-radius:8px;border:1px solid var(--primary-color);background:transparent;color:var(--primary-color);cursor:pointer;margin:8px 8px 0 0}
        button.main{background:var(--primary-color);color:var(--text-primary-color,#fff)}button:disabled{opacity:.5}
        a{color:var(--primary-color)}[hidden]{display:none!important}.error{color:var(--error-color)}
      </style>
      <header><ha-menu-button></ha-menu-button><span>GSE</span></header>
      <main>
        <section id="import" hidden><h2>Dati letti dal GSE</h2><div id="summary"></div>
          <button class="main" id="ok">Importa</button><button id="no">Annulla</button></section>
        <section id="result" hidden role="status"></section>
        <section><h2>Come si importa</h2><ol>
          <li>Solo la prima volta: trascina <a id="bookmark">GSE → HA</a> nella barra dei preferiti.<br>
            <button id="copy">Copia il codice del preferito</button></li>
          <li>Entra nell'<a href="https://areaclienti.gse.it/" target="_blank" rel="noreferrer">Area Clienti GSE</a>, apri <b>Servizi</b>, poi <b>Ritiro Dedicato</b> con <b>Accedi al portale</b>.</li>
          <li>Sul portale Ritiro Dedicato premi il preferito e aspetta: si riapre questa pagina.</li>
          <li>Controlla il riepilogo e premi <b>Importa</b>.</li></ol>
          <div>Puoi ripetere quando vuoi: i dati già presenti non si duplicano.</div></section>
      </main>`;
    const $ = this._$ = id => this.shadowRoot.getElementById(id);
    const bar = this.shadowRoot.querySelector('ha-menu-button');
    bar.hass = this._hass;
    bar.narrow = this._narrow;
    $('ok').onclick = () => this._import();
    $('no').onclick = () => { this._data = null; $('import').hidden = true; };
    this._bookmark();
    this._read();
  }

  async _bookmark() {
    const { bookmarklet, path } = this._panel.config;
    const source = await (await fetch(bookmarklet)).text();
    const code = 'javascript:' + encodeURIComponent(source.replace('/*__HA__*/ null', () => JSON.stringify(location.origin + path)));
    this._$('bookmark').href = code;
    this._$('bookmark').onclick = e => { e.preventDefault(); this._say('Trascina il preferito nella barra del browser: qui non va premuto.'); };
    this._$('copy').onclick = async () => {
      try { await navigator.clipboard.writeText(code); this._say('Codice copiato: usalo come indirizzo di un nuovo preferito.'); }
      catch (e) { window.prompt('Copia il codice del preferito:', code); }
    };
  }

  _say(text, error = false) {
    const box = this._$('result');
    box.textContent = text;
    box.className = error ? 'error' : '';
    box.hidden = false;
  }

  _read() {
    const hash = location.hash.slice(1);
    if (!hash || !this._started) return;
    history.replaceState(history.state, '', location.pathname);
    this._data = decode(hash);
    if (!this._data) { this._say('I dati ricevuti non sono leggibili: ripeti la lettura dal portale GSE.', true); return; }
    const { fatture, mesi } = this._data;
    const years = fatture.map(r => String(r[0])).sort();
    const key = r => String(r[5]).split('/').reverse().join('');
    const paid = fatture.filter(r => /^corrispettivi/i.test(r[1]) && r[5]).sort((a, b) => key(b).localeCompare(key(a)))[0];
    const lines = [`${fatture.length} fatture e pagamenti, dal ${years[0]} al ${years[years.length - 1]}`,
      `${mesi.length} righe di corrispettivi mensili`];
    if (paid) lines.push(`Pagamento più recente: ${paid[6]} € con data ${paid[5]}`);
    this._$('summary').replaceChildren(...lines.map(t => { const d = document.createElement('div'); d.textContent = t; return d; }));
    this._$('result').hidden = true;
    this._$('import').hidden = false;
  }

  async _import() {
    const ok = this._$('ok');
    ok.disabled = true;
    try {
      const r = await this._hass.callWS({ type: 'gse/import', data: this._data });
      this._data = null;
      this._$('import').hidden = true;
      this._say(`Importazione riuscita: ${r.invoices} fatture e pagamenti in archivio, ${r.added === 1 ? '1 nuovo' : r.added + ' nuovi'}.` +
        (r.last ? ` Ultimo incasso: ${euro(r.last.importo)} il ${day(r.last.data)}.` : ''));
    } catch (e) {
      this._say('Importazione non riuscita: ' + (e.message || 'Home Assistant non risponde') + '. L’archivio precedente non è cambiato.', true);
    } finally { ok.disabled = false; }
  }
}
// The browser may still hold the class of the previous version.
if (!customElements.get('gse-import-panel')) customElements.define('gse-import-panel', GseImportPanel);

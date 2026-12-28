// GSE Ritiro Dedicato → Home Assistant. Press it on the RID portal after the official login.
// Reads the invoice and monthly lists with the portal's own searches (no other command is sent) and opens
// Home Assistant with the rows in the URL fragment. Session, tax code, IBAN and contract are never passed.
(async () => {
  const HA = /*__HA__*/ null;
  const APP = 'https://serviziweb.gse.it/RIDWEB_UI/';
  const old = document.getElementById('gse-ha');
  if (old) return;
  const box = document.createElement('div');
  box.id = 'gse-ha';
  box.style.cssText = 'position:fixed;top:16px;right:16px;width:340px;z-index:2147483647;background:#fff;color:#111;' +
    'border:2px solid #03a9f4;border-radius:10px;padding:14px 16px;font:15px/1.45 system-ui,sans-serif;text-align:left;box-shadow:0 8px 30px #0006';
  const title = document.createElement('div');
  title.textContent = 'GSE → Home Assistant';
  title.style.cssText = 'font-weight:700;margin-bottom:6px';
  const text = document.createElement('div');
  box.append(title, text);
  document.body.append(box);
  const say = t => { text.textContent = t; };
  const stop = t => {
    say(t);
    const close = document.createElement('button');
    close.type = 'button';
    close.textContent = 'Chiudi';
    close.style.cssText = 'margin-top:10px;padding:6px 14px;font:inherit;cursor:pointer';
    close.onclick = () => box.remove();
    box.append(close);
  };
  class Known extends Error {}

  if (!location.href.startsWith(APP)) {
    stop('Qui non posso leggere i dati. Entra nell’Area Clienti GSE, apri Servizi, poi «Ritiro Dedicato» con «Accedi al portale», e ripremi il preferito su quella pagina.');
    return;
  }
  const clean = s => s.replace(/\s+/g, ' ').trim();
  const parse = t => new DOMParser().parseFromString(t, 'text/html');
  const post = async (page, fields) => {
    const form = page.doc.forms[0];
    if (!form || !form.querySelector('[name="__VIEWSTATE"]')) throw new Known('La sessione GSE è scaduta: rientra nel portale e riprova.');
    const body = new URLSearchParams();
    for (const f of form.elements) {
      if (!f.name || f.disabled || ['submit', 'button', 'image', 'reset', 'file'].includes(f.type)) continue;
      if (['checkbox', 'radio'].includes(f.type) && !f.checked) continue;
      body.append(f.name, f.value);
    }
    for (const [k, v] of Object.entries(fields)) body.set(k, v);
    const action = new URL(form.getAttribute('action') || page.url, page.url).href;
    if (!action.startsWith(APP)) throw new Known('Il portale è cambiato: il preferito va aggiornato.');
    const r = await fetch(action, { method: 'POST', body, credentials: 'same-origin', cache: 'no-store' });
    if (!r.ok || !r.url.startsWith(APP)) throw new Known('La sessione GSE è scaduta: rientra nel portale e riprova.');
    return { doc: parse(await r.text()), url: r.url };
  };
  const menu = arg => post({ doc: document, url: location.href }, { __EVENTTARGET: 'ctl00$MainMenu', __EVENTARGUMENT: arg });

  // columns: position in the grid → expected heading. A different heading stops the import.
  async function list(page, id, fields, columns, onPage) {
    const rows = [];
    let current = await post(page, fields);
    for (let n = 1; ; n++) {
      const grid = current.doc.querySelector('[id$="' + id + '"]');
      if (!grid) { if (n === 1) return rows; throw new Known('Lettura interrotta a pagina ' + n + ': riprova.'); }
      const own = [...grid.rows].filter(r => r.closest('table') === grid);
      const head = own.find(r => r.querySelector('th'));
      if (head) {
        for (const [i, label] of Object.entries(columns)) {
          if (!head.cells[i] || !clean(head.cells[i].textContent).toLowerCase().startsWith(label)) throw new Known('Il portale ha cambiato le colonne: il preferito va aggiornato.');
        }
        const width = head.cells.length;
        for (const r of own) if (r !== head && r.cells.length === width) rows.push(Object.keys(columns).map(i => clean(r.cells[i].textContent)));
      }
      onPage(rows.length);
      if (!grid.innerHTML.includes('Page$' + (n + 1))) return rows;
      if (n > 200) throw new Known('Troppe pagine: lettura interrotta.');
      current = await post(current, { __EVENTTARGET: grid.id.replace(/_/g, '$'), __EVENTARGUMENT: 'Page$' + (n + 1) });
    }
  }

  try {
    say('Leggo fatture e pagamenti…');
    const fatture = await list(await menu('GestStoGenFatt'), 'gwlElencoFatture', { 'ctl00$mainCopy$btnRicerca': 'Ricerca' },
      { 1: 'anno', 2: 'tipologia', 3: 'stato', 4: 'fattura', 5: 'data emissione', 6: 'data pagamento', 7: 'totale' },
      n => say('Leggo fatture e pagamenti: ' + n));
    if (!fatture.length) throw new Known('Il portale non mostra nessuna fattura: riprova.');
    const mesi = [];
    const search = await menu('GestBenestareRid');
    const start = Math.min(...fatture.map(r => +r[0]));
    for (let year = new Date().getFullYear(); year >= start; year--) {
      const before = mesi.length;
      mesi.push(...await list(search, 'gwlBenestareRid', {
        'ctl00$mainCopy$txtMeseAnnoInizio': '01/' + year, 'ctl00$mainCopy$txtMeseAnnoFine': '12/' + year, 'ctl00$mainCopy$btnRicerca': 'Ricerca',
      }, { 1: 'mese', 2: 'anno', 10: 'natura economica', 11: 'tipologia operazione', 13: 'energia rem. netta', 15: 'importo',
        16: 'data pubblicazione', 17: 'stato fattura', 19: 'numero fattura', 21: 'data pagamento' },
      n => say('Leggo i corrispettivi del ' + year + ': ' + (before + n))));
    }
    if (!mesi.length) throw new Known('Il portale non mostra i corrispettivi mensili: riprova.');
    const bytes = new TextEncoder().encode(JSON.stringify({ v: 1, fatture, mesi }));
    let raw = '';
    for (const b of bytes) raw += String.fromCharCode(b);
    if (!HA) throw new Known('Trascina il preferito dalla pagina GSE di Home Assistant.');
    say('Letti ' + fatture.length + ' pagamenti e fatture. Apro Home Assistant…');
    location.assign(HA + '#' + btoa(raw).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''));
  } catch (e) {
    stop(e instanceof Known ? e.message : 'Lettura non riuscita: controlla la connessione, rientra nel portale e riprova.');
  }
})();

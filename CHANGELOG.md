# Changelog

## 0.4.0b1

- Card «Storico GSE»: tutti i pagamenti con i mesi a cui si riferiscono, le fatture del GSE con il PDF, l'energia venduta mese per mese.
- Archivio dei documenti: fatture in PDF, CSV collegati, dettagli mensili ed elenchi, senza doppioni. Automatico con una cartella sul NAS, altrimenti a richiesta con l'azione `gse.download_invoices`.
- Se l'archivio non è raggiungibile i dati si aggiornano lo stesso e Home Assistant avvisa.

## 0.3.0b2

- Icona e logo dell'integrazione.
- README riscritto, licenza MIT e indicazioni per la sicurezza.
- Nessuna modifica al funzionamento.

## 0.3.0b1

- Lettura automatica una volta al mese con le credenziali del GSE, facoltativa: si attiva da **Riconfigura**.
- Pulsante «Leggi ora dal portale».
- Dopo un rifiuto o una richiesta di codice la lettura si ferma e avvisa, senza riprovare.

## 0.2.0b1

- Importazione dal portale Ritiro Dedicato con un preferito: fatture, pagamenti e corrispettivi mensili, storico compreso.
- Pagina di importazione con riepilogo e conferma, riservata agli amministratori.
- Otto sensori: pagamenti, incassi e costi per anno, importi in sospeso, energia venduta e prezzo medio.
- Rimossa l'importazione dei CSV di dettaglio: il preferito legge gli stessi importi.

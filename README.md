<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/gse/brand/dark_logo.png">
  <img alt="GSE Ritiro Dedicato" src="custom_components/gse/brand/logo.png" width="310">
</picture>

# GSE Ritiro Dedicato per Home Assistant

[![Marketplace e HACS: repository personalizzato](https://img.shields.io/badge/Marketplace%20%7C%20HACS-custom%20repository-41BDF5)](#installazione)
[![Home Assistant 2026.12+](https://img.shields.io/badge/Home%20Assistant-2026.12%2B-18BCF2)](https://www.home-assistant.io/)
[![Test](https://github.com/EnrCol/ha-gse/actions/workflows/test.yml/badge.svg)](https://github.com/EnrCol/ha-gse/actions/workflows/test.yml)
[![Licenza: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Per chi ha un impianto fotovoltaico in **Ritiro Dedicato** (RID): porta in Home Assistant pagamenti, fatture ed energia venduta dal portale del GSE, con tutto lo storico che il portale mostra.

> [!IMPORTANT]
> **Non ufficiale.** Questo progetto non è affiliato, approvato o supportato dal GSE (Gestore dei Servizi Energetici). Legge le pagine del portale, che non sono documentate e possono cambiare senza preavviso. Logo e icona sono originali, non sono marchi del GSE.

> [!NOTE]
> **Versione beta.** È collaudata su un solo impianto. Il rifiuto della password e la richiesta di un codice di verifica sono provati soltanto con un portale simulato. Sviluppata con un forte aiuto di agenti AI.

Copre solo il Ritiro Dedicato: Conto Energia, Scambio sul Posto e comunità energetiche non sono letti.

## Due modi per leggere i dati

| | Lettura automatica | Preferito del browser |
|---|---|---|
| Come funziona | Home Assistant accede al portale una volta al mese | Accedi tu e premi un preferito |
| Credenziali | Salvate nella configurazione di Home Assistant e nei suoi backup | Mai chieste né ricevute |
| Limite | Si ferma se il GSE chiede un codice di verifica; un solo soggetto associato all'utenza | Un accesso e un clic a ogni lettura |

Il preferito funziona anche con la lettura automatica attiva. Si importano solo fatture, pagamenti e corrispettivi: mai IBAN o numero di contratto.

## Installazione

Richiede Home Assistant **2026.12** o successiva.

1. Apri **Impostazioni → Marketplace**, scheda **Aggiungi dal collegamento**, oppure [questo link](https://my.home-assistant.io/redirect/marketplace_repository/?owner=EnrCol&repository=ha-gse&category=integration).
2. Inserisci `https://github.com/EnrCol/ha-gse`, tipo **Integrazione**, e aggiungilo.
3. Apri **GSE**, scegli **Installa** e riavvia Home Assistant.
4. In **Impostazioni → Dispositivi e servizi → Aggiungi integrazione** cerca **GSE** e scegli il modo. Si cambia quando vuoi con **Riconfigura**; scegliendo il solo preferito le credenziali vengono cancellate.

In alternativa copia `custom_components/gse` nella cartella `custom_components` di Home Assistant e riavvia.

## Lettura automatica

- La prima lettura parte subito, poi una al mese dal giorno 2. Il pulsante **Leggi ora dal portale** ne avvia una a richiesta.
- Le credenziali vengono inviate solo al modulo di accesso ufficiale `auth.gse.it`, la sessione si chiude a fine lettura. Le credenziali non compaiono in log, attributi o errori. Nel file di configurazione di Home Assistant sono in chiaro, come per ogni integrazione.
- Se il GSE le rifiuta, chiede una nuova password o un codice di verifica, la lettura si ferma e Home Assistant ti avvisa: nessun nuovo tentativo, per non rischiare il blocco dell'account.
- Se il portale non risponde, riprova dopo un giorno, al massimo tre volte al mese.

## Preferito

Prepara: premi l'ingranaggio dell'integrazione, si apre la pagina di importazione (`/gse-importa`, solo amministratori). Trascina **GSE → HA** nella barra dei preferiti. Il preferito riapre l'indirizzo di Home Assistant da cui è stato trascinato.

**Browser:** usa Chrome, dallo stesso computer per Home Assistant e portale GSE. In Safari, nelle prove, il portale Ritiro Dedicato non si è aperto: usa una scheda nuova, quindi puoi provare a consentire le finestre a comparsa per `areaclienti.gse.it` (**Safari → Impostazioni → Siti web → Finestre a comparsa**).

1. Entra nell'[Area Clienti GSE](https://areaclienti.gse.it/), apri **Servizi**, poi **Ritiro Dedicato** con **Accedi al portale**.
2. Sul portale premi il preferito. Esegue solo le ricerche di *Pagamenti e Fatture → Gestione* e *Corrispettivi RID*.
3. Si riapre Home Assistant con il riepilogo: controlla e premi **Importa**.

Ogni importazione, in entrambi i modi, rilegge tutto lo storico: aggiorna gli stati e non crea doppioni. Se il portale smette di mostrare gli anni vecchi, quelli già importati restano. Se il formato è diverso dal previsto, l'importazione si ferma e l'archivio non cambia.

![Pagina di importazione con dati di esempio](docs/images/importa.png)

## Sensori

| Sensore | Valore | Attributi |
|---|---|---|
| Ultimo pagamento | Ultimo incasso con data già passata | Ultimi 24 pagamenti |
| Prossimo pagamento | Primo accredito con data futura | Data e numero |
| Incassato quest'anno | Pagamenti ricevuti, per data di pagamento | Incassato, costi e netto per anno |
| Fatture GSE quest'anno | Costi fatturati dal GSE | |
| Da incassare | Importi in pagamento o sotto soglia | Elenco |
| Energia venduta quest'anno | kWh remunerati, per mese di competenza | Per anno e per mese |
| Prezzo medio quest'anno | Importo diviso kWh, stessa competenza | |
| Ultima importazione | Data e ora | Righe in archivio, documenti archiviati |

### Card

La card si installa con l'integrazione: la trovi tra quelle personalizzate come **Storico GSE**.

```yaml
type: custom:gse-history-card
title: Storico Ritiro Dedicato   # facoltativo
view: payments                   # facoltativo: payments o energy
```

- **Pagamenti e fatture:** per anno di pagamento, con i mesi di energia, i kWh e il prezzo. Le fatture del GSE si aprono in PDF se sono già archiviate; per i pagamenti ricevuti il portale non dà un documento.
- **Energia venduta:** kWh ed euro mese per mese, a confronto con l'anno prima.

Se dopo un aggiornamento non compare, ricarica la pagina.

## Archivio dei documenti

L'azione `gse.download_invoices` legge il portale e salva solo quello che manca. Serve la lettura automatica.

| Documento | Nome |
|---|---|
| Fattura GSE | `ANNO/AAAA-MM-GG-fattura-gse-NUMERO.pdf` |
| CSV collegato | `ANNO/AAAA-MM-GG-fattura-gse-NUMERO-imponibile.csv` |
| Dettaglio mensile | `ANNO/Dettaglio_corrispettivi/AAAA-MM_Dettaglio_Benestare_RID_….csv` |
| Elenchi completi | `elenco-fatture-e-pagamenti.csv`, `elenco-corrispettivi-mensili.csv` |

I documenti già presenti non vengono mai sovrascritti; i due elenchi si aggiornano a ogni lettura. La cartella predefinita è `media/gse/ritiro_dedicato`.

**Su un NAS**, dopo ogni lettura l'archivio si aggiorna da solo:

1. Collega la condivisione in **Impostazioni → Sistema → Archiviazione**, uso **Condivisione** (compare sotto `/share`).
2. Crea nella cartella un file `.ha-invoice-archive` che contiene solo `gse`: se il NAS si scollega, Home Assistant se ne accorge e non scrive altrove.
3. Crea `archivio_bollette.json` nella cartella di configurazione: `{"gse": {"root": "/share/NOME"}}`. È lo stesso file delle integrazioni ATS, Contarina, MyTIM e Plenitude.

### Esempio con i sensori

```yaml
type: entities
title: Ritiro Dedicato
entities:
  - sensor.gse_ultimo_pagamento
  - sensor.gse_prossimo_pagamento
  - sensor.gse_da_incassare
  - sensor.gse_incassato_quest_anno
  - sensor.gse_energia_venduta_quest_anno
  - sensor.gse_prezzo_medio_quest_anno
```

I nomi delle entità sono quelli creati con Home Assistant in italiano: se li hai diversi, correggili.

## Problemi frequenti

| Messaggio | Cosa fare |
|---|---|
| Credenziali rifiutate | Prova l'accesso sul [sito del GSE](https://areaclienti.gse.it/), poi aggiorna le credenziali da Home Assistant. Non insistere: l'account può bloccarsi. |
| Serve un codice di verifica | La lettura automatica non è possibile: usa il preferito. |
| Il portale non risponde | Attendi: Home Assistant riprova da solo il giorno dopo. |
| Portale diverso dal previsto | Il GSE ha cambiato le pagine: [apri una segnalazione](https://github.com/EnrCol/ha-gse/issues/new/choose). |

Nelle segnalazioni non inserire codice fiscale, password, numeri di pratica o importi reali. Per i problemi di sicurezza segui [SECURITY.md](SECURITY.md).

## Rimozione

Elimina **GSE** da **Impostazioni → Dispositivi e servizi**, poi disinstallala dal Marketplace e riavvia. Eliminando la voce si cancellano anche le credenziali e i dati importati, che restano solo nei backup già fatti. I documenti archiviati restano dove sono.

## Sviluppo

```
python3 -m unittest discover -s tests -t . -v   # richiede aiohttp
python -m pytest -c tests_ha/pytest.ini --rootdir . tests_ha   # richiede pytest-homeassistant-custom-component
```

I test usano solo dati sintetici.

## Licenza

[MIT](LICENSE)

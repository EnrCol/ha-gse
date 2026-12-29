# GSE per Home Assistant

Porta in Home Assistant pagamenti, fatture ed energia del **Ritiro Dedicato** (RID) del GSE, in uno di questi modi:

| | Lettura automatica | Preferito del browser |
|---|---|---|
| Come funziona | Home Assistant accede al portale una volta al mese | Accedi tu e premi un preferito |
| Credenziali | Salvate nella configurazione di Home Assistant e nei suoi backup | Mai chieste né ricevute |
| Limite | Si ferma se il GSE chiede un codice di verifica; un solo soggetto associato all'utenza | Un accesso e un clic a ogni lettura |

Il preferito funziona anche con la lettura automatica attiva. Si importano solo fatture, pagamenti e corrispettivi: mai IBAN o numero di contratto.

## Installazione

1. Aggiungi il repository a HACS come integrazione personalizzata (oppure copia `custom_components/gse`) e riavvia.
2. **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → GSE** e scegli il modo. Si cambia quando vuoi con **Riconfigura**; scegliendo il solo preferito le credenziali vengono cancellate.

## Lettura automatica

- La prima lettura parte subito, poi una al mese dal giorno 2. Il pulsante **Leggi ora dal portale** ne avvia una a richiesta.
- Le credenziali vengono inviate solo al modulo di accesso ufficiale `auth.gse.it`, la sessione si chiude a fine lettura. Le credenziali non compaiono in log, attributi o errori. Nel file di configurazione di Home Assistant sono in chiaro, come per ogni integrazione.
- Se il GSE le rifiuta, chiede una nuova password o un codice di verifica, la lettura si ferma e Home Assistant ti avvisa: nessun nuovo tentativo, per non rischiare il blocco dell'account.
- Se il portale non risponde, riprova dopo un giorno, al massimo tre volte al mese.

## Preferito

Prepara: premi l'ingranaggio dell'integrazione, si apre la pagina di importazione (`/gse-importa`, solo amministratori). Trascina **GSE → HA** nella barra dei preferiti. Il preferito riapre l'indirizzo di Home Assistant da cui è stato trascinato.

**Browser:** usa Chrome, dallo stesso computer per Home Assistant e portale GSE. Safari non è stato collaudato: il portale Ritiro Dedicato si apre in una scheda nuova e, se non compare, prova a consentire le finestre a comparsa per `areaclienti.gse.it` (**Safari → Impostazioni → Siti web → Finestre a comparsa**).

1. Entra nell'[Area Clienti GSE](https://areaclienti.gse.it/), apri **Servizi**, poi **Ritiro Dedicato** con **Accedi al portale**.
2. Sul portale premi il preferito. Esegue solo le ricerche di *Pagamenti e Fatture → Gestione* e *Corrispettivi RID*.
3. Si riapre Home Assistant con il riepilogo: controlla e premi **Importa**.

Ogni importazione, in entrambi i modi, rilegge tutto lo storico: aggiorna gli stati e non crea doppioni. Se il portale smette di mostrare gli anni vecchi, quelli già importati restano. Se il formato è diverso dal previsto, l'importazione si ferma e l'archivio non cambia.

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
| Ultima importazione | Data e ora | Righe in archivio |

## Test

```
python3 -m unittest discover -s tests -t . -v   # richiede aiohttp
python -m pytest -c tests_ha/pytest.ini --rootdir . tests_ha   # richiede pytest-homeassistant-custom-component
```

I test usano solo dati sintetici.

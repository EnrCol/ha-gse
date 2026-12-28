# GSE per Home Assistant

Porta in Home Assistant pagamenti, fatture ed energia del **Ritiro Dedicato** (RID) del GSE con un preferito del browser.

Il GSE rilascia un accesso di 60 minuti e nessun rinnovo, quindi una lettura automatica senza login non è possibile. L'accesso si fa sempre sul sito ufficiale: l'integrazione non chiede e non riceve credenziali, sessioni, codice fiscale, IBAN o numero di contratto.

## Installazione

1. Aggiungi il repository a HACS come integrazione personalizzata (oppure copia `custom_components/gse`) e riavvia.
2. **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → GSE**.
3. Premi l'ingranaggio dell'integrazione: si apre la pagina di importazione (`/gse-importa`, solo amministratori). Trascina **GSE → HA** nella barra dei preferiti.

Il preferito riapre l'indirizzo di Home Assistant da cui è stato trascinato.

**Browser:** usa Chrome, dallo stesso computer per Home Assistant e portale GSE. Safari non è stato collaudato: il portale Ritiro Dedicato si apre in una scheda nuova e, se non compare, prova a consentire le finestre a comparsa per `areaclienti.gse.it` (**Safari → Impostazioni → Siti web → Finestre a comparsa**).

## Importazione

1. Entra nell'[Area Clienti GSE](https://areaclienti.gse.it/), apri **Servizi**, poi **Ritiro Dedicato** con **Accedi al portale**.
2. Sul portale premi il preferito. Esegue solo le ricerche di *Pagamenti e Fatture → Gestione* e *Corrispettivi RID*.
3. Si riapre Home Assistant con il riepilogo: controlla e premi **Importa**.

Ogni importazione rilegge tutto lo storico: aggiorna gli stati e non crea doppioni. Se il portale smette di mostrare gli anni vecchi, quelli già importati restano. Se il formato è diverso dal previsto, l'importazione si ferma e l'archivio non cambia.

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
python3 -m unittest discover -s tests -v
python -m pytest -c tests_ha/pytest.ini --rootdir . tests_ha   # richiede pytest-homeassistant-custom-component
```

I test usano solo dati sintetici.

# GSE per Home Assistant

Integrazione sperimentale per il Ritiro Dedicato. Importa localmente il **CSV di dettaglio del corrispettivo** e crea tre sensori: saldo di competenza, contratti e benestare importati. Il sensore del saldo include i totali per anno di competenza.

## Installazione e importazione

1. Aggiungi questo repository a HACS come repository personalizzato di tipo integrazione, oppure copia la cartella `custom_components/gse` nella configurazione di Home Assistant e riavvia.
2. In **Impostazioni → Dispositivi e servizi**, aggiungi **GSE** e seleziona il CSV di dettaglio già scaricato dal portale RID.
3. Per aggiungere altri file usa **Riconfigura** nel menu dell'integrazione. Reinviare un benestare con gli stessi totali non altera lo storico. Se i totali dello stesso benestare differiscono, l'importazione viene rifiutata e l'archivio rimane disponibile.

Il parser accetta CSV UTF-8 o Windows-1252 fino a 2 MiB. La struttura di riferimento è quella del dettaglio RID con le colonne `Numero Pratica`, `Benestare`, `Data` e `Importo`. Il parser è verificato su fixture sintetiche. La compatibilità con un file reale scaricato dal portale resta da collaudare.

Il saldo è il totale per competenza dal punto di vista del produttore: gli importi a suo favore sono positivi e i costi negativi. Il saldo descrive i corrispettivi importati. Il CSV non attesta la data valuta o l'incasso. L'integrazione conserva identificativi dei contratti e dei benestare e somme annuali nella configurazione Home Assistant. Il file caricato viene consumato dal componente File Upload di Home Assistant.

## Stato

Prova iniziale. L'integrazione lavora sui file importati. L'accesso a GSE, il polling, la riautenticazione e il download automatizzato di documenti dipendono dalla validazione separata del flusso di autenticazione.

## Test

`python3 -m unittest discover -s tests -v`

I file in `tests/fixtures/` contengono esclusivamente dati sintetici.

[Documentazione ufficiale GSE per il Ritiro Dedicato](https://www.gse.it/servizi-per-te/fotovoltaico/ritiro-dedicato)

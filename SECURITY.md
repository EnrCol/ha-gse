# Sicurezza

## Versioni supportate
Le correzioni arrivano solo sull'ultima versione pubblicata.

## Segnalare una vulnerabilità
**Non aprire una segnalazione pubblica.** Usa quella privata di GitHub: **Security → Report a vulnerability** in questo repository.

Non inviare mai credenziali, codice fiscale, numeri di pratica o l'archivio `.storage/gse.archive`, nemmeno in privato: descrivi il problema e come riprodurlo con il tuo account.

## Dati trattati
- **Credenziali GSE**, solo con la lettura automatica: restano nella configurazione di Home Assistant (in chiaro, come per ogni integrazione) e nei suoi backup. Vengono inviate solo al modulo di accesso `auth.gse.it`.
- **Fatture, pagamenti e corrispettivi mensili**: restano in `.storage/gse.archive`.
- **Sessione del portale**: solo in memoria, chiusa a fine lettura.

La lettura automatica contatta solo indirizzi `https` di `gse.it`. Il preferito passa i dati dal browser direttamente al tuo Home Assistant.

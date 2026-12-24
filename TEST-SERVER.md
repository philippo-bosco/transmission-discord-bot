# Installazione e prova della 1.0.3 su Linux

La nuova configurazione richiede un canale privato, un ruolo dedicato, una lista
di utenti autorizzati e un endpoint RPC privato con autenticazione. I vecchi
file YAML e `.env` contengono impostazioni incompatibili. Conserva la versione
precedente in una cartella separata e proteggi le sue credenziali.

## 1. Controlla la rete

Il bot apre connessioni in uscita verso Discord e il servizio RPC. Non avvia
server web e non richiede porte in ingresso. Usa Docker Engine con Compose v2
e BuildKit. Servono Internet per la build e accesso a Discord durante l'uso.

- Verifica che il servizio RPC di Transmission e il suo eventuale proxy siano
  accessibili solo dalla rete privata autorizzata. Non pubblicare la porta 9091.
- HTTP sulla porta 9091 è il valore iniziale. Usalo solo su una rete isolata e
  fidata perché le credenziali e i dati RPC viaggiano in chiaro. Discord continua
  a usare HTTPS e WSS. Puoi attivare TLS anche per RPC come descritto al punto 4.
- Usa un nome di servizio o un indirizzo IPv4 privato. Se Transmission condivide
  la rete di un altro servizio con `network_mode: service:...`, usa il nome di
  quel servizio. `localhost` indica il container del bot. Evita la modalità host,
  i servizi non fidati sulla rete RPC e l'accesso al socket Docker.
- Se vuoi limitare anche il traffico in uscita, applica sul server o sul gateway
  una politica di rete che autorizzi soltanto DNS fidato, Discord HTTPS/WSS e
  l'endpoint RPC privato. Verifica le regole effettive della rete Docker. Il
  progetto non modifica il firewall né le porte pubblicate da altri container.

Se i due servizi sono in progetti Compose distinti, individua la rete privata
di Transmission con `docker network ls`. Per collegare il bot alla stessa
[rete Docker](https://docs.docker.com/compose/how-tos/networking/), crea un
`compose.override.yaml` accanto a `compose.yaml` e sostituisci il nome di esempio.
La rete deve anche consentire al bot di raggiungere Discord.

```yaml
networks:
  default:
    external: true
    name: nome_rete_esistente
```

## 2. Configura Discord

1. Usa un'applicazione privata dedicata. Disabilita le installazioni pubbliche.
   Installa il bot sul solo server previsto con gli scope `bot` e
   `applications.commands`. Non concedere Administrator né intent privilegiati.
2. Crea un ruolo dedicato e un canale privato. Nega la visibilità a @everyone.
   Verifica anche i permessi ereditati. Concedi al bot solo la visibilità del
   canale, l'invio di messaggi e i link incorporati. Consenti al ruolo autorizzato
   l'uso dei comandi applicazione nel canale.
3. Copia gli ID numerici di server, canale, ruolo e utenti con la modalità
   sviluppatore di Discord. Il ruolo e l'ID individuale sono entrambi necessari.
   La stessa regola vale per gli amministratori.
4. Dopo la prima sincronizzazione, nelle impostazioni del server apri
   **Integrazioni → il bot → /torrents** e consenti esplicitamente il ruolo e
   il canale. I permessi iniziali del comando sono impostati a zero.
   Gli amministratori possono comunque vedere il comando.

## 3. Prepara la configurazione

Per usare un'immagine già pubblicata, copia `compose.yaml` e `.env.sample`
in una nuova cartella del server e aprila. Per una build locale usa invece la
radice del codice sorgente, da Git o dall'archivio estratto con
`tar -xzf transmission-discord-bot-1.0.3.tar.gz`.

```sh
umask 077
cp -n .env.sample .env
chmod 600 .env
nano .env
```

Esempio con valori fittizi da sostituire.

```dotenv
BOT_IMAGE=transmission-discord-bot:1.0.3-local
SERVER_ID=111111111111111111
ALLOWED_CHANNEL_ID=222222222222222222
ALLOWED_ROLE_ID=333333333333333333
ALLOWED_USER_IDS=444444444444444444,555555555555555555
OPERATOR_USER_IDS=
TRANSMISSION_HOST=transmission
TRANSMISSION_PROTOCOL=http
TRANSMISSION_PORT=9091
```

Per Docker Hub imposta `BOT_IMAGE` a `<namespace>/transmission-discord-bot:<tag>`
sostituendo entrambi i segnaposto. Verifica che il tag sia disponibile per la
tua architettura. Il workflow produce immagini Linux amd64 e arm64.

Lascia `OPERATOR_USER_IDS` vuoto durante le prime prove. Per abilitare le
modifiche inserisci soltanto ID già inclusi in `ALLOWED_USER_IDS`. Ometti
token, password e credenziali dal file `.env`.

## 4. Prepara i tre segreti

Questi comandi sono per Docker Engine su Linux senza rimappatura UID. Crea
tre file con un solo valore ciascuno, senza virgolette o prefissi. Non inserire
segreti nella cronologia del terminale. Esegui i comandi su una cartella nuova.

```sh
umask 077
mkdir -m 700 secrets
nano secrets/discord_token
nano secrets/transmission_username
nano secrets/transmission_password
chmod 400 secrets/discord_token secrets/transmission_username secrets/transmission_password
sudo chown 10001:10001 secrets/discord_token secrets/transmission_username secrets/transmission_password
```

Il processo usa UID e GID 10001. I file montati devono risultare di proprietà
del suo UID e privi di permessi per gruppo e altri. Con Docker rootless, user
namespace o NAS verifica la mappatura degli UID e adatta il proprietario sul
server. Non risolvere un errore di accesso rendendo i segreti leggibili a tutti.
Il proprietario del server e chi controlla Docker possono accedere ai segreti.
Ruota le vecchie credenziali se sono finite in log, repository o YAML condivisi.

### HTTPS e TLS facoltativi per Transmission

Se il servizio RPC offre HTTPS, imposta `TRANSMISSION_PROTOCOL=https` e
`TRANSMISSION_HOST` al nome coperto dal certificato. Imposta anche la porta
corretta o lascia `TRANSMISSION_PORT=` per usare 443. Il nome deve risolvere
a un IPv4 privato. Il client richiede TLS 1.2 o successivo e verifica il
certificato. Un errore TLS interrompe la richiesta. Per un proxy privato,
proteggi anche il tratto verso il demone e inoltra POST, la risposta 409 e
l'header `X-Transmission-Session-Id` senza reindirizzamenti o compressione.

Se il certificato è già attendibile per il sistema, questi parametri bastano.
Se usi una CA privata, puoi impostare tutto in YAML come nell'esempio seguente.

Salva solo il certificato pubblico della CA come `secrets/rpc-ca.crt` in formato
PEM. Rendilo leggibile dal processo del bot con `chmod 400 secrets/rpc-ca.crt`
e `sudo chown 10001:10001 secrets/rpc-ca.crt`. Non copiare chiavi private.
Aggiungi queste sezioni a `compose.override.yaml`, conservando l'eventuale rete.

```yaml
services:
  bot:
    environment:
      TRANSMISSION_PROTOCOL: https
      TRANSMISSION_HOST: rpc.example.internal
      TRANSMISSION_PORT: "443"
      TRANSMISSION_CA_FILE: /run/secrets/rpc_ca
    secrets:
      - rpc_ca
secrets:
  rpc_ca:
    file: ./secrets/rpc-ca.crt
```

## 5. Verifica prima di fermare il vecchio bot

Controlla la configurazione con `docker compose config --quiet`. Per un'immagine
pubblicata esegui `docker compose pull bot`. Per l'immagine locale esegui
`docker compose build --pull bot` dalla radice dei sorgenti. Poi esegui i tre
controlli con Transmission già in funzione.

```sh
docker compose run --rm --no-deps bot --check
docker compose run --rm --no-deps bot --check-config
docker compose run --rm --no-deps bot --check-transmission
```

- `--check` carica i sei comandi offline.
- `--check-config` controlla ID, parametri e leggibilità dei tre file senza
  connettersi. Non verifica la validità del token Discord.
- `--check-transmission` legge la sessione e gli identificativi dei torrent
  (ID e hash) senza stamparli né accedere a Discord. Deve stampare `Transmission RPC OK`.

Se un controllo fallisce, verifica proprietario e permessi dei file, DNS,
protocollo, porta, autenticazione e, per HTTPS, certificato e proxy.
Il bot rifiuta indirizzi pubblici, reindirizzamenti e certificati non attendibili.

## 6. Passaggio alla nuova versione

Ferma il bot precedente prima di riutilizzare il token. Lascia Transmission attivo.

```sh
docker compose up -d --no-build bot
docker compose ps
docker compose logs --tail=50 bot
```

Controlla che la colonna delle porte sia vuota e che appaia `Bot ready`.
Configura i permessi di integrazione del punto 2. Attendi almeno cinque secondi
tra i comandi dello stesso utente.

1. Prova `/torrents help` e `/torrents list`. Verifica da un secondo account
   autorizzato che le risposte siano visibili soltanto al richiedente.
2. Verifica che un utente escluso o un canale diverso non possano vedere dati.
   Un lettore deve poter usare solo la guida e l'elenco.
3. Se desideri abilitare le modifiche, imposta `OPERATOR_USER_IDS` e ricrea il
   container con il comando qui sotto. Prova solo con dati di test.
4. Per aggiungere usa un info hash pubblico di 40 cifre esadecimali nel campo
   `url`. Non incollare link privati. Il bot non permette tracker, percorsi o
   parametri aggiuntivi. Un magnet senza tracker potrebbe non trovare peer.
5. Per rimuovere, richiedi il codice con `/torrents remove id:12`, controlla
   il nome e ripeti con `confirm:<codice>` entro 60 secondi. Il codice vale
   per quell'utente e quel torrent. I file vengono sempre conservati.

```sh
docker compose up -d --no-build --force-recreate bot
docker compose logs --tail=50 bot
```

Ricrea il container dopo ogni cambio di credenziali o lista utenti. I controlli
sul ruolo usano i dati della nuova interazione. Non eseguire più repliche
con lo stesso token. In caso di timeout, verifica lo stato prima di riprovare.

## 7. Arresto

Esegui `docker compose stop bot` dalla cartella della nuova versione. I segreti
rimangono sul server. L'arresto non annulla le operazioni già effettuate su
Transmission. Prima di tornare al vecchio bot ricorda che le sue protezioni
sono diverse e che potrebbe cancellare i file con il comando di rimozione.

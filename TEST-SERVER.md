# Installazione e prova della 1.0.3 su Linux

Per usare un'immagine pubblicata basta **un solo YAML**. Inserisci le
[otto variabili obbligatorie](README.md#required-variables) nell'editor dello
stack, nella shell o in un file privato `.env`. Servono una rete privata
condivisa con Transmission, le credenziali RPC e un'applicazione Discord dedicata.

- Per le credenziali nelle variabili usa [compose.yaml](compose.yaml).
- Per i tre file dei segreti usa solo [compose.secrets.yaml](compose.secrets.yaml)
  e segui il punto 4. Se usi già `BOT_SECRETS_DIR=/run/secrets` puoi conservare
  lo stack e i mount esistenti.

**Se aggiorni uno stack esistente**, mantieni il nome del progetto. Il vecchio
YAML del repository usava `transmission-discord-bot-local`. Se lo usavi dalla
CLI, imposta `COMPOSE_PROJECT_NAME=transmission-discord-bot-local` prima
dell'aggiornamento. Trasferisci le personalizzazioni nel template scelto e
sposta eventuali vecchi `compose.override.yaml` fuori dalla cartella attiva
per evitare che Compose li carichi automaticamente.

**Controlla i permessi prima di aggiornare.** Se `OPERATOR_USER_IDS` manca o è
vuota, tutti gli utenti in `ALLOWED_USER_IDS` hanno ora accesso a tutti i
comandi. Per conservare la sola lettura imposta `OPERATOR_USER_IDS=none`.

## 1. Controlla la rete

Il bot apre connessioni in uscita verso Discord e il servizio RPC. Non avvia
server web e non richiede porte in ingresso. Usa Docker con il plugin Compose
e container Linux amd64 o arm64. La build locale richiede anche BuildKit e
accesso a Internet.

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
[rete Docker](https://docs.docker.com/compose/how-tos/networking/), togli
il commento alle ultime quattro righe del template, da `networks:` a `name:`.
Sostituisci `your_existing_network` con il nome della rete. Questa deve anche
consentire al bot di raggiungere Discord. Nello stesso stack, se i servizi
condividono già la rete predefinita, lascia il blocco commentato.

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

### Con un editor di stack

1. In [Portainer](https://docs.portainer.io/user/docker/stacks/add) su Docker
   Standalone apri **Stacks → Add stack → Web editor**. In [Dockhand](https://dockhand.pro/manual/)
   apri **Stacks → Create stack**. Per un aggiornamento apri lo stack esistente.
2. Incolla il template scelto. Per integrarlo in uno stack con altri servizi,
   copia solo `bot:` sotto `services:`. Se usi file di segreti, aggiungi anche
   le tre definizioni sotto `secrets:` alla radice. Evita chiavi duplicate.
3. Inserisci i valori dell'esempio nei campi delle variabili dello stack.
   Nei singoli campi inserisci i valori senza gli apici dell'esempio.
   In Dockhand puoi contrassegnare le tre credenziali come segreti nel
   pannello di destra. In quel caso usa Dockhand anche per i deploy successivi.
4. Controlla rete e permessi, ferma l'eventuale bot precedente e usa il
   pulsante di deploy. Consulta i log e le prove del punto 6. Per gli
   aggiornamenti successivi usa lo stesso editor.

### Con Docker Desktop o Docker Engine e Compose

Salva il template scelto come `compose.yaml` nella cartella di deploy.
[Docker Desktop](https://docs.docker.com/compose/install/) include Compose.
I comandi seguenti si eseguono da terminale. Su Linux, se preferisci un file
privato alle variabili della shell, copia anche [.env.sample](.env.sample)
nella cartella. Per una build locale usa la radice dei sorgenti da Git o
dall'archivio estratto con `tar -xzf transmission-discord-bot-1.0.3.tar.gz`.

```sh
umask 077
cp -n .env.sample .env
chmod 600 .env
nano .env
```

### Valori da inserire

Sostituisci tutti i valori di esempio. Le ultime tre righe servono solo
con il template standard.

```dotenv
BOT_IMAGE=tuo-namespace/transmission-discord-bot:codex-test
SERVER_ID=111111111111111111
ALLOWED_CHANNEL_ID=222222222222222222
ALLOWED_ROLE_ID=333333333333333333
ALLOWED_USER_IDS=444444444444444444
DISCORD_TOKEN='token-di-esempio'
TRANSMISSION_USERNAME='utente-di-esempio'
TRANSMISSION_PASSWORD='password-di-esempio'
```

Sostituisci il namespace e il tag con quelli della tua immagine fidata.
Il bot usa `http://transmission:9091`. Se Transmission condivide la rete di
Gluetun, aggiungi `TRANSMISSION_HOST=gluetun`. Per una porta diversa aggiungi
`TRANSMISSION_PORT`. Per una build locale imposta
`BOT_IMAGE=transmission-discord-bot:1.0.3-local` e `BOT_PULL_POLICY=never`.
Rimuovi quest'ultima variabile quando torni a Docker Hub.

Nel file `.env` mantieni gli apici singoli per conservare caratteri come `$` e `#`.
Le variabili già esportate nella shell possono prevalere su `.env`.
Compose passa al bot solo le chiavi elencate nel servizio. Chi ha accesso
amministrativo a Docker può comunque leggere le credenziali nell'ambiente del
container. Non condividere l'output di `docker compose config` o `docker inspect`
senza filtri. Usa `docker compose config --quiet` per convalidare il file.
Se preferisci i file dedicati, ometti le tre righe delle credenziali e segui
il punto 4.

Per autorizzare più persone separa gli ID con una virgola. La tabella usa
`ALLOWED_USER_IDS=444444444444444444,555555555555555555`.

| Valore di `OPERATOR_USER_IDS` | Effetto con gli ID di esempio |
| --- | --- |
| Assente o vuoto | Entrambi possono usare tutti i comandi |
| `444444444444444444` | Il primo può modificare i torrent, il secondo può usare solo `help` e `list` |
| `none` | Entrambi possono usare solo `help` e `list` |

Con un solo utente puoi quindi indicare il tuo ID in `ALLOWED_USER_IDS` e
omettere `OPERATOR_USER_IDS`. Restano obbligatori il server, il canale e il
ruolo previsti. Un ID operatore esterno alla lista o una lista malformata
impediscono l'avvio.

### Destinazioni di download facoltative

Per abilitare `destination`, scegli le sole directory di download già montate
in scrittura nel container di Transmission. Con un volume come
`/srv/media/film:/movies` il valore da usare è `/movies`. Lascia fuori le
directory di configurazione, i segreti e la cartella di importazione dei torrent.
Per esempio, se sono montate sia `/movies` sia `/downloads`, imposta nel bot
queste due variabili.

```dotenv
ALLOWED_DOWNLOAD_DIRS=/downloads,/movies
DEFAULT_DOWNLOAD_DIR=/downloads
```

Entrambi i template leggono queste variabili direttamente dalle impostazioni
dello stack, dalla shell o da `.env`. Non montare nel bot i volumi di
Transmission o il socket Docker.

- La lista accetta al massimo 64 percorsi assoluti distinti di 255 caratteri
  ciascuno. Nei nomi puoi usare lettere, numeri, trattini e trattini bassi.
  Spazi e punti sono ammessi solo all'interno di un nome.
- Un valore assente o sconosciuto di `destination` seleziona `DEFAULT_DOWNLOAD_DIR`.
  Se lo lasci vuoto, vale la directory predefinita di Transmission. Verifica
  anche che questa sia sicura e scrivibile. Una lista vuota disattiva le
  destinazioni personalizzate.
- Una lista malformata o un valore esplicito di `DEFAULT_DOWNLOAD_DIR` esterno
  alla lista blocca l'avvio. Dopo ogni modifica ripeti il controllo dei mount
  al punto 5 e ricrea il bot.

## 4. Configurazioni facoltative

Per il setup standard passa direttamente al punto 5.

### File dei segreti

Usa [compose.secrets.yaml](compose.secrets.yaml) come unico file dello stack
con [segreti Docker Compose](https://docs.docker.com/compose/how-tos/use-secrets/).
Se mantieni il nome originale, sostituisci `docker compose` con
`docker compose -f compose.secrets.yaml` in tutti i comandi successivi.
Ometti `DISCORD_TOKEN`, `TRANSMISSION_USERNAME` e `TRANSMISSION_PASSWORD`
dalle variabili dello stack. Restano obbligatori `BOT_IMAGE` e i quattro ID.

La directory predefinita sull'host è `./secrets`. In un editor remoto usa
`BOT_SECRETS_PATH` con il percorso assoluto della directory sul server Docker.
Verifica che il gestore possa montare i file. Se esistono già, conservali.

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

Il template passa al bot `BOT_SECRETS_DIR=/run/secrets` e monta i tre file.
Con questa opzione il bot richiede i file anche se sono presenti vecchie
credenziali nell'ambiente. Un file mancante o non sicuro blocca l'avvio.
Il processo usa UID e GID 10001. I file montati devono risultare di proprietà
del suo UID e privi di permessi per gruppo e altri. Con Docker rootless, user
namespace o NAS verifica la mappatura degli UID e adatta il proprietario sul
server. Non risolvere un errore di accesso rendendo i segreti leggibili a tutti.
Il proprietario del server e chi controlla Docker possono accedere ai segreti.
Ruota le vecchie credenziali se sono finite in log, repository o YAML condivisi.

### Limiti e rotazione dei log

I valori predefiniti sono già attivi. Per personalizzarli, inserisci solo
le variabili che ti servono nell'editor dello stack, nella shell o in `.env`
e ripeti il deploy. Ad esempio, `BOT_MEM_LIMIT=384m` porta il limite di
memoria a 384 MiB. Queste variabili sono lette da Compose e restano fuori
dall'ambiente del processo.

| Variabile facoltativa | Valore iniziale | Impostazione |
| --- | --- | --- |
| `BOT_PIDS_LIMIT` | `64` | Limite dei processi |
| `BOT_MEM_LIMIT` | `256m` | Memoria |
| `BOT_CPUS` | `1.0` | Quota CPU |
| `BOT_NOFILE` | `256` | Limiti soft e hard dei descrittori aperti |
| `BOT_LOG_MAX_SIZE` | `5m` | Dimensione di ciascun file di log |
| `BOT_LOG_MAX_FILE` | `3` | Numero massimo di file di log |

Il driver dei log è `local`. Mantieni disabilitati i core dump con
`ulimits.core` a zero. Da terminale applica i cambiamenti con
`docker compose up -d --no-deps bot`.

### HTTPS e TLS facoltativi per Transmission

Se il servizio RPC offre HTTPS, imposta `TRANSMISSION_PROTOCOL=https` e
`TRANSMISSION_HOST` al nome coperto dal certificato. Imposta anche la porta
corretta o lascia `TRANSMISSION_PORT=` per usare 443. Il nome deve risolvere
a un IPv4 privato. Il client richiede TLS 1.2 o successivo e verifica il
certificato. Un errore TLS interrompe la richiesta. Per un proxy privato,
proteggi anche il tratto verso il demone e inoltra POST, la risposta 409 e
l'header `X-Transmission-Session-Id` senza reindirizzamenti o compressione.

Se il certificato è già attendibile per il sistema, questi parametri bastano.
Per una CA privata, salva il solo certificato pubblico in formato PEM su un
percorso leggibile dall'UID 10001. Mantieni la chiave privata fuori dal bot.
Togli il commento alle tre righe sotto `Private CA` nel template. Sostituisci
`/absolute/path/rpc-ca.crt` con il percorso assoluto del certificato sull'host.
Il bot lo legge in sola lettura tramite `TRANSMISSION_CA_FILE`.

## 5. Verifica prima di fermare il vecchio bot

Controlla la configurazione con `docker compose config --quiet`. Per un'immagine
pubblicata esegui `docker compose pull bot`. Per l'immagine locale esegui
`docker build --pull -t transmission-discord-bot:1.0.3-local .` dalla radice
dei sorgenti. Poi esegui i tre controlli con Transmission già in funzione.

```sh
docker compose run --rm --no-deps --pull never bot --check
docker compose run --rm --no-deps --pull never bot --check-config
docker compose run --rm --no-deps --pull never bot --check-transmission
```

- `--check` carica i sei comandi offline.
- `--check-config` controlla ID, parametri e presenza delle credenziali nelle
  variabili o nei file. Non contatta Discord o Transmission.
- `--check-transmission` legge la sessione e gli identificativi dei torrent
  (ID e hash) senza stamparli né accedere a Discord. Deve stampare `Transmission RPC OK`.

### Verifica delle destinazioni sul server

Se hai impostato `ALLOWED_DOWNLOAD_DIRS`, esegui anche questo controllo prima
del deploy. Usa il nome del **container** di Transmission nel primo comando e
il nome del **servizio** del bot nel secondo. Se Transmission condivide la
rete di un altro container, i volumi da verificare restano quelli di Transmission.

```sh
docker inspect --type container --format '{{range .Mounts}}{{.Type}} {{.RW}} {{println (json .Destination)}}{{end}}' transmission |
  docker compose run --rm --no-deps --pull never -T bot --check-destinations
```

Prosegui se vedi `Download destinations OK`. Il [filtro di Docker](https://docs.docker.com/engine/cli/formatting/)
passa solo tipo, flag di scrittura e destinazione interna di ciascun mount.
Il controllo locale fallisce se anche un solo percorso autorizzato manca,
è di sola lettura o non corrisponde esattamente a un bind mount o volume.
Verifica a parte i permessi di scrittura dell'utente di Transmission.
Il bot in esecuzione usa la lista configurata. L'API RPC di Transmission non
espone i mount Docker, quindi ripeti il controllo quando cambiano.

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
3. Se hai iniziato con `OPERATOR_USER_IDS=none`, rimuovi la variabile per
   abilitare tutti gli utenti autorizzati oppure indica un sottoinsieme e
   ricrea il bot. Prova solo con dati di test.
4. Per aggiungere usa `/torrents add url:<magnet-o-hash> [destination:<percorso>]`.
   Consulta la prova qui sotto prima di inviare il comando.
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

### Verifica dell'aggiornamento di `/torrents add`

Se hai già installato una versione precedente, scarica o
ricostruisci l'immagine aggiornata come al punto 5. Ricrea il solo bot con
`docker compose up -d --no-deps --no-build --force-recreate bot`.
Un semplice riavvio del vecchio container conserva il vecchio codice.
`ALLOWED_DOWNLOAD_DIRS` e `DEFAULT_DOWNLOAD_DIR` sono facoltative. Verifica
i permessi di `OPERATOR_USER_IDS` come indicato al punto 3.

1. Controlla `docker compose logs --since=2m bot`. All'avvio il bot sincronizza
   i comandi sul server configurato e rilegge la definizione da Discord.
   Cerca `Discord confirmed /torrents add url max_length=6000 and optional destination`. La sola riga
   `Bot ready` indica la connessione del bot. Il controllo offline `--check`
   non contatta Discord.
2. Se leggi `definition missing or out of date` o `Could not verify`, controlla
   l'immagine in uso, `SERVER_ID`, lo scope `applications.commands` e la
   connettività a Discord. Dopo la correzione riavvia l'unica istanza del bot.
   Se il client mostra ancora il vecchio comando, riapri Discord e
   seleziona il comando dell'applicazione corretta.
3. Puoi provare il campo senza aggiungere torrent. Incolla il magnet di esempio
   nel campo `url`, verifica che venga accettato oltre il carattere 60 e annulla
   con Esc senza inviarlo.

```text
magnet:?dn=Prova&xt=urn:btih:AERUKZ4JVPG66AJDIVTYTK6N54ASGRLH&tr=udp%3A%2F%2Ftracker.invalid%3A80
```

Per una prova reale usa da operatore un magnet pubblico di test con un solo
`xt=urn:btih:` in esadecimale (40 cifre) o Base32 (32 caratteri). Il limite
è 6000 caratteri. Verifica in Transmission l'info hash e la destinazione
predefinita. Il bot scarta il nome, i tracker, le sorgenti e gli altri
parametri, compresa l'eventuale componente v2 di un magnet ibrido. I magnet
solo v2, gli hash v1 duplicati, gli URL HTTP(S) e i percorsi locali vengono
rifiutati. Se mancano fonti di peer, il recupero dei metadati può fermarsi.

Per provare `destination`, usa torrent pubblici diversi e controlla la
destinazione finale nell'interfaccia di Transmission. Con la configurazione
di esempio del punto 3 prova questi casi.

| Valore del campo | Destinazione finale | Risposta privata dopo l'aggiunta |
| --- | --- | --- |
| `/movies` | `/movies` | Destinazione richiesta selezionata |
| `/Movies`, `/movies/`, `/movies/altro` o percorso sconosciuto | `/downloads` | Destinazione sconosciuta, usata la predefinita |
| Omesso | `/downloads` | Conferma consueta |

Il campo libero non propone percorsi. Solo l'operatore che ha inviato il
comando riceve l'avviso, senza percorsi. Il bot non invia la stringa errata a
Transmission. Un duplicato resta dov'è e non consente di verificare ipotesi
sulla lista. Discord riceve comunque il testo inserito, quindi evita di
digitare percorsi dell'host o dati riservati.

Verifica questi esiti nella risposta privata.

- **Torrent added** mostra ID, nome, stato e avanzamento nello stesso formato
  di `/torrents list`. Se i metadati tardano, il bot ripete solo la lettura
  fino a due volte a intervalli di un secondo. Per aggiornare la vista usa
  `/torrents list`.
- **Already present** indica che Transmission ha riconosciuto un duplicato.
  Ripeti la prova con lo stesso magnet dopo almeno cinque secondi e verifica
  che l'ID resti invariato.
- **Status unavailable** conserva l'ID e la conferma di aggiunta anche se
  la successiva richiesta di stato fallisce.
- Se Transmission rifiuta l'aggiunta, il bot lo indica. Se l'esito è incerto
  o c'è un timeout, controlla `/torrents list` prima di inviare di nuovo il magnet.

**Discord riceve il testo integrale prima del filtraggio.** Evita di inviare
passkey e link privati. Usa il solo hash esadecimale se il magnet contiene
dati riservati. La [politica sui tracker](README.md#tracker-policy) descrive
i rischi di privacy e di richieste verso servizi interni.

## 7. Aggiornare dal registro senza eliminare l'immagine

Il servizio usa [`pull_policy: always`](https://docs.docker.com/reference/compose-file/container-spec/#pull_policy)
per impostazione predefinita. Con uno stack personalizzato aggiungi quella riga
allo stesso livello di `image` nel solo servizio del bot. Un aggiornamento
dell'immagine non può modificare il file YAML sull'host.

Attendi che il workflow di pubblicazione sia riuscito. Per seguire il branch
usa `:codex-test`, per le release stabili `:latest`. Un tag di versione
rimane su quella versione. Se hai modificato volumi o destinazioni, scarica
l'immagine e ripeti il controllo del punto 5 prima di avviare il bot.
Esegui dalla cartella dello stack i comandi seguenti,
sostituendo `bot` con il nome del servizio se diverso.

```sh
docker compose up -d --no-deps --no-build bot
docker compose logs --tail=50 bot
docker inspect --format '{{.Image}} {{index .Config.Labels "org.opencontainers.image.revision"}}' "$(docker compose ps -q bot)"
```

[`docker compose up`](https://docs.docker.com/reference/cli/docker/compose/up/)
controlla il tag sul registro e ricrea il bot se cambia l'immagine o la
configurazione. L'ultimo comando mostra l'ID immagine locale e, per le build
pubblicate dal workflow, il commit Git da confrontare con quello della build.
L'ID locale può differire dal digest dell'indice multiarchitettura su Docker Hub.
Se mantieni un vecchio YAML, usa `docker compose up -d --no-deps --no-build --pull always bot`.
Un semplice `docker compose restart` riavvia l'immagine corrente.

## 8. Arresto

Esegui `docker compose stop bot` dalla cartella della nuova versione. I segreti
rimangono sul server. L'arresto non annulla le operazioni già effettuate su
Transmission. Prima di tornare al vecchio bot ricorda che le sue protezioni
sono diverse e che potrebbe cancellare i file con il comando di rimozione.

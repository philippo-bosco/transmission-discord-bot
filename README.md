# Transmission Discord Bot 1.0.3

A self-hosted Discord application for one guild, one channel and one Transmission instance.
This [fork](https://github.com/philippo-bosco/transmission-discord-bot) is based on
[Iolar Demartini Junior's original project](https://github.com/demartini/transmission-discord-bot).

**[Guida italiana di migrazione, configurazione e verifica sul server](TEST-SERVER.md)**

## Usage

Use a Linux **amd64** or **arm64** Docker host, an authenticated Transmission
RPC endpoint on a trusted private network and a [private Discord application](#access-model).
Run **one bot per token**. The image includes its dependencies and needs no
published ports or download volumes.

1. Copy the following [compose.yaml](compose.yaml) into your stack editor.
   If adding the bot to an existing stack, copy just the `bot:` service under
   its existing `services:` key.
2. Enter the [eight required values](#required-variables) in the stack's
   environment settings. The default endpoint is `http://transmission:9091`.
   If Transmission shares another service's network namespace, use that service
   name for `TRANSMISSION_HOST`. For separate stacks, see [networking](#private-networking-and-optional-tls).
3. Stop the old bot, deploy the stack and check the bot logs for `Bot ready`.

### Docker Compose

This template follows the line-by-line layout of the
[LinuxServer.io Transmission example](https://docs.linuxserver.io/images/docker-transmission/#usage).
Each `${NAME:?Set NAME}` requires a value. Entries with `:-` have a default.
[Compose interpolation](https://docs.docker.com/reference/compose-file/interpolation/)
uses stack variables, shell variables or an optional private `.env` file.

```yaml
services:
  bot:
    image: "${BOT_IMAGE:?Set BOT_IMAGE}"
    pull_policy: "${BOT_PULL_POLICY:-always}"
    environment:
      # Required
      - SERVER_ID=${SERVER_ID:?Set SERVER_ID}
      - ALLOWED_CHANNEL_ID=${ALLOWED_CHANNEL_ID:?Set ALLOWED_CHANNEL_ID}
      - ALLOWED_ROLE_ID=${ALLOWED_ROLE_ID:?Set ALLOWED_ROLE_ID}
      - ALLOWED_USER_IDS=${ALLOWED_USER_IDS:?Set ALLOWED_USER_IDS}
      - DISCORD_TOKEN=${DISCORD_TOKEN:?Set DISCORD_TOKEN}
      - TRANSMISSION_USERNAME=${TRANSMISSION_USERNAME:?Set TRANSMISSION_USERNAME}
      - TRANSMISSION_PASSWORD=${TRANSMISSION_PASSWORD:?Set TRANSMISSION_PASSWORD}

      # Optional
      - TRANSMISSION_HOST=${TRANSMISSION_HOST:-transmission}
      - TRANSMISSION_PROTOCOL=${TRANSMISSION_PROTOCOL:-http}
      - TRANSMISSION_PORT=${TRANSMISSION_PORT:-} # 9091 HTTP, 443 HTTPS
      - OPERATOR_USER_IDS=${OPERATOR_USER_IDS:-} # empty grants all allowed users write access
      - ALLOWED_DOWNLOAD_DIRS=${ALLOWED_DOWNLOAD_DIRS:-}
      - DEFAULT_DOWNLOAD_DIR=${DEFAULT_DOWNLOAD_DIR:-}

      # Private CA for HTTPS only. Uncomment the next three lines and set the host path.
      # - TRANSMISSION_CA_FILE=/run/rpc-ca.crt
    # volumes:
    #   - /absolute/path/rpc-ca.crt:/run/rpc-ca.crt:ro

    user: "10001:10001"
    init: true
    read_only: true
    cap_drop:
      - ALL
    security_opt:
      - no-new-privileges:true

    pids_limit: ${BOT_PIDS_LIMIT:-64}
    mem_limit: ${BOT_MEM_LIMIT:-256m}
    cpus: ${BOT_CPUS:-1.0}
    ulimits:
      core: 0
      nofile: ${BOT_NOFILE:-256}
    logging:
      driver: local
      options:
        max-size: "${BOT_LOG_MAX_SIZE:-5m}"
        max-file: "${BOT_LOG_MAX_FILE:-3}"
    restart: unless-stopped

# For a separate stack, uncomment and enter the existing private network name.
# networks:
#   default:
#     external: true
#     name: your_existing_network
```

### Where to enter the variables

| Platform | Setup |
| --- | --- |
| [Portainer](https://docs.portainer.io/user/docker/stacks/add) | On a Docker Standalone environment, select **Stacks → Add stack → Web editor**. Paste the YAML, fill in **Environment variables** and deploy. |
| [Dockhand](https://dockhand.pro/manual/) | Open **Stacks → Create stack**, paste the YAML and enter the variables in the right panel. Mark credentials as secrets and redeploy from Dockhand to keep them available. |
| [Docker Desktop](https://docs.docker.com/compose/install/) or Docker Engine with Compose | Save the block as `compose.yaml`. Use Linux containers and supply values through the shell or a private copy of [.env.sample](.env.sample) named `.env`. Run the commands below from that directory. |

```sh
docker compose config --quiet
docker compose up -d bot
docker compose logs --tail=50 bot
```

For other stack editors, use Docker Compose support with variable interpolation.
The template targets standalone Compose. Swarm and Kubernetes use different
deployment settings.

### Required variables

| Variable | Value |
| --- | --- |
| `BOT_IMAGE` | Full trusted image and tag, e.g. `<namespace>/transmission-discord-bot:codex-test`. Replace `<namespace>` with your Docker Hub publisher. |
| `SERVER_ID` | Discord server ID |
| `ALLOWED_CHANNEL_ID` | Exact channel ID. Threads and DMs are excluded. |
| `ALLOWED_ROLE_ID` | Dedicated role ID other than @everyone |
| `ALLOWED_USER_IDS` | Comma-separated Discord user IDs, at most 128. By default all can modify torrents. |
| `DISCORD_TOKEN` | Discord bot token |
| `TRANSMISSION_USERNAME` | Transmission RPC username |
| `TRANSMISSION_PASSWORD` | Transmission RPC password |

<details>
<summary>Copy the eight names for a bulk entry field</summary>

```dotenv
BOT_IMAGE=
SERVER_ID=
ALLOWED_CHANNEL_ID=
ALLOWED_ROLE_ID=
ALLOWED_USER_IDS=
DISCORD_TOKEN=
TRANSMISSION_USERNAME=
TRANSMISSION_PASSWORD=
```

</details>

Keep credentials out of the YAML and version control. Enter raw values in
individual editor fields. In a Compose `.env`, single-quote credentials as in
the sample and restrict file access to your account. Docker administrators can
inspect container variables. For file credentials, use the [standalone secrets
template](#optional-docker-secrets) and omit the last three variables.

### Optional variables

| Variable | Default | Effect |
| --- | --- | --- |
| `TRANSMISSION_HOST` | `transmission` | Private DNS name or IPv4 address, without a scheme, port or path |
| `TRANSMISSION_PROTOCOL` | `http` | Use `https` for [verified TLS](#private-networking-and-optional-tls) |
| `TRANSMISSION_PORT` | Automatic | 9091 over HTTP or 443 over HTTPS. Set a number for a different port. |
| `OPERATOR_USER_IDS` | All allowed users | Use a subset of `ALLOWED_USER_IDS` for selected operators or `none` for read-only mode. |
| `ALLOWED_DOWNLOAD_DIRS` | Empty | Comma-separated [writable mount targets](#optional-download-destinations) inside Transmission, e.g. `/downloads,/movies`. Empty disables custom destinations. |
| `DEFAULT_DOWNLOAD_DIR` | Transmission default | Optional fallback from the allowed targets |
| `BOT_PULL_POLICY` | `always` | Check the registry on redeploy. Use `never` for a local build. |

You can also change the [resource and log defaults](#resource-and-log-defaults)
in the same stack editor. No extra Compose file is needed.

### Updating an existing deployment

Keep the existing stack name. Older CLI deployments used
`transmission-discord-bot-local`. If that is your project's name, set
`COMPOSE_PROJECT_NAME=transmission-discord-bot-local` before using the new
template. If you have an old override file, transfer any required settings to
the selected template and retire the override before deploying.

The supplied Compose file defaults to [`pull_policy: always`](https://docs.docker.com/reference/compose-file/container-spec/#pull_policy).
When using your own stack, add that setting alongside the bot's `image` key.
For each redeploy run the following command, substituting your service name.

```sh
docker compose up -d --no-deps --no-build bot
```

Docker checks the registry for the selected tag and reuses cached layers.
[`compose up`](https://docs.docker.com/reference/cli/docker/compose/up/) recreates
the bot when its image or service configuration changes. There is no need to
remove the container or delete images. A restart alone reuses the old image.
Use `:codex-test` for branch builds or `:latest` for stable releases. A fixed
version or `:sha-<commit>` stays on the selected tag. For a local build set
`BOT_PULL_POLICY=never` and rebuild explicitly.

## Access model

**Permission change on upgrade** — If `OPERATOR_USER_IDS` is missing or empty,
everyone in `ALLOWED_USER_IDS` can now use all commands after the guild, channel
and role checks. Set `OPERATOR_USER_IDS=none` before upgrading to keep a
read-only deployment. To limit writes, list only the allowed users who can
modify torrents. Invalid entries and IDs outside the allowlist stop startup.

Use a dedicated Discord application with public installation disabled, a private
channel, a dedicated role and an explicit list of individual Discord IDs. Use
guild installation with the `bot` and `applications.commands` scopes. Give the
bot only the channel permissions needed to view the channel, send messages and
embed links. It uses only the Guilds intent.

The guild command is registered with [default member permissions set to zero](https://docs.discord.com/developers/interactions/application-commands#permissions).
In the server's integration settings, explicitly allow the dedicated role to
use `/torrents` in the selected channel. Check inherited permissions on the
channel. Discord administrators can still see commands. The bot applies its
own checks to administrators as well.

All checks must pass. The member and role come from the current Discord interaction.
Replies are [ephemeral](https://docs.discord.com/developers/interactions/receiving-and-responding)
from the initial acknowledgement. Mentions are disabled. Discord processes command
inputs and responses, and recipients can copy them. Avoid submitting secrets,
private tracker URLs, passwords or sensitive torrent names to Discord.

| Command | Access | Effect |
| --- | --- | --- |
| `/torrents help` | Reader | Show the caller's available commands |
| `/torrents list [page]` | Reader | Ten torrents per page with sanitized names, state and progress |
| `/torrents add url:<magnet-or-hash> [destination:<path>]` | Operator | Add a public magnet or v1 hex hash to an approved destination or the default |
| `/torrents pause id:<id>` | Operator | Stop a single torrent |
| `/torrents resume id:<id>` | Operator | Start a stopped torrent |
| `/torrents remove id:<id>` | Operator | Request a private confirmation code |
| `/torrents remove id:<id> confirm:<code>` | Operator | Remove that torrent and keep its files |

A removal code expires after 60 seconds and is bound to the user, torrent ID and
info hash. A new request replaces the prior code. A confirmation attempt consumes
it. Restarting clears all pending codes. The bot never deletes downloaded files.

### Adding a torrent

Paste a public magnet link or a 40-digit hexadecimal info hash into `url`.
The bot enforces the [Discord string option limit](https://docs.discord.com/developers/interactions/application-commands#application-command-object-application-command-option-structure)
of 6000 characters before parsing. A magnet must contain one `xt=urn:btih:…`
with 40 hexadecimal digits or 32 Base32 characters. Both formats are
case-insensitive. A [hybrid v1/v2 magnet](https://www.bittorrent.org/beps/bep_0009.html)
can also contain a v2 topic. The bot uses only v1. It rejects v2-only links,
duplicate v1 topics, malformed encodings, standalone HTTP(S) URLs and file paths.

These illustrative inputs produce the same RPC request.

```text
0123456789abcdef0123456789abcdef01234567
magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567
magnet:?dn=Example&xt=urn:btih:AERUKZ4JVPG66AJDIVTYTK6N54ASGRLH&tr=udp%3A%2F%2Ftracker.invalid%3A80
```

The RPC filename is always `magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567`
for these examples. Magnet parameters cannot set the destination.
The bot never resolves or fetches URLs in the pasted text. **Discord receives
the original input before the bot can filter it.** If the link contains a
private tracker passkey or other sensitive metadata, submit the hex hash alone.

The bot distinguishes [new and duplicate torrents](https://github.com/transmission/transmission/blob/4.0.6/docs/rpc-spec.md#34-adding-a-torrent)
from the daemon's reply. A new torrent gets a private snapshot with its ID,
sanitized name, state and progress, using the same display as `/torrents list`.
While metadata is pending the bot can repeat the status read twice at one-second
intervals. It checks the ID and info hash before displaying any details. If the
read fails, the confirmation and ID remain visible. A duplicate gets a separate
message with the existing ID. If the add request times out, check
`/torrents list` before retrying.

### Optional download destinations

For a Transmission mapping such as `/srv/media/films:/movies`, use the
container target `/movies`. Keep host paths, configuration, watch directories
and secret mounts out of the list. Only include dedicated download directories
that Transmission can write to. For example, with two writable mounts, set
these values in the stack environment or private `.env`.

```dotenv
ALLOWED_DOWNLOAD_DIRS=/downloads,/movies
DEFAULT_DOWNLOAD_DIR=/downloads
```

Before deploying, run this check on the Docker host with the updated image
already pulled or built. Replace `transmission` with the Transmission container
name and `bot` with the bot service name.

```sh
docker inspect --type container --format '{{range .Mounts}}{{.Type}} {{.RW}} {{println (json .Destination)}}{{end}}' transmission |
  docker compose run --rm --no-deps --pull never -T bot --check-destinations
```

Expect `Download destinations OK`. The [Docker mount data](https://docs.docker.com/engine/storage/bind-mounts/#use-a-bind-mount)
includes the target and read/write flag. The command filters out host paths
and checks every configured target against writable bind mounts or volumes.
Check the Transmission process's filesystem permissions separately. Repeat
after changes to mounts or settings and recreate the bot. The running bot
relies on the configured list. Transmission RPC cannot enumerate Docker mounts,
and the bot needs neither access to the Docker socket nor any download volumes.

```text
/torrents add url:0123456789abcdef0123456789abcdef01234567 destination:/movies
```

Use an exact, case-sensitive target. The list supports up to 64 absolute paths
of up to 255 characters each. Use letters, digits, underscores, hyphens and
internal spaces or dots in each component. Subdirectories require a separate
mount and list entry. Unknown or omitted paths select the configured fallback.
If it is empty, the bot omits `download-dir` so Transmission uses its own default.
An invalid list or a fallback outside that list prevents startup.

The command has no choices or autocomplete. Discord receives the value you type.
Only after a successful new addition with a supplied destination does the
operator get a private message indicating whether the request matched or the
fallback was selected. It never echoes paths. The bot checks the allowlist again
before sending RPC and never probes user-supplied paths. Duplicates stay in place.

### Tracker policy

The bot discards all supplied trackers (`tr`), display names (`dn`), web seeds
(`ws`), alternate sources (`as`, `xs`), peer addresses (`x.pe`) and other
parameters. This includes public trackers. A tracker hostname can resolve
differently inside Transmission's network, potentially directing requests at
internal services ([SSRF](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)).
Even a public tracker sees the connecting IP and receives the
[info hash and peer ID](https://www.bittorrent.org/beps/bep_0003.html#trackers).
Configure any trusted trackers and outbound network restrictions directly on
the Transmission side. Without peer discovery such as DHT or a suitable
tracker, metadata retrieval can stall.

## Deployment and trust boundaries

Compose forwards only the named bot variables. Variables exported in the shell
can take precedence over `.env`. Protect backups and rotate any credentials
exposed in logs or shared configuration. Use `docker compose config --quiet`
for validation. Never share raw Compose configuration or inspection output.

### Optional Docker secrets

For [file credentials](https://docs.docker.com/compose/how-tos/use-secrets/),
deploy [compose.secrets.yaml](compose.secrets.yaml) **on its own**. Paste it
into the editor or save it as your deployment's `compose.yaml`. With the
original filename, use `docker compose -f compose.secrets.yaml` for every
Compose command. Supply the image and the four Discord ID settings. Omit
`DISCORD_TOKEN`, `TRANSMISSION_USERNAME` and `TRANSMISSION_PASSWORD`.

The template reads three files from `BOT_SECRETS_PATH` (default `./secrets`).
For a remote stack editor, choose an absolute directory on the Docker host
that the manager can mount. On a standard Linux Docker Engine, prepare each
file with one raw value, without quotes.

```sh
umask 077
mkdir -m 700 secrets
nano secrets/discord_token
nano secrets/transmission_username
nano secrets/transmission_password
chmod 400 secrets/discord_token secrets/transmission_username secrets/transmission_password
sudo chown 10001:10001 secrets/discord_token secrets/transmission_username secrets/transmission_password
```

The template sets `BOT_SECRETS_DIR=/run/secrets` inside the container.
Missing or unsafe files block startup. Recreate the bot after rotating
credentials. See [the server guide](TEST-SERVER.md) for user namespace and
migration checks.

### Resource and log defaults

These [service settings](https://docs.docker.com/reference/compose-file/container-spec/)
are applied by Compose. To change one, set just that variable in the stack or
shell and redeploy. For example, `BOT_MEM_LIMIT=384m` raises the memory limit.
The variables in this table stay outside the bot's environment.

| Stack variable | Default | Docker setting |
| --- | --- | --- |
| `BOT_PIDS_LIMIT` | `64` | Process limit |
| `BOT_MEM_LIMIT` | `256m` | Memory limit |
| `BOT_CPUS` | `1.0` | CPU quota |
| `BOT_NOFILE` | `256` | Soft and hard limits on open file descriptors |
| `BOT_LOG_MAX_SIZE` | `5m` | Maximum size of each [local log file](https://docs.docker.com/engine/logging/drivers/local/) |
| `BOT_LOG_MAX_FILE` | `3` | Number of log files to keep |

The service runs as UID/GID 10001 with a read-only root filesystem. Core
dumps are disabled. Keep the security options in place when copying the service.

### Private networking and optional TLS

Connect the bot and the RPC service to a common trusted
[Docker network](https://docs.docker.com/compose/how-tos/networking/). In the
same stack, the default network usually works. For a separate stack, uncomment
the `networks` block at the bottom of the selected template and replace
`your_existing_network` with the actual private network name. The bot also
needs outbound access to Discord. Leave the RPC port unpublished.

Use the RPC service's network name. `localhost` points to the bot itself.
If Transmission shares the network namespace of a VPN service such as
`gluetun`, set `TRANSMISSION_HOST=gluetun`. HTTP sends credentials and data
in cleartext. Use it only on a trusted isolated network.

For HTTPS set `TRANSMISSION_PROTOCOL=https` and use a `TRANSMISSION_HOST`
covered by the server certificate. The system trust store is used by default.
For a private CA, uncomment the three lines under `Private CA` in the
template. Replace `/absolute/path/rpc-ca.crt` with the host path to the
public CA certificate. The bot reads the mounted certificate through
`TRANSMISSION_CA_FILE`. Keep private keys off the bot.

A TLS failure stops the request. The bot never starts an HTTP or HTTPS
server. Discord continues to use encrypted connections.

The bot runs without published ports, inbound services, host networking, writable
host volumes, Docker capabilities or a Docker socket. Compose limits memory, CPU,
processes, file descriptors and logs. The bot uses outbound Discord HTTPS/WSS, DNS
and a private RPC endpoint at `/transmission/rpc`. Only private RFC 1918 IPv4 and loopback addresses
are accepted. The selected address is pinned per operation. Redirects, compressed
RPC responses and responses over 4 MiB are rejected. The bot checks RPC methods
and arguments before sending, including the read-only probe.

Compose does not install an outbound firewall. Enforce egress rules on the host
or gateway and keep the RPC endpoint inaccessible from public networks. Protect
the path between any TLS proxy and Transmission. Transmission itself can contact
peers and trackers. Its network, storage permissions, download quota and access
controls are separate from the bot. Everyone allowed to list torrents can see
the same library. Use a dedicated Transmission instance for isolation.

Run one replica. Admission limits and confirmation state are local to the process.
Each user may start one command every five seconds, up to 20 accepted commands
per minute across the instance. At most two reads or one exclusive mutation
can run. Excess operations are rejected immediately. Check state after any
timeout before retrying.

## Local checks and development

For local builds set `BOT_IMAGE=transmission-discord-bot:1.0.3-local` and
`BOT_PULL_POLICY=never` in the shell or `.env`. Run the following from the project root
after preparing the configuration and credentials.

```sh
docker compose config --quiet
docker build --pull -t transmission-discord-bot:1.0.3-local .
docker compose run --rm --no-deps bot --check
docker compose run --rm --no-deps bot --check-config
docker compose run --rm --no-deps bot --check-transmission
```

The first two application checks run offline. The last reads the RPC session
and verifies the torrent list without reading the Discord token or printing data.
The image includes all locked runtime dependencies. No startup package installation
is needed. See [TEST-SERVER.md](TEST-SERVER.md) before switching the live bot.

When upgrading, pull or rebuild the image and recreate the bot. At startup it
syncs guild commands and reads back both options from Discord.
Look for `Discord confirmed /torrents add url max_length=6000 and optional destination` in the logs.
The offline `--check` command cannot confirm remote registration.

For source development use Python 3.12 and Poetry 2.5.1. Existing regular,
private files in the project's `secrets/` directory take precedence over
environment values. Do not copy production credentials to a development machine.

```sh
poetry sync
poetry check --lock --strict
poetry run python -m compileall -q src tests
poetry run ruff check src tests
poetry run ruff format --check src tests
poetry run python -m unittest discover -s tests -v
poetry run python src/main.py --check
```

The application loads only approved commands. New extensions must declare
their access class in `src/utils/access.py` and allowed outbound operations in
`src/utils/rpc.py`. The locked client versions matter for the HTTP transport
hook and Discord permission serialization. Run the tests and a private staging
check before updating either library.

## Publishing from a fork

Create a public `transmission-discord-bot` repository on Docker Hub. Enable
GitHub Actions in the fork and configure the repository variable
`DOCKERHUB_NAMESPACE` plus the secrets `DOCKER_USERNAME` and `DOCKER_PASSWORD`
(a Docker Hub access token with read and write permissions). Never upload
Discord or Transmission credentials to GitHub. If the namespace is unset,
the Docker Hub push job is skipped.

Pushes to `codex-test` run checks and publish preview tags `codex-test` and
`sha-<full-commit-id>` for Linux amd64 and arm64. Preview builds leave
`latest` unchanged. To publish a stable version, merge the tested workflow
into the default branch and publish a non-prerelease GitHub release tagged
`vX.Y.Z` matching `project.version`. This publishes `X.Y.Z` and `latest` on
Docker Hub. The separate GHCR workflow also runs on published releases.
Local builds do not publish.

[Changelog](CHANGELOG.md) · [MIT license](LICENSE)

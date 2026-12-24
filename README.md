# Transmission Discord Bot 1.0.3

A self-hosted Discord application for one guild, one channel and one Transmission instance.
This [fork](https://github.com/philippo-bosco/transmission-discord-bot) is based on
[Iolar Demartini Junior's original project](https://github.com/demartini/transmission-discord-bot).

**[Guida italiana di migrazione, configurazione e verifica sul server](TEST-SERVER.md)**

## Quick start with a Docker Hub image

The image targets Linux amd64 and arm64. The bot needs a running Transmission
instance with RPC authentication and a Discord application. No VPN or reverse
proxy is required on a trusted local network.

1. Copy `compose.yaml` and `.env.sample` into a new directory. Copy `.env.sample`
   to `.env` and set `BOT_IMAGE` to a published Docker Hub image such as
   `<namespace>/transmission-discord-bot:<version>`. Replace both placeholders.
2. Set the guild, channel, role and user IDs below. Leave operators empty for
   the initial read-only test. Create the three secret files described below.
3. Set `TRANSMISSION_HOST` to a reachable service name or private IPv4 address.
   For separate Compose projects, see the shared network example below.
4. Pull the image and run the checks. Stop any previous bot using the same
   Discord token before the `up` step.

```sh
docker compose config --quiet
docker compose pull bot
docker compose run --rm --no-deps bot --check-config
docker compose run --rm --no-deps bot --check-transmission
docker compose up -d --no-build bot
docker compose logs --tail=50 bot
```

## Access model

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

| Setting in `.env` | Required value |
| --- | --- |
| `SERVER_ID` | Guild ID |
| `ALLOWED_CHANNEL_ID` | Exact channel ID. Threads and DMs are excluded |
| `ALLOWED_ROLE_ID` | Dedicated role ID other than @everyone |
| `ALLOWED_USER_IDS` | Comma-separated user IDs, at most 128 |
| `OPERATOR_USER_IDS` | Optional subset of the previous list. Empty enables read-only mode |
| `TRANSMISSION_HOST` | Private hostname or IPv4 address. Compose defaults to `transmission` |
| `TRANSMISSION_PROTOCOL` | `http` for a trusted private network, `https` for verified TLS |
| `TRANSMISSION_PORT` | Optional override. Leave empty for 9091 over HTTP or 443 over HTTPS |

All checks must pass. The member and role come from the current Discord interaction.
Replies are [ephemeral](https://docs.discord.com/developers/interactions/receiving-and-responding)
from the initial acknowledgement. Mentions are disabled. Discord processes command
inputs and responses, and recipients can copy them. Avoid submitting secrets,
private tracker URLs, passwords or sensitive torrent names to Discord.

| Command | Access | Effect |
| --- | --- | --- |
| `/torrents help` | Reader | Show the caller's available commands |
| `/torrents list [page]` | Reader | Ten torrents per page with sanitized names, state and progress |
| `/torrents add url:<magnet-or-hash>` | Operator | Add a public magnet or v1 hex hash to the default Transmission destination |
| `/torrents pause id:<id>` | Operator | Stop a single torrent |
| `/torrents resume id:<id>` | Operator | Start a stopped torrent |
| `/torrents remove id:<id>` | Operator | Request a private confirmation code |
| `/torrents remove id:<id> confirm:<code>` | Operator | Remove that torrent and keep its files |

A removal code expires after 60 seconds and is bound to the user, torrent ID and
info hash. A new request replaces the prior code. A confirmation attempt consumes
it. Restarting clears all pending codes. The bot rejects download path overrides
and data deletion.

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

Only `magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567`
reaches Transmission. The RPC guard independently rejects extra parameters.
The bot never resolves or fetches URLs in the pasted text. **Discord receives
the original input before the bot can filter it.** If the link contains a
private tracker passkey or other sensitive metadata, submit the hex hash alone.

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

Use the supplied `compose.yaml` on Linux with Docker Compose v2 and BuildKit.
The [server guide](TEST-SERVER.md) covers the exact steps, file permissions and
private CA configuration. The three [Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/)
are `secrets/discord_token`, `secrets/transmission_username` and
`secrets/transmission_password`. Keep one value per file. On Linux they must
belong to the runtime UID (10001 in Compose), with mode 0400. Use a secret
directory accessible only to the deployer. Docker administrators and privileged
host users remain trusted. Protect backups and rotate any credentials previously
present in logs, version control or shared configuration.

On Linux with a standard Docker Engine installation, prepare the files in a
new directory. Store one raw value per file without quotes.

```sh
umask 077
mkdir -m 700 secrets
nano secrets/discord_token
nano secrets/transmission_username
nano secrets/transmission_password
chmod 400 secrets/discord_token secrets/transmission_username secrets/transmission_password
sudo chown 10001:10001 secrets/discord_token secrets/transmission_username secrets/transmission_password
```

### Private networking and optional TLS

For service discovery, connect the bot and the RPC service to a common
[Docker network](https://docs.docker.com/compose/how-tos/networking/). In separate
Compose projects, create a `compose.override.yaml` alongside the bot's Compose
file and replace the example network name with an existing trusted network.

```yaml
networks:
  default:
    external: true
    name: your_existing_network
```

Use the other service's network name, since `localhost` points to the bot
container itself. If Transmission shares another service's network namespace,
use that service's name. You can avoid publishing the RPC port on the host.
HTTP sends the RPC credentials and payload in cleartext. Only use it on a
trusted isolated network. For TLS, set the following values in the bot service
and use a certificate valid for the configured name.

```yaml
services:
  bot:
    environment:
      TRANSMISSION_PROTOCOL: https
      TRANSMISSION_HOST: rpc.example.internal
      TRANSMISSION_PORT: "443"
```

The client uses the system trust store or an optional mounted CA at
`TRANSMISSION_CA_FILE`. A TLS failure stops the request. The bot never starts
an HTTP or HTTPS server. Discord continues to use encrypted connections.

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

For local builds use the local image tag in `.env.sample` and run the following
from the project root after preparing the configuration and secrets.

```sh
docker compose config --quiet
docker compose build --pull bot
docker compose run --rm --no-deps bot --check
docker compose run --rm --no-deps bot --check-config
docker compose run --rm --no-deps bot --check-transmission
```

The first two application checks run offline. The last reads the RPC session
and verifies the torrent list without reading the Discord token or printing data.
The image includes all locked runtime dependencies. No startup package installation
is needed. See [TEST-SERVER.md](TEST-SERVER.md) before switching the live bot.

When upgrading, pull or rebuild the image and recreate the bot. At startup it
syncs guild commands and reads back the registered `url` option from Discord.
Look for `Discord confirmed /torrents add url max_length=6000` in the logs.
The offline `--check` command cannot confirm remote registration.

For source development use Python 3.12 and Poetry 2.5.1. The source defaults to
the project's `secrets/` directory and the invoking user's UID. Do not copy
production credentials to a development machine.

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

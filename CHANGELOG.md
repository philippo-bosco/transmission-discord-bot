# Changelog

## v1.0.3 - Unreleased

- Provide one copyable Compose template with explicit stack variables, a
  private `transmission:9091` default and optional resource and log settings.
  Stack editors can supply all required values without a local `.env` file.
- For file credentials use `compose.secrets.yaml` on its own. CI checks the
  README example and both templates. Keep the existing project name when
  upgrading. Build local images with `docker build` before deploying.
- Forward the optional `/torrents add` destination directly to Transmission
  after validating its syntax. Remove the bot's path list, default directory
  setting and Docker mount check. Omitted or malformed paths use Transmission's
  default. Report the directory match privately after a new addition without
  displaying paths. Transmission controls directory creation and write access.
- **Access change** — Missing or empty `OPERATOR_USER_IDS` now grants operator
  access to all allowed users. Set `none` to retain read-only access or provide
  an explicit subset of the allowlist.
- Distinguish added, duplicate, rejected and unconfirmed torrent requests.
  Include a private status snapshot for the new torrent and preserve the
  confirmation if the status read fails.
- Check the configured registry tag on Compose redeploys. Support local builds
  with `BOT_PULL_POLICY=never`.
- Build a self-contained Python 3.12 image with locked runtime dependencies, an
  explicit virtual environment entry point and offline tests before tagging.
- Add a local Compose project and read-only Transmission connection check.
- Upgrade to interactions.py 6 and transmission-rpc 7.0.13. Register commands
  before login and run blocking RPC calls outside the Discord event loop.
- Correct progress and status displays, paginate torrent lists and validate IDs.
- Require a guild, channel, role and user allowlist. Separate operators from
  readers, cap concurrency and send ephemeral replies without mentions.
- Accept full and minimal magnets up to 6000 characters in `/torrents add`,
  including Base32 v1 topics and hybrid links. Keep support for bare hex hashes.
  Forward only a normalized v1 magnet without trackers or other parameters.
- Verify the registered Discord option length after guild sync at startup.
- Bind removal to a one-time confirmation and always keep downloaded files.
- Use authenticated HTTP on trusted private networks by default. Support
  optional verified HTTPS with a custom CA and no protocol fallback.
- Validate owner-only credential files and RPC requests. Reject
  redirects and oversized responses.
- Run with a read-only filesystem, dropped capabilities, no published ports,
  bounded resources and console logs without arguments or service credentials.
- Publish opt-in Docker Hub builds for amd64 and arm64. Separate the codex-test
  preview tag from stable release tags.

## v1.0.2 - 2025-05-25

### 📦 Other

- chore(main): release v1.0.1
- chore(docker): improve Dockerfile build efficiency
- chore(release): 1.0.2

## v1.0.1 - 2025-05-25

### 📦 Others

- build(deps): bump actions/checkout from 4.1.6 to 4.1.7
- build(deps): bump certifi from 2024.2.2 to 2024.7.4
- build(deps): bump docker/setup-qemu-action from 3.0.0 to 3.2.0
- build(deps): bump docker/setup-buildx-action from 3.3.0 to 3.6.1
- build(deps): bump docker/build-push-action from 5.3.0 to 6.7.0
- Merge pull request #14 from demartini/dependabot/github_actions/docker/setup-qemu-action-3.2.0
- Merge pull request #15 from demartini/dependabot/github_actions/docker/setup-buildx-action-3.6.1
- build(deps): bump aiohttp from 3.9.5 to 3.11.0b0
- Merge pull request #18 from demartini/dependabot/github_actions/docker/build-push-action-6.7.0
- Merge branch 'main' into dependabot/pip/aiohttp-3.11.0b0
- Merge pull request #19 from demartini/dependabot/pip/aiohttp-3.11.0b0
- Merge branch 'main' into dependabot/pip/certifi-2024.7.4
- Merge pull request #7 from demartini/dependabot/pip/certifi-2024.7.4
- Merge branch 'main' into dependabot/github_actions/actions/checkout-4.1.7
- Merge pull request #2 from demartini/dependabot/github_actions/actions/checkout-4.1.7
- build(deps): bump urllib3 from 2.2.1 to 2.2.2
- Merge branch 'main' into dependabot/pip/urllib3-2.2.2
- Merge pull request #4 from demartini/dependabot/pip/urllib3-2.2.2
- chore(dependabot): add pip support to dependabot config
- build(deps): bump docker/build-push-action from 6.7.0 to 6.17.0
- build(deps): bump docker/metadata-action from 5.5.1 to 5.7.0
- build(deps): bump docker/setup-buildx-action from 3.6.1 to 3.10.0
- build(deps): bump actions/checkout from 4.1.7 to 4.2.2
- build(deps): bump colorlog from 6.8.2 to 6.9.0
- Merge pull request #29 from demartini/dependabot/pip/colorlog-6.9.0
- Merge branch 'main' into dependabot/github_actions/actions/checkout-4.2.2
- Merge pull request #24 from demartini/dependabot/github_actions/actions/checkout-4.2.2
- Merge branch 'main' into dependabot/github_actions/docker/setup-buildx-action-3.10.0
- Merge pull request #23 from demartini/dependabot/github_actions/docker/setup-buildx-action-3.10.0
- build(deps): bump python-dotenv from 1.0.1 to 1.1.0
- Merge branch 'main' into dependabot/github_actions/docker/build-push-action-6.17.0
- build(deps): bump docker/setup-qemu-action from 3.2.0 to 3.6.0
- Merge pull request #20 from demartini/dependabot/github_actions/docker/build-push-action-6.17.0
- Merge branch 'main' into dependabot/github_actions/docker/metadata-action-5.7.0
- Merge pull request #21 from demartini/dependabot/github_actions/docker/metadata-action-5.7.0
- Merge branch 'main' into dependabot/github_actions/docker/setup-qemu-action-3.6.0
- Merge pull request #22 from demartini/dependabot/github_actions/docker/setup-qemu-action-3.6.0
- Merge branch 'main' into dependabot/pip/python-dotenv-1.1.0
- Merge pull request #25 from demartini/dependabot/pip/python-dotenv-1.1.0
- build(deps): bump transmission-rpc from 7.0.6 to 7.0.11
- Merge pull request #27 from demartini/dependabot/pip/transmission-rpc-7.0.11
- build(deps): bump discord-py-interactions from 5.12.1 to 5.14.0
- Merge pull request #26 from demartini/dependabot/pip/discord-py-interactions-5.14.0
- build(deps-dev): bump ruff from 0.4.4 to 0.11.11
- Merge pull request #28 from demartini/dependabot/pip/ruff-0.11.11
- chore(release): 1.0.1
- chore(ci): add release workflow and changelog file

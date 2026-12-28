# NodeGuard — Centralized Node Management Panel for PasarGuard and Rebecca

NodeGuard is a lightweight, self-contained web panel (FastAPI + SQLite) that connects node servers to a central panel using an **outbound-only** model. A Python agent (standard library only) is installed on each server; it discovers **PasarGuard** (Docker) and **Rebecca** (systemd binary or Docker) nodes, reports server/node resources and traffic, and provides full control from the browser (start/stop/restart, node deletion, logs, shell, traffic caps, and time limits).

- Complete Persian (RTL) UI with no CDN or external resources (Vazirmatn fonts are bundled locally in `panel/static/fonts/`).
- **Bilingual Persian/English UI:** a language switcher on the login/setup screens and in the top bar. Persian is the default, right-to-left, using Vazirmatn; English is left-to-right using the operating system's system font (no extra fonts or libraries, no network requests). All English translations live inside `app.js`, and the selected language is stored in the browser's `localStorage`.
- Simple login page: the title "Node management panel" appears under the NodeGuard name, and the explanatory text below the login card has been removed.
- **Mobile-friendly UI:** on phones and small tablets (≤900px) tables become stacked, labelled cards instead of scrolling sideways, touch targets and form inputs are enlarged (16px inputs prevent iOS zoom, safe-area insets keep the bottom navigation clear of notches), and the page never scrolls horizontally. Desktop keeps the full table layout.
- **One-command updates (`nodeguard update`):** from 1.1 onwards, `sudo nodeguard update` checks GitHub for the latest release, shows download progress, backs up the database and code, updates in place while keeping the password, secret path and all data, verifies the new version and rolls back automatically on failure. `nodeguard status` summarizes the installation and any agents that still need updating.
- Agents connect **only from the node server to the panel**; no inbound port needs to be opened on node servers.
- **Secret panel path** (e.g. `https://panel.example.com/ng-a1b2c3d4e5f6`): every part of the panel is served only under that path, and every other URL returns a plain 404.
- One-line interactive installation from GitHub: asks for the port, secret path, HTTP or domain + automatic HTTPS (Caddy + Let's Encrypt), and a one-time 15-minute setup token to set the admin password. Login is password-only (no username required).
- Versions: panel `1.1`, agent `1.1`, 198 automated tests (115 agent tests + 83 panel tests, including 37 CLI tests). See [Updating](#updating) for the `nodeguard update` command and the one-time installer step for 1.0 and earlier 1.1 installations without the CLI.

---

## Table of Contents

1. [Architecture](#architecture)
2. [Requirements](#requirements)
3. [Panel Installation](#panel-installation)
4. [Paths and Services](#paths-and-services)
5. [Login and Initial Security](#login-and-initial-security)
6. [Adding a Server and Installing the Agent](#adding-a-server-and-installing-the-agent)
7. [Node Discovery](#node-discovery)
8. [Traffic Measurement and Reset](#traffic-measurement-and-reset)
9. [Traffic Limits, Expiry, and Automatic Behavior](#traffic-limits-expiry-and-automatic-behavior)
10. [Panel Controls and Features](#panel-controls-and-features)
11. [Settings](#settings)
12. [HTTPS and Reverse Proxy](#https-and-reverse-proxy)
13. [Updating](#updating)
14. [Backup and Restore](#backup-and-restore)
15. [Troubleshooting](#troubleshooting)
16. [Removal and Cleanup](#removal-and-cleanup)
17. [Running the Tests](#running-the-tests)
18. [Project Structure](#project-structure)
19. [Security Notes](#security-notes)

---

## Architecture

```
+--------------------------- Panel server ------------------------+
|  nodeguard-panel.service  (uvicorn / FastAPI, port 8080)        |
|  SQLite WAL at /var/lib/nodeguard/nodeguard.db                  |
|  / -> bilingual SPA  |  /install.sh  |  /agent.py              |
+-------------------------------▲---------------------------------+
                                │  HTTPS/HTTP (outbound from node)
              ┌─────────────────┼─────────────────┐
              │                 │                 │
    +---------+-------+ +-------+-------+ +-------+-------+
    | server A        | | server B        | | server C      |
    | nodeguard-agent | | nodeguard-agent | | nodeguard-agent|
    | PasarGuard /    | | PasarGuard /    | | PasarGuard /  |
    | Rebecca nodes   | | Rebecca nodes   | | Rebecca nodes |
    +-----------------+ +-----------------+ +---------------+
```

- By default, the agent reads Xray traffic counters every 3 seconds and sends a heartbeat to the panel every 10 seconds (both are configurable in panel settings: `sample_interval` between 1 and 10 seconds, and `push_interval` between 2 and 60 seconds). Because Xray counters are cumulative, reducing the sampling frequency does not change the total traffic; it only reduces the load on the node server.
- In response to each heartbeat, the panel returns the current policies (`policies`) and pending commands (`commands`). The agent executes commands in a separate thread and reports the result in the next heartbeat.
- No inbound port is opened on node servers, and the panel never connects directly to nodes.
- The agent uses `docker`, `systemctl`, `journalctl`, and `/proc` for discovery and control, and runs as `User=root`.

---

## Requirements

**Panel server (Ubuntu 22.04+ / Debian 12+ recommended):**

- Linux with systemd, root access, `curl`, Python 3.9 or newer, and `venv` support (the script tries to install `python3-venv` if missing).
- Outbound Internet access to install `fastapi==0.115.6` and `uvicorn==0.34.0` from pip (or set `PIP_INDEX_URL`).
- One free port (default 8080); if the panel sits behind an HTTPS reverse proxy, you can bind it to loopback only with `--host 127.0.0.1`.

**Node servers (on each server):**

- Linux with systemd, Python 3.8+, `curl`, and root access.
- Docker and the `docker` CLI if there are Docker nodes (the agent installer does not need to install Docker).
- No inbound ports need to be opened.

---

## Panel Installation

### Option 1: Interactive `install.sh` script (recommended)

```bash
curl -fsSL https://raw.githubusercontent.com/onlyoneiliya/NodeGuard/main/install.sh | sudo bash
```

Or from inside the project directory:

```bash
sudo bash install.sh
```

The questions asked in order (on a real terminal; each step announces what it does):

1. **Panel port** (default `8080`): if the port is already in use by another service, it shows the process name and asks again.
2. **Secret panel path** (e.g. `/ng-a1b2c3d4e5f6`): pressing Enter generates a random 16-character path; on reinstall, the existing path is the default. `/` means the root (no secret path).
3. **Access mode**: `1) Direct HTTP on the server IP` or `2) Domain + automatic HTTPS (Caddy + Let's Encrypt)`. In domain mode, you are also asked for the domain and, optionally, a Let's Encrypt email. The script checks the DNS record, installs Caddy from the official repository if needed, and writes the managed domain block into `/etc/caddy/Caddyfile` (initial backup: `/var/backups/nodeguard-caddyfile.orig`). The block proxies only `handle /PATH*` to the panel and answers every other URL with 404.

The panel is then installed with a **one-time 15-minute setup token** (no admin password is created in advance). The token is printed in the installer output and saved to `/root/nodeguard-setup-token.txt` (root-only, mode `600`). Open the panel URL, enter the token, and choose the admin password yourself. Creating the account invalidates the token, and future logins use only that password. If the token expires:

```bash
sudo nodeguard-setup-token            # fresh 15-minute token
sudo nodeguard-setup-token --ttl 600  # custom lifetime between 60 and 3600 seconds
```

`install.sh` options:

| Option | Description | Default |
|---|---|---|
| `--port PORT` | Panel port (1..65535). | `8080` |
| `--panel-path PATH` | Secret panel path; `/` means the root. | Fresh install: random `/ng-...`; reinstall: existing path |
| `--http` | Direct HTTP mode on `http://SERVER-IP:PORT/PATH`. | — |
| `--domain DOMAIN` | Domain + automatic HTTPS mode (Caddy + Let's Encrypt). | — |
| `--email EMAIL` | Optional Let's Encrypt account email. | No email |
| `--ttl SECONDS` | Setup token lifetime (60..3600). | `900` |
| `--public-url URL` | Stored public URL of the panel (the secret path is appended if missing). | Automatic |
| `--skip-dns-check` | Continue even if the domain's DNS does not point to this server. | Off |
| `--repo-slug OWNER/REPO` / `--ref REF` | GitHub repository and branch/tag to download the source from. | `onlyoneiliya/NodeGuard`@`main` |
| `--source-dir DIR` / `--archive FILE` | Install from a local directory or archive. | — |
| `--non-interactive` | No prompts; port 8080, HTTP, 15-minute token, random path (or existing path). | — |
| `--dry-run` | Only run checks and print the installation plan; change nothing. | — |

Domain-mode notes: ports `80` and `443` must be free or owned by the panel's own Caddy instance, and the domain's A record must point to the server IP. If, for example, port `443` is occupied by Xray or another service, the script stops without making any changes and prints a clear message; in that case use `--http` with a port and secret path, or free the port first. The default Caddy welcome page (if present) is removed only when the Caddyfile contains nothing except the stock `:80` block; custom user configuration is left untouched. Direct-to-IP HTTP requests and unknown Host headers also receive a plain 404, while HTTP requests for the domain are redirected to HTTPS.

### Option 2: Direct panel installation with `install-panel.sh`

Copy the `nodeguard/` directory to the server (e.g. with `scp`) and run from inside it:

```bash
sudo bash install-panel.sh --port 8080 --public-url http://SERVER_IP:8080 --base-path /my-secret-panel
```

Options:

| Option | Description | Default |
|---|---|---|
| `--public-url URL` | Public panel URL (starting with `http://` or `https://`); used to build the agent install command and stored in settings. If `--base-path` is set and the path is missing from the URL, it is appended automatically. | Empty |
| `--base-path PATH` | Secret panel path; all other paths return 404. Empty or `/` means the root. On reinstall without this option, the existing value from `/etc/nodeguard/panel.env` is kept. | Root |
| `--host ADDRESS` | Bind address for uvicorn. Use `127.0.0.1` behind Caddy/Nginx. | `0.0.0.0` |
| `--port PORT` | Panel bind port. | `8080` |
| `--setup-token` | Fresh install only: no admin is created and a one-time setup token is issued. If an admin already exists, the existing password/user is kept and the token file is removed. | Off |
| `--setup-ttl SEC` | Setup token lifetime (60..3600). | `900` |
| `--username NAME` | Admin username (install without `--setup-token`). | `admin` |
| `--password PASS` | Admin password (at least 8 characters, install without `--setup-token`). | Randomly generated |
| `--reset-password` | Reset the admin password on reinstall. | Off |
| `-h`, `--help` | Show help. | — |

The script:

1. Creates the `nodeguard` system user and copies the application to `/opt/nodeguard`.
2. Creates a virtualenv at `/opt/nodeguard/venv` and installs `fastapi` and `uvicorn`.
3. Creates `/var/lib/nodeguard` (owned by `nodeguard`, mode 750) and `/etc/nodeguard/panel.env` (containing `NODEGUARD_BASE_PATH`).
4. Initializes the database, creates the admin user or setup token, and stores `--public-url` in settings.
5. Creates, enables, and restarts `nodeguard-panel.service` and health-checks `http://HOST:PORT/BASE_PATH/`.
6. Installs `/usr/local/bin/nodeguard-setup-token` (issues a new setup token) and `/usr/local/bin/nodeguard` (the `update`, `status` and `version` command-line tool).

If a password is generated without `--setup-token`, it is printed once in the output and saved to `/root/nodeguard-admin-password.txt` (mode 600). Re-running the script on an existing installation does not change the existing password, user, or secret path, and prints `Password: unchanged`; use `--reset-password` or the "Change password" section in panel settings to change it.

After installation (assuming the secret path `/my-secret-panel`):

```bash
systemctl status nodeguard-panel
journalctl -u nodeguard-panel -f
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/my-secret-panel/   # 200
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/                   # 404
```

If a firewall (e.g. UFW) is active and the panel is accessed directly from the Internet:

```bash
ufw allow 8080/tcp
```

> Recommendation: for Internet access, put the panel behind HTTPS and do not expose port 8080 publicly (see [HTTPS and Reverse Proxy](#https-and-reverse-proxy)).

### Secret panel path (`NODEGUARD_BASE_PATH`)

- The value is stored in `/etc/nodeguard/panel.env` as `NODEGUARD_BASE_PATH=/my-secret-panel` and validated in `panel/app/basepath.py`.
- Allowed format: segments separated by `/`, each segment containing English letters, digits, and `. _ ~ -` (must start with a letter or digit, max 64 characters each), with the whole path at most 160 characters. Empty or `/` means the root. An invalid value causes a clear error at install time or `RuntimeError: invalid NODEGUARD_BASE_PATH` when the panel starts.
- Everything (the UI, `/assets/*`, fonts, `/api/*`, `/install.sh`, and `/agent.py`) is available only under that path, and every URL outside it receives a plain 404 (`Not Found`) with `Cache-Control: no-store`. A request for the exact secret path is redirected with `307` to `<PATH>/` (preserving the query string).
- In domain mode, the Caddy block generated by `install.sh` proxies only `handle /PATH*` to `127.0.0.1:PORT` and returns `respond "Not Found" 404` for everything else. The stock Caddy package `:80` block (which showed the welcome page on the IP) is removed only when the Caddyfile has no other custom configuration; in that case a `:80` block is also added inside the managed block so HTTP requests with the IP as Host or an unknown Host get a plain 404. HTTP requests for the domain still redirect to HTTPS, and custom Caddy configuration is left untouched.
- The UI learns the secret path from `data-base` on the `<html>` tag (no inline script, CSP-friendly) and prefixes all fetches and icons with it; fonts are loaded relative to `styles.css`.
- **Changing the path on an existing installation:** `sudo bash install.sh --http --port 8080 --panel-path /new-secret` (or `sudo bash install-panel.sh --base-path /new-secret --port 8080 ...`). Because every URL outside the new path returns 404, **before switching the live panel path** you must update `panel_url` in `/etc/nodeguard-agent/config.json` on all connected agents to the new path and restart the agent service; otherwise agents will get 404s. The install command for agents created later from the panel automatically includes the secret path (`public_url` + `NODEGUARD_BASE_PATH`).
- **Important:** the secret path is only an obscurity layer; it is not a substitute for authentication, a strong password, and HTTPS.

---

## Paths and Services

**Panel:**

| Item | Path |
|---|---|
| Application code | `/opt/nodeguard` (panel in `/opt/nodeguard/panel`, agent in `/opt/nodeguard/agent`) |
| Virtualenv | `/opt/nodeguard/venv` |
| Data and database | `/var/lib/nodeguard/nodeguard.db` |
| Environment settings | `/etc/nodeguard/panel.env` |
| systemd service | `nodeguard-panel.service` |
| System user | `nodeguard` |
| Initial password file | `/root/nodeguard-admin-password.txt` |
| Setup token (only until used/expired) | `/root/nodeguard-setup-token.txt` (root-only, 600) |
| New-token helper | `/usr/local/bin/nodeguard-setup-token` |
| Update/status CLI | `/usr/local/bin/nodeguard` |
| Update backups and logs | `/var/backups/nodeguard/` (mode 700; database/code backups and installer logs mode 600) |

**Agent (on node servers):**

| Item | Path |
|---|---|
| Agent code | `/opt/nodeguard-agent/agent.py` (previous version kept as `agent.py.bak` during updates) |
| Configuration (0600) | `/etc/nodeguard-agent/config.json` |
| Persistent state (0600) | `/var/lib/nodeguard-agent/state.json` |
| systemd service | `nodeguard-agent.service` |
| Runs as user | `root` |

---

## Login and Initial Security

- Open the panel URL in a browser: `http://SERVER_IP:8080/PANEL_PATH/` (e.g. `http://SERVER_IP:8080/ng-a1b2c3d4e5f6/`). URLs without the secret path return 404.
- **Installed with a setup token (the `install.sh` default):** the "Initial setup" page opens; enter the one-time 15-minute token from the installer output or `/root/nodeguard-setup-token.txt` and choose the admin password yourself (at least 8 characters). Creating the account invalidates the token. If the token expires, run `sudo nodeguard-setup-token` for a new one.
- **Login is password-only** and no username is required (the admin account is named `admin` by default). The API still accepts an optional `username` field; if multiple users exist in the database, the password is matched against the corresponding user.
- **Direct install with `install-panel.sh` without `--setup-token`:** the password is in the installer output and `/root/nodeguard-admin-password.txt` (default user `admin`).
- After the first login, change the password on the "Settings" page.

Implemented security properties:

- Sessions are kept in an `HttpOnly`, `SameSite=Lax` cookie (`Secure` over HTTPS).
- The admin password is hashed with `scrypt`; agent, install, and setup tokens are stored only as SHA-256 hashes in the database.
- The setup token is single-use, expires after 15 minutes (900 seconds, configurable 60..3600), and only its hash is stored in the `settings` table. The `GET /api/setup/status` and `POST /api/setup` endpoints (which require the `X-Requested-With: nodeguard` header and are rate-limited) only work before the first admin is created.
- Mutating requests (anything other than GET) must include the `X-Requested-With: nodeguard` header (CSRF protection).
- Security headers (CSP with no external resources, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`) are sent on every response.
- Failed-login rate limiting (10 attempts per 10 minutes per IP; the optional username field cannot bypass the limit).
- `/docs`, `/redoc`, and `/openapi.json` are disabled.
- The secret panel path (`NODEGUARD_BASE_PATH`) returns 404 for every URL outside it, but it is an obscurity layer and not a replacement for authentication and HTTPS.

---

## Adding a Server and Installing the Agent

1. In the panel, go to **Servers** and click **Add server**. Enter a name and an optional note. If the panel does not have a valid TLS certificate (self-signed), enable "Panel does not have a valid TLS certificate".
2. After creation, a **one-line install command** and a **one-time enroll token** with an expiry (24 hours by default) are displayed, for example:

```bash
curl -fsSL http://SERVER_IP:8080/PANEL_PATH/install.sh | bash -s -- --panel http://SERVER_IP:8080/PANEL_PATH --token ENROLL_TOKEN
```

For an HTTPS panel with a self-signed certificate (`--insecure` is added for the agent and `-k` for curl):

```bash
curl -kfsSL https://panel.example.com/PANEL_PATH/install.sh | bash -s -- --panel https://panel.example.com/PANEL_PATH --token ENROLL_TOKEN --insecure
```

> If the panel is installed at the root (`NODEGUARD_BASE_PATH` empty), remove `PANEL_PATH` from the URLs. When building the install command, the panel automatically appends the secret path to `public_url`.

3. Run this command on the target server **as root**. The `install-agent.sh` script (served by the panel at `PANEL_PATH/install.sh`) does the following:
   - Checks for Python 3.8+ (attempts to install it with apt-get if missing).
   - Downloads the agent source from `${PANEL_URL}/agent.py` (i.e. `PANEL_PATH/agent.py`) and validates it.
   - Writes `/etc/nodeguard-agent/config.json` with mode 600.
   - Registers the server with the panel using the one-time token (receives `agent_token` and `server_id`).
   - Creates and starts `nodeguard-agent.service` and verifies that it is active.
4. Return to the panel; the server becomes "online" within seconds and nodes are discovered automatically.

The enroll token is invalidated on the first successful connection. To reconnect or install on another server, use the **New install token** button on the server details page (the previous token is invalidated). To verify the installation on the node server:

```bash
systemctl status nodeguard-agent
journalctl -u nodeguard-agent -f
```

---

## Node Discovery

On every discovery cycle, and in response to the `discover` command (the "Rescan" button on the server page), the agent finds nodes from two sources:

### 1) PasarGuard / Rebecca Docker

- Containers whose image contains `pasarguard/node` (PasarGuard node) or contains both `rebecca` and `node` (Rebecca Docker node) are detected.
- The node name is derived from the Compose project label or the WorkingDirectory path (under `/opt/...`); the node key is `pasarguard:<name>` or `rebecca:<name>`.
- The corresponding systemd service is chosen from Compose labels (such as `pg-node-service.service` or `finlad-service.service`) or existing units.
- Ports and paths are read from the `.env` file next to the project and from `/opt/<name>`: `SERVICE_PORT`, `API_PORT` (the node gRPC port, not Xray Stats), `XRAY_API_PORT`, and `data_dir` (default `/var/lib/<name>`).

### 2) Rebecca Binary

- Directories under `/opt` that contain `/opt/<name>/bin/rebecca-node` or whose `.install-mode` file indicates binary mode are detected with the key `rebecca:<name>`.
- If a unit named `<name>.service` exists on the server, it is used for service control. Otherwise `service_name` stays empty and the node status is shown as `unknown` (not running/stopped); in that case service control (start/stop/restart/logs) is not possible until the service unit is created.

### Discovery behavior in the panel

- The first time a node is seen, it sets the counter baseline.
- If discovery succeeds and a node is no longer in the output, that node is marked `missing`.
- If discovery fails (e.g. Docker is unavailable), the previous node status is preserved.
- Docker nodes are not removed when the Docker daemon is unreachable, so the panel does not incorrectly mark them as missing.

---

## Traffic Measurement and Reset

### How traffic is calculated

1. **Reading the cumulative counter:** every few seconds (3 seconds by default, `sample_interval`), the agent runs `xray api statsquery --server=127.0.0.1:PORT -pattern "user>>>"` for each running node (via `docker exec` inside the container or the Xray binary for systemd nodes) and sums only the values of `user>>>...>>>traffic>>>...` items. This number is the cumulative traffic of all users on the node since Xray started.
2. **Converting cumulative values to usage:** `TrafficTracker` adds the difference between each sample and the previous one (`delta = raw - previous`) to `traffic_total`. `traffic_total` never decreases; if Xray restarts and the counter resets to zero (`delta < 0`), the new value is added as fresh usage, and if the source changes (e.g. network fallback), only the difference of that same source is counted. The first sample is only a baseline and counts as zero usage. Because the counter is cumulative, longer sampling intervals do not change the total usage; they only affect the accuracy of the instantaneous rate and how quickly a cap is enforced.
3. **Instantaneous rate:** `rate = delta / dt`, smoothed with an exponentially weighted moving average (EWMA with weight 0.5) so the displayed rate does not fluctuate wildly.
4. **Network fallback:** only when the server has a single running node and the Stats API cannot be read, the physical interface's `rx+tx` total is used as a fallback source (`nic`); with multiple nodes this is not done to avoid double counting.
5. **Persistence and reporting:** the agent stores counters and auto-stop state in `/var/lib/nodeguard-agent/state.json` so usage is not lost after an agent/service restart. Every heartbeat (10 seconds by default) sends `traffic_total`, `traffic_rate`, `traffic_ok`, and node statuses to the panel, which stores them in SQLite and in history/charts.
6. **Stats API port discovery** works as follows:
   - **Docker (PasarGuard/Rebecca):** only LISTEN ports of `xray` processes inside the same container (via cgroup in `/proc`) are checked. For PasarGuard, `API_PORT` (the gRPC port) is never probed as the stats port. For Docker Rebecca, `XRAY_API_PORT` from `.env` (and `api_port`) is also tried.
   - **Binary / host:** LISTEN ports of `xray` processes associated with the node and `XRAY_API_PORT` from `.env` are checked.
   - A working port is cached; if none works, the expensive scan is not repeated until `PORT_SCAN_COOLDOWN` (30 seconds) has passed.
7. If a node has no Xray process at all (e.g. a PasarGuard container without an active Xray), `traffic_ok=false`, the rate is reported as 0, and the panel shows "Traffic data not received"; previous counters in the panel are not erased.

### Reducing load on node servers

- **Traffic sampling every 3 seconds** instead of every 1 second; in earlier versions the sampling loop used `wait(min(remaining, 0.5))` and effectively ran every 0.5 seconds (twice per second per node). Now the real `sample_interval` spacing is respected, heartbeat wake-ups do not cause early samples, and missed ticks are not replayed; meaning `docker exec xray api statsquery` calls dropped from twice per second to about once every 3 seconds (6x fewer).
- **Heartbeat every 10 seconds** instead of 5 (fewer HTTP requests and less panel-side processing); configurable from 2 to 60 seconds.
- **`docker stats` every 20 seconds with caching** instead of every heartbeat; between samples, the cached CPU/RAM/PID values are reported. Binary nodes still read directly from cgroupfs.
- **Service/container status every 10 seconds** instead of 4, and **discovery every 120 seconds** instead of 45 (fewer scans of `/opt`, `docker ps`, and `systemctl list-unit-files`; the "Rescan" button is still immediate).
- **Agent/node version checks every 30 minutes** and **disk `du -sb` every 15 minutes** instead of 15 and 5 minutes; if disk measurement fails, it is not retried until the next slot.
- Traffic caps are still enforced by the agent itself, even when the panel is unreachable; with 3-second sampling, a cap is reached within a few seconds.

**Absolute cap:** when you set a traffic cap on a node, `limit_at_total = traffic_base + limit_bytes` is calculated and sent to the agent; i.e. the cap is measured relative to current usage (from the time it was configured), not from the beginning of the node's history.

**Reset traffic (`reset_traffic`):** the "Reset usage" action in the panel zeroes the node's usage counter and tells the agent to adjust its baseline so usage restarts from zero (`base = total - used_before`); future relative caps are therefore also measured against the new usage. This does not affect real Xray traffic or the PasarGuard/Rebecca database; it only resets NodeGuard's accounting.

---

## Traffic Limits, Expiry, and Automatic Behavior

For each node, from the "Nodes" page → **Limits** (or the node details page), you can configure:

- **Traffic cap:** in GB or TB (1024-based). Zero means no cap.
- **Expiry time:** any date/time; empty means no time limit.
- **Enforce:** when enabled, the automatic rules are applied.

The rules run in the agent and are stored in `state.json`, so they remain in effect even if the panel connection is lost:

- **Automatic stop:** if a node is running and usage reaches the cap or the expiry time passes, the agent stops the node (`auto_stopped=true`) and records the reason (`traffic` or `time`). Traffic cap takes priority over time.
- **Automatic start:** if a node was stopped because of a limit and the limit is cleared (cap raised or removed, expiry extended or removed, or traffic reset), the agent automatically starts the node again.
- **Manual stop:** if you stop a node yourself (`manual_stop=true`), it will not be started automatically when limits are cleared or policies change; starting it must be done manually.
- **Preventing start:** starting a node that is still over a limit (cap reached or expired) is rejected with an error.
- Starting/stopping when already in the requested state is safe (e.g. `start` on a running node only returns "Node was already running." and does not touch the service).

---

## Panel Controls and Features

Panel pages: **Dashboard, Servers, Nodes, Activity, Settings**, and server/node detail pages.

- **Dashboard:** overview of server/node counts, used traffic and instantaneous rate, items needing attention, and summary cards for servers and nodes.
- **Servers:** create/edit/delete servers; view online/offline status, CPU/RAM/Swap/Disk resources, network rate, uptime, and chart history.
- **Server details:**
  - **Rescan nodes** (`discover`)
  - **Shell terminal** (`cmd.exec`): run arbitrary commands as root and view output (command length limit 4000 characters, timeout up to 60 seconds)
  - **Update agent** (`agent.update`): fetch the new version from the panel, validate it, replace it, and restart the service while keeping state
  - **New install token** (one-time, with an insecure option)
  - **Edit** name/note and **delete** the server (related nodes and history are deleted as well)
  - View nodes and resource history (15 minutes, 1 hour, 6 hours, 24 hours)
- **Nodes:** list of all nodes with server/type/status filters; shows status, usage and traffic rate, resources (CPU, RAM, PID count), expiry, and actions:
  - **Start / Stop / Restart** (`node.start` / `node.stop` / `node.restart`)
  - **Logs** (`node.logs`): container logs via `docker logs` for Docker nodes, or `journalctl -u <service>` for systemd nodes (line count 20 to 1000, default 120)
  - **Limits** (traffic cap, expiry, enforce, reset usage, display name)
  - **Delete node** (`node.delete`): available from the node row and the node details page; permanently removes only the selected node deployment from its server (see [Deleting a Node](#deleting-a-node))
- **Activity:** event history (login/logout, password change, server create/edit/delete, agent enrollment, agent update, commands, node settings changes, etc.).
- **Settings:** panel public URL, history retention, heartbeat interval, change password, and security/backup notes.
- **UI language:** a language switcher (Persian/English) on the login page, the initial setup page, and the top bar. Selecting English switches the layout to `ltr` and the font to the system font, and translates all labels, messages, API errors, and fixed agent/panel outputs into English; actual shell command output remains untouched. The language choice is stored in `localStorage` (key `nodeguard.lang`) and defaults to Persian.

### Deleting a Node

The **Delete** button on each node row and **Delete node** on the node details page permanently remove that node's deployment from its server, then remove the node row from the panel.

- **Requirements and confirmation:** the server must be online (the agent performs the cleanup; it never connects inbound), the request requires an authenticated session and the CSRF header, and a confirmation dialog warns that the operation is irreversible.
- **What is removed:** the node's systemd unit is disabled and stopped, the unit file is deleted and systemd is reloaded (`/etc/systemd/system`), a Docker node's container is force-removed (`docker rm -f`), and the node's application directory and safe data directory are deleted. Only the selected node is affected; other services on the server (including PasarGuard/Rebecca infrastructure, bots, Xray and unrelated containers) are left untouched.
- **Safety guards:** the agent validates the queued metadata strictly before touching anything. Unit names must match `<name>.service` or `<name>-service.service`, the application directory must be strictly inside the managed `/opt` root with no symlink escapes, and the data directory is only deleted when its basename matches the node name in a safe location outside `/opt` and protected paths. If a data directory is unsafe it is skipped with a note in the command output. Deletion is refused when another node shares the same container, unit, application directory or data directory.
- **Progress and retries:** while a delete is pending or being processed, duplicate delete requests and start/stop/restart/logs actions for that node return a conflict until it finishes. The agent detaches the node from discovery and limit handling during cleanup so it cannot be resurrected or restarted mid-delete. The command is idempotent and safe to retry after a partial failure or timeout; on success the panel removes the node and its history samples and records a `node.deleted` audit entry, while a failure keeps the node row intact.
- **Missing nodes:** a node marked missing (`present=0`) on the server can still be deleted using its saved metadata.

> **Warning:** node deletion is destructive and cannot be undone from the panel. Back up any configuration or data you need before deleting a node.

---

## Settings

From the panel's **Settings** page:

| Setting | Description | Range/Default |
|---|---|---|
| Panel public URL (`public_url`) | Base URL used to build the agent install command. If empty, the current browser URL is used. Behind a domain/HTTPS, enter the full value such as `https://panel.example.com/ng-SECRET`; if it lacks the secret path, the panel appends it automatically. | Empty |
| History retention (`retention_days`) | Number of days to keep server resource samples and node traffic samples. | 1 to 90 (default 7) |
| Agent push interval (`push_interval`) | Default heartbeat interval; applied from the agents' next connection. | 2 to 60 seconds (default 10) |
| Traffic sampling interval (`sample_interval`) | How often node Xray traffic counters are read; applied from the agents' next connection, and since counters are cumulative the total remains accurate. | 1 to 10 seconds (default 3) |

Change the password on the same page (at least 8 characters) or by re-running `install-panel.sh --reset-password`.

---

## HTTPS and Reverse Proxy

Example with **Caddy** (simplest option, automatic Let's Encrypt certificate). Domain mode in `install.sh --domain` writes this block automatically and proxies only the secret path:

```caddyfile
panel.example.com {
    encode zstd gzip
    handle /ng-SECRET* {
        reverse_proxy 127.0.0.1:8080
    }
    handle {
        respond "Not Found" 404
    }
}
```

(If the panel is installed at the root, `reverse_proxy 127.0.0.1:8080` alone is enough.)

Then run the panel on loopback only:

```bash
sudo bash install-panel.sh --host 127.0.0.1 --port 8080 --base-path /ng-SECRET --public-url https://panel.example.com/ng-SECRET
```

Or set `NODEGUARD_HOST=127.0.0.1` in `/etc/nodeguard/panel.env` and run `systemctl restart nodeguard-panel`.

Example with **Nginx**:

```nginx
server {
    listen 443 ssl http2;
    server_name panel.example.com;
    # ssl_certificate ...; ssl_certificate_key ...;

    location /ng-SECRET/ {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
    location / {
        return 404;
    }
}
```

Notes:

- uvicorn runs with `--proxy-headers --forwarded-allow-ips=*`, and the session cookie is sent as `Secure` over HTTPS.
- After switching to HTTPS, also update the public URL in settings to `https://.../ng-SECRET` so future install commands are generated correctly.
- If you used `install.sh --domain`, `public_url` already includes the secret path from the start.
- If the certificate is valid, do not enable the self-signed option when creating a server, so `-k` and `--insecure` are not used.
- Do not open port 8080 in the public firewall; only ports 80/443 are needed for the proxy.

---

## Updating

### Updating with the `nodeguard` command (1.1+)

On NodeGuard 1.1 and newer, update the panel in place with one command:

```bash
sudo nodeguard update
```

The updater is a small standard-library-only Python 3 tool installed at `/usr/local/bin/nodeguard`. It prints colored steps (when connected to a terminal), a download progress bar and a summary, and performs these steps:

1. Finds the newest GitHub release (or the release/branch given with `--version REF`) and compares it with the installed panel version. If you are already on the latest version it exits without changing anything.
2. Downloads the release source archive (with codeload/GitHub fallbacks), checks the archive layout, extracts it into a temporary directory and verifies that the source declares the expected version before touching the installation.
3. Backs up the SQLite database with SQLite's online backup API to `/var/backups/nodeguard/nodeguard-pre-update-<timestamp>.db` and the current panel/agent code to `/var/backups/nodeguard/code-pre-update-<timestamp>.tar.gz`.
4. Runs the release's own `install-panel.sh` with the existing bind address, port, secret path and stored public URL, using `--setup-token` only as a "keep existing admin credentials" path. Your database, admin password, secret path, servers, nodes, limits, history, settings and Caddy configuration are preserved.
5. Verifies the newly installed panel version and that `nodeguard-panel.service` is active, then prints the panel URL, backup paths, installer log path and a reminder if any enrolled agents are still on an older version.
6. If the installer fails or verification does not match, it stops the service, restores the previous code and database and starts the old service again. The backup files are kept. The full installer output is saved to `/var/backups/nodeguard/update-<timestamp>.log`.

Commands and options:

| Command / option | Description |
|---|---|
| `sudo nodeguard update` | Update to the latest GitHub release. |
| `sudo nodeguard update --check` | Only check whether a newer release exists; changes nothing and does not require root. |
| `sudo nodeguard update --version v1.1` | Install a specific release tag, branch or ref instead of the latest release. |
| `sudo nodeguard update --force` | Reinstall the same version, or allow a downgrade to an older `--version`. |
| `--no-color` | Disable ANSI colors (the `NO_COLOR` environment variable is also respected). |
| `sudo nodeguard status` | Show panel/agent versions, service state, panel URL, base path, access mode, server/agent counts and backup folder. |
| `nodeguard version` / `nodeguard --version` | Show CLI, panel and agent versions (or just the CLI version). |
| `nodeguard --help`, `nodeguard update --help` | Show usage and examples. |

Abridged example of `sudo nodeguard update` output:

```
NodeGuard updater
  Installed: 1.1  (/opt/nodeguard)
  Target:    v1.2  https://github.com/onlyoneiliya/NodeGuard/releases/tag/v1.2

[1/4] Downloading NodeGuard v1.2
✓ Downloaded v1.2 (420.0 KB)
✓ Source verified (panel 1.2, agent 1.2)
[2/4] Backing up database and current code
✓ Database backup: /var/backups/nodeguard/nodeguard-pre-update-20261228-120000.db
✓ Code backup: /var/backups/nodeguard/code-pre-update-20261228-120000.tar.gz
[3/4] Installing NodeGuard v1.2
✓ Installer finished (log: /var/backups/nodeguard/update-20261228-120000.log)
[4/4] Verifying the new installation
✓ Panel 1.2 verified; service is active.

Update complete: NodeGuard 1.1 → 1.2
...
• Agents: 2 of 2 enrolled agent(s) are not on 1.2 yet (1.1: 2). Open each server in the panel and click 'Update agent'.
```

> `nodeguard update` updates the **panel** and the agent source served by the panel. Agents installed on node servers are still updated from the panel UI: open each server's details page and click **Update agent** (the updater reminds you when enrolled agents are not on the new version yet).

If the updater fails, check the printed error and `/var/backups/nodeguard/update-*.log`. Common causes are missing outbound access to GitHub, an invalid `--version` ref, or the installer health check failing; the previous installation is restored automatically whenever the installer had started. `--check` is a safe read-only way to test GitHub connectivity:

```bash
sudo nodeguard update --check
```

The CLI reads its defaults from the installed panel: `/opt/nodeguard/panel/app/version.py`, `/etc/nodeguard/panel.env`, the SQLite database in `/var/lib/nodeguard`, the managed block in `/etc/caddy/Caddyfile`, and stores backups in `/var/backups/nodeguard`. For custom layouts and tests these environment variables override the defaults: `NODEGUARD_APP_ROOT`, `NODEGUARD_ENV_FILE`, `NODEGUARD_CADDYFILE`, `NODEGUARD_BACKUP_DIR`, `NODEGUARD_SERVICE`, `NODEGUARD_REPO`.

### First update from 1.0 or an earlier 1.1 build: install the current 1.1 with the one-time installer

Version 1.0 and the first 1.1 build (before the `nodeguard` command was added) do not include the CLI. Run the current 1.1 one-line installer once on the panel server; it updates the panel and installs `/usr/local/bin/nodeguard`. After that, use `sudo nodeguard update` for future updates.

```bash
curl -fsSL https://raw.githubusercontent.com/onlyoneiliya/NodeGuard/v1.1/install.sh | sudo bash -s -- --ref v1.1
```

The installer detects the existing installation and asks the same questions as a fresh install:

- **Port:** type your current panel port (the prompt shows `8080` as the default, so do not just press Enter if your panel runs on another port).
- **Secret path:** press Enter to keep the existing secret path (it is read from `/etc/nodeguard/panel.env` and shown as the default).
- **Mode:** choose the mode your panel already uses: `1` for HTTP, or `2` for domain + HTTPS (then enter the same domain and optional email).

On a domain/HTTPS install you can pass the domain up front so only the port and path prompts remain:

```bash
curl -fsSL https://raw.githubusercontent.com/onlyoneiliya/NodeGuard/v1.1/install.sh | sudo bash -s -- --ref v1.1 --domain panel.example.com
```

Or run it fully non-interactively (HTTP example; add your port and keep or omit `--panel-path` to preserve the stored one):

```bash
curl -fsSL https://raw.githubusercontent.com/onlyoneiliya/NodeGuard/v1.1/install.sh | sudo bash -s -- --ref v1.1 --port 8080 --http --non-interactive
```

After the panel restarts, verify with `nodeguard version` and `nodeguard status` (or open **Settings** and confirm the panel version is `1.1`). Then update the agents: for each online server open its details page and click **Update agent**. The panel serves the new agent source at `PANEL_PATH/agent.py`; the agent validates it, keeps the previous version as `agent.py.bak`, and restarts; node state and traffic counters are preserved. The **Update agent** button is shown while the server is online, so for a server that is currently offline, wait until it reconnects and then click **Update agent** on its page.

### Manual update (source or existing 1.x installer)

**Panel (manual/source method):** copy the new project files to the server and re-run the script:

```bash
sudo bash install.sh --port 8080 --http --non-interactive
```

Or directly:

```bash
sudo bash install-panel.sh --port 8080 --public-url http://SERVER_IP:8080/ng-SECRET
```

Re-running updates the code in `/opt/nodeguard`, installs `/usr/local/bin/nodeguard`, preserves the existing database, password, and secret path, and restarts the service. If you omit `--base-path`/`--panel-path`, `NODEGUARD_BASE_PATH` is read from `/etc/nodeguard/panel.env` and kept. If you omit `--public-url`, the value stored in settings is left unchanged. If an admin already exists, no new token is issued even with `--setup-token`, and the old token file is removed.

> If you change the secret path, first (or immediately afterwards) update `panel_url` in `/etc/nodeguard-agent/config.json` on all agents to the new path and run `systemctl restart nodeguard-agent`, because the old URL returns 404.

**Agent:** the agent version lives in `agent/agent.py` and is served by the panel at `/agent.py`. On the server details page, click **Update agent**; the agent downloads the new version, keeps the current one as `agent.py.bak`, replaces it, and restarts the service (state and traffic are preserved). If the versions are already the same, the message "Agent is already up to date" is shown.

> After any change to `agent/agent.py`, increase `AGENT_VERSION` so the update can be detected through the panel. The panel and agent versions are bumped together for each release.

---

## Backup and Restore

The SQLite database runs in WAL mode: `/var/lib/nodeguard/nodeguard.db` (together with `-wal` and `-shm`). Use SQLite's online backup API for a safe backup:

```bash
sudo install -d -m 700 /var/backups/nodeguard
sudo sqlite3 /var/lib/nodeguard/nodeguard.db ".backup '/var/backups/nodeguard/nodeguard-$(date +%F).db'"
```

Or without installing `sqlite3` (Python only):

```bash
sudo python3 - <<'PY'
import sqlite3, datetime
src = sqlite3.connect('/var/lib/nodeguard/nodeguard.db')
dst = sqlite3.connect('/var/backups/nodeguard/nodeguard-%s.db' % datetime.date.today())
with dst:
    src.backup(dst)
dst.close(); src.close()
PY
```

Restore:

```bash
sudo systemctl stop nodeguard-panel
sudo cp /var/backups/nodeguard/nodeguard-YYYY-MM-DD.db /var/lib/nodeguard/nodeguard.db
sudo rm -f /var/lib/nodeguard/nodeguard.db-wal /var/lib/nodeguard/nodeguard.db-shm
sudo chown nodeguard:nodeguard /var/lib/nodeguard/nodeguard.db
sudo systemctl start nodeguard-panel
```

- The database backup contains the password hash, agent token hashes, and history; keep it confidential.
- You can also include the panel configuration in `/etc/nodeguard/panel.env` and the agent files in `/etc/nodeguard-agent/` and `/var/lib/nodeguard-agent/state.json` (auto-stop/manual-stop state and traffic baseline) in your backups.
- Automatic retention: the panel's maintenance loop runs every 5 minutes and deletes records older than `retention_days`.
- `sudo nodeguard update` also creates its own safety backups in `/var/backups/nodeguard/` before changing anything: `nodeguard-pre-update-<timestamp>.db` (consistent SQLite online backup), `code-pre-update-<timestamp>.tar.gz` (panel app/static, requirements and agent files) and `update-<timestamp>.log` (full installer output). The folder is mode 700 and the files are mode 600. Failed updates restore these automatically; to restore manually, stop `nodeguard-panel.service`, copy the chosen `.db` backup over `/var/lib/nodeguard/nodeguard.db` (removing `-wal`/`-shm` sidecars and keeping `nodeguard:nodeguard` ownership), and for a code rollback extract the chosen `code-pre-update-*.tar.gz` into `/opt/nodeguard` so `panel/app`, `panel/static`, `panel/requirements.txt` and `agent/` are replaced, then start the service. Old updater backups are not deleted automatically; remove them when no longer needed.

---

## Troubleshooting

| Problem | Check and solution |
|---|---|
| Panel does not start | Check `systemctl status nodeguard-panel` and `journalctl -u nodeguard-panel -n 80 --no-pager`; verify the port is correct and free with `ss -tlnp`. If you see `invalid NODEGUARD_BASE_PATH`, fix `NODEGUARD_BASE_PATH` in `/etc/nodeguard/panel.env`. |
| Panel is unreachable from outside or everything returns 404 | The URL must include the secret path (`http://SERVER_IP:8080/PANEL_PATH/`); the root `/` intentionally returns 404. Check `NODEGUARD_BASE_PATH` in `/etc/nodeguard/panel.env`. The firewall (UFW/iptables/cloud firewall) must allow port 8080, or the domain/HTTPS proxy must be configured correctly. Check with `curl -sS -o /dev/null -w '%{http_code}\n' http://SERVER_IP:8080/PANEL_PATH/`, which should return `200`. |
| Panel went offline after changing the secret path / agents get 404 | `panel_url` in `/etc/nodeguard-agent/config.json` on agents still points to the old path; change it to `http://IP:PORT/NEW_PATH` or `https://DOMAIN/NEW_PATH` and run `systemctl restart nodeguard-agent`. |
| `install.sh` says there is no interactive terminal | Run the script in a real terminal, or pass the options directly, e.g. `sudo bash install.sh --port 8080 --http --panel-path /my-secret --non-interactive`. |
| Domain mode says port 443 is in use | Do not stop the occupying service (e.g. Xray) unless you intend to; use `--http` with a port and secret path, or free the port. |
| Setup token expired/lost | `sudo nodeguard-setup-token` (or `sudo nodeguard-setup-token --ttl 600`) creates a new token and writes it to `/root/nodeguard-setup-token.txt`. |
| `curl .../install.sh` fails | The URL must include the panel's secret path (`.../PANEL_PATH/install.sh` and `--panel .../PANEL_PATH`) and be reachable from the node server; for a self-signed certificate enable the insecure option (in the UI) or `-k` and `--insecure`. |
| Enroll token reports expired/used | The token is single-use; create a new one with "New install token" on the server page and run the new command. |
| Agent installed but server is offline | Check `systemctl status nodeguard-agent`, `journalctl -u nodeguard-agent -n 80 --no-pager`, the contents of `/etc/nodeguard-agent/config.json` (without printing the token), and the server's outbound access to the panel URL. |
| PasarGuard node is not detected | On the node server, check `docker ps -a` and `systemctl list-units`; the agent runs as root to access the Docker socket. Then click "Rescan" in the panel and check the agent log. |
| "Traffic data not received" | The agent has not found the Xray Stats API, or the Xray process is not running inside the container. Check Xray ports with `docker top <container>` and `ss -tlnp`. For containers like PasarGuard that only expose gRPC and do not run Xray separately, this is expected. |
| Rebecca node shows `unknown` | The `/opt/<name>/bin/rebecca-node` binary exists, but the systemd service `<name>.service` is not installed/enabled; create and enable the service unit on the server before controlling it. |
| Node logs or control fail | The node must be `present`; Docker nodes need a container name and binary nodes need `service_name`. Check the command error in the panel (details/activity) and the agent log. |
| Node deletion is rejected or fails | The server must be online; a conflict message means a delete for that node is already in progress. "Node deletion details are invalid" means the saved node metadata failed agent validation (unit/container/app/data path), and the shared-resources message means the node shares a container, service, app directory or data directory with another node. If the systemd service cannot be stopped, nothing else is removed and the node is restored; retry after fixing the service. Partial cleanup is safe to retry. |
| Agent update does not happen | The panel must serve `PANEL_PATH/agent.py` (check with `curl -fsS http://PANEL/PANEL_PATH/agent.py | grep -m1 AGENT_VERSION`). If the versions are the same, the message "Agent is already up to date" is shown. |
| Installer health check fails | Check `journalctl -u nodeguard-panel -n 40`; the script probes the actual bind address (`--host`) at `http://HOST:PORT/BASE_PATH/`. |
| `nodeguard: command not found` | The CLI is installed by the current 1.1+ panel installer (`/usr/local/bin/nodeguard`). If the panel is on 1.0 or an earlier 1.1 build without the CLI, run the one-time `v1.1` installer once (see [First update from 1.0 or an earlier 1.1 build](#first-update-from-10-or-an-earlier-11-build-install-the-current-11-with-the-one-time-installer)); after that `sudo nodeguard update` keeps it updated. |
| `nodeguard update` says it must be run as root | Run it with `sudo nodeguard update`. Read-only `nodeguard status`, `nodeguard version` and `nodeguard update --check` work without root (some database/server details may require root). |
| `nodeguard update` cannot reach GitHub | Check outbound HTTPS access from the panel server (`curl -sI https://api.github.com/repos/onlyoneiliya/NodeGuard/releases/latest`) and run `sudo nodeguard update --check` to confirm the lookup; the updater tries the GitHub API, the releases/latest redirect and three download URLs, and supports `NODEGUARD_REPO=owner/repo` for forks. |
| `nodeguard update` fails or rolls back | The error is printed together with the last lines of the installer log. The updater stops the service, restores the previous code and database, and starts the old service again; review the full `/var/backups/nodeguard/update-<timestamp>.log` and the backups printed in the summary, or re-run with a specific release (`sudo nodeguard update --version v1.1`). |

> **Important:** never stop/restart real node services (such as `pg-node-service`, `finlad-service`, `x-ui`, `pg-node-bot`, `monitor-bot`) for testing without coordination. `node.start` on an already running node is only a safe no-op.

---

## Removal and Cleanup

**Remove the agent from a node server:**

```bash
sudo systemctl disable --now nodeguard-agent.service
sudo rm -f /etc/systemd/system/nodeguard-agent.service
sudo systemctl daemon-reload
sudo rm -rf /opt/nodeguard-agent /etc/nodeguard-agent /var/lib/nodeguard-agent
```

Then delete the server from the panel. This does not touch PasarGuard/Rebecca, their containers, or their services.

**Remove the panel:**

```bash
sudo systemctl disable --now nodeguard-panel.service
sudo rm -f /etc/systemd/system/nodeguard-panel.service
sudo systemctl daemon-reload
sudo rm -rf /opt/nodeguard /var/lib/nodeguard /etc/nodeguard /root/nodeguard-admin-password.txt
sudo userdel nodeguard 2>/dev/null || true
```

> Back up first if needed. Deleting `/var/lib/nodeguard` removes all servers, nodes, history, and policies.

---

## Running the Tests

On a system with Python 3.10+ (locally or on a server):

```bash
python -m pip install -r panel/requirements.txt pytest httpx
python -m pytest agent/tests panel/tests -q
```

- Agent tests: `agent/tests/test_agent.py` (115 tests, including 14 node-deletion tests for Docker/binary cleanup, metadata validation, symlink escapes, unsafe data directories, shared resources, stop-failure restore, partial-failure retry, missing-node idempotency, duplicate protection and concurrent discovery; the symlink test is skipped on Windows hosts without symlink privileges)
- Panel tests: `panel/tests/test_panel.py` (46 tests; covering setup token and secret path, password-only login/setup, agent interval settings, login page without footer text and with the "Node management panel" subtitle, bilingual/English catalog, language switch, English pluralization/wording, stop/restart/new-install-token confirmation titles, the mobile responsive viewport/stacked-table layout, 1.1 version/agent-update wiring, and node deletion authorization, validation, queueing, duplicate blocking, result handling, late success, audit logging and UI translations)
- CLI tests: `panel/tests/test_nodeguard_cli.py` (37 tests; covering version comparison, config/env overrides, SQLite and agent summaries, access detection, GitHub release lookup and download fallbacks, safe archive extraction, source verification, database/code backup and restore, rollback on installer/version/service failure, `status`/`version`, color/TTY/ASCII output and argument parsing)

**198 tests** in total. Agent tests use an automatic fixture so real `/etc/systemd/system` units on the host and `detect_local_ip` do not affect results. Panel and CLI tests use a temporary database, fake source archives and mocked installers/network calls and do not touch any real service or the network.

Example on a server with a dedicated virtualenv:

```bash
python3 -m venv ~/ng-venv
~/ng-venv/bin/pip install -q -r panel/requirements.txt pytest httpx
PYTHONUTF8=1 ~/ng-venv/bin/python -m pytest agent/tests panel/tests -q
```

---

## Project Structure

```
nodeguard/
├── install.sh                  # interactive installer (GitHub or local): port, secret path, HTTP or domain+SSL, setup token
├── install-panel.sh            # direct panel installer (systemd + venv + SQLite + --base-path/--setup-token + /usr/local/bin/nodeguard)
├── nodeguard                   # stdlib-only CLI installed as /usr/local/bin/nodeguard: update, status, version
├── README.md
├── .gitignore
├── agent/
│   ├── agent.py                # agent (stdlib only, Python 3.8+ compatible)
│   ├── install-agent.sh        # agent installer (served by the panel at PANEL_PATH/install.sh)
│   └── tests/test_agent.py
└── panel/
    ├── requirements.txt        # fastapi==0.115.6, uvicorn==0.34.0
    ├── app/
    │   ├── main.py             # FastAPI app, CSP, SPA, favicon, secret path enforcement
    │   ├── basepath.py         # NODEGUARD_BASE_PATH normalization and BasePathMiddleware (404/307)
    │   ├── admin_api.py        # admin API /api/* and /api/setup
    │   ├── agent_api.py        # register / heartbeat / command_result and PANEL_PATH/install.sh and agent.py
    │   ├── store.py            # domain logic, policies, counters, history, setup token
    │   ├── db.py               # SQLite WAL and schema
    │   ├── security.py         # scrypt, token hashing, login rate limiting
    │   ├── schemas.py          # input models
    │   ├── bootstrap.py        # database init, admin user or setup token (CLI)
    │   └── version.py          # PANEL_VERSION / AGENT_VERSION
    ├── static/                 # bilingual SPA (Persian/English): index.html, app.js (built-in EN catalog), styles.css, favicon, fonts
    └── tests/
        ├── test_panel.py
        └── test_nodeguard_cli.py
```

---

## Security Notes

- **The panel has full control of servers:** the shell terminal runs with root access on connected servers. Expose the panel only behind HTTPS with a strong password.
- The secret panel path (`NODEGUARD_BASE_PATH`) hides the UI/API and returns 404 everywhere else, but it does not provide security if the path leaks; take strong passwords, HTTPS, and IP/firewall restrictions seriously. Do not post the path in public places (e.g. screenshots or logs).
- In plain HTTP mode, the login password, session cookie, enroll token, and data are not encrypted; always use HTTPS in production.
- The agent runs as root because it needs access to the Docker socket, systemd, and `/proc`; access to a node server through the panel is equivalent to root access.
- Agent and enroll tokens are stored only as hashes; `/etc/nodeguard-agent/config.json` and `/var/lib/nodeguard-agent/state.json` are protected with mode 600.
- The agent never opens a listening port; it only makes outbound connections to the panel and initiates all requests itself.
- The enroll token is single-use with an expiry and is invalidated after use.
- Keep the database and its backups confidential, and prevent unauthorized users from accessing `/var/backups/nodeguard`.
- **Updater trust and backups:** `nodeguard update` downloads releases over HTTPS from `github.com`/`codeload.github.com` (the same trust model as the `install.sh` one-liner), checks the archive layout and version, keeps backups readable only by root (backup folder mode 700, backup/log files mode 600), and never prints secrets. Run it only from an account you trust on the panel server; use `sudo nodeguard update` so the service files and `/var/lib/nodeguard` are updated with the correct ownership.
- If you want to verify an update before applying it, run the read-only `sudo nodeguard update --check` first and review the release notes at the printed GitHub URL. The previous code and database remain in `/var/backups/nodeguard/` after every successful or rolled-back update.

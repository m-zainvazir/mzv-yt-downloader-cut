# Putting MZV YT Downloader on a server

This folder runs the app on a Linux server with Docker, behind HTTPS, with log-in accounts.
The set-up below is the one chosen in PLAN.md §18: **Oracle Cloud Always Free + Docker + Caddy + a free
DuckDNS name**. Other hosting options are the same files with different settings (see the end).

What runs (all from `compose.yaml`):

| Part | What it does |
|---|---|
| `app` | The app itself (built from this repository). Everything it saves is in the Docker volume `mzv_data`. |
| `bgutil` | The PO-token helper: makes YouTube trust the server more. |
| `caddy` | HTTPS on ports 80/443. Gets and renews a free certificate by itself. |
| `duckdns` | Keeps `your-name.duckdns.org` pointing at the server. |
| `warp`, `cloudflared` | Optional, off unless you turn them on (see "If YouTube blocks the server"). |

You need: an Oracle Cloud account, a DuckDNS account (sign in with Google/GitHub), and about an hour.

---

## 1. Make the server (Oracle Cloud)

1. Sign up at **cloud.oracle.com** (Always Free). Pick a home region near you; it can't be changed later.
   The card check is only a check; Always Free resources aren't charged.
2. **Menu → Compute → Instances → Create instance.**
   - **Image:** Canonical Ubuntu 24.04 (the normal one, not "Minimal").
   - **Shape:** Change shape → Ampere → **VM.Standard.A1.Flex**, **2 OCPUs, 12 GB** memory.
     If it says "out of capacity", try another availability domain, or again later.
   - **SSH keys:** "Generate a key pair for me" → **Save private key**. Keep that file safe.
   - **Boot volume:** 100 GB is fine (up to 200 GB is free).
   - Create. When it's running, note the **Public IP address**.
3. **Open ports 80 and 443** (two places):
   - On the instance page: **Subnet → Default security list → Add ingress rules**:
     source `0.0.0.0/0`, TCP, destination port `80`; another for `443`; and one with protocol UDP, port `443`.
   - On the server itself (Oracle's Ubuntu also blocks them in its own firewall). After step 2 below, run:
     ```sh
     sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
     sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
     sudo iptables -I INPUT 6 -m state --state NEW -p udp --dport 443 -j ACCEPT
     sudo netfilter-persistent save
     ```

## 2. Log in to the server

From Windows Terminal on your PC (use the key file you saved):

```sh
ssh -i C:\path\to\ssh-key.key ubuntu@YOUR.PUBLIC.IP
```

## 3. Install Docker

```sh
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
exit
```

Log in again (step 2) so the new group applies. `docker run --rm hello-world` should print "Hello from Docker!".

## 4. Get a DuckDNS name

1. Sign in at **duckdns.org**.
2. Type a name (e.g. `mzv-yt`) → **add domain**. Put the server's public IP in its **current ip** box → **update ip**.
3. Copy your **token** (top of the page). It's a password: don't share it or put it in git.

## 5. Get the app and fill in the settings

```sh
git clone https://github.com/m-zainvazir/mzv-yt-downloader-cut.git
cd mzv-yt-downloader-cut/deploy
cp .env.example .env
nano .env
```

Fill in at least:

```
MZV_DOMAIN=mzv-yt.duckdns.org
DUCKDNS_TOKEN=the-token-you-copied
```

Save with **Ctrl+O, Enter**, quit with **Ctrl+X**.

## 6. Start it

```sh
docker compose up -d --build
```

The first build takes about 10 minutes on the Oracle server. Then check:

```sh
docker compose ps                # app should say "healthy"
docker compose logs caddy | tail # look for "certificate obtained successfully"
```

## 7. Make your account and open the app

```sh
docker compose exec app python -m engine.users add zain --admin
```

It asks for a password twice. Then open **https://mzv-yt.duckdns.org** and log in.
Add other people in **Settings → People**: each gets their own list, history and look.

---

## Day to day

| To… | Run (in `mzv-yt-downloader-cut/deploy`) |
|---|---|
| See what it's doing | `docker compose logs -f app` (Ctrl+C to stop watching) |
| Get the newest app version | `git pull && docker compose up -d --build` |
| Restart it | `docker compose restart app` (or Settings → Server in the app) |
| Stop it (keeps everything) | `docker compose down` |
| Start it again | `docker compose up -d` |
| Back up accounts, lists and history | `docker run --rm -v mzv_data:/data -v "$PWD":/backup alpine tar czf /backup/mzv-backup.tgz -C /data .` |
| Manage accounts by command | `docker compose exec app python -m engine.users --help` |

**Never run `docker compose down -v`**: the `-v` deletes the data volume (accounts, lists, history).

yt-dlp updates itself (Settings → Server → "Update the engine automatically", or **Update now**). Updates
are kept in the data volume, so they survive restarts and rebuilds.

Oracle may reclaim an Always Free server that sits almost completely idle for a week. Light daily use is
usually enough; PLAN.md §18 (C8) records what we found.

## If YouTube blocks the server

The app shows a red banner ("YouTube is blocking this server right now"). Try these in order:

1. **Wait an hour or two.** It often clears by itself.
2. **Cookies:** Settings → Server → **Upload cookies.txt**, exported from a *spare* Google account
   (never your main one) with a "Get cookies.txt" browser extension while on youtube.com.
3. **Cloudflare WARP** (free): in `.env` set
   ```
   COMPOSE_PROFILES=caddy,duckdns,warp
   MZV_YT_PROXY=socks5://warp:1080
   ```
   then `docker compose up -d`. Settings → Server → "Connection to YouTube" then says "Through a proxy".
4. **Your home connection:** run a SOCKS proxy on your home PC, reach it over Tailscale, and set
   `MZV_YT_PROXY=socks5://100.x.y.z:1080`.

## Other ways to host it (same files, different settings)

| Option (PLAN.md §18) | What to change in `.env` |
|---|---|
| 6. Cloud, YouTube traffic via home | `MZV_YT_PROXY=socks5://<home PC's Tailscale address>:1080` |
| 5. A spare machine at home | Same as Oracle; forward ports 80/443 on your router to it |
| 3. Cloudflare Tunnel (no open ports) | `COMPOSE_PROFILES=tunnel` + `CLOUDFLARE_TUNNEL_TOKEN=…`; in Cloudflare point the tunnel at `http://app:8080`. With Cloudflare Access in front: `MZV_AUTH=header`, `MZV_AUTH_HEADER=Cf-Access-Authenticated-User-Email` |
| 2. Your PC + Tailscale | `MZV_AUTH=header`, `MZV_AUTH_HEADER=Tailscale-User-Login`, `COMPOSE_PROFILES=` and put `tailscale serve` in front of port 8080 |

With `MZV_AUTH=header` the people allowed in are still the accounts in Settings → People (by their
Tailscale / Cloudflare login), but nobody types a password.

## Testing the set-up on a Windows PC

`scripts/docker_smoke.py` (from the repository root) starts this same set-up on Docker Desktop as the
project `mzv-test`, at https://localhost:8443 with demo videos, checks it in Chrome, and removes it again.

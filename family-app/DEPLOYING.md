This is how to run the family website on a server of your own. The site itself is described in `site-src/README.md`. Record your own server's details (its address, where things are, the state of email and DNS) in `family-app/SERVER.md`, which the framework never touches.

The setup assumes a Linux server you can reach over SSH, with Docker, and a Caddy web server that handles HTTPS and routes each site from its own file in a `conf.d` folder, with the app containers on a shared Docker network called `web`. Nothing is built on the server: `tools/build_site.py` runs on your own machine, where `tree.ged` and `sources/` live, and `family-app/deploy.sh` copies only the built `site/` and `private/` folders and the app code up with rsync. `sources/` never leaves your machine.

Every request for a page, image or data file goes through Caddy's `forward_auth` to the app first, so nothing is served to anyone without a valid session. Living relatives' details are never in the static files; the app hands each reader only the ones the grandparents rule allows (`site-src/README.md`, "Living relatives").

## The files

| File | Belongs to | What it is |
|---|---|---|
| `app.py`, `Dockerfile`, `requirements.txt` | the framework | the sign-in app |
| `deploy.sh` | the framework | builds the site and copies it up |
| `docker-compose.yml` | the project | the app's container, settings and folders |
| `family.env.example` | the project | the template for `/etc/family.env` on the server |
| `family.caddy` | the project | the Caddy site file |
| `aws/` | the project | IAM policies for sending mail through Amazon SES |

## Setting it up

1. Choose an address for the site, such as `family.example.com`, and point a DNS A record at the server.
2. Fill in `deploy` in `site-src/site.json`: `ssh_host` (`user@host`), `remote_dir` (the folder for `site/`, `private/` and `app/`; a relative path is in the SSH user's home), and `url`.
3. Choose how email is sent. `EMAIL_BACKEND=console` writes each email to the container's log (`docker logs family-api`), which is enough to test and to sign yourself in. To invite relatives, set up a sending service. The app supports any service that accepts SMTP over TLS (`EMAIL_BACKEND=smtp` with `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER` and `SMTP_PASSWORD`; for Resend's free plan, 100 emails a day, these are `smtp.resend.com`, `587`, `resend` and a sending-only API key; use 587, since some hosts, Hetzner among them, block outgoing ports 25 and 465), and Amazon SES (`EMAIL_BACKEND=ses`), with the policies and steps in `aws/README.md`. A new SES account starts in a sandbox that sends only to addresses checked one by one, and AWS may refuse to lift it for a small personal site, as it did for the first site built with this framework in November 2026; Resend asked only for three DNS records. Plan for SPF, DKIM and DMARC records on the domain, or the emails will land in spam.
4. Copy `family-app/` to the server, then on the server: `sudo install -m 640 -o root -g "$USER" <remote_dir>/app/family.env.example /etc/family.env`, edit it, and `sudo mkdir -p /data/family`.
5. Run `family-app/deploy.sh` on your machine. It builds the site, copies it and the app up, starts the container, and checks the sign-in page.
6. Edit `family.caddy` (the address and the bind mount), copy it into Caddy's `conf.d`, add the mount of `<remote_dir>/site` as `/srv/family` to the Caddy container, validate the Caddyfile, and restart Caddy.

The env file takes one `NAME=value` per line with no spaces around `=`, and comments on their own lines only.

## After each research update

```bash
family-app/deploy.sh
```

The script builds the site (including the split `site/data/boot.v<hash>.json` and `site/data/archive.v<hash>.json` bundles with `.gz` sidecars, `site/data/public.json` for server tools and tests, and local `vendor/leaflet.js` and `vendor/leaflet.css`), copies `site/` and `private/` atomically with `rsync --delay-updates --delete` alongside `family-app/` (never `/etc/family.env`, and never a local `family-app/data/`), rebuilds the `family-api` container only when the app code changed, and ends by checking that the sign-in page answers 200 (`/healthz` is also available for container health checks of SQLite and the data files). The app notices a new `private.json` or `public.json` by its modification time. Deploying publishes the tree's current state to every approved reader, so an agent runs it only when the owner asks.

## First sign-in

Open the site, enter `ADMIN_EMAIL`, and sign in with your password or with a 6-digit email setup code or link (from the inbox, or from `docker logs family-api` while the console backend is on). Readers can save an email and password in their browser or keychain for 90-day sessions (via the `__Host-fh_session` cookie over HTTPS, or `fh_session` over local HTTP), or use a 6-digit email code (5-attempt limit) or 5-use magic link (60 minutes for sign-in, 7 days for a welcome link) whenever they need to set or reset a password. The admin page is `/admin`: requests waiting for a decision, a form to add someone directly (with an optional initial password), the text, photo and voice contributions relatives have sent (with a button to publish a family memory onto that person's page), and the list of readers with a Remove button. When approving, choose who the reader is in the tree; the site opens on that person, and the choice decides which living relatives they see.

The request email to the admin has an admin-only `/review/{tok}` link (valid for 14 days). The link alone never approves anyone, because email security scanners open links automatically; the decision needs an authenticated admin session and a button press. A denied address may ask again, but its requests are recorded without emailing the admin.

## Testing locally

```bash
python3 tools/build_site.py
cd family-app
pip install -r requirements.txt
SITE_DIR=../site PRIVATE_DIR=../private DATA_DIR=./data ADMIN_EMAIL=you@example.com BASE_URL=http://localhost:8000 \
  uvicorn app:app --port 8000
```

With `SITE_DIR` set, the app serves the static site itself behind the same session check, so Caddy is not needed. Sign-in links appear in the terminal. `family-app/data/` is git-ignored.

## What the app stores

`/data/family/family.db` holds readers (email, name, person in the tree, password hash, approved or denied), access requests (with admin-only `/review/{tok}` links expiring after 14 days), setup and reset magic links and 6-digit codes (stored as hashes; 60 minutes, or 7 days for the welcome link, up to 5 uses across devices, and a 5-attempt limit on 6-digit OTP codes), sessions (`__Host-fh_session` hashes, 90 days), contributions (including optional prompt text, voice audio, and whether shared on the site), and a rate-limit table. Attached photos, PDFs and voice recordings are in `/data/family/uploads/`, served only to the admin or (when the admin marks a memory as shared) to readers authorized to see that person. Removing a reader on the admin page also ends their sessions.

Back up `/data/family/` daily with a consistent SQLite snapshot and an upload sync, for example in cron:

```bash
sqlite3 /data/family/family.db "VACUUM INTO '/var/backups/family/family.db'" && rsync -a --delete /data/family/uploads/ /var/backups/family/uploads/
```

## Known limits

- The sign-in page tells a visitor whether an address is on the list, because it shows the request form if it is not. That seemed acceptable for a family site; hide it if your family would mind.
- Rate limits are per address and per IP: 5 sign-in emails an hour for an address, 20 requests an hour from an IP. There is no CAPTCHA, only a hidden honeypot field. If bots find the form, add Cloudflare Turnstile or similar.
- The sign-in code is the project's own, built from standard pieces (hashed expiring 5-use magic links and 5-attempt 6-digit OTPs, an `HttpOnly` `__Host-fh_session` cookie over HTTPS, an Origin check on every form, and `/healthz` for liveness checks). Have someone review it before you invite people whose data is sensitive.

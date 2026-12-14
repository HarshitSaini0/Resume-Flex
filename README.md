# Resume tailor (self-hosted)

One-page resumes, cover letters and application answers from your own documents.
FastAPI, Postgres with pgvector, Docker. Accounts are created by you on the server; there is no public sign-up.

## What you need
- Your Oracle server (Ubuntu 24.04) and its SSH key.
- A domain pointing at it, for example `resume.harshit-saini.duckdns.org`
  (DuckDNS sends any name under your subdomain to the same IP).
- At least one AI **API key**. A Claude or ChatGPT app subscription does not include API credit; API use is billed separately (some providers have a free tier).
- Optional: a Tavily or Firecrawl API key, for reading job links.

## 1. Copy the project to the server
On your own computer:

    scp -i /path/to/your-key resume-tailor.zip ubuntu@YOUR_SERVER_IP:~
    ssh -i /path/to/your-key ubuntu@YOUR_SERVER_IP

On the server:

    sudo apt update && sudo apt install -y unzip docker.io docker-compose-v2
    unzip resume-tailor.zip && cd resume-tailor
    sudo usermod -aG docker $USER && newgrp docker

(The `docker` group is equivalent to root. Only your own account should be in it.)

## 2. Check memory and ports

    free -h
    sudo ss -tlnp | grep -E ':(80|443|8000)\s'

- Under 2 GB of RAM: add swap once.

      sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
      echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

  If it is still too tight, set `EMBEDDINGS=off` in `.env` (keyword search only).
- Apache listed on 80/443: use **step 5A**. Nothing listed: use **step 5B**.
- Something already on 8000: change `127.0.0.1:8000:8000` in `docker-compose.yml` to `127.0.0.1:8010:8000` and use 8010 below.

## 3. Create secrets and start

    ./setup.sh
    docker compose up -d --build
    docker compose ps
    curl -I http://127.0.0.1:8000/

The first build takes several minutes. You want `HTTP/1.1 200 OK`.
**Copy `MASTER_KEY` from `.env` into a password manager.** Without it, saved API keys and two-step sign-in cannot be decrypted.

## 4. Create your account

    docker compose exec app python -m app.cli adduser harshit00saini00199@gmail.com

To let someone else in, run it again with their email. Each person sees only their own data.

## 5A. HTTPS through your existing Apache
1. Edit `ServerName` in `apache-resume.conf` if you want a different name.
2. Run:

       sudo cp apache-resume.conf /etc/apache2/sites-available/resume.conf
       sudo a2enmod proxy proxy_http headers
       sudo a2ensite resume
       sudo apache2ctl configtest && sudo systemctl reload apache2
       sudo certbot --apache -d resume.harshit-saini.duckdns.org --redirect --hsts

## 5B. HTTPS with the included Caddy (only if ports 80 and 443 are free)

    sed -i 's/^DOMAIN=.*/DOMAIN=resume.harshit-saini.duckdns.org/' .env
    docker compose --profile caddy up -d

Caddy gets the certificate by itself. Use `--profile caddy` in later `docker compose` commands too.

## 6. Open the firewall
In the Oracle console: **Networking > Virtual cloud networks > your VCN > Security Lists** and add ingress rules for TCP **80** and **443** from `0.0.0.0/0`. Do **not** open 8000 or 5432.

On the server (skip if your Apache site is already reachable from outside):

    sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT
    sudo netfilter-persistent save

## 7. First use
Open `https://resume.harshit-saini.duckdns.org` and sign in.

1. **Edit profile**: set an avatar, then turn on **two-step sign-in** (add the setup key to Google Authenticator or similar).
2. **Settings**: add an AI key with the model ID from that provider's docs. Press **Test**. Add a second with priority 2 as the backup.

   | Provider | Service to pick | Base URL |
   |---|---|---|
   | Anthropic | Anthropic | leave empty |
   | OpenAI | OpenAI-compatible | leave empty |
   | Google Gemini | OpenAI-compatible | `https://generativelanguage.googleapis.com/v1beta/openai` |
   | Groq | OpenAI-compatible | `https://api.groq.com/openai/v1` |
   | OpenRouter | OpenAI-compatible | `https://openrouter.ai/api/v1` |

3. Add a Tavily or Firecrawl key for job links.
4. **My details**: fill in your details, press **Save details**, upload your documents.
5. **Create resume**: paste a job link and press **Fetch job and company**, or paste the posting. Then **Write**.

LinkedIn and Glassdoor often require a login, so fetching them may fail. Use the company's careers page or paste the text.

## 8. Backups and updates

    ./backup.sh
    (crontab -l 2>/dev/null; echo "15 3 * * * cd $HOME/resume-tailor && ./backup.sh >> backups.log 2>&1") | crontab -

Copy `backups/` to your own computer now and then. To restore:

    gunzip -c backups/FILE.sql.gz | docker compose exec -T db psql -U resume resume

Monthly updates:

    docker compose pull db && docker compose build --pull && docker compose up -d
    sudo apt update && sudo apt upgrade -y

## Security: what is done, and what is up to you
No system is 100% secure. This is what the app does:

- No sign-up page. Passwords hashed with Argon2id, 12 characters minimum. Login attempts are limited. Optional two-step codes.
- Session cookies are HttpOnly, Secure and SameSite=Strict; changing your password signs out other devices.
- API keys are encrypted in the database and never sent back to the browser.
- Every record is checked against the signed-in user.
- Strict content security policy; page content is never inserted as HTML. Avatars are re-encoded.
- The database has no published port and no internet access. The app container is read-only, non-root and has no extra privileges.

Your part:

- Turn on two-step sign-in and use a unique password.
- Use SSH keys only: set `PasswordAuthentication no` in `/etc/ssh/sshd_config`, check `sudo sshd -T | grep passwordauth`, then `sudo systemctl restart ssh`. Keep your current session open while testing a new one.
- `sudo apt install unattended-upgrades`.
- Set a spending limit on each AI provider account.

Know these limits:

- Your documents and details are sent to whichever AI provider answers, and job links to Tavily or Firecrawl. Check their data terms. Free tiers may train on your data.
- Anyone with root on the server can read the database and `.env`.
- This has not had an independent security audit.

## If something breaks

    docker compose logs --tail 80 app

| Symptom | Fix |
|---|---|
| Build fails downloading the search model | Set `EMBEDDINGS=off` in `.env`, build again |
| App keeps restarting | Check the logs; often low memory (see step 2) |
| 502 in the browser | `docker compose ps`; the app must be running |
| Sign-in works but you are signed out again | Open the site with `https://`, not `http://` |
| Forgot password | `docker compose exec app python -m app.cli passwd you@example.com` |
| Lost your authenticator | `docker compose exec app python -m app.cli reset2fa you@example.com` |
| Too many attempts | Wait 15 minutes or `docker compose restart app` |

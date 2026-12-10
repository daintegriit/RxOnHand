# Deploying RxOnHand

Every command below is labelled with where it runs: **[Mac]** for your laptop,
**[server]** for the EC2 host.

The target shape is one EC2 instance running the compose stack behind Caddy,
which obtains and renews TLS on its own. That is roughly $10–15/month and it is
the right size for this. ECS + RDS + ElastiCache is the textbook answer and
costs five times as much to run a demo.

---

## Before anything else

This system holds synthetic patient records and publishes its sign-in
credentials in the README. It is **not HIPAA-compliant** — no encryption at
rest, no BAAs, no breach procedure, no key management. Deploying it publicly is
fine *because* the data is fake. Keep it that way:

- Do not load real patient data into a deployed instance.
- Leave the demo banner on (`DEMO_DATA` in `frontend/src/App.tsx`).
- If you ever change the first point, the second stops being enough.

---

## 1. Check it builds locally first

**[Mac]**

```bash
cd ~/Coding/VScodeProjects/RXOnHand
cp .env.docker.example .env.docker
```

Fill in `.env.docker`. Generate the signing key rather than inventing one:

**[Mac]**

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
python3 -c "import secrets; print(secrets.token_urlsafe(24))"
```

First into `JWT_SECRET`, second into `POSTGRES_PASSWORD`. Then:

**[Mac]**

```bash
docker compose --env-file .env.docker up --build
```

The API container migrates before it serves, so the schema is built for you.
Seed it in a second terminal:

**[Mac]**

```bash
docker compose --env-file .env.docker exec api python -m app.seed
```

Open <http://localhost:8080>. If the customer lookup and the staff console both
work there, the image is sound and the rest is infrastructure.

---

## 2. Provision the server

A `t4g.small` (2 vCPU, 2 GB, ARM) is enough and cheaper than x86. The frontend
build is the memory-hungry step and it happens in the image, so if you build on
the instance, give it swap or build elsewhere and push to a registry.

Security group: inbound 80 and 443 from anywhere, 22 from your address only.
Postgres and Redis stay on the compose network and are never published.

Point an A record at the elastic IP and let it propagate before step 4 — Caddy's
certificate request will fail against a domain that doesn't resolve yet.

---

## 3. Install Docker on the server

**[server]**

```bash
sudo dnf install -y docker git
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
```

Log out and back in for the group to apply. On Ubuntu, `apt install docker.io`
and add the compose plugin.

---

## 4. Deploy

**[server]**

```bash
git clone https://github.com/daintegriit/RxOnHand.git
cd RxOnHand
cp .env.docker.example .env.docker
```

Edit `.env.docker` on the server — **generate new secrets, don't copy the ones
from your laptop.** Set:

```
ENVIRONMENT=production
DOMAIN=rxonhand.yourdomain.com
ACME_EMAIL=you@yourdomain.com
CORS_ORIGINS=https://rxonhand.yourdomain.com
TRUSTED_PROXY_HOPS=2
```

`TRUSTED_PROXY_HOPS=2` matters: Caddy appends one hop and nginx appends another.
Set it to 1 and every caller gets charged to Caddy's address, so one visitor
rate-limits everybody. Set it to 3 and callers can forge the header to dodge the
limit entirely.

**[server]**

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml \
  --env-file .env.docker up -d --build
docker compose --env-file .env.docker logs -f caddy
```

Watch for the certificate to be issued. Then seed:

**[server]**

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml \
  --env-file .env.docker exec api python -m app.seed
```

---

## 5. Verify the things that are easy to get wrong

**[Mac]**

```bash
curl -s https://rxonhand.yourdomain.com/health
curl -sI https://rxonhand.yourdomain.com | grep -i strict-transport
curl -s "https://rxonhand.yourdomain.com/api/public/drugs?q=lipitor"
```

Then confirm the refusals still refuse in production, not just in tests:

- A controlled substance returns `availability: "call_store"`, never a count:
  `/api/public/availability?drug_id=<oxycodone>&latitude=40.86&longitude=-74.16`
- Rate limiting bites after `PUBLIC_RATE_LIMIT` requests in a minute — and
  check it bites *per caller*, not globally, which is what a wrong
  `TRUSTED_PROXY_HOPS` would cause.
- `/api/customers` without a token returns 401.

---

## Updating

**[server]**

```bash
cd RxOnHand && git pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml \
  --env-file .env.docker up -d --build
```

Migrations run automatically on API start. The app refuses to serve against a
schema it doesn't match, so a failed migration stops the deploy instead of
producing confusing 500s later.

---

## Backups

The Postgres volume is the only state worth keeping, and for a demo it is
regenerable from `app.seed`. If that changes:

**[server]**

```bash
docker compose --env-file .env.docker exec db \
  pg_dump -U rxonhand rxonhand | gzip > rxonhand-$(date +%F).sql.gz
```

---

## Known gaps

- **Migrations run on API start.** Correct for one instance. With replicas,
  move them to a job that runs to completion first.
- **No log aggregation.** `docker compose logs` is the whole story.
- **Caddy's volume holds the certificates.** Destroy it and Let's Encrypt
  re-issues, which is rate-limited — don't do it casually.
- **Single instance, single AZ.** The box going away takes the site with it.

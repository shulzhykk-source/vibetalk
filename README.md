# VibeTalk

A Telegram bot that helps people practice spoken English in real-life situations
(ordering coffee, a job interview, a doctor visit...). An AI partner plays the other role,
then gives feedback and turns useful phrases into flashcards with spaced repetition.

This repository is also a **DevOps portfolio project**: the bot is small on purpose, and most of the
work is the delivery pipeline and the operations around it - CI/CD with automatic rollback,
a hardened server, PostgreSQL with streaming replication, verified backups, and a failover drill
documented in a [runbook](docs/RUNBOOK.md).

## What it demonstrates

| Area | What is in the repo | Status |
|---|---|---|
| CI | GitHub Actions: lint (ruff), tests on a real PostgreSQL service container, Docker build, compose validation | done |
| CD | Push to `main` -> image to ghcr.io -> SSH deploy -> health check -> **automatic rollback** | done |
| Containers | Non-root user, read-only filesystem, all capabilities dropped, memory limits, log rotation, health check | done |
| Databases | PostgreSQL 16, **streaming replication** (primary + replica), replication slot | done |
| Backups | Daily `pg_dump`, integrity check, rotation, **restore test** into a temporary database | done |
| Reliability drills | Failover to the replica (14 s) and failback (25 s) rehearsed on the real server, no data lost | done |
| Operations | [Runbook](docs/RUNBOOK.md) with 8 incident scenarios and an honest list of gaps | done |
| Server hardening | SSH keys only, root login off, firewall, dedicated deploy user and robot key | done |
| Infrastructure as Code | **OpenTofu** (server + firewall on DigitalOcean) and **Ansible** (configuration); a clean server was built and the playbook re-run with `changed=0` | done |
| Cloud | Move to a managed cloud setup, off-site backups, replica on a separate machine | planned |
| Monitoring | Prometheus + Grafana, alerts, a health check that tests the database | planned |
| Security scanning | Image and dependency scanning in CI | planned |

## Rebuild a server from scratch

The whole server is reproducible from this repository (OpenTofu is the open-source fork of Terraform and uses the same HCL).

1. Create the server and firewall (needs a DigitalOcean API token in the `DIGITALOCEAN_TOKEN` environment variable, never in a file):

   ```
   cd infra && tofu init && tofu apply
   ```

2. Copy `ansible/inventory.example.ini` to `ansible/inventory.ini`, put the new IP in it (first run as `root`), then configure the server:

   ```
   cd ansible && ansible-playbook site.yml
   ```

3. Fill in `~/vibetalk/.env` on the server (secrets are deliberately not in Ansible), then push to `main` so the pipeline deploys the app.
4. Switch the inventory user to `deploy` (the playbook turns root login off) and run the playbook again: it must report `changed=0`.

Remove a test server with `tofu destroy`.

## Architecture

```mermaid
flowchart LR
    U[User in Telegram] <-->|long polling| BOT
    subgraph Server["Server (Docker Compose)"]
        BOT[vibetalk<br/>Python bot] -->|SQL| DB[(vibetalk-db<br/>PostgreSQL primary)]
        DB -->|streaming replication| REP[(vibetalk-db-replica<br/>read-only copy)]
        CRON[cron 03:17 UTC] -->|pg_dump| BK[/~/backups<br/>7 daily copies/]
        DB -.-> CRON
    end
    BOT -->|HTTPS| AI[Gemini API]
```

- No inbound ports except SSH: the bot polls Telegram, so nothing is exposed to the internet.
- The database port is not published; only containers in the Compose network can reach it.

## Delivery pipeline

```mermaid
flowchart LR
    P[git push to main] --> C[CI: ruff + pytest<br/>on PostgreSQL]
    C --> D[CI: compose check<br/>+ docker build]
    D --> R[Publish image<br/>ghcr.io :sha]
    R --> S[SSH to server<br/>pull + up]
    S --> H{healthy<br/>in 3 min?}
    H -->|yes| OK[done, new image recorded]
    H -->|no| RB[automatic rollback<br/>to previous image]
```

Details that matter:

- Every image is tagged with the commit SHA, so any version can be redeployed exactly.
- The deploy job has its own SSH key that can only log in as the unprivileged `deploy` user; the
  server host key is pinned in a secret.
- Jobs get the minimum GitHub permissions they need; runs are serialized so two deploys never overlap.
- The previous healthy image is stored on the server (`.current_image`); a failed deploy restores it
  and the job ends red. Tested with a deliberately broken image.

## Reliability, measured

| Drill | Result |
|---|---|
| Primary database stopped, replica promoted, bot switched over | 14 seconds |
| Return to the normal layout (data written during the incident kept) | 25 seconds |
| Data lost in the drill | none observed |
| Backup restore test (compares row counts with the live database) | passes |

Steps and commands: [docs/RUNBOOK.md](docs/RUNBOOK.md). It also lists what is **not** covered yet.

## Repository layout

```
src/                  the bot (bot.py, ai_helper.py, database.py, scenarios*.py)
tests/                pytest; database tests need PostgreSQL (DATABASE_URL)
scripts/              deploy.sh, backup.sh, restore-test.sh, setup-replication.sh,
                      replica-entrypoint.sh, failover.sh, failback.sh, healthcheck.py
.github/workflows/    ci.yml (checks), deploy.yml (publish + deploy)
docs/RUNBOOK.md       what to do when something breaks
Dockerfile            image of the bot
docker-compose.yml    bot + PostgreSQL primary + replica
```

## Run it locally

You need Docker and a Telegram bot token (from @BotFather) and a Gemini API key.

```bash
cp .env.example .env
# add to .env:  TELEGRAM_TOKEN=...  GEMINI_API_KEY=...
#               POSTGRES_PASSWORD=<any long random string>
#               REPLICATION_PASSWORD=<any long random string>
mkdir -p data
docker compose up -d --build bot     # also starts the database the bot depends on
docker compose logs -f bot
```

The replica is part of the server layout (its helper scripts are copied there by the pipeline),
so locally only the bot and the primary database run.

Run the tests (they need a PostgreSQL; this one-liner starts a throwaway one):

```bash
docker run -d --name pg-test -e POSTGRES_USER=vibetalk -e POSTGRES_PASSWORD=ci \
  -e POSTGRES_DB=vibetalk_test -p 5432:5432 postgres:16-alpine
pip install -r requirements-dev.txt
# PowerShell: $env:DATABASE_URL="postgresql://vibetalk:ci@localhost:5432/vibetalk_test"; pytest -q
DATABASE_URL=postgresql://vibetalk:ci@localhost:5432/vibetalk_test pytest -q
ruff check src tests
```

## Known limitations

- Replica and backups live on the same server as the primary: they protect from a database
  crash, not from losing the machine. Off-site copies and a second machine come with the cloud stage.
- Failover is manual (a script a person starts), on purpose; automatic failover tools are too much
  for a project this size.
- Replication is asynchronous, so the last moments before a crash can be missing on the replica.
- One bot instance per Telegram token (long polling); scaling out would need webhooks.
- No monitoring or alerts yet (planned).

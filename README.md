# VibeTalk

Two Telegram bots that help people practice spoken English in real-life situations:

- **VibeTalk** for adults (ordering coffee, a job interview, a doctor visit...). An AI partner plays the
  other role, then gives feedback and turns useful phrases into flashcards with spaced repetition.
- **VibeTalk Kids** for children 4-16 in four age groups. A voice teacher ("Miss Lily") teaches a few useful phrases
  per lesson, the child repeats them aloud, talks with the teacher, and gets a small "mission for real life".
  Built with child safety in mind (see [Kids bot](#kids-bot)).

This repository is also a **DevOps portfolio project**: the bots are small on purpose, and most of the
work is the delivery pipeline and the operations around it - CI/CD with security gates and automatic rollback,
a hardened server, PostgreSQL with streaming replication, verified backups, infrastructure as code, and a
failover drill documented in a [runbook](docs/RUNBOOK.md).

## What it demonstrates

| Area | What is in the repo | Status |
|---|---|---|
| CI | GitHub Actions: lint (ruff), tests on a real PostgreSQL service container, Docker build, compose validation | done |
| Security scanning | **gitleaks** (secrets in the whole git history), **pip-audit** (dependencies), **Trivy** (image, fails on fixable CRITICAL), Dependabot weekly update PRs | done |
| IaC checks in CI | `tofu fmt` + `tofu validate`, `ansible-lint`, playbook syntax check - no real server is touched | done |
| Branch protection | Ruleset on `main`: changes only through a pull request with 4 required checks, no force push, no deletion | done |
| CD | Merge to `main` -> checks again -> image to ghcr.io -> SSH deploy -> health check of **both bots** -> **automatic rollback** | done |
| Containers | Non-root user, read-only filesystem, all capabilities dropped, memory limits, log rotation, health check (heartbeat + database) | done |
| Databases | PostgreSQL 16, **streaming replication** (primary + replica), replication slot; separate database and role per bot | done |
| Backups | Daily `pg_dump` per database, integrity check, rotation, **restore test** into a temporary database (tables are discovered automatically) | done |
| Reliability drills | Failover to the replica and failback rehearsed on the real server (adult bot, then both bots), no data lost. The second drill found a real bug (kids health check) that was fixed afterwards | done |
| Monitoring | Watchdog every minute (container state, disk usage) with alerts to Telegram, plus an external dead-man's switch (Healthchecks.io); the alert path was tested by stopping the bot | done |
| Operations | [Runbook](docs/RUNBOOK.md) with incident scenarios and an honest list of gaps | done |
| Server hardening | SSH keys only, root login and password login off, firewall (only SSH open), dedicated deploy user and robot key, secrets files readable by the owner only | done |
| Infrastructure as Code | **OpenTofu** (server + firewall on DigitalOcean) and **Ansible** (configuration); a clean server was built and the playbook re-run with `changed=0` | done |
| Metrics and dashboards | **Prometheus + Grafana** with node-exporter and cAdvisor in a separate compose project (memory-capped, ports on localhost only, viewed through an SSH tunnel); dashboard is provisioned from code. **Alert rules** (container missing, memory, disk) go through Alertmanager to Telegram and were tested on the real server. Found and fixed a cAdvisor/Docker 29 incompatibility | done |
| Cloud | Move to a managed cloud setup, off-site backups, replica on a separate machine | planned |

## Rebuild a server from scratch

The whole server is reproducible from this repository (OpenTofu is the open-source fork of Terraform and uses the same HCL).

1. Create the server and firewall (needs a DigitalOcean API token in the `DIGITALOCEAN_TOKEN` environment variable, never in a file):

   ```
   cd infra && tofu init && tofu apply
   ```

2. Copy `ansible/inventory.example.ini` to `ansible/inventory.ini`, put the new IP in it (first run as `root`), install the
   collections and configure the server:

   ```
   cd ansible && ansible-galaxy collection install -r requirements.yml && ansible-playbook site.yml
   ```

3. Fill in `~/vibetalk/.env` (and `~/vibetalk/.env.kids` for the kids bot) on the server - secrets are deliberately not in Ansible -
   then push to `main` so the pipeline deploys the app.
4. Switch the inventory user to `deploy` (the playbook turns root login off) and run the playbook again: it must report `changed=0`.

Remove a test server with `tofu destroy`.

## Architecture

```mermaid
flowchart LR
    U[Adult in Telegram] <-->|long polling| BOT
    K[Child in Telegram] <-->|long polling| KIDS
    subgraph Server["Server (Docker Compose)"]
        BOT[vibetalk<br/>adult bot] -->|SQL| DB[(vibetalk-db<br/>PostgreSQL primary)]
        KIDS[vibetalk-kids<br/>same image, own secrets] -->|SQL, own database| DB
        DB -->|streaming replication| REP[(vibetalk-db-replica<br/>read-only copy)]
        CRON[cron 03:17 and 03:27 UTC] -->|pg_dump, one per database| BK[/~/backups and ~/backups-kids<br/>7 daily copies each/]
        DB -.-> CRON
        WATCH[alert.sh every minute]
    end
    BOT -->|HTTPS| AI[Gemini API]
    KIDS -->|HTTPS| AI
    WATCH -->|alerts| TG[Telegram chat of the owner]
```

- No inbound ports except SSH: the bots poll Telegram, so nothing is exposed to the internet.
- The database port is not published; only containers in the Compose network can reach it.
- Both bots run from one image (`command` differs), but have separate environment files, separate databases and roles,
  and separate backup folders, so a mistake in one does not touch the other.

## Delivery pipeline

```mermaid
flowchart LR
    PR[Pull request] --> CHK[check<br/>ruff + pytest on PostgreSQL]
    PR --> SEC[security<br/>gitleaks + pip-audit]
    PR --> IAC[iac<br/>tofu validate + ansible-lint]
    CHK --> DK[docker<br/>compose check + build + Trivy]
    DK --> M{all 4 green?<br/>branch protection}
    SEC --> M
    IAC --> M
    M -->|merge to main| R[Same checks again,<br/>publish image ghcr.io :sha]
    R --> S[SSH to server<br/>pull + up]
    S --> H{both bots healthy<br/>in 3 min?}
    H -->|yes| OK[done, new image recorded]
    H -->|no| RB[automatic rollback<br/>to previous image]
```

Details that matter:

- Every image is tagged with the commit SHA, so any version can be redeployed exactly.
- The deploy job has its own SSH key that can only log in as the unprivileged `deploy` user; the
  server host key is pinned in a secret.
- Jobs get the minimum GitHub permissions they need; runs are serialized so two deploys never overlap.
- The previous healthy image is stored on the server (`.current_image`); a failed deploy restores it
  and the job ends red. Tested with a deliberately broken image. The kids bot is only part of the check
  when its secrets file is filled in, so a fresh test server does not fail the deploy.
- Dependabot opens pull requests for libraries, GitHub Actions and the base image; they go through the same
  checks and are merged one at a time while watching the bots.

## Reliability, measured

| Drill | Result |
|---|---|
| Primary database stopped, replica promoted, adult bot switched over (2026-12-02) | 14 seconds |
| Same with both bots (2026-12-16) | first run: the script timed out on a kids health check bug (found and fixed); second run: 47 seconds, both bots answered |
| Return to the normal layout with both bots and both databases (2026-12-16) | 58 seconds |
| Data lost in the drills | none observed (a marker row written on the replica came back) |
| External alert: bot stopped on purpose | Telegram message in about 2 minutes, email from Healthchecks.io in about 10 |
| Backup restore test, main database (compares row counts with the live database) | passes |
| Backup restore test, kids database | passes |

Steps and commands: [docs/RUNBOOK.md](docs/RUNBOOK.md). It also lists what is **not** covered yet.

## Kids bot

`VibeTalk Kids` is a second service, built so that it can be tested with real families without risking children's data:

- **Minimal data.** It stores only the Telegram id, the age group, stars, streak and learned words. It does not store
  conversation text, voice or photos, and never asks for a surname, address, school or phone. `/delete_me` removes everything.
- **Two safety layers.** The child's message is checked before it goes to the AI (personal data, adult topics, signs of distress),
  and the AI reply is checked again before it is sent.
- **Limits.** A daily limit of replies per child and a global daily limit protect the AI quota.
- **Honest about being an AI.** The teacher says so when asked.
- **Learning design.** Lessons are a fixed curriculum per age group (a few life-useful phrases, a short dialogue, a "mission for real life"),
  spaced repetition of words, and a lesson counts as done only when the child really said the required words.
- **Tested.** Pure logic (spaced repetition, streaks, safety filters, curriculum, helper functions) is covered by unit tests that run in CI.

Settings of the kids bot (names only, values live in `.env.kids` on the server): `KIDS_TELEGRAM_TOKEN`, `GEMINI_API_KEY`,
`KIDS_DATABASE_URL`, `KIDS_DAILY_LIMIT`, `KIDS_GLOBAL_DAILY_LIMIT`, `REMINDER_TZ`.

## Repository layout

```
src/                  the adult bot (bot.py, ai_helper.py, database.py, scenarios*.py)
src/kids_bot.py       the kids bot entry point; src/kids/ holds its logic (curriculum, safety, storage, spaced repetition...)
tests/                pytest; database tests need PostgreSQL (DATABASE_URL)
scripts/              deploy.sh, backup.sh, restore-test.sh, setup-replication.sh, replica-entrypoint.sh,
                      failover.sh, failback.sh, healthcheck.py, alert.sh
infra/                OpenTofu: server and firewall
ansible/              playbook and roles (base, docker, firewall, ssh_hardening, users, app), requirements.yml
.github/workflows/    ci.yml (checks), deploy.yml (publish + deploy)
.github/dependabot.yml  weekly dependency update PRs
docs/RUNBOOK.md       what to do when something breaks
Dockerfile            image shared by both bots
docker-compose.yml    adult bot + kids bot + PostgreSQL primary + replica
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
so locally only the bot and the primary database run. The kids bot needs its own `.env.kids`
and its own database. On the server the database and role are created by `scripts/init-kids-db.sh`, which the deploy script runs.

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
- The watchdog only knows "up or down" and disk usage; there are no metrics or dashboards yet (planned).
  The external check covers the loss of the whole server, but it is email only and its secret ping URL is put on the server by hand.
- A deploy during a failover would undo it (the runbook says not to deploy; the pipeline does not enforce it).
- CI takes base images from the AWS public mirror because Docker Hub rate-limited the shared runners; a mirror can lag behind.
- SQL of the kids bot is tested only against a real PostgreSQL in manual checks, not yet by automated integration tests.
- The kids bot has no automated end-to-end test of the Telegram conversation (handlers are tested by hand during a pilot).

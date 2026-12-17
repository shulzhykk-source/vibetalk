# VibeTalk Runbook

What to do when something breaks. Written for the person on call (today: one person).
Every command was run on the real server unless it is marked **not rehearsed**.

## 1. The system in one minute

```
GitHub pull request -> CI (check, security, iac, docker) -> merge to main -> same CI -> image to ghcr.io -> SSH deploy
                                                                                               |
Server (Ubuntu 24.04, Docker Compose, folder ~/vibetalk)  <------------------------------------+
  vibetalk            the adult Telegram bot (Python)
  vibetalk-kids       the kids Telegram bot (same image, own secrets and own database)
  vibetalk-db         PostgreSQL 16, the primary (databases: vibetalk and vibetalk_kids)
  vibetalk-db-replica PostgreSQL 16, streaming replica (read-only copy)
Metrics (separate compose project "monitoring", folder ~/vibetalk/monitoring):
  vibetalk-prometheus, vibetalk-grafana, vibetalk-node-exporter (machine), vibetalk-cadvisor (containers),
  vibetalk-alertmanager (sends Prometheus alerts to Telegram)
Backups: ~/backups/*.sql.gz (adult) at 03:17 UTC and ~/backups-kids/*.sql.gz (kids) at 03:27 UTC, last 7 of each kept
Watchdog: alert.sh runs every minute (cron), checks the 4 containers and disk usage, alerts to Telegram
External check: every 5 minutes a cron job pings Healthchecks.io, but only while the adult bot is healthy.
                No ping for 10 minutes -> an email "vibetalk-server is DOWN". Works even if the whole server is dead.
```

- Connect: `ssh deploy@<SERVER_IP>` (key only, no passwords).
- Project folder on the server: `~/vibetalk` (compose file, scripts, `.env` and `.env.kids` with secrets).
- The adult bot reaches the database through `DATABASE_URL`. The host part is `${DB_HOST:-db}`:
  normally `db`, during a failover `db-replica`.
- The kids bot has its own database `vibetalk_kids` and its own role `kids` (`KIDS_DATABASE_URL` in `.env.kids`).
- Metrics and dashboards are described in section 3.13. Their ports are bound to 127.0.0.1 only, the firewall stays closed.
- The 4 cron entries (adult backup, kids backup, watchdog, Healthchecks ping) are defined in Ansible; do not add cron lines by hand.
- The kids database and role are created by `~/vibetalk/init-kids-db.sh` (safe to run again). The deploy script runs it on every deploy
  when `.env.kids` is filled in, and it prints `kids role and database are in place` in the deploy log.
- Secrets live only in `~/vibetalk/.env`, `~/vibetalk/.env.kids` and `~/.healthchecks_url` (all chmod 600) and in GitHub Secrets.
  Never paste them in chats or tickets. Enter tokens on the server with `read -rs`, never in a chat or a screenshot.

## 2. First look (works for every incident)

```
docker ps                                  # 4 containers, all "healthy"?
docker logs --tail 50 vibetalk             # what does the adult bot say?
docker logs --tail 50 vibetalk-kids        # what does the kids bot say?
docker logs --tail 50 vibetalk-db          # what does the database say?
docker inspect -f '{{.State.Health.Status}}' vibetalk vibetalk-kids
df -h /                                    # is the disk full?
free -h                                    # memory and swap
docker stats --no-stream                   # memory use of each container (limit 512 MB each)
```

The health check of a bot looks at two things: a heartbeat file that the bot rewrites every 30 seconds,
and a real `SELECT 1` against the database. `healthy` therefore means "the bot loop runs and the database answers".
It does **not** prove that Telegram, the voice engine or the AI answer, so also send a message to the bot in Telegram.

## 3. Scenarios

### 3.1 A deploy went wrong

- The pipeline waits up to 3 minutes for **both** bots to become healthy (the kids bot is checked only when
  `~/vibetalk/.env.kids` is filled in). If they do not, `deploy.sh` **rolls back automatically** to the previous image
  and the GitHub job turns red. (Checked in a real deploy: the log shows `vibetalk: healthy` and `vibetalk-kids: healthy`.
  A rollback caused by the kids bot alone was **not rehearsed**.)
- Which image is live: `cat ~/vibetalk/.current_image`
- Rollback by code (preferred, leaves a history): `git revert <bad-commit>` then open a pull request, merge it.
  `main` is protected, so a direct push is refused; the pipeline deploys the reverted code. (Rehearsed: a deliberately broken
  Dockerfile was rolled back.)
- Rollback by hand to a known image:
  ```
  cd ~/vibetalk
  IMAGE=ghcr.io/<owner>/vibetalk:<commit-sha> docker compose up -d --no-deps bot kids
  ```

### 3.2 The adult bot does not answer

1. `docker ps` - is `vibetalk` there? If not: `cd ~/vibetalk && IMAGE="$(cat .current_image)" docker compose up -d`.
2. `docker logs --tail 50 vibetalk` - look for database errors or Telegram/Gemini API errors.
3. Database errors -> go to 3.3. Telegram token problems -> section 3.8.

### 3.3 The kids bot does not answer

1. `docker ps` - is `vibetalk-kids` there and healthy?
2. `docker logs --tail 50 vibetalk-kids`. Typical causes:
   - the container stops at once with "Нет KIDS_TELEGRAM_TOKEN": `.env.kids` is empty or missing (the token is in section 3.9);
   - database errors: check that `vibetalk-db` is healthy (3.4), and that `KIDS_DATABASE_URL` in `.env.kids` is correct;
   - the child gets "На сегодня хватит" or "Я сегодня очень устала": a daily limit was reached, which is normal;
     the limits are `KIDS_DAILY_LIMIT` (per child, default 40) and `KIDS_GLOBAL_DAILY_LIMIT` (all children, default 500) in `.env.kids`;
   - voice replies are missing and only text arrives: the voice engine (edge-tts) failed, the bot then falls back to text.
3. Restart only the kids bot: `cd ~/vibetalk && IMAGE="$(cat .current_image)" docker compose up -d --force-recreate kids`.
4. The kids bot keeps no conversation on disk. After a restart a child just taps "Start" again; stars, words and progress are in the database.

### 3.4 The primary database is down  (rehearsed 2026-12-02 with the adult bot, 2026-12-16 with both bots)

Symptom: `vibetalk-db` is not running or not healthy, the bots log connection errors.
Both bots use this one PostgreSQL instance (different databases), so both are affected.

1. Try the easy fix first: `docker start vibetalk-db` and watch `docker ps`. If it comes back healthy, stop here.
2. If it does not come back, fail over to the replica:
   ```
   bash ~/vibetalk/failover.sh        # type YES
   ```
   The script: stops the primary, promotes the replica (`pg_promote`), restarts **both bots** with `DB_HOST=db-replica`
   (the kids bot takes it as `KIDS_DB_HOST`, so its secrets file stays untouched), waits for `healthy`.
   The replica holds the kids database too (replication copies the whole instance), so no kids data is missing.
   **Drill of 2026-12-16:** both bots started on the replica and the kids bot answered in Telegram, but the script ended with a
   timeout: the health check of the kids bot still asked the old host and reported `unhealthy`. This was fixed afterwards
   (`scripts/healthcheck.py` honours `KIDS_DB_HOST`, with unit tests). **Repeated after the fix (same night):** the script ended with
   `OK: failover finished in 47 seconds`, both bots answered in Telegram from the replica, and failback took 58 s again.
3. Check: send a message to each bot, then
   ```
   docker exec vibetalk-db-replica psql -U vibetalk -d vibetalk -c "select pg_is_in_recovery()"   # must be f
   ```
4. **While in failover mode:** do NOT deploy (a deploy would point the bots back at the stopped primary), do NOT start
   `vibetalk-db`, do NOT run `docker compose up -d` without `DB_HOST`. Two writable databases ("split brain") lose data.
   Expect the watchdog to send `vibetalk-db is unhealthy` messages in this mode: that is normal.
5. When the old primary is repaired, return to the normal layout:
   ```
   bash ~/vibetalk/failback.sh        # type YES
   ```
   It stops both bots, dumps **both databases** (`vibetalk` and `vibetalk_kids`) from the promoted replica, loads them into the old primary
   (the kids database is recreated by `init-kids-db.sh` and loaded as the role `kids`, so the tables belong to it), rebuilds the replica
   from scratch and starts everything normally. Copies of the dumps stay in `~/failback-<date>.sql` and `~/failback-kids-<date>.sql`:
   they contain user data, so delete them once you have checked the result.

Drill of 2026-12-16 (rehearsed on the real server): a marker table written to the kids database on the replica came back on the primary,
the tables were owned by `kids`, all four containers were healthy afterwards.
Measured with both bots (2026-12-16, second run after the fix): failover 47 s, failback 58 s with both databases
(+ about 1 minute until the new replica has copied the data).
Earlier measurement with the adult bot only (2026-12-02): failover 14 s, failback 25 s. No data written during a failover was lost.

### 3.5 Data was deleted or damaged by mistake: restore from backup

Backups are plain SQL dumps (`ls -lt ~/backups` for the adult database, `ls -lt ~/backups-kids` for the kids database).
Pick the newest good one.

Adult database:

```
docker stop vibetalk
docker exec vibetalk-db psql -U vibetalk -d postgres -c "DROP DATABASE vibetalk WITH (FORCE)" -c "CREATE DATABASE vibetalk"
gzip -dc ~/backups/vibetalk-<date>-<time>.sql.gz | docker exec -i vibetalk-db psql -U vibetalk -d vibetalk -v ON_ERROR_STOP=1 -q
docker start vibetalk
```

Kids database (the role `kids` must own the tables, so the dump is loaded as `kids`). The same drop / create / load-as-`kids` sequence
was rehearsed on the live server inside the failback drill of 2026-12-16; **restoring from a backup file was not rehearsed on the live database:**

```
docker stop vibetalk-kids
docker exec vibetalk-db psql -U vibetalk -d postgres -c "DROP DATABASE vibetalk_kids WITH (FORCE)" \
  -c "CREATE DATABASE vibetalk_kids OWNER kids" -c "REVOKE ALL ON DATABASE vibetalk_kids FROM PUBLIC"
gzip -dc ~/backups-kids/vibetalk-<date>-<time>.sql.gz | docker exec -i vibetalk-db psql -U kids -d vibetalk_kids -v ON_ERROR_STOP=1 -q
docker start vibetalk-kids
```

After this, send a message to the kids bot to confirm it can read and write.

The replica follows the primary automatically. Everything after the backup time is lost.
Status: backups of **both** databases are verified every time `restore-test.sh` runs (restore into a temporary database,
row counts of every table compared with the live database). Both drills passed on the real server on 2026-12-15.
The production restores above use the same load command but were **not rehearsed on the live databases**.

Run the drills any time (they never touch the live databases):

```
bash ~/vibetalk/restore-test.sh                                                                         # adult
BACKUP_DIR=$HOME/backups-kids DB_NAME=vibetalk_kids bash ~/vibetalk/restore-test.sh                     # kids
```

### 3.6 The replica is broken or far behind

Check: `docker exec vibetalk-db psql -U vibetalk -d vibetalk -c "select application_name, state from pg_stat_replication"`
Expected `replica1 | streaming`. If the row is missing or the replica is unhealthy, rebuild it
(the bots are not affected):

```
cd ~/vibetalk
docker rm -f vibetalk-db-replica
docker volume rm vibetalk_pgreplica
IMAGE="$(cat .current_image)" docker compose up -d
```

The replica copies the primary again in about a minute. (Same steps as in `failback.sh`, rehearsed.)

### 3.7 Disk is full

```
df -h /                      # overall
docker system df            # images, volumes
du -sh ~/backups ~/backups-kids   # backups (7 kept of each, so bounded)
docker image prune -f       # remove unused images
docker exec vibetalk-db psql -U vibetalk -d vibetalk -c \
  "select slot_name, active, pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)) as wal_kept from pg_replication_slots"
```

The watchdog (`alert.sh`) alerts when the disk is at 85% or more. If the replica is down for a long time, the primary keeps
WAL for it. It is capped (`max_slot_wal_keep_size=2GB`), so it cannot fill the disk alone, but fix the replica (3.6).
**Not rehearsed.**

### 3.8 Rotate the deploy SSH key  (rehearsed once, after a key was exposed in a screenshot)

1. On your computer create a new key pair: `ssh-keygen -t ed25519 -f ~/.ssh/vibetalk_deploy`.
2. On the server remove the old public key line from `~/.ssh/authorized_keys` and add the new `.pub`.
3. Put the new private key into the GitHub secret `SSH_PRIVATE_KEY`.
4. Run the pipeline once to confirm it can deploy.

### 3.9 A secret leaked

Rule number one: revoke first, clean up afterwards. Enter a new token on the server with `read -rs` (nothing is shown or stored in the
shell history), never in a chat, a screenshot or a PowerShell prompt.

| Secret | What to do |
|---|---|
| Adult bot token | BotFather -> revoke/regenerate, update `TELEGRAM_TOKEN` in `~/vibetalk/.env`, then `IMAGE="$(cat .current_image)" docker compose up -d --force-recreate bot` (rehearsed) |
| Kids bot token | BotFather -> revoke/regenerate, update `KIDS_TELEGRAM_TOKEN` in `~/vibetalk/.env.kids`, then `IMAGE="$(cat .current_image)" docker compose up -d --force-recreate kids`; check with `getMe` that the new token works |
| Gemini API key | Create a new key in Google AI Studio, update `GEMINI_API_KEY` in **both** `.env` and `.env.kids`, recreate both bots, delete the old key |
| Database password (adult) | Changing `POSTGRES_PASSWORD` in `.env` alone does NOT change it inside the existing database. Run `ALTER ROLE vibetalk PASSWORD '<new>'` in `vibetalk-db`, update `.env`, recreate the bot. **Not rehearsed.** |
| Database password (kids) | Put the new password in `KIDS_DATABASE_URL` **and** `DATABASE_URL` in `.env.kids` (the health check may use the second), run `bash ~/vibetalk/init-kids-db.sh` (it sets the role password in the database from that file), then recreate `kids`. **Not rehearsed.** (The script already runs on every deploy with the unchanged password.) |
| Healthchecks.io ping URL | Create a new check (or reset the URL) on the site, then `read -rs U; (umask 077; printf '%s\n' "$U" > ~/.healthchecks_url); unset U` on the server. The URL gives only the right to send "I am alive" pings |
| SSH key | 3.8 |

### 3.10 A CI check is red

`main` is protected: a pull request can be merged only when `check`, `docker`, `security` and `iac` are green.

| Red check | Meaning | What to do |
|---|---|---|
| `security` - gitleaks | A secret-like string is in the code or in the git history | Treat the secret as leaked (3.9) and revoke it first. Only then remove it from the code. Removing it from the latest commit does not remove it from history |
| `security` - pip-audit | A Python library has a known vulnerability | Raise the minimum version in `requirements.txt`, check the tests, merge |
| `docker` - Trivy | The image has a CRITICAL vulnerability that has a fix | Update the base image in the `Dockerfile` (or the library named in the report) and rebuild |
| `iac` - tofu / ansible-lint | The infrastructure code is badly formatted or invalid | Run `tofu fmt` in `infra/`, or fix what `ansible-lint` names. No server is touched by this check |
| `check` | Lint or tests fail | Read the log of the failing step |
| any job: `429 Too Many Requests` from `auth.docker.io` | Docker Hub limits pulls from the shared GitHub runners. Happened on 2026-12-16 | CI now takes the test database, the Python base image and Trivy from the AWS public mirror (`public.ecr.aws`), so this should be rare. If it still happens, wait 10-15 minutes and use "Re-run failed jobs". If a mirror tag is missing, check the tag on the mirror |

These scanners found nothing on their first run, so most of these steps were **not yet needed in practice** (the Docker Hub row was).

### 3.11 Dependency updates (Dependabot)

Dependabot opens a pull request each week. Every merge to `main` deploys to the live server, so: merge **one at a time**, wait for
the green deploy, check both bots with `docker ps` and `docker logs`, send a message to each bot. Close the risky ones
(for example a jump of several Python versions in the base image) with the comment `@dependabot close`.
(Done on 2026-12-15: two GitHub Actions bumps and five library bumps merged, one base-image bump closed.)

### 3.12 Email "vibetalk-server is DOWN" from Healthchecks.io

Meaning: no ping arrived for 10 minutes. The ping is sent every 5 minutes, only while `vibetalk` is healthy. So either the server is
unreachable, or cron stopped, or the adult bot is unhealthy.

1. `ssh deploy@<SERVER_IP>`. If it does not connect, the server is down or the network is: use the provider's console and check the
   droplet status. After a reboot, check `docker ps` (all containers have `restart: unless-stopped`).
2. If you are in, run section 2 (`docker ps`, logs). Usually the adult bot is unhealthy and the Telegram watchdog already sent a message.
3. If everything is healthy but the check is red: `crontab -l` must show the line `vibetalk healthchecks ping`, and `~/.healthchecks_url` must exist
   and not be empty (`wc -c ~/.healthchecks_url`, about 57 characters). To test by hand:
   `curl -fsS -m 10 "$(cat ~/.healthchecks_url)"` must print `OK`.
4. The check turns green again by itself after the next ping. (Rehearsed on 2026-12-16: the adult bot was stopped for the test.)

### 3.13 Metrics and dashboards (Prometheus + Grafana)

What it is: Prometheus collects numbers every 30 seconds from node-exporter (the machine: memory, disk, CPU, load) and cAdvisor (each
container: memory, CPU). Grafana shows them on the dashboard "VibeTalk overview". Data is kept 7 days. Together the five containers
are limited to about 640 MB of memory. Nothing is open to the internet: Grafana (3000) and Prometheus (9090) listen on 127.0.0.1 only.

How to open the dashboard (from your own computer, not on the server):

1. Window 1: `ssh -N -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 deploy@<SERVER_IP>` (it prints nothing; leave it open).
2. Browser: `http://localhost:3000/d/vibetalk-overview`, log in as `admin` with the password from `~/vibetalk/monitoring/.env`
   (`GRAFANA_ADMIN_PASSWORD`; the file is chmod 600 and created by hand with `read -rsp`, never committed).
3. When done, close the window with Ctrl+C.

What to look at: "Containers running (expect 4)" must be 4. Right after a deploy it can show 6 for about 5 minutes: the replaced
containers are still "remembered" as separate series. Container memory in % of its limit should stay far from 100.

If the dashboard is empty or the stack is down: this does **not** affect the bots (separate compose project). Check
`docker ps --filter name=vibetalk-` and `docker logs vibetalk-cadvisor`. To start it again:
`cd ~/vibetalk && docker compose -f monitoring/docker-compose.yml --env-file monitoring/.env up -d`.
The deploy script starts it by itself, but only if `monitoring/.env` exists (so a rebuilt server has no monitoring until that file is created).

Lesson (2026-12-17): the first cAdvisor version (v0.49.1) did not see individual containers on the server's Docker 29
(its Docker client was too old for the new minimum API version): the dashboard showed "No data" for containers while the machine
panels worked. The log line `DockerVersion: DockerAPIVersion:` (empty) gave it away. Fixed by cAdvisor v0.55.1. After a Docker major
upgrade, open the dashboard and check that container panels still have data.

### 3.14 Telegram message "ALERT (vibetalk server)" from Prometheus

Prometheus checks 5 rules every 30 seconds (file `monitoring/prometheus/alerts.yml`); Alertmanager sends the message. When the problem
is gone, the same chat gets "RESOLVED". The old watchdog (`alert.sh`) keeps working next to it, so one problem can produce two messages.

| Message says | Rule (waits this long) | What to do |
|---|---|---|
| "A VibeTalk container is missing: only N of 4 are running" | ContainerMissing (2 min) | `docker ps -a`, then section 2 and 3.2 / 3.3 / 3.4. Expected (not a fault) while a failover is running |
| "Container X uses N% of its memory limit" | ContainerMemoryHigh, above 85% (5 min) | `docker stats --no-stream`; look at the container logs; the limit kills the container at 100%, so raise the limit or find the leak |
| "The server has only N% of its memory available" | HostMemoryLow, below 10% (10 min) | `free -m`, `docker stats --no-stream`; swap use is normal in small amounts |
| "The server disk is N% full" | HostDiskAlmostFull, above 85% (10 min) | section 3.7 |
| "Monitoring cannot read JOB" | MetricsTargetDown (3 min) | `docker ps --filter name=vibetalk-`, restart the named monitoring container; the bots are not affected |

How the Telegram settings get there: `monitoring/init-alerting.sh` (run by the deploy script) reads `TELEGRAM_TOKEN` and the first id of
`ADMIN_IDS` from `~/vibetalk/.env` (the same ones the watchdog uses) and writes `monitoring/alertmanager/alertmanager.yml` and
`telegram_token` (both mode 600, in `.gitignore`, never in git). To redo it by hand: `cd ~/vibetalk && bash monitoring/init-alerting.sh`
and then `docker restart vibetalk-alertmanager`. The deploy log must contain `init-alerting: Telegram alert config written`; if it
shows `WARNING: the alert config was not written`, there are no Prometheus alerts (the watchdog still works).

Rehearsed on 2026-12-17: the container `vibetalk-db-replica` was stopped, the ALERT message arrived in Telegram, after the start
the RESOLVED message arrived. The other four rules were checked only for syntax (`promtool check rules`), not by causing the problem.

Two real problems found while setting this up: (1) the `.env` line `ADMIN_IDS=...` has a trailing comment and Windows line ends, so
a naive reader got a bad chat id (the script now cuts both); (2) if Docker starts a container before the `alertmanager` folder exists,
Docker creates it owned by root and the deploy user cannot write into it. Fix: `docker stop vibetalk-alertmanager`,
`rmdir ~/vibetalk/monitoring/alertmanager` (it is empty), run `init-alerting.sh`, start the container again.

## 4. Numbers

| Measure | Value |
|---|---|
| Failover time (promote replica, bots back on it) | 47 s with both bots (2026-12-16, after the kids health check fix); 14 s with the adult bot only (2026-12-02) |
| Failback time | 58 s with both bots and both databases (2026-12-16), + about 1 min to rebuild the replica |
| Data lost in the failover drills | none observed (a marker row written to the kids database on the replica came back) |
| Alert path of the external check | tested 2026-12-16: adult bot stopped, Telegram message after about 2 minutes, email "DOWN" after about 10 |
| Backup schedule / retention | adult 03:17 UTC, kids 03:27 UTC / 7 copies of each |
| Restore drill (both databases) | passes (2026-12-15) |
| Worst-case data loss (RPO) after a backup restore | up to 24 hours |
| Replication mode | asynchronous: the last moments before a crash can be missing on the replica |
| Memory | each bot container has a 512 MB limit; about 180 MB used at rest; the monitoring stack is capped at about 600 MB in total |
| Alert path of Prometheus rules | tested 2026-12-17: a container was stopped, the ALERT message arrived; after the start the RESOLVED message arrived |
| Metrics | scrape every 30 s, kept 7 days (at most 1 GB), dashboard "VibeTalk overview" (machine and per-container panels) |

## 5. Known gaps (honest list)

- The replica runs on the **same server** as the primary. It protects against a database crash, not against losing the server.
  Same for backups (`~/backups`, `~/backups-kids`). Off-site copies come with the cloud stage.
- Failover is **manual** (a script a human starts). The drill of 2026-12-16 found a bug in the kids health check (fixed and drilled again),
  and showed that a deploy during a failover would undo it (the runbook says "do not deploy"; nothing in the pipeline enforces it).
  No automatic failover tool
  (such as Patroni) on purpose: too much for this project.
- Monitoring is a watchdog (container state, disk) with alerts to Telegram, plus an external Healthchecks.io check for the loss of the whole
  server (email only; the ping is sent only while the adult bot is healthy, so a dead kids bot alone is caught by the watchdog, not by it).
  Metrics, a dashboard (section 3.13) and 5 alert rules (section 3.14) exist, but the bots export no metrics of their own
  (only machine and container numbers), and only one of the five rules was tested by causing a real problem. The alerts reuse the
  watchdog's Telegram bot and chat: if that token is revoked, both stop. The dashboard is reached through an SSH tunnel, there is no
  public address. A rebuilt server has no Prometheus alerts until `.env` is filled in and the deploy runs again.
- The Healthchecks.io ping URL lives in `~/.healthchecks_url` on the server and is put there by hand (it is a secret, so it is not in
  Ansible); a rebuilt server stays silent until it is added again.
- CI takes base images from the AWS public mirror because of the Docker Hub rate limit. A mirror can lag behind Docker Hub; Dependabot
  may not follow the image name in the build argument.
- The production restores of both databases from backup files and the "kids bot failed during a deploy" rollback were **not rehearsed**.
- If the old primary's data is lost for good, the promoted replica has to become the new primary and a new replica is built from it. **Not rehearsed.**
- The kids bot has no automated test of the whole Telegram conversation and no automated test of its SQL against a real
  PostgreSQL yet (the CI already has a PostgreSQL service that could be used).

## 6. After every incident

Write 5 lines in the repository: what happened, how it was noticed, what fixed it, how long it took,
what we change so it does not happen again. Then update this file.

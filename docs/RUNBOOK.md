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
Backups: ~/backups/*.sql.gz (adult) at 03:17 UTC and ~/backups-kids/*.sql.gz (kids) at 03:27 UTC, last 7 of each kept
Watchdog: alert.sh runs every minute (cron), checks the 4 containers and disk usage, alerts to Telegram
```

- Connect: `ssh deploy@<SERVER_IP>` (key only, no passwords).
- Project folder on the server: `~/vibetalk` (compose file, scripts, `.env` and `.env.kids` with secrets).
- The adult bot reaches the database through `DATABASE_URL`. The host part is `${DB_HOST:-db}`:
  normally `db`, during a failover `db-replica`.
- The kids bot has its own database `vibetalk_kids` and its own role `kids` (`KIDS_DATABASE_URL` in `.env.kids`).
- Secrets live only in `~/vibetalk/.env` and `~/vibetalk/.env.kids` (both chmod 600) and in GitHub Secrets.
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

### 3.4 The primary database is down  (rehearsed 2026-12-02, adult bot)

Symptom: `vibetalk-db` is not running or not healthy, the bots log connection errors.
Both bots use this one PostgreSQL instance (different databases), so both are affected.

1. Try the easy fix first: `docker start vibetalk-db` and watch `docker ps`. If it comes back healthy, stop here.
2. If it does not come back, fail over to the replica:
   ```
   bash ~/vibetalk/failover.sh        # type YES
   ```
   The script: stops the primary, promotes the replica (`pg_promote`), restarts the bot with
   `DB_HOST=db-replica`, waits for `healthy`.
   **The failover script was rehearsed with the adult bot only**, and as described above it restarts only that bot. The kids bot
   reads `KIDS_DATABASE_URL`, whose host is `db`. Check the script before relying on it for the kids bot; if needed, point the kids bot
   at the replica by hand (change the host in `KIDS_DATABASE_URL` and `DATABASE_URL` of `.env.kids` to `db-replica`,
   then recreate `kids`). **Not rehearsed.**
3. Check: send a message to the bot, then
   ```
   docker exec vibetalk-db-replica psql -U vibetalk -d vibetalk -c "select pg_is_in_recovery()"   # must be f
   ```
4. **While in failover mode:** do NOT deploy, do NOT start `vibetalk-db`, do NOT run `docker compose up -d`
   without `DB_HOST`. Two writable databases ("split brain") lose data.
5. When the old primary is repaired, return to the normal layout:
   ```
   bash ~/vibetalk/failback.sh        # type YES
   ```
   It dumps everything from the promoted replica (including data written during the incident),
   loads it into the old primary, rebuilds the replica from scratch and starts everything normally.
   A copy of the dump stays in `~/failback-<date>.sql`. (Rehearsed before the kids database existed; whether the script also
   carries the kids database over was **not checked**. Read the script and rehearse it before relying on it.)

Measured: failover 14 s, failback 25 s (+ about 1 minute until the new replica has copied the data).
No data written during the failover was lost.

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

Kids database (the role `kids` must own the tables, so the dump is loaded as `kids`). **Not rehearsed on the live database:**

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
| Database password (kids) | `ALTER ROLE kids PASSWORD '<new>'` in `vibetalk-db`, update `KIDS_DATABASE_URL` **and** `DATABASE_URL` in `.env.kids` (the health check uses the second), recreate `kids`. **Not rehearsed.** |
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

These scanners found nothing on their first run, so these steps were **not yet needed in practice**.

### 3.11 Dependency updates (Dependabot)

Dependabot opens a pull request each week. Every merge to `main` deploys to the live server, so: merge **one at a time**, wait for
the green deploy, check both bots with `docker ps` and `docker logs`, send a message to each bot. Close the risky ones
(for example a jump of several Python versions in the base image) with the comment `@dependabot close`.
(Done on 2026-12-15: two GitHub Actions bumps and five library bumps merged, one base-image bump closed.)

## 4. Numbers

| Measure | Value |
|---|---|
| Failover time (promote replica, bot back on it) | 14 s (rehearsed 2026-12-02, adult bot) |
| Failback time | 25 s + about 1 min to rebuild the replica |
| Data lost in the failover drill | none observed |
| Backup schedule / retention | adult 03:17 UTC, kids 03:27 UTC / 7 copies of each |
| Restore drill (both databases) | passes (2026-12-15) |
| Worst-case data loss (RPO) after a backup restore | up to 24 hours |
| Replication mode | asynchronous: the last moments before a crash can be missing on the replica |
| Memory | each bot container has a 512 MB limit; about 180 MB used at rest |

## 5. Known gaps (honest list)

- The replica runs on the **same server** as the primary. It protects against a database crash, not against losing the server.
  Same for backups (`~/backups`, `~/backups-kids`). Off-site copies come with the cloud stage.
- Failover is **manual** (a script a human starts), and the script switches only the adult bot. No automatic failover tool
  (such as Patroni) on purpose: too much for this project.
- Monitoring is a watchdog (container state, disk) with alerts to Telegram. There are **no metrics or dashboards** yet
  (planned: Prometheus and Grafana). The watchdog runs on the same server, so if the whole server dies nobody is alerted;
  an external "is the server alive" check is planned.
- The kids database and its role were **created by hand**, not by code. A new server built from the repository gets an empty kids setup
  until they are created (the creation commands are not yet in Ansible).
- The kids backup cron line is defined in Ansible, but on the live server it was first added by hand. Before the playbook is applied,
  remove the manual line (`crontab -e`), otherwise the kids backup runs twice.
- The production restores of both databases and the "kids bot failed during a deploy" rollback were **not rehearsed**.
- If the old primary's data is lost for good, the promoted replica has to become the new primary and a new replica is built from it. **Not rehearsed.**
- The kids bot has no automated test of the whole Telegram conversation and no automated test of its SQL against a real
  PostgreSQL yet (the CI already has a PostgreSQL service that could be used).

## 6. After every incident

Write 5 lines in the repository: what happened, how it was noticed, what fixed it, how long it took,
what we change so it does not happen again. Then update this file.

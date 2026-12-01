# VibeTalk Runbook

What to do when something breaks. Written for the person on call (today: one person).
Every command was run on the real server unless it is marked **not rehearsed**.

## 1. The system in one minute

```
GitHub push -> CI (lint, tests on PostgreSQL, docker build) -> image to ghcr.io -> SSH deploy
                                                                                   |
Server (Ubuntu 24.04, Docker Compose, folder ~/vibetalk)  <------------------------+
  vibetalk            the Telegram bot (Python)
  vibetalk-db         PostgreSQL 16, the primary (all reads and writes)
  vibetalk-db-replica PostgreSQL 16, streaming replica (read-only copy)
Backups: ~/backups/*.sql.gz, every day 03:17 UTC, last 7 kept
```

- Connect: `ssh deploy@<SERVER_IP>` (key only, no passwords).
- Project folder on the server: `~/vibetalk` (compose file, scripts, `.env` with secrets).
- The bot reaches the database through `DATABASE_URL`. The host part is `${DB_HOST:-db}`:
  normally `db`, during a failover `db-replica`.
- Secrets live only in `~/vibetalk/.env` (chmod 600) and in GitHub Secrets. Never paste them in chats or tickets.

## 2. First look (works for every incident)

```
docker ps                                  # 3 containers, all "healthy"?
docker logs --tail 50 vibetalk             # what does the bot say?
docker logs --tail 50 vibetalk-db          # what does the database say?
docker inspect -f '{{.State.Health.Status}}' vibetalk
df -h /                                    # is the disk full?
free -h                                    # memory and swap
```

Important: the bot's health check only looks at a heartbeat file. **`healthy` does not prove the
bot can reach the database.** Always also send a message to the bot in Telegram.

## 3. Scenarios

### 3.1 A deploy went wrong

- The pipeline waits up to 3 minutes for the bot to become healthy. If it does not, `deploy.sh`
  **rolls back automatically** to the previous image and the GitHub job turns red.
- Which image is live: `cat ~/vibetalk/.current_image`
- Rollback by code (preferred, leaves a history): `git revert <bad-commit>` then `git push`.
  The pipeline deploys the reverted code. (Rehearsed: a deliberately broken Dockerfile was rolled back.)
- Rollback by hand to a known image:
  ```
  cd ~/vibetalk
  IMAGE=ghcr.io/<owner>/vibetalk:<commit-sha> docker compose up -d --no-deps bot
  ```

### 3.2 The bot does not answer

1. `docker ps` - is `vibetalk` there? If not: `cd ~/vibetalk && IMAGE="$(cat .current_image)" docker compose up -d`.
2. `docker logs --tail 50 vibetalk` - look for database errors or Telegram/Gemini API errors.
3. Database errors -> go to 3.3. Telegram token problems -> section 3.8.

### 3.3 The primary database is down  (rehearsed 2026-12-02)

Symptom: `vibetalk-db` is not running or not healthy, the bot logs connection errors.

1. Try the easy fix first: `docker start vibetalk-db` and watch `docker ps`. If it comes back healthy, stop here.
2. If it does not come back, fail over to the replica:
   ```
   bash ~/vibetalk/failover.sh        # type YES
   ```
   The script: stops the primary, promotes the replica (`pg_promote`), restarts the bot with
   `DB_HOST=db-replica`, waits for `healthy`.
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
   A copy of the dump stays in `~/failback-<date>.sql`.

Measured: failover 14 s, failback 25 s (+ about 1 minute until the new replica has copied the data).
No data written during the failover was lost.

### 3.4 Data was deleted or damaged by mistake: restore from backup

Backups are plain SQL dumps in `~/backups` (`ls -lt ~/backups`). Pick the newest good one.

```
docker stop vibetalk
docker exec vibetalk-db psql -U vibetalk -d postgres -c "DROP DATABASE vibetalk WITH (FORCE)" -c "CREATE DATABASE vibetalk"
gzip -dc ~/backups/vibetalk-<date>-<time>.sql.gz | docker exec -i vibetalk-db psql -U vibetalk -d vibetalk -v ON_ERROR_STOP=1 -q
docker start vibetalk
```

The replica follows the primary automatically. Everything after the backup time is lost.
Status: backups are verified every time `restore-test.sh` runs (restore into a temporary database,
row counts compared with the live database - rehearsed). The production restore above uses the same
load command but was **not rehearsed on the live database**.

Run the drill any time (it never touches the live database): `bash ~/vibetalk/restore-test.sh`

### 3.5 The replica is broken or far behind

Check: `docker exec vibetalk-db psql -U vibetalk -d vibetalk -c "select application_name, state from pg_stat_replication"`
Expected `replica1 | streaming`. If the row is missing or the replica is unhealthy, rebuild it
(the bot is not affected):

```
cd ~/vibetalk
docker rm -f vibetalk-db-replica
docker volume rm vibetalk_pgreplica
IMAGE="$(cat .current_image)" docker compose up -d
```

The replica copies the primary again in about a minute. (Same steps as in `failback.sh`, rehearsed.)

### 3.6 Disk is full

```
df -h /                      # overall
docker system df            # images, volumes
du -sh ~/backups            # backups (7 kept, so bounded)
docker image prune -f       # remove unused images
docker exec vibetalk-db psql -U vibetalk -d vibetalk -c \
  "select slot_name, active, pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)) as wal_kept from pg_replication_slots"
```

If the replica is down for a long time, the primary keeps WAL for it. It is capped
(`max_slot_wal_keep_size=2GB`), so it cannot fill the disk alone, but fix the replica (3.5).
**Not rehearsed.**

### 3.7 Rotate the deploy SSH key  (rehearsed once, after a key was exposed in a screenshot)

1. On your computer create a new key pair: `ssh-keygen -t ed25519 -f ~/.ssh/vibetalk_deploy`.
2. On the server remove the old public key line from `~/.ssh/authorized_keys` and add the new `.pub`.
3. Put the new private key into the GitHub secret `SSH_PRIVATE_KEY`.
4. Run the pipeline once to confirm it can deploy.

### 3.8 A secret leaked

| Secret | What to do |
|---|---|
| Telegram bot token | BotFather -> revoke/regenerate, update `TELEGRAM_TOKEN` in `~/vibetalk/.env`, then `IMAGE="$(cat .current_image)" docker compose up -d --force-recreate bot` |
| Gemini API key | Create a new key in Google AI Studio, update `.env`, recreate the bot as above, delete the old key |
| Database password | Changing `POSTGRES_PASSWORD` in `.env` alone does NOT change it inside the existing database. Run `ALTER ROLE vibetalk PASSWORD '<new>'` in `vibetalk-db`, update `.env`, recreate the bot. **Not rehearsed.** |
| SSH key | 3.7 |

## 4. Numbers

| Measure | Value |
|---|---|
| Failover time (promote replica, bot back on it) | 14 s (rehearsed 2026-12-02) |
| Failback time | 25 s + about 1 min to rebuild the replica |
| Data lost in the failover drill | none observed |
| Backup schedule / retention | daily 03:17 UTC / 7 copies |
| Worst-case data loss (RPO) after a backup restore | up to 24 hours |
| Replication mode | asynchronous: the last moments before a crash can be missing on the replica |

## 5. Known gaps (honest list)

- The replica runs on the **same server** as the primary. It protects against a database crash, not against losing the server. Same for backups (`~/backups`). Off-site copies come with the cloud stage.
- Failover is **manual** (a script a human starts). No automatic failover tool (such as Patroni) on purpose: too much for this project.
- No monitoring and no alerts yet: nobody is paged when something breaks. Planned: Prometheus and Grafana, plus a health check that really tests the database.
- If the old primary's data is lost for good, the promoted replica has to become the new primary and a new replica is built from it. **Not rehearsed.**
- Server setup was done by hand (Docker, swap, firewall, cron). Planned: Ansible and Terraform.

## 6. After every incident

Write 5 lines in the repository: what happened, how it was noticed, what fixed it, how long it took,
what we change so it does not happen again. Then update this file.

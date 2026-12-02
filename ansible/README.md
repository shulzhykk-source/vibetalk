# Ansible: server configuration as code

Describes everything that was first done by hand on the server: the `deploy` user, SSH hardening,
firewall, swap, Docker, the backup cron job and the folders the app uses.

| Role | What it does |
|---|---|
| `base` | packages, cron, 2 GB swap |
| `docker` | installs Docker |
| `users` | `deploy` user, sudo, allowed SSH public keys |
| `firewall` | ufw: only SSH is open |
| `app` | project/data/backup folders, empty `.env` if missing, daily backup cron job |
| `ssh_hardening` | no root login, no passwords (runs last) |

Not here on purpose: secrets (`.env`) and the application files (the deploy pipeline copies them).

## Use

Ansible needs Linux (on Windows: WSL). From the repository root:

```bash
cd ansible
export ANSIBLE_CONFIG=$PWD/ansible.cfg      # needed on WSL, see note below
sed 's/<SERVER_IP>/YOUR.SERVER.IP/' inventory.example.ini > inventory.ini
ansible-playbook site.yml --syntax-check
ansible-playbook site.yml --check --diff     # dry run: shows what WOULD change
ansible-playbook site.yml                    # real run
```

Run it twice: the second run must report `changed=0`. That is the proof the code is idempotent.

Note: Ansible ignores `ansible.cfg` in a world-writable folder (such as `/mnt/c/...` in WSL),
that is why the path is given in `ANSIBLE_CONFIG`.

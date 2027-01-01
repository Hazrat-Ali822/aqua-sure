# AQUA SURE application

One Django project serves two parts:

- the public website at `/`
- the business management system (ERP) at `/app/`

The specification is in the repository root (`AQUA_SURE_SRS_v1.1.pdf` and `AQUA_SURE_Database_Schema_ERD_v1.1.pdf`).

## Local setup (Windows PowerShell)

Create the virtual environment and install the dependencies:

```powershell
cd "D:\AQUA SURE"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r aquasure\requirements-dev.txt
```

Copy the example environment file, then edit `.env`:

```powershell
cd aquasure
Copy-Item .env.example .env
```

PostgreSQL is the supported database. Create a development role and database. Run this as the `postgres` superuser and choose your own password:

```sql
CREATE ROLE aquasure LOGIN PASSWORD 'choose-a-password' CREATEDB;
CREATE DATABASE aquasure OWNER aquasure;
```

Then set `DATABASE_URL` in `.env`:

```
DATABASE_URL=postgres://aquasure:choose-a-password@localhost:5432/aquasure
```

The role needs `CREATEDB` so the test runner can create its test database. The migrations create the `btree_gist` extension, which blocks overlapping price periods. It is a trusted extension, so the database owner can create it. If the role is not the owner, a superuser must run `CREATE EXTENSION btree_gist;` once. If `DATABASE_URL` is not set, a local SQLite file is used; use that only for quick experiments.

Create the tables and roles, create the first administrator, and start the server:

```powershell
..\.venv\Scripts\python.exe manage.py migrate
..\.venv\Scripts\python.exe manage.py sync_roles
..\.venv\Scripts\python.exe manage.py createsuperuser
..\.venv\Scripts\python.exe manage.py runserver
```

## Checks

| Check | Command |
| --- | --- |
| Tests (use `config.settings.test` automatically) | `..\.venv\Scripts\python.exe manage.py test` |
| Lint | `..\.venv\Scripts\ruff.exe check .` |
| Formatting | `..\.venv\Scripts\ruff.exe format --check .` |
| Missing migrations | `..\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run` |

## Roles and permissions

- Roles are the SRS section 4 roles, stored as Django groups.
- `apps/accounts/roles.py` is the single source of truth for which permissions each role has. `manage.py sync_roles` applies it, replacing each role's permissions with exactly what that file lists.
- Changes made to a role in the admin are overwritten on the next sync. Change `roles.py` instead.
- The owner can give one person more than their roles allow under Setup > Users > Extra access: for each area (customers, suppliers, expenses ...) No extra access, View only, View and add new, or View, add and edit. It is stored as the person's own permissions, so `sync_roles` leaves it alone. The areas and what each level gives are `ACCESS_AREAS` in `apps/accounts/roles.py`; the code that applies them is `apps/accounts/access.py`. Nothing in the app is ever deleted, so there is no "delete" level: a person who may edit can turn a record off. The Users screen, selling prices, approving, paying, closing a month, stock adjustments, journals, route loads and reports stay with the roles.

## Test deployment on PythonAnywhere (free plan, SQLite)

The testing phase runs on a PythonAnywhere free account with SQLite, using `config.settings.staging`.

- **Same security as production.** DEBUG is off, cookies are secure, and the host and secret come from `.env`.
- **Not for real data.** Put only synthetic test data on it:
  - SQLite has no row-level locks.
  - The append-only database triggers exist only on PostgreSQL.
- **Moving to production.** When testing ends, the production deployment starts fresh on PostgreSQL (see the next section). Do not copy the test database across.

In the steps below, replace `<username>` with your PythonAnywhere username.

### 1. Get the code

The GitHub repository is private.

1. In GitHub, create a fine-grained personal access token:
   - **Access:** read-only **Contents** access to this repository only.
   - **Expiry:** a short one.
2. In a PythonAnywhere **Bash console**, clone the repository:

   ```bash
   git clone https://github.com/Hazrat-Ali822/aqua-sure.git ~/aqua-sure
   ```

3. Enter your GitHub username, and paste the token when git asks for the password. Never put the token in the URL: git would save it in `.git/config`.

### 2. Virtualenv and settings module

```bash
mkvirtualenv --python=/usr/bin/python3.10 aquasure
pip install -r ~/aqua-sure/aquasure/requirements.txt
echo 'export DJANGO_SETTINGS_MODULE=config.settings.staging' >> ~/.virtualenvs/aquasure/bin/postactivate
deactivate && workon aquasure
```

### 3. The `.env` file

1. Create the file:

   ```bash
   cd ~/aqua-sure/aquasure
   python -c "import secrets; print(secrets.token_urlsafe(50))"
   nano .env
   ```

2. Put this in `.env`, with the key the second command printed as the secret key:

   ```
   DJANGO_SECRET_KEY=<the key printed above>
   DJANGO_ALLOWED_HOSTS=<username>.pythonanywhere.com
   DJANGO_CSRF_TRUSTED_ORIGINS=https://<username>.pythonanywhere.com
   NUM_PROXIES=1
   DJANGO_ADMIN_URL=<a-private-path>/
   ```

   - **`DATABASE_URL`:** leave it out. The database is then `~/aqua-sure/aquasure/db.sqlite3`.
   - **`DJANGO_ADMIN_URL`:** choose a path that is hard to guess, and end it with `/`.

3. Make the file readable only by you: `chmod 600 .env`.

### 4. Database, roles, static files and the first administrator

```bash
python manage.py migrate
python manage.py createcachetable
python manage.py sync_roles
python manage.py collectstatic --noinput
python manage.py check --deploy
python manage.py createsuperuser
```

`check --deploy` shows two expected warnings:

- **`security.W004` (HSTS):** HSTS is off on purpose, because the site is a test site on a shared host name.
- **`security.W008` (SSL redirect):** HTTPS is forced by PythonAnywhere in step 5.

### 5. The web app

On the **Web** tab:

1. **Add a new web app**, choosing **Manual Configuration** (not "Django") and **Python 3.10**.
2. **Code:** set the source code directory to `/home/<username>/aqua-sure/aquasure`.
3. **Virtualenv:** enter `aquasure`.
4. **WSGI configuration file:** open the file linked in the **Code** section (`/var/www/<username>_pythonanywhere_com_wsgi.py`). Replace everything in it with:

   ```python
   import os
   import sys

   path = "/home/<username>/aqua-sure/aquasure"
   if path not in sys.path:
       sys.path.insert(0, path)

   os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.staging"

   from django.core.wsgi import get_wsgi_application

   application = get_wsgi_application()
   ```

5. **Static files:** add URL `/static/` with directory `/home/<username>/aqua-sure/aquasure/staticfiles`.
6. **Security:** switch on **Force HTTPS**.
7. Click **Reload**.

### 6. Check it

1. Open `https://<username>.pythonanywhere.com/` and sign in at `/app/login/`.
2. **Check the recorded IP address.** The sign-in lockout and the enquiry limit use it.
   1. Open the ERP **Activity log** (left menu: For accountant, then the Activity log tab at the top) and check that your sign-in shows your own public IP address.
   2. Check that a client cannot fake its address. In a PythonAnywhere Bash console, make one failed sign-in that claims a fake address:

      ```bash
      SITE=https://<username>.pythonanywhere.com
      curl -s -c /tmp/jar -o /tmp/login.html "$SITE/app/login/"
      TOKEN=$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' /tmp/login.html | cut -d'"' -f4)
      curl -s -b /tmp/jar -o /dev/null -w "%{http_code}\n" -H "Referer: $SITE/app/login/" \
        -H "X-Forwarded-For: 203.0.113.9" --data-urlencode "csrfmiddlewaretoken=$TOKEN" \
        -d "username=nobody&password=wrong-password" "$SITE/app/login/"
      ```

      It prints `200`, and the Activity log shows a new "Sign-in failed" event.
   3. That event must not show `203.0.113.9`.
   4. If every event shows the same internal address, or the fake address appears, set `NUM_PROXIES` to match what the host sends, then reload.

### 7. Update after a push

The repository is private, so `git pull` asks for your GitHub username and a token, as in step 1. The server does not save the token; if the old one has expired, create a new read-only token first. Run the pull on its own and wait for it to finish. Pasted together with other commands, the lines after it are typed into the username and password prompts.

```bash
cd ~/aqua-sure && git pull
```

When the pull has finished, run the rest as one line. It stops at the first step that fails:

```bash
cd ~/aqua-sure/aquasure && workon aquasure && pip install -r requirements.txt && python manage.py migrate && python manage.py sync_roles && python manage.py collectstatic --noinput && python manage.py check_ledger
```

`check_ledger` should end with "All accounts reconcile". Then click **Reload** on the Web tab.

### 8. Install it as an app (optional)

The ERP can be installed on a computer or a phone, and it opens the pages saved on that device when there is no internet. `docs/offline-design.md` says what works offline and what does not.

1. Sign in while online and stay on Home for about 20 seconds. A line at the bottom says "Ready to work offline."
2. Install it. Open the site's address in the browser (there is no store to download it from); the app is installed from the browser, and your profile menu (your name, top right) shows an **Install app** button when the browser allows it:
   - **Windows (Edge or Chrome):** click the install icon at the right end of the address bar, then **Install**.
   - **Android (Chrome):** menu, **Install app**.
   - **iPhone (Safari):** Share, **Add to Home Screen**.
3. To try it offline, turn the internet off and open a menu page you used before. It opens with a notice that it is the copy saved on this device.

A form that **adds** something (a new expense, a new sale, a new customer and so on) is kept on the device when the server cannot be reached. It appears under **Waiting to send** in the left menu (that line shows only while something is waiting) and is sent by itself when the connection is back. If the server refuses an entry, it moves to "Needs attention" with the reason. Changing an existing record is kept too, if you opened its edit page while online. If somebody else changed that record in the meantime, your change is not applied and shows under "Needs attention", so you can open the record again and enter it again. Approving, cancelling, paying and similar actions, closing a month, payroll, the chart of accounts, and the salary and commission setup still need the internet: the page keeps what you typed and asks you to press the button again when the connection is back. Signing out with unsent entries asks first. Sign out on a shared device: it deletes the pages saved on it.

A salesman can record deliveries (to a customer without an order, and to a pre-booked order) with no internet. Do this once online after the stock is issued to the load: open the app, and the load and its delivery pages are saved. Checking in and settling cash still need the internet. Before the storekeeper checks a load in, wait until the salesman's **Waiting to send** list is empty: a delivery that arrives after the check-in is refused.

Saving the pages happens quietly in the background. Your name at the top right opens your profile menu (on a phone, it is at the foot of the left menu), which shows when the saved pages were last refreshed, with a **Refresh now** button. They refresh by themselves about once an hour and as soon as the connection is back.

Two protections for a lost or forgotten device. In your profile menu, **Set a PIN** (4 to 8 digits): after 5 minutes without use the app locks and asks for the PIN, and **Lock now** locks it at once. What was typed is still there after unlocking. Five wrong PINs delete the saved pages and leave only **Sign out**; sign in again with the password. The PIN lasts until the next sign-in, and it only keeps out a person who picks up the device, so staff still need a passcode on the phone or computer itself. Also, a device that has not reached the server for 7 days deletes its saved pages on its next use (it says so, and they are saved again after the next sign-in). Entries still under **Waiting to send** are kept through both.

Optional settings in `.env` (the defaults are used when they are missing; 0 turns a setting off): `OFFLINE_IDLE_LOCK_MINUTES=5`, `OFFLINE_WIPE_AFTER_DAYS=7`, `OFFLINE_PIN_REQUIRED=False` (set it to True to make everybody set a PIN before using the app).

Nothing new is needed on PythonAnywhere for the lock and the wipe. The usual update commands are enough; they include `migrate`, which adds the one table that the offline entries need.

### Notes

- **Expiry.** Free web apps must be renewed from time to time; the Web tab shows the expiry date.
- **Backups.** To keep a copy of the test data, run:

  ```bash
  sqlite3 db.sqlite3 ".backup db-backup.sqlite3"
  ```

- **Restoring.**
  1. Disable the web app on the Web tab.
  2. Copy the backup over `db.sqlite3`.
  3. Run `python manage.py check_ledger`; it must report that all accounts reconcile.
  4. Enable the web app again.

## Shared hosting with cPanel (production)

For a shared host that offers "Setup Python App" (Passenger), a terminal and PostgreSQL. This runs `config.settings.production`, so real data may go on it. In the steps below, replace `<user>` with the cPanel user name and `example.com` with the domain.

### 1. Check the host

In the cPanel terminal:

```bash
psql --version
```

Django 5.2 needs **PostgreSQL 14 or newer**. If the host only has **13**, add `DB_POSTGRESQL_13=true` to `.env` (step 5). That pair is not tested by Django, and PostgreSQL 13 gets no more security fixes, so take the daily backups of step 8 off the server too, and remove the line once the host upgrades. Anything older than 13 cannot be used. Also turn on the free SSL certificate for the domain (cPanel, "SSL/TLS Status").

### 2. Database

In cPanel, "PostgreSQL Databases": create a database and a user with a long password, and add the user to the database. cPanel puts the account name in front of both names. Use letters and digits in the password, so that it needs no encoding inside a URL.

### 3. Get the code

The repository is private, so give the server its own read-only key:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/aquasure_deploy -N ""
cat ~/.ssh/aquasure_deploy.pub
```

Add that line on GitHub under the repository's Settings, "Deploy keys", without write access. Then:

```bash
cd ~
GIT_SSH_COMMAND="ssh -i ~/.ssh/aquasure_deploy" git clone git@github.com:<owner>/<repository>.git aqua-sure
git -C ~/aqua-sure config core.sshCommand "ssh -i ~/.ssh/aquasure_deploy"
```

### 4. Create the Python app

cPanel, "Setup Python App", "Create Application":

| Field | Value |
| --- | --- |
| Python version | 3.10 or newer |
| Application root | `aqua-sure/aquasure` |
| Application URL | the domain |
| Application startup file | `passenger_wsgi.py` |
| Application entry point | `application` |

cPanel replaces `passenger_wsgi.py` with its own file when it creates the app, and that file loads itself (error 500, `RecursionError` in `stderr.log`). Right after "Create", put ours back, and do the same after saving the app's settings again:

```bash
cd ~/aqua-sure/aquasure && git checkout -- passenger_wsgi.py && mkdir -p tmp && touch tmp/restart.txt
```

The page then shows a command that activates the app's virtualenv (`source /home/<user>/virtualenv/.../bin/activate && cd ...`). Run it in the terminal before every `python` or `pip` command below.

### 5. The `.env` file

In `~/aqua-sure/aquasure`, create `.env` (`nano .env`), then run `chmod 600 .env`:

```
DJANGO_SECRET_KEY=<output of: python -c "import secrets; print(secrets.token_urlsafe(50))">
DATABASE_URL=postgres://<db user>:<db password>@localhost:5432/<db name>
DJANGO_ALLOWED_HOSTS=example.com,www.example.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://example.com,https://www.example.com
DJANGO_HSTS_SECONDS=3600
DB_POSTGRESQL_13=<true only if the host has PostgreSQL 13, else leave this line out>
DJANGO_ADMIN_URL=<a word that is hard to guess>/
```

`DJANGO_HSTS_SECONDS` starts at one hour. Remove the line (the default is one year) once HTTPS has worked for a few days. If the site keeps redirecting to itself, the host ends HTTPS in front of the app: add `DJANGO_SECURE_SSL_REDIRECT=false` and turn on "Force HTTPS Redirect" in cPanel instead.

On PostgreSQL 13, check first that the database user can create objects (`psql -h localhost -U <db user> -d <db name>`). This must show `t`:

```sql
SELECT has_database_privilege(current_user, current_database(), 'CREATE');
```

### 6. Install and set up

```bash
export DJANGO_SETTINGS_MODULE=config.settings.production
pip install -r requirements.txt
python manage.py migrate
python manage.py createcachetable
python manage.py sync_roles
python manage.py collectstatic --noinput
python manage.py check --deploy
python manage.py createsuperuser
touch tmp/restart.txt 2>/dev/null || (mkdir -p tmp && touch tmp/restart.txt)
```

`check --deploy` may warn about HSTS settings (`security.W005`, `security.W021`); both are expected. Then open the domain, and sign in at `/app/login/`.

### 7. Update after a push

```bash
cd ~/aqua-sure && git pull
```

Activate the virtualenv with the command from step 4, then:

```bash
export DJANGO_SETTINGS_MODULE=config.settings.production
pip install -r requirements.txt && python manage.py migrate && python manage.py sync_roles && python manage.py collectstatic --noinput && python manage.py check_ledger && touch tmp/restart.txt
```

### 8. Backups

In cPanel, "Cron Jobs", add a daily job that dumps the database, and copy the dumps off the server as well. Put the password in `~/.pgpass` (`localhost:5432:<db name>:<db user>:<db password>`, then `chmod 600 ~/.pgpass`), create the folder with `mkdir -m 700 ~/backups`, and use:

```bash
pg_dump --format=custom --host=localhost --username=<db user> --file=$HOME/backups/aquasure-$(date +\%u).dump <db name>
```

This keeps one dump per weekday.

## Production deployment

The target is a Linux VPS running Nginx in front of Gunicorn.

1. **Environment.** Set these:
   - `DJANGO_SETTINGS_MODULE=config.settings.production`
   - `DJANGO_SECRET_KEY`
   - `DATABASE_URL`, which must be PostgreSQL
   - `DJANGO_ALLOWED_HOSTS`
   - `DJANGO_CSRF_TRUSTED_ORIGINS`
   - `NUM_PROXIES=1`, when Nginx is the only proxy
2. **Proxy headers.** Nginx must set `X-Forwarded-For` (with `$proxy_add_x_forwarded_for`) and `X-Forwarded-Proto`. The login lockout and the enquiry rate limit both use the client IP.
3. **Deploy commands.** On every deploy, run:
   - `migrate`
   - `createcachetable`
   - `sync_roles`
   - `collectstatic --noinput`
   - `check --deploy`
4. **Start the app** with `gunicorn config.wsgi`.

### Files in `deploy/`

The files in `deploy/` assume the repository at `/srv/aquasure`, a virtualenv at `/srv/aquasure/.venv`, and a system user `aquasure`. Each file's header explains how to install it.

| File | Purpose |
| --- | --- |
| `aquasure-gunicorn.service` | systemd unit for Gunicorn on a Unix socket, with service hardening |
| `nginx-aquasure.conf` | HTTPS site: redirects plain HTTP, serves static files and passes the proxy headers |
| `backup.sh` | Daily `pg_dump` in custom format, keeping 30 days; copy the dumps off the server as well |
| `restore-drill.sh` | Restores the latest dump into a scratch database, then runs `migrate --check` and `check_ledger` and prints record counts |

Suggested cron entries for the `aquasure` user:

```
15 2 * * * /srv/aquasure/aquasure/deploy/backup.sh
30 2 * * * cd /srv/aquasure/aquasure && DJANGO_SETTINGS_MODULE=config.settings.production /srv/aquasure/.venv/bin/python manage.py check_ledger
```

`python manage.py check_ledger` compares every control account with its source records, and exits with an error if any differ. Run it daily, before closing a month, and after any restore.

Before go-live, work through `docs/production-checklist.md`. Acceptance testing follows `docs/uat-checklist.md`.

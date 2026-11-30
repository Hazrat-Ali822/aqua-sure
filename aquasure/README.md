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

# AQUA SURE Production Checklist

Complete every item before real business data is entered. The deployment target is a Linux VPS with PostgreSQL, Nginx and Gunicorn; `aquasure/README.md` ("Production deployment") gives the commands. The PythonAnywhere test deployment is not production.

Mark each item with the date and the initials of the person who checked it.

## 1. Server and database

- [ ] A supported Linux server with automatic security updates.
- [ ] PostgreSQL installed, with these settings:
  - a dedicated `aquasure` role with `CREATEDB`
  - an `aquasure` database owned by that role
  - the `btree_gist` extension available
- [ ] The full test suite has passed on PostgreSQL:
  - **Command:** `python manage.py test` with `DATABASE_URL` pointing at PostgreSQL.
  - **Why it matters:** the 5 tests skipped on SQLite then run. They cover the append-only triggers, the price-overlap constraint and concurrent sales of the last units (AT-12).
- [ ] The app runs as its own system user, `aquasure`, not as root.

## 2. Configuration

- [ ] `aquasure/.env` holds these values, and its permissions are `600`:
  - `DJANGO_SECRET_KEY`: a new random value, never reused from testing
  - `DATABASE_URL`: `postgres://...`
  - `DJANGO_ALLOWED_HOSTS`
  - `DJANGO_CSRF_TRUSTED_ORIGINS`
  - `NUM_PROXIES=1`
  - `DJANGO_ADMIN_URL`: a private path
  - the business contact details
- [ ] `.env` is not in git, and is backed up separately in a safe place.
- [ ] `python manage.py check --deploy` with `config.settings.production` shows only the two HSTS warnings (subdomains, preload), which are off on purpose.

## 3. Install and start

- [ ] Run `migrate`, `createcachetable`, `sync_roles` and `collectstatic --noinput`.
- [ ] `deploy/aquasure-gunicorn.service` is installed and enabled.
- [ ] `deploy/nginx-aquasure.conf` is installed with the real host name, and HTTPS works with a valid certificate.
- [ ] `http://` redirects to `https://`. The browser shows a secure connection, and the response headers include `Strict-Transport-Security`.
- [ ] The audit log shows real client IP addresses for sign-ins. Test this as in the README's PythonAnywhere section, step 6.

## 4. Accounts and data

- [ ] The owner's superuser account exists, with a strong password. Every other person has their own account with only their role.
- [ ] No test accounts or test data are copied from PythonAnywhere.
- [ ] Opening balances are entered:
  - **Stock (materials):** stock adjustments with the reason "Opening stock". Bottles cannot be added by hand; how to enter bottles already on hand is an open decision in `findings.md`.
  - **Cash, bank and equity:** a manual journal.
  - **Customer and supplier balances:** follow the decision recorded in `findings.md`.
- [ ] The owner and accountant decisions in `findings.md` are answered: the "assumptions" sections for each sprint, plus the posting-rule map.
- [ ] `python manage.py check_ledger` reports "All accounts reconcile."

## 5. Backups and recovery

- [ ] `deploy/backup.sh` runs daily from cron, and the dumps are also copied off the server.
- [ ] `deploy/restore-drill.sh` has been run on this server and printed "Restore drill passed". Record the date, the dump file and the counts it printed.
- [ ] Recovery objectives are agreed:
  - **Data loss limit:** at most one day's data (daily backups).
  - **Recovery time:** the time needed to restore the latest dump, as measured in the drill.
- [ ] `check_ledger` runs daily from cron, and someone reads its result.

## 6. Monitoring

- [ ] Gunicorn and Nginx logs are kept and rotated.
- [ ] Someone is named to watch for failed sign-ins (the dashboard shows the last 24 hours) and to review the audit log weekly.

## 7. Sign-off

- [ ] User acceptance testing is complete (`docs/uat-checklist.md`), with every failed item fixed and retested.

| Role | Name | Date | Signature |
| --- | --- | --- | --- |
| Owner | | | |
| Accountant | | | |

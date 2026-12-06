# AQUA SURE — Project Instructions

## Project facts

- **What it is:** AQUA SURE is a pure-water bottling and distribution business. This repository holds:
  - its specification documents (`AQUA_SURE_SRS_v1.1.pdf` and `AQUA_SURE_Database_Schema_ERD_v1.1.pdf`, generated from `source/`)
  - the application in `aquasure/`, which serves both the public website and the ERP
- **Stack:**
  - Python 3.10, Django 5.2 LTS, PostgreSQL. SQLite is accepted only for quick local runs.
  - django-environ, django-axes and WhiteNoise.
  - Server-rendered Django templates for the user interface.
  - Django REST Framework is added only when the first API is built.
- **Architecture:** a modular monolith. Every domain app lives under `aquasure/apps/` and owns its models. Cross-domain posting goes through explicit service functions, never through model-save side effects. App boundaries follow SRS Appendix A.
- **Brand:**
  - Headings use Manrope 700/800; body text uses Inter 400/500/600.
  - Colours:

    | Name | Hex |
    | --- | --- |
    | Deep Ocean | `#063B5C` |
    | Aqua | `#0796C7` |
    | Crystal Cyan | `#54C8E8` |
    | Ice White | `#EAF8FC` |
    | White | `#FFFFFF` |
    | Slate Navy | `#183747` |

  - Dark blue is used only for the hero and the footer.
  - The design tokens live in `aquasure/static/css/tokens.css`.
- **Commands** (run from `aquasure/`, after activating `..\.venv`):
  - `python manage.py runserver`
  - `python manage.py test`
  - `python manage.py sync_roles`
  - `ruff check .`
  - `ruff format --check .`
- **Planning files:** `task_plan.md`, `findings.md` and `progress.md` at the repository root record the plan, the decisions and the session log. Read them at the start of a task and update them as you work.
- **Spec documents:** to change a spec, edit `source/build_srs.py` or `source/build_erd.py` and re-run it. Never hand-edit the PDFs.
- **Plain wording:** the owner is not an accountant. User-facing text uses the simple English words in `docs/plain-wording.md`; new screens reuse them.
- **Testing deployment:** the owner tests every change on PythonAnywhere (free plan, SQLite, `config.settings.staging`). After every push, give the owner the update commands from `aquasure/README.md` ("Update after a push"), plus any extra step that push needs (a new `.env` variable, a new management command).

---

## Engineering standards

The general engineering standards (role, scope, security, money, testing, reporting) are
the global `~/.claude/CLAUDE.md`, which loads in every project. The copy that used to be
pasted here was removed on 2026-12-06 to stop loading the same rules twice per message;
its text is in git history (`git show b5fd0b4:CLAUDE.md`).

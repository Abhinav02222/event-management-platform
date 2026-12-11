# EventHub – Event Management & Registration Platform

Hiring assignment for **Addon Shareware Private Limited**.
Organizations sign up, create events, build a public landing page (no code), design a dynamic registration form, set ticket categories, publish a readable link (`/event/techfest-2027`), and manage participants from a dashboard. All registrations are free.

> **Author:**Abhinav Behera **Repo:**https://github.com/Abhinav02222/event-management-platform · **Live demo:** Not deployed · **Demo video:** https://www.loom.com/share/b393cba6939b407da1b7ee58dac6c46f
>
> 
## Tech stack and why

| Layer | Choice | Reason |
|---|---|---|
| Backend | **Python + Django 4.2–5.x** | Batteries included: ORM, auth with hashed passwords, CSRF, forms/validation, admin. |
| Database | **PostgreSQL** (recommended) / MySQL / SQLite | Relational data (events → tickets → registrations) fits SQL. `SELECT ... FOR UPDATE` inside a transaction stops two people taking the last seat. SQLite is the zero-setup default so reviewers can run it in a minute. |
| Frontend | Django templates + HTML/CSS + **Bootstrap 5** (CDN) | Responsive UI without a JS framework. **No custom JavaScript** – reorder/add/remove are normal POST buttons. |
| Images | Pillow + local `MEDIA_ROOT` | Logo/banner uploads (max 2 MB, validated as real images). |
| Email | Django `send_mail` | Console backend by default; SMTP (Mailtrap/Gmail) via `.env`. |

## Run locally

```bash
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                # Windows: copy .env.example .env  (then edit SECRET_KEY)

python manage.py migrate
python manage.py seed_demo          # creates the test accounts listed below
python manage.py runserver

python manage.py runserver
```
Open http://127.0.0.1:8000/ . Run tests with `python manage.py test`.

**PostgreSQL:** create a database, `pip install psycopg2-binary`, then in `.env` set `DB_ENGINE=postgres`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`. MySQL: `DB_ENGINE=mysql` + `pip install mysqlclient`.

**Real emails:** set `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` and your Mailtrap/Gmail SMTP values in `.env`. Without it, emails print in the terminal.

## Test credentials (created by `python manage.py seed_demo`)

| Role | Login | Password |
|---|---|---|
| Organization | `demo@example.com` | `Demo@12345` |
| Platform admin (`/admin/`) | `admin@example.com` | `Admin@12345` |

Demo public page: `/event/techfest-2027`

## Database schema

```mermaid
erDiagram
    USER ||--|| ORGANIZATION : has
    ORGANIZATION ||--o{ EVENT : owns
    EVENT ||--o{ PAGE_SECTION : has
    EVENT ||--o{ TICKET_CATEGORY : has
    EVENT ||--o{ FORM_FIELD : has
    EVENT ||--o{ REGISTRATION : receives
    TICKET_CATEGORY ||--o{ REGISTRATION : chosen_in
    ORGANIZATION { string name string phone image logo text description }
    EVENT { string name string slug_unique date date time start_end string status bool taken_down datetime registration_start_end int max_registrations string layout_color_font }
    PAGE_SECTION { string section_type string title text content int order bool visible }
    TICKET_CATEGORY { string name int quantity }
    FORM_FIELD { string label string field_type bool required text options int order }
    REGISTRATION { string registration_id_unique string full_name string email string phone json answers datetime created_at }
```

Design notes
- `Registration` stores fixed columns (name, email, phone) so search/filter/export are plain SQL, plus an `answers` JSON `{field label: value}` for the organizer-defined fields. Answers are a snapshot, so renaming or deleting a form field later never corrupts old registrations.
- `UniqueConstraint(event, email)` – one registration per email per event.
- `Registration.ticket` uses `RESTRICT`: a ticket with registrations can't be deleted, but deleting a whole event still cascades.

## Features

**Completed – Core modules 1–9**
1. Organization sign-up (name, email, phone, password, logo, description), login, logout; hashed passwords.
2. Dashboard: total/active events, total registrations, upcoming & past events, recent registrations, create-event shortcut.
3. Event creation/editing: all required details, online/offline, banner and logo.
4. Landing page builder: 7 sections (About, Schedule, Speakers, Sponsors, Venue, FAQs, Contact), add/edit/remove/hide, up/down reorder, hero heading, tagline, highlights, colour, font, **2 layouts** (Classic, Modern), banner/logo, **preview before publishing**.
5. Dynamic form builder: 9 field types, mandatory/optional, custom options, add/edit/remove/reorder, live preview; server-side validation (required, email, phone, number, choices, date).
6. Ticket categories: quantity each, overall limit, registration start/end, remaining seats on the public page, registration stops automatically when sold out or the end date passes.
7. Publishing: unique readable slug, publish / unpublish / close / reopen / cancel / delete.
8. Participant registration: unique ID (`EVT-XXXXXXXXXX`), ticket saved, confirmation page, confirmation email.
9. Event dashboard: per-event stats, per-ticket counts, seats remaining, participant list with search (name/email/phone/ID), filters (ticket, date range), details page, **CSV export**.

**Bonus done:** admin panel (Django admin: list organizations/events/registrations, activate/deactivate organizations, take down events), 2 layouts, registrations-over-time bars, automated tests.

**Skipped:** QR/downloadable ticket, drag-and-drop, file-upload field, custom min/max validation rules, password reset, multiple event images/video link, deployment config.

**Known issues / limitations**
- Reordering uses buttons and a page reload (no drag-and-drop).
- Uploaded files are stored locally (`media/`); use S3/Cloudinary for production hosting.
- SQLite ignores `SELECT FOR UPDATE`; use PostgreSQL/MySQL in production for race-safe seat limits.
- The confirmation page is reachable by anyone who has the unguessable registration ID (by design, since participants don't have accounts).
- Confirmation emails print in the terminal unless SMTP is set in '.env'.
- There is no forgot-password page.

## Security
- Passwords hashed by Django (PBKDF2); password validators on sign-up.
- **Server-side access control:** every organization view loads data through `org_event()` which filters by `organization=request.org`; other orgs' IDs return 404. Covered by tests.
- CSRF on all forms, POST-only for state changes (publish, delete, move, logout).
- Validation on the client (HTML5 `required`, `type=email`, phone `pattern`, `min`/`minlength` attributes; the browser blocks invalid submits) and again on the server (Django forms/validators), so it cannot be bypassed.
- CSV export neutralises spreadsheet formula injection; sponsor links allow only `http(s)`.
- Secrets live in `.env` (git-ignored); `.env.example` is committed. App refuses to start with `DEBUG=False` and the default secret key.

## Assumptions
- Full name and email are always collected; the first *Phone* field (if any) is copied to the searchable phone column.
- One registration per email per event; each registration is for one person/seat.
- "Active event" = published and not yet past.
- Registration with no start/end date is open from publishing until the event date.
- Event capacity = sum of ticket quantities, capped by the optional overall limit.
- Time zone is `Asia/Kolkata` (change `TIME_ZONE` in settings).
- Organization sign-up gives immediate access (no email verification).

## Project structure
```
config/      settings, root urls
common/      shared validators, Bootstrap form mixin, PhoneField
accounts/    Organization model, sign-up/login, admin actions
events/      models.py   Event, PageSection, TicketCategory, FormField, Registration
             forms.py    model forms + dynamic RegistrationForm
             services.py seat-safe create_registration, email, event bootstrap
             views.py    organization dashboard & builders (access-controlled)
             public_views.py  public page, registration, confirmation
             tests.py    access control, registration, limits, CSV
templates/   base, accounts, events (org UI), public (landing page), emails
```

## Suggested commit history
Commit as you go, e.g. `init django project`, `add models`, `org auth`, `dashboard`, `event CRUD`, `ticket categories`, `form builder`, `landing page builder`, `public page + registration`, `participants + CSV`, `tests`, `README`.

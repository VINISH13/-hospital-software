# MediCore – Hospital Management System

A centralized, role-based Hospital Management System built with **Python / Django 5** and server-rendered **HTML** (Bootstrap 5 UI). It manages the whole patient journey on one platform: registration, OPD, IPD, pharmacy, laboratory and billing.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo          # optional demo data
python manage.py runserver
```

Open http://127.0.0.1:8000. All demo accounts use the password **`Hospital@123`**:

| Username     | Role             |
|--------------|------------------|
| `admin`      | Administrator (also has `/django-admin/`) |
| `dr.sharma`, `dr.iyer`, `dr.khan` | Doctor |
| `nurse.mary` | Nurse            |
| `reception`  | Receptionist     |

Pharmacy, laboratory and finance work is done from the `admin` login.

Run the tests with `python manage.py test`.

## What each role can do

| Role | Capabilities |
|------|--------------|
| **Administrator** | Everything, plus staff accounts, departments, wards and beds, and the audit log |
| **Receptionist** | Register patients, book appointments, check patients in, admit patients, billing desk |
| **Doctor** | OPD list, consultations (diagnosis, prescription, lab orders), admit and discharge, lab results |
| **Nurse** | Vitals with automatic abnormal-value alerts, IPD nursing notes, bed maintenance |
| **Pharmacist** | Prescription queue, dispensing with stock checks, inventory, low-stock and expiry tracking |
| **Lab technician** | Work list sorted by priority (STAT first), sample to processing to result workflow |
| **Accountant** | Invoices, discounts, payments (cash, card, UPI, bank, insurance), financial reports |
| **Patient** | Self sign-up, online booking, medical records, lab results, bills |

## The patient journey

1. **Reception** registers the patient. A unique MRN is generated.
2. An appointment is booked from the doctor's free slots. Each one gets a token number.
3. The patient is **checked in**. The doctor and nurses are notified.
4. The **nurse** records vitals. Fever, low SpO₂ or abnormal BP alerts the doctor.
5. The **doctor** writes the consultation and prescription and orders lab tests. The consultation fee is billed automatically.
6. The **pharmacist** dispenses. Stock is deducted, medicines are billed, and low stock raises an alert.
7. The **lab** collects the sample and publishes the result. An abnormal result sends an urgent alert to the doctor.
8. If needed, the patient is **admitted** to a bed and later **discharged**. Room charges are billed by length of stay.
9. The **accountant** issues the single combined invoice and records payments.

## Live updates

Every page polls lightweight JSON endpoints, by default every 10 seconds (set with `HMS_POLL_INTERVAL_MS`). This gives:

- a notification bell with an unread count and pop-up messages for new events,
- dashboard numbers that refresh without reloading the page,
- an **OPD live queue** screen (`/appointments/queue/`) that can run full-screen on a waiting-room display.

All notifications go through `core.services.notify()`. To switch to WebSockets (Django Channels), SMS or email, change that one function. No module code needs to change.

## Security

- Custom user model with role-based access checks on every view (`core.permissions`)
- An account locks for 15 minutes after 5 failed sign-ins
- Strong password rules, HTTP-only session cookies, CSRF protection and clickjacking protection
- HTTPS/HSTS and secure cookies turn on automatically when `DJANGO_DEBUG=0`
- An audit log records sign-ins, failed sign-ins and every data change, with the user and IP address
- Patients can see only their own records

## Architecture

```
hms/            project settings & root URLs
core/           roles, permissions, notifications, audit log, dashboard, navigation, departments
accounts/       custom User (role), DoctorProfile, login, sign-up, staff management
patients/       patient registry and the full medical record view
appointments/   slot-based booking, tokens, check-in, live queue
clinical/       vitals, consultations, prescriptions, wards, beds, admissions, nursing notes
pharmacy/       medicines, stock ledger, dispensing
laboratory/     test catalog, lab orders and results
billing/        invoices, automatic charge capture, payments, reports
templates/      HTML templates (one folder per module)
static/         app.css and app.js (live updates, slot picker, dynamic forms)
```

### Adding a new module (e.g. radiology, OT scheduling, HR)

1. `python manage.py startapp radiology` and add it to `INSTALLED_APPS`.
2. Protect views with `@role_required(...)` or `RoleRequiredMixin`.
3. Bill through `billing.services.add_charge()` and send alerts through `core.services.notify_roles()`.
4. Add a menu entry in `core/navigation.py`, and optionally dashboard cards in `core/dashboard.py`.
5. Include its URLs in `hms/urls.py`.

## Production configuration

| Variable | Purpose |
|----------|---------|
| `DJANGO_SECRET_KEY` | **Required** in production |
| `DJANGO_DEBUG` | `0` in production |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated host names |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | e.g. `https://hms.example.com` |
| `DB_ENGINE=postgres`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Use PostgreSQL (install `psycopg[binary]`) |
| `HMS_HOSPITAL_NAME`, `HMS_CURRENCY`, `DJANGO_TIME_ZONE` | Branding and locale |

Run `python manage.py collectstatic` and serve the app with gunicorn or uvicorn behind a reverse proxy.

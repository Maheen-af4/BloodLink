# BloodLink — Live Blood Donation Coordinator

A Flask and SQLite web application built for **SEL-311 Software Construction (BSE-5A)** to coordinate time-sensitive blood donation requests between verified hospitals, eligible donors, and system administrators.

**Author:** Maheen Akbar (`09-131242-041`)

---

## Features

- **Role-Based Workflows (Donor, Hospital, Admin):** Separate dashboards and navigation menus driven by polymorphic `User.get_menu_items()` in a shared `base.html` template.
- **3-Factor Authentication & Privacy:** Sign-up and login with 13-digit CNIC (stored as SHA-256 hash and shown masked), email, and password, plus a 5-attempt / 10-minute account lockout.
- **Smart Blood Matching:** Matches requests to compatible, active, available donors in the same city using a 27-row `blood_compatibility` SQLite table, sorted by urgency (`Critical`, `Urgent`, `Normal`) and earliest deadline.
- **Encapsulated Eligibility & Safeguards:** Enforces a 90-day post-donation cooldown inside `Donor.is_eligible()`, displays read-only eligibility status on `/donor/profile`, requires donor phone numbers on the sign-up form, and blocks both duplicate accepts and multiple simultaneous active visit codes.
- **6-Digit Visit Code Verification:** Accepting a request generates a 6-digit visit code; hospital confirmation updates request status (`Open` → `Partly Filled` → `Fulfilled`), adds `+1` unit to `blood_stock` (42-day shelf life), starts the 90-day cooldown, issues milestone badges (1, 3, 5, 10), and sends a thank-you notification.
- **5-Second Live Polling:** Logged-in pages poll `/api/live` every 5 seconds to refresh unread notification counts without reloading the page.
- **Global Error Handling:** Maps domain exceptions (`BloodLinkError`) and HTTP `403`/`404`/`500` errors to clean alert banners or error pages.

---

## OOP & Architecture Map

| Concept | Where It Lives | How It Works |
| :--- | :--- | :--- |
| **4-Layer Architecture** | `models/`, `repositories/`, `services/`, `templates/`, `app.py` | Separates domain models, SQLite access, business rules, and Flask routes/UI. |
| **Encapsulation** | `models/domain.py` (`Donor`) & `/donor/profile` | Keeps 90-day cooldown math inside `Donor` methods (`next_eligible_date()`, `is_eligible()`, `eligibility_reason()`); users cannot edit cooldown dates directly. |
| **Inheritance** | `User`, `Notification`, `BloodLinkError` | Abstract base classes extended by `Donor`, `Hospital`, `Admin`, and 4 notification types. |
| **Polymorphism** | `get_menu_items()`, `build_subject()`, `build_body()`, `http_status()` | Shared layouts and handlers adapt automatically per role, notification, or error type. |
| **Collections & Iteration** | `services/core.py`, `/notifications`, `/hospital/stock` | Loops over SQLite query results to dispatch alerts and render tables dynamically. |

---

## Project Structure

```text
BloodLink/
├── app.py                  # Flask routes, auth decorators, error handlers, /api/live
├── schema.sql              # SQLite schema & 27-row blood_compatibility table
├── seed_more_requests.py   # Optional script to seed extra requests & demo visit codes
├── models/
│   ├── domain.py           # User, Donor, Hospital, Admin & Notification classes
│   └── errors.py           # Custom BloodLinkError exception hierarchy
├── repositories/
│   └── db.py               # SQLite connection, init_db(), CNIC hashing & masking
├── services/
│   └── core.py             # Validators, AuthService, RequestService, DonationService
├── templates/              # Jinja2 templates sharing base.html
└── tests/
    └── test_bloodlink.py   # Automated pytest suite
```

---

## Setup & Run (Windows PowerShell)

```powershell
# 1. Create and activate virtual environment
python -m venv venv
venv\Scripts\activate

# 2. Install dependencies
pip install flask pytest

# 3. Start the Flask server (initializes SQLite DB automatically)
python app.py
```

Open **`http://127.0.0.1:5000`** in your browser.

---

## Optional Demo Seeding

To add 5 sample blood requests (`Critical`, `Urgent`, `Normal`) and 2 pre-accepted requests ready for hospital verification:

```powershell
python seed_more_requests.py
```

Pre-accepted demo visit codes created by the script:
- `B+` (Urgent) — `482910` (Ali Hassan, `ali.donor@bloodlink.pk`)
- `AB+` (Urgent) — `739204` (Ayesha Tariq, `ayesha.donor@bloodlink.pk`)
- Password for those seeded donor accounts: `Blood1234`

---

## Running Automated Tests

```powershell
python -m pytest -v
```

---

## Key Routes

- **Public:** `/`, `/signup`, `/login`, `/logout`
- **Donor:** `/donor/dashboard`, `/donor/profile`, `/donor/history`, `/donor/accept/<id>`, `/donor/decline/<id>`
- **Hospital:** `/hospital/dashboard`, `/hospital/post`, `/hospital/request/<id>`, `/hospital/confirm/<id>`, `/hospital/close/<id>`, `/hospital/stock`
- **Admin:** `/admin/dashboard`, `/admin/hospitals`, `/admin/users`, `/admin/reports`
- **Shared / API:** `/notifications`, `/api/live`

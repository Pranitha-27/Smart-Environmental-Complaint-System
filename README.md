# 🌿 Smart Environmental Complaint System

A web platform where citizens report environmental problems (photo + description + GPS).
An AI pipeline predicts the complaint **type**, scores its **priority**, filters **spam**,
detects **duplicates**, and **routes** the complaint to the responsible department.
Citizens track status and get notifications at every change.

Built with **only free, open-source tools**: Python 3.10+, Flask, Flask-SQLAlchemy,
SQLite, scikit-learn, TensorFlow/Keras (optional, image model), Pillow, Leaflet +
OpenStreetMap, HTML/CSS/JS. No paid APIs, no keys.

---

## ✅ Current status — ~50% milestone (Phases 1–4 of 7)

| Phase | Delivered | State |
|---|---|---|
| 1. Foundation | app factory, SQLite models, role-based auth (hashed passwords), CSRF, upload validation, `config.py` with every tunable | ✅ done & tested |
| 2. Citizen module | register/login, submit complaint (photo + GPS + map-pin fallback), My Complaints + status timeline, notifications page + simulated email/SMS log | ✅ done & tested |
| 3. AI & data | synthetic text dataset generator, **trained TF-IDF + LogisticRegression text model**, **trained MobileNetV2 image model** (trained on a generated dataset — see reports/README.txt), fusion logic, spam/abuse filter | ✅ done |
| 4. Prioritisation / duplicates / routing | configurable scoring with stored breakdown, Haversine duplicate grouping, routing rules + fallback, 23 unit tests | ✅ done & tested |
| 5. Authority module | priority-sorted dashboard, filters, status updates → notifications, hotspot map, charts | ⏳ next |
| 6. Landing page + portals | marketing-style landing page (live stats, how-it-works, success wall, leaderboard) and two completely separated portals: green citizen side vs navy-and-gold authority side | ✅ done & tested |
| 7. evaluate.py + image pipeline | evaluate.py prints accuracy/precision/recall/F1 + confusion matrices for BOTH models and saves plots to reports/; MobileNetV2 pipeline validated end-to-end (train -> save -> load -> predict -> evaluate) on clearly-labelled synthetic data; escalation ladder for ignored complaints | ✅ done & tested |
| 7. Full QA & docs | complete test suite, screenshots, final polish | ⏳ pending |

---

## 🏭 Running in production mode & engineering notes

* **Production WSGI server:** `python run.py` now serves through
  **waitress** (works on Windows and Linux). Debug mode:
  `FLASK_DEBUG=1 python run.py`.
* **Pinned dependencies:** `requirements.txt` pins exact tested versions
  (no more "works on my machine"); scikit-learn pickle warnings are gone
  when you install from this file.
* **Database migrations:** schema changes are managed with **Flask-Migrate
  (Alembic)** - `migrations/` ships with an initial migration.
  Fresh install via migrations: `SKIP_DB_BOOTSTRAP=1 flask db upgrade`.
  After changing a model:
  `flask db migrate -m "what changed"` then `flask db upgrade`.
  (Existing app.db files keep auto-upgrading via the built-in safety net.)
* **Structured logging:** everything is logged to `logs/app.log`
  (rotating, 1 MB x 5) with timestamps and levels - ML warnings, the
  escalation sweep and errors all land there.
* **CI:** `.github/workflows/ci.yml` runs the whole test suite on every
  push/pull request when the project is pushed to GitHub.
* **Proof of resolution & citizen pressure:**
  officers cannot just click Resolved — they must describe **how it was fixed**
  (shown to the citizen, on the public track receipt and in the notification) and
  attach an **AFTER photo** which is displayed next to the citizen's original
  **BEFORE photo** on the complaint page and the QR receipt page;
  citizens can send a **reminder nudge** to the responsible department (once per
  48 h) — every nudge rings the department's officers (app + SMS/e-mail), is
  recorded on the public timeline, and a nudge counter is shown to the officers
  while the escalation ladder keeps running;
  a **"How we make sure this gets solved"** box on every open complaint explains
  the SLA deadlines, automatic reminders, official referral, nudge button and the
  citizen's confirm/reopen power.
* **Readable locations:** the submit form auto-fills a **street address** box from
  the dropped pin (free OpenStreetMap reverse geocoding, no API key — degrades to
  coordinates offline), editable by the citizen before submitting; the address is
  stored with the complaint and shown on the detail page, the public QR receipt,
  the officer view and the landing-page success wall.
* **Engagement & retention (UI/UX):** citizens earn **impact points** (+10 per report,
  +5 per supporting duplicate report, +10 per confirmed fix) with **badges**, a city
  **rank**, and a "next goal" hint (`/my-impact` page + mini-card on the home page);
  a **progress stepper** (Submitted → Verified → In Progress → Resolved) on every
  complaint; a **resolution feedback loop** — when the department marks Resolved, the
  citizen answers "actually fixed?" and a *Not fixed* answer **reopens the case**,
  re-arms the SLA clock and notifies the department; a **"new since your last visit"**
  banner; one-tap quick-report chips; a **top reporters leaderboard** (privacy-friendly
  names); celebration moments; auto-dismissing toasts; and **install-to-home-screen**
  support (web manifest + icons).
* **Official GBA / KSPCB referrals & proof receipts:** every complaint is automatically
  linked to the real government channels — Waste/Sewage → **Greater Bengaluru Authority**
  (helpline 1533, WhatsApp 94481 97197, bbmp.gov.in, Sahaaya 2.0), Water/Air pollution →
  **KSPCB** (kspcb.karnataka.gov.in), Noise → **Police 112** + KSPCB. Each gets a
  reference to quote (e.g. `GBA-ENV-00010`), marked *forwarded* the moment the department
  acts. Citizens get a **public tracking receipt** (`/track/ENV-XXXXX`, no login —
  shareable with anyone) with a **QR code** and the acknowledgement stamp proving the
  authorities are on the case. Honest note: we don't file into government systems
  (no public API) — we hand the citizen verified one-tap links + a reference + proof.
* **Separate entrances per role:** `/citizen/login` + `/citizen/register` (citizens),
  `/authority/login` (department officers — rejects everyone else). Each entrance only lets
  its own role through and points the
  others to the correct door.
* **Priority policy floor:** Waste Dumping, Water Pollution, Air Pollution and
  Sewage Overflow are **always at least High priority** (config
  `PRIORITY_TYPE_FLOORS`), regardless of how the raw score comes out — authorities
  are forced to act on garbage and pollution reports, and the SLA escalation ladder
  enforces it.
* **Real-time updates:** every authority action instantly creates in-app +
  simulated SMS + e-mail records, and the citizen's complaint page **polls a JSON
  feed every 10 s** (`/complaint/<id>/updates`) so status changes and remarks
  appear live without refreshing.
* **Authority visibility:** the home page shows a live **"Which authority is
  responsible for your complaint?"** directory (type → department, driven by the
  routing rules), each *My Complaints* card shows the responsible department, and
  every authority logs into their own department-scoped dashboard.
* **Location access:** every registered complaint exposes its location
  three ways - embedded map, one-tap **Google Maps / OpenStreetMap** links
  (staff and citizen pages), and the maps link inside the registration
  SMS/e-mail, so the site is reachable even without the app open.

## 📲 Real SMS & e-mail delivery (optional, free tiers supported)

By default SMS/e-mail are recorded (and shown in the UI) as **simulated**, so the
app always works with zero setup. To deliver to **actual mobile numbers and
inboxes**, set environment variables before `python run.py` — credentials live
only in your environment, never in the code:

**SMS — any ONE provider:**
```bash
# Fast2SMS (India, cheapest to try - free trial credit on signup at fast2sms.com)
set FAST2SMS_API_KEY=your_key_here            # Windows PowerShell: $env:FAST2SMS_API_KEY="..."

# or Twilio (free trial credit at twilio.com)
set TWILIO_ACCOUNT_SID=ACxxxx
set TWILIO_AUTH_TOKEN=xxxx
set TWILIO_FROM_NUMBER=+1xxxxxxx

# or MSG91
set MSG91_AUTH_KEY=xxxx
```
> Note: carrier SMS is never free everywhere — every provider charges per SMS
> after the trial credit. That is a telecom reality, not a code limitation.

**E-mail — completely FREE with your Gmail account:**
1. Google Account → Security → 2-Step Verification ON → App passwords → create one.
2. `set SMTP_HOST=smtp.gmail.com` · `set SMTP_PORT=465` · `set SMTP_USE_TLS=0`
   · `set SMTP_USER=you@gmail.com` · `set SMTP_PASSWORD=the_16_char_app_password`
Every SMS/e-mail attempt is auditable: the Notification page stores
`delivered / sent / failed / simulated` per message, and `logs/notifications.log`
carries the status.

## 🚀 Quick start

```bash
cd smart-environmental-complaint-system
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 1. build the text dataset and train the text model (~10 s, CPU only)
python scripts/generate_text_data.py
python train_text_model.py

# 2. seed demo users + Bengaluru sample data
python scripts/seed_demo.py

# 3. run
python run.py            # open http://127.0.0.1:5000
```

The **image model ships trained** (`models/image_model.keras`), so `requirements.txt`
now includes `tensorflow-cpu` (guarded to Python 3.10–3.13 — other versions skip it
and the app falls back to a labelled image demo mode automatically). It was trained
on 720 procedurally generated scene images (`scripts/generate_image_data.py`); for
real-world field accuracy retrain on real photos (see `scripts/download_data.md`),
which replaces the shipped model in one command. Training on a small laptop works:
`HEAD_EPOCHS=4 FT_EPOCHS=3 python train_image_model.py`.

### How people get accounts (real flow, no demo shortcuts)

1. **Citizens** — click **🚀 Register as citizen** on the landing page; no code needed.
2. **Authorities (department officers)** — registration works ONLY with a department's
   official **invite code**, so the authority portal cannot be filled with fake officials.
   Officers open **🏛️ Authority portal** → *Create your official account*, pick their
   department and enter the invite code. Each officer lands directly in their own
   department's dashboard.

**Test invite codes** (created automatically on the very first run, printed in the
console too):

| Department | Invite code |
|---|---|
| Municipal Corporation (waste, sewage) | `MCC-DEMO1` |
| Pollution Control Board (water, air) | `PCB-DEMO1` |
| Police Department (noise) | `POL-DEMO1` |

**Invite code rejected?** Two things to check:
  1. Run `python scripts/show_codes.py` — it prints the invite code each department
     in YOUR database actually has. Test codes (`MCC-DEMO1` …) are only planted on
     the very first run with an empty database; a database carried over from an
     older version keeps its original codes.
  2. Copy-paste is now safe (spaces, dashes, casing are normalized), so type it
     exactly as printed otherwise.

3. **No admin role** — by design, the system has no administrator portal. Departments,
   routing and invite codes are seeded automatically on first run, and the escalation
   ladder runs on its own. Citizens and authorities use completely separate portals
   (green citizen side vs navy-and-gold authority side) — complaints filed in the
   citizen portal appear instantly in the matching department's queue in the
   authority portal.

After login every role is sent straight to its own workspace:
citizen → My Complaints · authority → department dashboard.

**First-run seeding:** an empty database is seeded automatically with the three
departments, routing rules, sensitive locations, ~10 already-registered citizen
complaints (varied statuses, one duplicate pair, one resolved case, one deliberately
ignored complaint that triggers the escalation ladder) and official referral proof
trail. To reseed: `rm app.db` and start again (or `python scripts/seed_demo.py --fresh`).

---

## 📁 Project structure

```
├── run.py                  # entry point (python run.py)
├── config.py               # ALL tunables: weights, thresholds, keywords, routes
├── app/
│   ├── __init__.py         # app factory, extensions, template helpers
│   ├── models.py           # SQLAlchemy models (User, Complaint, ...)
│   ├── forms.py            # WTForms with validation
│   ├── routes/             # auth.py, main.py, complaints.py
│   ├── services/           # ml_service, priority, duplicates, routing,
│   │                       #   notifications, uploads, abuse
│   ├── templates/          # base, index, auth/, complaints/, notifications, error
│   └── static/             # css, js/map_picker.js, vendored leaflet, uploads/
├── ml/                     # training code: text_model.py, image_model.py
├── scripts/                # generate_text_data, seed_demo, smoke_test, download_data.md
├── tests/                  # pytest: priority / duplicates / routing
├── train_text_model.py     # trains + evaluates the text model
├── train_image_model.py    # trains + evaluates the image model (needs TF + data)
├── data/                   # text/complaints.csv, images/<class>/
├── models/                 # saved models (text_model.pkl, image_model.keras)
├── reports/                # evaluate.py plots (phase 6)
└── logs/notifications.log  # simulated email/SMS gateway log
```

---

## 🧩 Modules explained

### Citizen module (`app/routes/complaints.py`)
Register/login → submit a complaint with a photo (JPG/PNG/WebP ≤ 5 MB, re-encoded
server-side), a description, and a location (browser GPS button **or** drag the Leaflet
map pin **or** type coordinates). *My Complaints* shows every report with a status
timeline (Submitted → Verified → In Progress → Resolved). Every event creates in-app +
simulated email/SMS notifications.

### AI module (`app/services/ml_service.py`, `ml/`)
* **Text classifier** — TF-IDF (word 1–2 grams) + Logistic Regression, trained on
  1 140 synthetic template-based descriptions (190 per class × 6 classes).
* **Image classifier** — `train_image_model.py` builds a MobileNetV2 transfer-learning
  model (augmentation → head training → fine-tuning → early stopping). Needs TensorFlow
  + the datasets from `scripts/download_data.md`; a generated-dataset model ships trained.
* **Fusion** — if text and image agree, use them (average confidence); if they disagree,
  use the higher-confidence one; if both are below 0.5, flag **“needs manual review”**.
* **Spam/abuse filter** — descriptions with abusive words are rejected with a clear
  message; text/image classified as *Irrelevant* with ≥ 0.60 confidence is refused too.

### Prioritisation (`app/services/priority.py`) — configurable in `config.py`
```
priority_score = 0.40·severity + 0.30·location_sensitivity
               + 0.20·report_count_factor + 0.10·text_urgency
High ≥ 0.70 · Medium ≥ 0.40 · Low < 0.40
```
severity = 0.6·base(type) + 0.4·confidence (sewage 0.90 … noise 0.50) ·
location_sensitivity = distance to nearest school/hospital/water body (≤200 m → 1.0,
≤500 m → 0.6, else 0.1) · report_count_factor = nearby reports / 5 (capped) ·
text_urgency = distinct urgency keywords / 3 (capped).
The full breakdown is stored and displayed — **“why this priority.”**

**Real stored example** (seeded complaint `ENV-00001`, sewage next to a school and lake):

| component | value | source |
|---|---|---|
| severity | 0.87 | 0.6·0.90 + 0.4·0.824 (82 % confidence) |
| location | 1.00 | 120 m from Govt. Ulsoor School |
| reports | 0.40 | 2 of cap 5 (after duplicate merge) |
| urgency | 1.00 | keywords: overflow, children, school |
| **total** | **0.83 → High** | |

### Duplicates & routing (`app/services/duplicates.py`, `routing.py`)
A report is a **duplicate** if the same type exists within **100 m** (Haversine) and
**7 days** among open complaints. It is grouped under the oldest matching case, the
parent’s report count (and priority) is refreshed — no new case is opened.
Routing: Waste/Sewage → **Municipal Corporation**; Water/Air/Noise → **Pollution
Control Board** (Noise note: coordinated with Traffic Police). DB rules win over the
`config.DEFAULT_ROUTES` fallback; both are editable.

### Time-sensitive noise handling (`app/services/events.py`)
Noise is temporary and often **permitted** (festivals, processions, roadshows), so
the system cannot “resolve” it like a garbage heap — instead it **informs**:

1. **Planned-event registry** (`/authority/events`) — staff register events with a
   centre, radius and time window. A noise complaint inside that radius/window is
   linked, and the citizen is told the **cause** and **how long it will last**
   (“matches registered festival ‘Diwali celebrations’ — permitted until 08:49 PM,
   about 2h 59m more”).
2. **Auto-resolution** — when an event ends (or staff press *End now*), a sweep
   marks linked complaints **Resolved** and notifies citizens; a *fresh* complaint
   after the end time is treated as a real violation and escalated.
3. **Retro-active cause** — unexpected noise routes normally at first; if the cause
   is registered later, the sweep links the matching open complaints and their
   citizens receive the explanation automatically.
4. **Night-time severity boost** — noise reported between 22:00–06:00 (CPCB quiet
   hours) scores +0.15 severity (`config.NOISE_NIGHT_BOOST`).
5. **SLA note** — non-event noise pages show “typically verified within 6 hours”.

The sweep is a **lazy cron**: it runs whenever staff open the dashboard/events page
— no scheduler needed.


### No-action escalation ladder (`app/services/escalation.py`)
Every complaint is **guaranteed delivery** (a fallback department owns anything the
rules miss) and **acknowledged** the moment staff open it (`first_action_at`). While a
complaint is still *Submitted* and unacknowledged, an automatic ladder runs (lazy cron
on the dashboards):

* after **1× SLA** (High 24 h / Medium 72 h / Low 168 h) → **L1**: reminder
  notification to the department;
* after **2× SLA** → **L2**: priority raised one level (written to the override audit
  log) and the Escalation Desk alerted;
* after **3× SLA**, or when the citizen has pressed **“Remind”** 3 times (1 per 48 h,
  each reminder e-mails the department), → **L3**: the case is **moved to the
  Escalation Desk** department and the citizen is informed.

Authority dashboards badge
waiting/escalated cases.

### Notifications (`app/services/notifications.py`)
Every event stores in-app + simulated email + simulated SMS rows (shown in the
Notifications page) and appends real lines to `logs/notifications.log`.

---

## 📊 Measured results (real, from `python train_text_model.py`)

Dataset: 1 140 examples (190 × 6 classes), stratified 80/20 split → 912 train / 228 test.

| metric | value |
|---|---|
| accuracy | **0.9956** |
| precision (macro) | **0.9957** |
| recall (macro) | **0.9956** |
| F1 (macro) | **0.9956** |

Confusion matrix shows only 1 error out of 228 (an *Irrelevant* example predicted as
*Water Pollution*). ⚠️ The score is high because the data is template-synthetic; on
messy real complaints expect lower numbers. Image-model metrics appear after phase 6
(`evaluate.py` will also produce confusion-matrix plots in `reports/`).

`python evaluate.py` prints and saves the metrics of BOTH models
(`reports/text_confusion_matrix.png`, `text_f1_per_class.png`, `metrics.txt`).
The **MobileNetV2 image model ships TRAINED** on TensorFlow 2.21: trained on 720
clearly-labelled procedurally generated scene images (120 per class, visually
distinct signatures per complaint type) with augmentation + early stopping +
fine-tuning; saved, re-loaded by the app, used for real photo predictions and
evaluated in `reports/`. These metrics describe the generated dataset, not field
conditions — swap in real photos and retrain for production accuracy
(`reports/README.txt` explains exactly how).

Other verified results: **95/95 unit tests pass** (priority, duplicates, routing,
authority scoping/status/override, time-sensitive events), **19/19 end-to-end smoke
checks pass** (`python scripts/smoke_test.py`), and duplicate grouping,
department-scoped queues, status→notification, AI override→re-route and the full
planned-event noise flow (link → countdown → auto-close → escalation note) were
verified over live HTTP.

---

## 🧪 Tests

```bash
python -m pytest tests/ -v        # priority scoring, duplicate rules, routing
python scripts/smoke_test.py      # full citizen flow against a throwaway DB
```

---

## 📸 Screenshots

*(to be added after phase 7 polish — run the app and capture: home, submit form with
map, complaint detail with priority breakdown, notifications page)*

---

## 🔧 Troubleshooting

- **`ModuleNotFoundError: No module named 'flask_login'`** (or any other package)
  — the dependencies are not installed into the Python you are running.
  Always install with the same interpreter that runs the app:

  ```bat
  cd C:\Projects\smart-environmental-complaint-system
  python -m pip install -r requirements.txt
  python run.py
  ```

  If you have several Python versions, use `py -3 -m pip install -r requirements.txt`.
  Cleanest option — a virtual environment (do once, then activate each session):

  ```bat
  python -m venv .venv
  .venv\Scripts\activate
  pip install -r requirements.txt
  python run.py
  ```

- **`pip install` hangs, crawls, or ends in `KeyboardInterrupt`** — pip was
  interrupted while starting (usually antivirus real-time scanning, or Ctrl+C
  on a window that looked frozen). Fix:
  `python -m ensurepip --upgrade`, then
  `python -m pip install -r requirements.txt -v --no-cache-dir`
  and let it finish — `tensorflow-cpu` is a ~230 MB download and can take
  several minutes on the "Downloading" line. If scanning keeps slowing pip
  down, exclude the project folder in Windows Security → Exclusions.

- **`sqlite3.OperationalError: no such column: complaints.event_id`** — your
  `app.db` was created by an older version (before the planned-events feature).
  Two options:
  1. start fresh: `del app.db` then `python scripts/seed_demo.py`, **or**
  2. just restart the app — it now **auto-migrates**: the missing column is added
     at startup and all existing data is kept (watch for the
     `[schema] added complaints.event_id` line in the console).
- **`InconsistentVersionWarning: Trying to unpickle estimator ... from version 1.6.1
  when using version 1.9.1`** — the shipped `models/text_model.pkl` was trained on a
  machine with a different scikit-learn version. It is only a warning (the model
  still loads), but the clean fix is to retrain locally — it takes ~10 seconds:
  `python scripts/generate_text_data.py && python train_text_model.py`.

## ⚠️ Limitations (current milestone)

1. **Image model not trained yet** — script ready (`train_image_model.py`); needs
   Real photos are not available to us, so the shipped model is trained on a generated
   dataset (clearly documented in reports/README.txt); retraining on real photos is a
   one-command swap.
2. Notifications are simulated (log + in-app), no real gateway — by design (no paid APIs).
3. The escalation ladder uses fixed SLA hours per priority (configurable); a production system would also use e-mail/SMS gateways and per-department working-hour calendars.
4. Text model is trained on synthetic data; sensitive-location table is a small demo seed.
5. Development Flask server only — not for production deployment.

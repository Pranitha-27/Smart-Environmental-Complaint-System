# Implementation of the Smart Environmental Complaint System
*(Simple theory, point-wise, with the important technical terms)*

---

## 1. Database Implementation

* Eight tables created using SQLAlchemy models: **User, Department, Complaint,
  StatusHistory, Notification, SensitiveLocation, RoutingRule, OverrideLog**.
* **User** stores name, e-mail, **role** (citizen / authority / admin) and the
  **hashed password** (never plain text).
* **Complaint** stores the description, photo, **GPS coordinates (latitude,
  longitude)**, AI results (predicted type, **confidence**), the **priority score
  breakdown**, status and **duplicate-grouping fields** (parent id, report count).
* **StatusHistory** keeps the **status timeline** (Submitted → Verified → In Progress
  → Resolved); **RoutingRule** maps complaint type → department.

---

## 2. Authentication and Security Implementation

* **Role-based authentication** — citizens, authority staff and admin see different
  pages after login.
* Passwords are secured using **salted hashing** (plain passwords never stored).
* Every form carries a **CSRF token** to prevent cross-site request forgery.
* **Input validation** on all forms; photo uploads restricted to
  **JPG / PNG / WebP, max 5 MB**, content verified and **re-encoded** (blocks fake files).
* **Access control:** a citizen can open only his/her own complaints
  (**403 Forbidden** otherwise).

---

## 3. Citizen Module Implementation

* **GPS auto-capture** using the browser **Geolocation API**, with a **draggable
  Leaflet map pin** as the manual fallback for location.
* **My Complaints** page lists all reports with status badges; the detail page shows
  the photo, location map, **status timeline** and the **priority breakdown**
  ("why this priority").
* **Notifications page** — e-mail and SMS are **simulated** and written to
  `logs/notifications.log` (no paid gateway).

---

## 4. AI Module Implementation

* **Text model:** descriptions are vectorised using **TF-IDF** and classified with
  **Logistic Regression**; the model outputs the complaint type with a **confidence**
  value.
* **Image model:** **transfer learning** — the pre-trained **MobileNetV2** CNN is used
  as a frozen **feature extractor**, a new **softmax classification head** is trained
  on complaint photos, and the last layers are **fine-tuned**; **data augmentation**
  and **early stopping** reduce overfitting.
* **Prediction fusion:** if image and text **agree** → accept; if they **disagree** →
  the **higher-confidence** prediction wins; if **both are below 0.5** → the complaint
  is flagged **"needs manual review"**.
* **Spam / abuse filter:** descriptions matching an **abusive-word list** are
  rejected; content classified **"Irrelevant"** with high confidence is rejected.
* **Demo mode:** if a trained model is missing, a **keyword-rule classifier** is used
  and the UI clearly shows a **"demo mode"** label.

---

## 5. Prioritisation Module Implementation

* Every valid complaint gets a score in **[0, 1]**:
  **`priority = 0.40·severity + 0.30·location_sensitivity + 0.20·report_count_factor
  + 0.10·text_urgency`** (weights kept configurable in `config.py`).
* **Severity** = base severity of the type (sewage 0.90 … noise 0.50) combined with
  model confidence.
* **Location sensitivity** = **Haversine distance** to the nearest school / hospital /
  water body (≤ 200 m → 1.0, ≤ 500 m → 0.6, otherwise 0.1).
* **Report count factor** = nearby similar reports (capped); **text urgency** =
  **urgency keywords** like "overflow", "chemical", "dead fish", "smoke" (capped).
* Thresholds: **≥ 0.70 High, 0.40–0.69 Medium, < 0.40 Low**; the breakdown is stored
  and displayed to the authority.

---

## 6. Duplicate Detection and Routing Implementation

* **Duplicate rule:** same complaint type + **Haversine distance ≤ 100 m** + complaint
  still **open** + created **within the last 7 days**.
* A duplicate is **grouped under the parent case**: the parent's **report count
  increases** and its priority score is **recomputed** — no new case is created.
* **Routing:** each type is mapped to a department using **RoutingRule** entries —
  Waste/Sewage → Municipal Corporation; Water/Air/Noise → Pollution Control Board.

---

## 7. Notifications Implementation

* On every event (new complaint, duplicate merge, status change) three records are
  created: **in-app, e-mail and SMS**.
* E-mail/SMS are **simulated**: messages are stored in the database and appended to a
  log file with **masked phone numbers** (privacy).

---

## 8. Testing Implementation

* **Unit tests:** priority scoring, Haversine duplicate rules and routing resolution —
  **23 tests, all passing**.
* **End-to-end smoke test:** registration → login → submit with photo → duplicate
  merge → notifications → abuse rejection → access control — **19 checks, all passing**.
* **Model evaluation:** **accuracy, precision, recall, F1-score and confusion matrix**
  printed by the training script.

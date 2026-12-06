# Methodology Diagrams — Point-wise Explanation

## Fig. 1: Block Diagram of the Methodology (main diagram)

* Fig. 1 is a **block diagram showing the 7 phases** used to build the project.
* The blocks are arranged **top to bottom in sequence**; each arrow means the
  output of one phase becomes the input of the next.
* It answers the question: **"How was the system developed?"**

### 1. Requirement Analysis
* Existing complaint systems and research papers were studied to find their gaps
  (no environmental focus, no prioritisation, no duplicate handling).
* Functional requirements finalised: registration, complaint submission with
  photo + description + GPS, AI classification, prioritisation, duplicate
  detection, routing, tracking and authority dashboard.
* Non-functional requirements also fixed: easy to use, secure, and built with
  only free, open-source tools.

### 2. Data Collection
* Two types of data are collected: **images** and **text**.
* Images → photos of the 5 complaint types (waste, water, air, noise, sewage)
  plus an "Irrelevant" class for spam, taken from free public datasets.
* Text → complaint descriptions written like real citizen complaints, stored as
  a labelled dataset (description, type) for every class.

### 3. Data Preprocessing
* Text: cleaned and converted to numbers using **TF-IDF** (word importance).
* Images: resized to **224 × 224**, pixel values normalised to the model's
  expected range.
* **Data augmentation** (flip, rotate, zoom) applied to images to increase
  variety and reduce overfitting.

### 4. Model Development (core phase — 3 parts)
* **Image Model** → MobileNetV2 **transfer learning**: reuse a pre-trained CNN's
  feature layers, train a new classification layer on our complaint photos.
* **Text Model** → TF-IDF features + **Logistic Regression** predicts the type
  from the description.
* **Fusion rule** → both models agree → accept; disagree → higher confidence
  wins; both below 0.5 → flagged **"needs manual review"**.
* **Priority Assignment** → weighted score:
  `0.40·severity + 0.30·location sensitivity + 0.20·nearby reports + 0.10·urgency`
  → mapped to High (≥ 0.70), Medium (0.40–0.69), Low (< 0.40).

### 5. System Development
* **Citizen Interface** → register, submit complaint, track status timeline.
* **Routing** → automatic mapping of complaint type → responsible department
  (e.g. waste/sewage → Municipal Corporation; water/air/noise → Pollution
  Control Board).
* **Authority Dashboard** → complaints in priority order, hotspot map, charts,
  status update facility.
* Database storage and **duplicate detection** (same type within 100 m and
  7 days → merged into one case with a report count) are implemented here.

### 6. Testing and Evaluation
* Models tested on held-out data: accuracy, precision, recall, F1, confusion
  matrix.
* Application logic (priority, duplicates, routing) verified with unit tests.
* Full citizen-to-authority flow tested end to end.

### 7. Deployment and Feedback
* App deployed on a local server and demonstrated with seeded demo data.
* Feedback used to fine-tune priority weights and thresholds — kept
  **configurable** so no code change is needed.
* Makes the methodology iterative: feedback can refine earlier phases.

---

## Fig. 2: Workflow of a Complaint (brief)

* Shows the **runtime journey of one complaint** inside the working app —
  answers: **"How does the system process a complaint?"**
* Five steps, left to right:
  1. **Complaint submitted** with photo, description and GPS (spam/abuse filtered).
  2. **Type identified** by combining image-model + text-model predictions.
  3. **Priority assigned** using the weighted scoring formula.
  4. **Sent to the responsible department** — duplicates of the same issue are
     merged first, then routing rules apply.
  5. **Status update sent to the citizen** at every stage, until resolution.

**One-line difference:** Fig. 1 = how the system was *built* (development view);
Fig. 2 = how the system *runs* on each complaint (runtime view).

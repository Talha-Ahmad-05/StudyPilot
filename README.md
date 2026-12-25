# StudyPilot

An offline, adaptive exam-preparation planner powered by Bayesian Knowledge Tracing, exponential forgetting curves, Thompson Sampling and Constraint Satisfaction scheduling.

## Features

- **Adaptive Practice**: Selects weak, unlocked high-weight topics using Thompson Sampling (`Beta(1+misses, 1+hits)`), supports `Adaptive` / `Easy` / `Medium` / `Hard` difficulty filtering and displays difficulty badges on question cards and result panels.
- **Knowledge & Memory Modeling**: Tracks mastery belief (`p_known`) with a 2-state Hidden Markov Model (BKT) and memory decay (`half_life_days`) via exponential forgetting curves.
- **Course Library & Curriculum DAG**: Browse and add 6 pre-built subjects (`Artificial Intelligence`, `Computer Networks`, `Data Structures & Algorithms`, `Information Security`, `Islamic Studies`, `Probability & Statistics` — 200 questions each, 60/80/60 Easy/Medium/Hard) or create custom courses with Kahn's topological sort and DFS cycle detection.
- **Constraint Satisfaction Scheduler**: Assigns study slots before the exam respecting daily minute budgets and prerequisite order (`prereq day <= topic day`), with step-by-step relaxation and plain-language explanations.
- **Analytics & Model Insights**: Live Matplotlib charts (readiness, accuracy over time, study minutes, 30-day forgetting curves), interactive BKT/Forgetting/Thompson simulators and a built-in empirical Evaluation tab.
- **Offline Security**: Local accounts with 200,000-iteration salted PBKDF2-SHA256 passwords, 5-attempt lockout, one-time 16-character recovery codes, atomic account deletion and an immutable SQLite `events` log.
- **Aurora Study UI**: CustomTkinter desktop interface with Dark/Light modes, 88 px Icon Rail, `Ctrl+K` Command Palette, stacked overlay sheets and zero-console-noise logging.

## Architecture

StudyPilot enforces a strict four-tier architecture with downward-only dependencies:

```
+-------------------------------------------------------------------+
|  presentation/   CustomTkinter UI, Router, Theme, Dialogs, Pages  |
+---------------------------------+---------------------------------+
                                  | calls services via Session
                                  v
+-------------------------------------------------------------------+
|  service/        Auth, Curriculum, Practice, Planner, Analytics,  |
|                  Demo Seeder, Empirical Evaluation                |
+----------------+----------------------------------+---------------+
                 | pure math/AI (no I/O)            | persistence
                 v                                  v
+-------------------------------+  +--------------------------------+
|  engine/                      |  |  repository/                   |
|  BKT, Forgetting, Graph,      |  |  SQLite WAL + FK, Migrations,  |
|  Thompson Selector, CSP       |  |  Immutable Triggers, Bank      |
+-------------------------------+  +--------------------------------+
```

## Algorithms & CS-272 Mapping

| Algorithm                           | Purpose in StudyPilot                                                         | Module                                    | CS-272 Week       |
| ----------------------------------- | ----------------------------------------------------------------------------- | ----------------------------------------- | ----------------- |
| Graph Search & Topological Sort     | Prerequisite DAG ordering, BFS dependents, DFS cycle detection                | `engine/graph.py`                       | Weeks 3–6        |
| Constraint Satisfaction (CSP)       | Exam-day study schedule with MRV, degree tie-break, forward checking          | `engine/scheduler.py`                   | Weeks 10–11      |
| Probability, Bayes' Rule & Bandits  | Posterior belief updates, Thompson Sampling (`Beta` weakness), AUC/log-loss | `engine/bkt.py`, `engine/selector.py` | Weeks 12–13      |
| Hidden Markov Models (BKT)          | 2-state latent mastery inference & vectorized grid-search fitting             | `engine/bkt.py`                         | Week 14           |
| Exponential Forgetting Curve        | Spaced-repetition retention decay & confidence-scaled half-life updates       | `engine/forgetting.py`                  | Applied Memory    |
| Markov Decision Processes (Related) | Sequential policy framing for long-horizon study planning (future extension)  | —                                        | Week 15 (Related) |

## Requirements & Environment

- **OS**: Windows 10/11
- **Python**: Python 3.14 (system installation, no virtual environment required)
- **Dependencies**: See `requirements.txt` (`customtkinter`, `pillow`, `numpy`, `scikit-learn`, `matplotlib`, `pytest`)

## Running StudyPilot

- **VS Code Code Runner**: Open `StudyPilot.py` and press `Ctrl+Alt+N`.
- **Silent Windows Launcher**: Double-click `StudyPilot.vbs` from any folder location (launches `pythonw StudyPilot.py` with no console window).
- **CLI Diagnostics**:
  - `python -u StudyPilot.py --selftest` — headless DB, trigger, service, question-bank, theme and icon check (`OK` / `FAIL`).
  - `python -u StudyPilot.py --smoke` — full GUI automation audit (`OK` / `FAIL`).

## Demo Account

Click **"Continue as Demo Student"** on the sign-in screen to provision the `demo` account (`Demo@1234`) idempotently with the `Artificial Intelligence` Course Library template and ~150 realistic practice events across the past 14 days.

## Security Notes

- **Password Hashing**: `hashlib.pbkdf2_hmac("sha256", ..., 200000)` with a per-user 16-byte random salt (`secrets.token_bytes`) and constant-time `hmac.compare_digest`. Plain passwords are never stored or logged.
- **Brute-Force Lockout**: 5 consecutive failed login or password-reset attempts lock the username for 60 seconds in memory.
- **Offline Recovery Codes**: Registration issues a one-time `XXXX-XXXX-XXXX-XXXX` code (unambiguous alphabet). Only its salted PBKDF2 hash is stored and it rotates on every password reset.
- **Immutable Event Log**: SQLite `BEFORE UPDATE` and `BEFORE DELETE` triggers on `events` prevent tampering.

## Testing

```powershell
python -m pytest -v
python -u StudyPilot.py --selftest
python -u StudyPilot.py --smoke
```

## Folder Structure

```
StudyPilot/
  StudyPilot.py          Entry point (--selftest, --smoke, GUI)
  StudyPilot.vbs         Console-free Windows launcher
  config.py              Paths, lazy directory setup, rotating file logger
  requirements.txt       Pinned third-party dependencies
  assets/                Icon.ico (16-256 px) and logo.jpg
  data/                  Runtime SQLite DB, logs, reports and 6-subject question_bank/*.json
  engine/                Pure Python + NumPy AI algorithms
  repository/            SQLite schema, migrations, queries, bank loader
  service/               Business logic, auth, demo seeder, evaluation
  presentation/          Aurora Study UI (components, pages, theme, router)
  tests/                 Pytest suite for config, DB, theme, engine and services
```

## Empirical Evaluation (Simulated Benchmarks, Seed 42)

Last evaluated: `2026-12-22` (runs in a few seconds via `service/evaluation.py`, saved to `data/reports/evaluation.json`):

- **Parameter Recovery** (`300` simulated students x `40` answers):
  - `p_init`: true `0.250` -> fitted `0.300` (abs err `0.050`)
  - `p_learn`: true `0.180` -> fitted `0.150` (abs err `0.030`)
  - `p_guess`: true `0.150` -> fitted `0.150` (abs err `0.000`)
  - `p_slip`: true `0.100` -> fitted `0.100` (abs err `0.000`)
  - Mean absolute error: `0.020`
- **Next-Answer Prediction** (`210` train / `90` held-out test students, `3600` predictions):
  - **BKT**: Accuracy `0.864`, ROC AUC `0.742`, Log Loss `0.368`
  - **Global Constant**: Accuracy `0.826`, ROC AUC `0.500`, Log Loss `0.462`
  - **Student Running Accuracy**: Accuracy `0.806`, ROC AUC `0.692`, Log Loss `0.755`
- **Adaptive vs. Random Practice** (`200` paired students, `60` steps, `Artificial Intelligence` template of the Course Library):
  - **Adaptive (Thompson + Prerequisites)**: Mean final true mastery `0.685` (`34/200` reached 80% of topics, mean `51.5` steps)
  - **Random**: Mean final true mastery `0.577` (`2/200` reached 80% of topics, mean `48.0` steps)
  - **Paired Mean Difference**: `+0.108` (95% bootstrap CI `[0.089, 0.127]`)

### Real-Data Evaluation Pipeline, Measured Numbers & Dataset Citations

`service/real_data.py` auto-detects flat CSV logs (`skill_builder_data.csv`, ASSISTments 2015) and 3-line-per-student `STATICS_train.csv` + `STATICS_test.csv` exports (with `Qmatrix.csv` skill mapping), caps each at `150,000` rows (`top 40` skills, `seed=42`), fits per-skill BKT on a `70/30` student split (predict-before-update), logs pooled median parameters as inactive `model_versions` rows and saves `data/reports/real_data_evaluation.json`.

Last evaluated: `2026-12-22` (runs in about one minute on a laptop; `seed=42`, `0` skipped):

- **ASSISTments 2009-2010** (`skill_builder_data.csv`, `150,000` rows, `1,613` users, `40` skills, `37,293` held-out predictions):

  - **BKT**: Accuracy `0.781`, ROC AUC `0.792`, Log Loss `0.476` (beats per-skill mean on `40/40` skills)
  - **Baselines**: Per-Skill Mean (`0.707` / `0.647` / `0.575`), Student Running Acc (`0.753` / `0.762` / `1.002`), Global Mean (`0.708` / `0.500` / `0.604`)
- **ASSISTments 2015** (`2015_100_skill_builders_main_problems.csv`, `150,000` rows, `6,134` users, `40` skills, `43,364` held-out predictions):

  - **BKT**: Accuracy `0.733`, ROC AUC `0.681`, Log Loss `0.552` (beats per-skill mean on `34/40` skills)
  - **Baselines**: Per-Skill Mean (`0.719` / `0.617` / `0.576`), Student Running Acc (`0.686` / `0.645` / `1.620`), Global Mean (`0.719` / `0.500` / `0.594`)
- **OLI Statics 2011** (`STATICS (train+test)`, `149,981` rows, `299` users, `40` skills, `46,434` held-out predictions):

  - **BKT**: Accuracy `0.769`, ROC AUC `0.638`, Log Loss `0.521` (beats per-skill mean on `23/40` skills)
  - **Baselines**: Per-Skill Mean (`0.767` / `0.595` / `0.529`), Student Running Acc (`0.757` / `0.646` / `0.964`), Global Mean (`0.767` / `0.500` / `0.543`)
- **Cross-Dataset Median Transfer (AUC / Log Loss)**: `2015 -> 2009`: `0.773 / 0.525`, `2015 -> STATICS`: `0.521 / 0.552`, `2009 -> 2015`: `0.655 / 0.572`, `2009 -> STATICS`: `0.541 / 0.542`, `STATICS -> 2015`: `0.633 / 0.576`, `STATICS -> 2009`: `0.770 / 0.546`.
- BKT is below the running-accuracy baseline on Statics 2011 (AUC `0.638` vs. `0.646`) and transfer to Statics is near chance.
- **ASSISTments 2009-2010 Skill Builder** (`skill_builder_data.csv`): Feng, M., Heffernan, N., & Koedinger, K. (2009). *Addressing the assessment challenge with an online system that tutors as it assesses.* User Modeling and User-Adapted Interaction, 19(3), 243–266.
- **ASSISTments 2015** (`user_id`, `sequence_id`/`skill`, `correct`): ASSISTments 2015 Longitudinal Problem-Set Data (Heffernan Lab, Worcester Polytechnic Institute).
- **OLI Statics 2011** (`Anon Student Id`, `KC`, `Correct First Attempt`): PSLC DataShop Engineering Statics Fall 2011 dataset (Koedinger et al., Carnegie Mellon University).

## Datasets (optional)

StudyPilot runs fully offline without external datasets; only the **"Run on real data"** button in **Model Insights -> Evaluation** requires them.

- **ASSISTments 2009-2010 Skill Builder** (`skill_builder_data.csv`): Download from the official ASSISTments 2009-2010 dataset page ([https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/skill-builder-data-2009-2010](https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/skill-builder-data-2009-2010)) and place in `data/datasets/`.
- **ASSISTments 2015 100 Skill Builders** (`2015_100_skill_builders_main_problems.csv`): Download from the official ASSISTments 2015 dataset page ([https://sites.google.com/site/assistmentsdata/datasets/2015-assistments-skill-builder-data](https://sites.google.com/site/assistmentsdata/datasets/2015-assistments-skill-builder-data)) and place in `data/datasets/`.
- **Statics2011** (`STATICS_train.csv`, `STATICS_test.csv`, `Qmatrix.csv`): Download from the official PSLC DataShop Statics 2011 dataset page ([https://pslcdatashop.web.cmu.edu/DatasetInfo?datasetId=507](https://pslcdatashop.web.cmu.edu/DatasetInfo?datasetId=507)) and place in `data/datasets/statics2011/`.

## Limitations & Future Work

- Evaluation benchmarks use synthetic students from a simplified BKT/binary-skill model rather than real classroom telemetry.
- Parameter fitting uses a coarse grid (`guess, slip <= 0.3`) for speed and explainability rather than continuous EM.
- Future work includes real student pilot studies, per-topic fitted BKT parameters and MDP value-iteration lookahead for multi-week exam cramming.

## Course & Team

- **Author**: Talha Ahmad
- **Course**: CS-272 Artificial Intelligence (BSCS-15C Semester Project)
- **Instructor**: Dr. Mehwish Awan

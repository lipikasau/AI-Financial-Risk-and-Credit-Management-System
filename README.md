# CreditGuard AI — Intelligent Credit Risk Assessment & Monitoring

> **Portfolio Project Notice:** Developed as an end-to-end financial risk, machine learning governance, and full-stack engineering demonstration tailored for a **Specialist – Risk Consulting** profile. All datasets, applicant profiles, and regional figures are **100% synthetic**.

---

## 1. Project Overview
**CreditGuard AI** is a production-style, full-stack financial risk & credit assessment platform. It enables credit risk analysts and governance teams to manage loan applications, estimate credit default probabilities using validated ML pipelines, explain individual risk drivers via **SHAP**, screen unusual profiles for **Potential Anomalies** via **Isolation Forest**, monitor statistical **data drift (PSI/KS)**, enforce **RBAC & immutable audit logs**, and export executive **PDF/CSV risk reports**.

## 2. Business Problem
Financial institutions face two intertwined challenges in credit underwriting and portfolio risk management:
1. **Asymmetric Risk & Opaque AI:** Black-box credit models may miss high-risk borrowers (costly false negatives) while offering analysts zero visibility into *why* an application was flagged.
2. **Governance, Drift & Control Gaps:** Without strict role-based segregation of duties, immutable audit trails, anomaly screening, and distribution-drift checks, automated decision-support tools violate model risk management standards (e.g., SR 11-7 principles).

## 3. Objectives
- Provide a **decision-support** credit risk workflow (never auto-approving/rejecting real loans without human review).
- Benchmark multiple ML classifiers (**Logistic Regression, Random Forest, Gradient Boosting**) with explicit focus on **default-class Recall** and false-negative mitigation.
- Deliver transparent **SHAP** explanations at both global and applicant levels while distinguishing statistical contribution from causation.
- Detect unusual financial profiles using **Isolation Forest + statistical Z-scores + consistency rules** labeled strictly as **Potential Anomaly**.
- Enforce backend **JWT + bcrypt** authentication, **Admin vs. Analyst RBAC**, and **immutable audit logging**.

## 4. Architecture
See [docs/project-architecture.md](docs/project-architecture.md) for the full architecture diagram and module breakdown.

- **Frontend:** React 18, Vite, Tailwind CSS, Recharts, Lucide React
- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic
- **Database:** PostgreSQL 16 (via Docker Compose / `DATABASE_URL`) with SQLite compatibility for local testing
- **Data Science & Explainability:** Pandas, NumPy, Scikit-learn, SciPy, SHAP, Joblib
- **Reporting & Testing:** `fpdf2` (PDF), CSV export, Pytest + FastAPI `TestClient`

## 5. Technology Stack
| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 18, Vite, Tailwind CSS, Recharts, Lucide React |
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0, Alembic |
| **Database** | PostgreSQL (`psycopg2-binary`), SQLite (local fallback) |
| **ML & XAI** | Scikit-learn, SHAP, Pandas, NumPy, SciPy, Joblib |
| **Security** | JWT (`python-jose`), `bcrypt` password hashing, RBAC |
| **Testing** | Pytest, HTTPX / TestClient |

## 6. Features
1. **Overview Dashboard:** 6 database-backed KPIs, 7 interactive Recharts visualizations, and 5 dynamic filters (Date Range, Loan Type, Employment Type, Risk Category, Application Status).
2. **Loan Application Management:** Full CRUD, search, multi-filter, column sorting, pagination, Pydantic input validation, human review workflow, and Admin-only deletion.
3. **Credit Risk Assessment:** On-demand scoring for stored records plus an interactive What-If Simulator with SHAP waterfall bars and configurable threshold disclaimers.
4. **Risk Analytics:** Portfolio exposure, illustrative Expected Loss (45% LGD proxy), income/purpose/regional segmentation, and an interactive **Probability × Financial Impact Risk Matrix Heatmap**.
5. **Fraud & Anomaly Detection:** Isolation Forest + statistical Z-scores + consistency rules; analyst workflow to mark alerts as `Under Review`, `Resolved`, or `False Positive`.
6. **Model Performance & Governance:** Side-by-side algorithm comparison, ROC/PR curves, confusion matrix, PSI/KS data drift table, model version registry, and full Model Card documentation.
7. **AI Explainability:** Global SHAP importance summary and applicant-level positive/negative factor breakdowns.
8. **Audit Logs (Admin Only):** Immutable trail of logins, application changes, predictions, anomaly reviews, model activations, and report exports.
9. **Executive Reports:** In-app report preview and downloadable **PDF** and **CSV** exports.
10. **Settings & RBAC:** Configurable threshold overview and Admin user/role management.

## 7. Database Schema
Managed with SQLAlchemy ORM and Alembic (`creditguard-ai/backend/alembic/`). Nine normalized tables with primary keys, foreign keys, indexes, and UTC timestamps:
- `users`
- `loan_applications`
- `credit_predictions` (append-only: preserves historical `model_version` & `predicted_at`; re-scores insert new rows linked via `rescored_from_id`)
- `assessment_reviews` (append-only review decisions linked to `credit_predictions`)
- `model_versions`
- `anomaly_alerts`
- `audit_logs` (append-only internal-control audit trail)
- `risk_assessments`
- `application_reviews`

Full column specifications are documented in [docs/data-dictionary.md](docs/data-dictionary.md).

> **Demo Data, Append-Only Policy & Re-scoring:** In application code, `credit_predictions`, `assessment_reviews`, and `audit_logs` are strictly **append-only** (updates and deletes are blocked via ORM event listeners). Primary/external identifiers (`id`, `assessment_id`, `applicant_id`) **must never be reused or overwritten** in production. In this demonstration environment, running `python scripts/train_and_seed.py --reset` explicitly **wipes all demo data tables** before regenerating `1,250` synthetic records; running `train_and_seed.py` without `--reset` (or calling `POST /api/predictions/rescore`) leaves all historical predictions intact and creates new rows linked by `rescored_from_id` (labeled `Re-scored with <version> on <date> (synthetic)` for seeded demo data).

## 8. ML Methodology
1. **Synthetic Data Generation:** 1,250 synthetic applications generated with realistic log-normal income distributions, stochastic default probabilities, ~10 injected duplicates, missing values, and ~3.2% injected anomalous profiles.
2. **Preprocessing:** Duplicate removal on `applicant_id`, IQR outlier diagnostics, median/mode imputation, `StandardScaler`, and `OneHotEncoder(handle_unknown="ignore")`.
3. **Training & Tuning:** 80/20 stratified split, 5-fold `StratifiedKFold` `GridSearchCV` across **Logistic Regression**, **Random Forest**, and **Gradient Boosting**, plus F2-optimal cutoff calibration on out-of-fold probabilities to reduce costly false negatives.
4. **Persistence:** Best validated pipeline and Isolation Forest detector saved with **Joblib** in `model_artifacts/`.

## 9. Model Evaluation
- Evaluated on held-out test set using Accuracy, Precision, **Recall (Default Class)**, F1-Score, ROC-AUC, PR-AUC, and Confusion Matrix.
- **Governance Rule:** Live production accuracy is **never** claimed unless ≥ 30 verified non-synthetic post-origination outcome labels exist in the database.
- Detailed disclosures appear in [docs/model-card.md](docs/model-card.md) and [docs/risk-assessment-framework.md](docs/risk-assessment-framework.md).

## 10. API Documentation
Interactive Swagger UI is available at `http://localhost:8000/docs` (and ReDoc at `http://localhost:8000/redoc`).

Key endpoints:
- **Auth:** `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, `GET /api/auth/users`, `PUT /api/auth/users/{id}`
- **Applications:** `GET/POST /api/applications`, `GET/PUT/DELETE /api/applications/{id}`
- **Predictions:** `POST /api/predictions`, `POST /api/predictions/rescore` (Admin append-only portfolio re-score), `GET /api/predictions`, `GET /api/predictions/{id}`, `PUT /api/predictions/{id}/review` (append-only review row)
- **Analytics:** `GET /api/analytics/overview`, `GET /api/analytics/risk-distribution`, `GET /api/analytics/portfolio`
- **Anomalies:** `GET /api/anomalies`, `PUT /api/anomalies/{id}/status`
- **Governance:** `GET /api/models`, `POST /api/models/{version}/activate`, `GET /api/models/performance`, `GET /api/models/drift`
- **Audit & Reports:** `GET /api/audit-logs`, `GET /api/reports/summary`, `GET /api/reports/export?format=pdf|csv`

## 11. Installation Instructions

### Option A: Docker Compose (PostgreSQL + Backend + Frontend)
```bash
cd creditguard-ai
cp .env.example .env
docker compose up --build
```

### Option B: Local Development Setup
**1. Backend:**
```bash
cd creditguard-ai/backend
pip install -r requirements.txt
python -m alembic upgrade head
python scripts/train_and_seed.py
uvicorn main:app --reload --port 8000
```

**2. Frontend:**
```bash
cd creditguard-ai/frontend
npm install
npm run dev
```

## 12. Environment Setup
Copy `.env.example` to `.env` and set:
- `DATABASE_URL`: PostgreSQL URL (`postgresql+psycopg2://user:pass@localhost:5432/creditguard_ai`) or local SQLite fallback
- `JWT_SECRET_KEY`: Strong random secret key (never commit real secrets)
- `RISK_THRESHOLD_LOW_MAX` (`0.30`) & `RISK_THRESHOLD_MEDIUM_MAX` (`0.65`)
- `VITE_API_BASE_URL` (`http://localhost:8000/api`)

## 13. Demo Credentials (Seeded)
| Role | Username | Password | Capabilities |
| :--- | :--- | :--- | :--- |
| **Admin** | `admin` | `Admin@1234` | Full access + audit logs, user management, model activation, delete test records |
| **Analyst** | `analyst` | `Analyst@1234` | Applications, predictions, SHAP, analytics, anomaly triage, PDF/CSV reports |

## 14. Screenshots Section
After starting the application (`http://localhost:5173`), add screenshots of:
- *Overview Dashboard (KPIs & 7 Recharts Visualizations)*
- *Credit Risk Assessment & SHAP Waterfall Breakdown*
- *Portfolio Risk Matrix Heatmap*
- *Model Governance, Confusion Matrix & PSI Drift Table*
- *Audit Logs & Executive PDF Report*

## 15. Testing Instructions
Run the automated Pytest suite covering authentication, RBAC permissions, database CRUD, ML validation, SHAP explainability, anomaly detection, drift monitoring, and PDF/CSV reporting:
```bash
cd creditguard-ai/backend
pytest -v
```

## 16. Limitations & Future Improvements
### Limitations
- Uses 100% synthetic data rather than empirical banking bureau records.
- Illustrative risk thresholds (`0.30` / `0.65`) are configurable demo parameters, not regulatory standards.
- Anomaly alerts highlight statistical deviations (`Potential Anomaly`), not confirmed fraud.

### Future Improvements
- Asynchronous Celery/Redis batch scoring for large portfolio uploads.
- Automated scheduled retraining pipelines triggered by PSI drift breaches.
- Multi-institution tenant isolation and OAuth2/SSO enterprise integration.

---
Additional Governance Documentation:
- [Risk Assessment Framework](docs/risk-assessment-framework.md)
- [Model Card](docs/model-card.md)
- [Data Dictionary](docs/data-dictionary.md)
- [Internal Controls](docs/internal-controls.md)
- [Project Architecture](docs/project-architecture.md)

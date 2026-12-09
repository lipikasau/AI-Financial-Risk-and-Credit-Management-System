# System Architecture — CreditGuard AI

## 1. High-Level Architecture

```
+-------------------------------------------------------------------+
|                   React 18 + Vite + Tailwind CSS                  |
|   Overview | Applications | Risk Assessment | Analytics | SHAP    |
|   Anomalies | Model Performance | Audit Logs | Reports | Settings |
+---------------------------------+---------------------------------+
                                  | HTTPS / JSON + Bearer JWT
                                  v
+-------------------------------------------------------------------+
|                      FastAPI Backend (/api)                       |
|  Auth & RBAC | Applications | Predictions | Analytics | Anomalies |
|  Model Governance | Audit Logs | PDF & CSV Report Engine          |
+----------------+--------------------------------+-----------------+
                 |                                |
                 v                                v
+--------------------------------+  +-------------------------------+
|  SQLAlchemy 2.0 ORM + Alembic  |  |  ML & Explainability Engine   |
|  PostgreSQL (prod) / SQLite    |  |  Scikit-learn (RF/GB/LogReg)  |
|  8 Normalized Tables + Indexes |  |  SHAP Explainer + Isolation   |
+--------------------------------+  |  Forest + PSI/KS Drift Check  |
                                    +-------------------------------+
```

## 2. Backend Module Layout
- `app/core/`: Environment config (`pydantic-settings`), bcrypt + JWT security, RBAC dependencies.
- `app/database/`: SQLAlchemy engine, `SessionLocal`, declarative `Base`, and Alembic migrations.
- `app/models/` & `app/schemas/`: 8 ORM tables and strict Pydantic v2 request/response validators.
- `app/ml/`: Synthetic dataset generator, cross-validated training pipeline, Joblib serialization, SHAP local/global attribution, Isolation Forest + rule anomaly detector, PSI/KS drift computation.
- `app/analytics/`: SQL/ORM aggregation layer driving Overview and Portfolio Risk Matrix visualizations.
- `app/services/`: Risk assessment orchestration, immutable audit trail logging, and `fpdf2` PDF + CSV report generation.
- `app/api/`: Modular FastAPI routers documented automatically via OpenAPI/Swagger (`/docs`).

## 3. Deployment Topology
- **Containerized (Recommended):** `docker-compose.yml` provisions PostgreSQL 16, FastAPI backend (running `alembic upgrade head` on startup), and the Vite React frontend.
- **Local Development:** Supports PostgreSQL via `DATABASE_URL` or zero-dependency SQLite (`creditguard_local.db`) for rapid local testing.

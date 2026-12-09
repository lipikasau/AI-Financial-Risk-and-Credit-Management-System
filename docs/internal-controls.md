# Internal Controls & Governance Architecture — CreditGuard AI

## 1. Segregation of Duties & Role-Based Access Control (RBAC)
Permissions are enforced strictly on **FastAPI backend dependencies** (`require_admin`, `require_analyst_or_admin`), never solely on the React UI:

| Capability | Admin | Analyst |
| :--- | :---: | :---: |
| View applications, analytics & reports | Yes | Yes |
| Create & edit loan applications / log human reviews | Yes | Yes |
| Generate ML risk predictions & SHAP explanations | Yes | Yes |
| Review & update Potential Anomaly alert statuses | Yes | Yes |
| Export PDF & CSV executive reports | Yes | Yes |
| **Delete test application records** | **Yes** | **Denied (403)** |
| **Access immutable system audit logs** | **Yes** | **Denied (403)** |
| **Manage user accounts & role assignments** | **Yes** | **Denied (403)** |
| **Activate / switch production model versions** | **Yes** | **Denied (403)** |

## 2. Authentication & Credential Security
- Passwords are salted and hashed with **bcrypt** (`rounds=12`).
- Sessions issue stateless **HS256 JWT** access tokens with explicit expiration (`ACCESS_TOKEN_EXPIRE_MINUTES`).
- Public self-registration (`/api/auth/register`) hard-assigns the `analyst` role to prevent privilege escalation.
- Secrets (`JWT_SECRET_KEY`, `DATABASE_URL`) are injected via environment variables (`.env`), never hardcoded.

## 3. Immutable Audit Logging (`audit_logs`)
Every control-sensitive action writes a timestamped record containing `user_id`, `username`, `action`, `entity_type`, `entity_id`, `application_id`, `model_version`, `previous_values`, `updated_values`, and `ip_address`:
- `USER_LOGIN` & `USER_LOGIN_FAILED`
- `USER_REGISTERED`, `USER_CREATED_BY_ADMIN`, `USER_ROLE_UPDATED`
- `APPLICATION_CREATED`, `APPLICATION_MODIFIED`, `APPLICATION_REVIEWED`, `APPLICATION_DELETED`
- `RISK_PREDICTION_GENERATED`
- `ANOMALY_STATUS_UPDATED`
- `MODEL_VERSION_ACTIVATED`
- `REPORT_GENERATED`

## 4. Human-in-the-Loop Override Controls
When an analyst approves or rejects an application contrary to the model's risk tier, the `application_reviews` table records `override_model_risk = True` alongside a mandatory `decision_rationale`, enabling audit committees to review override frequency and justification.

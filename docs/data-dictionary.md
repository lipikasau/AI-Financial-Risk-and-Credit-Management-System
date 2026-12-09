# Data Dictionary — CreditGuard AI (`v1.3.0`)

## 1. Synthetic Data Disclaimer & Dataset Versioning
All applicant, loan, and regional records in `datasets/` (`synthetic_credit_inr_v1.3`) and seeded database tables are **100% synthetic** and generated solely for demonstration and portfolio evaluation. All monetary columns (`annual_income`, `loan_amount`, `existing_debt`) are denominated in **INR (`₹`)** as synthetic demonstration currency.

## 2. Loan Application Features (`loan_applications`)

| Column | Type | Constraints / Range | Description |
| :--- | :--- | :--- | :--- |
| `id` | Integer | PK, Auto-increment | Internal surrogate database key |
| `applicant_id` | String(40) | Unique, Indexed | External synthetic identifier (e.g., `APP-10001`) |
| `applicant_name` | String(120) | Min 2 chars | Synthetic applicant full name |
| `age` | Integer | `18 <= age <= 100` | Applicant age in years |
| `annual_income` | Float | `> 0`, `<= 50,000,000` | Stated gross annual income (INR `₹`, synthetic) |
| `employment_status` | String(50) | `Employed`, `Self-Employed`, `Contract`, `Retired`, `Unemployed` | Primary employment category |
| `employment_duration` | Float | `0 <= x <= 60` | Years in current employment |
| `loan_amount` | Float | `> 0`, `<= 20,000,000` | Requested loan principal (INR `₹`, synthetic) |
| `loan_purpose` | String(80) | `Debt Consolidation`, `Home Improvement`, `Business`, `Education`, `Personal`, `Auto`, `Medical` | Stated borrowing purpose |
| `existing_debt` | Float | `>= 0` | Total outstanding debt obligations (INR `₹`, synthetic) |
| `credit_history_length` | Float | `0 <= x <= 70` | Length of credit file in years |
| `previous_defaults` | Integer | `0 <= x <= 30` | Count of prior historical defaults |
| `existing_loans_count` | Integer | `0 <= x <= 50` | Number of active open credit lines/loans |
| `debt_to_income_ratio` | Float | `0 <= x <= 5.0` | Annualized debt burden divided by income, calculated deterministically via the synthetic proxy formula `(existing_debt * 0.35 + loan_amount * 0.28) / annual_income`. **Synthetic Assumption:** `35%` represents an assumed annualized debt-service factor on existing obligations and `28%` represents an assumed annualized repayment factor on the requested loan principal (illustrative only, not a regulatory underwriting formula). |
| `credit_score` | Integer | `300 <= x <= 850` | Synthetic bureau credit score |
| `region` | String(40) | `North`, `South`, `East`, `West`, `Central` | Synthetic geographic region |
| `application_status` | String(40) | `Pending Review`, `Under Review`, `Approved`, `Rejected` | Human-reviewed workflow status |
| `actual_default_label` | Integer | Nullable (`0` or `1`) | Offline evaluation label only; null for live apps |
| `is_synthetic` | Boolean | Default `True` | Synthetic record indicator |
| `created_at` / `updated_at` | DateTime(TZ) | UTC timestamps | Record lifecycle timestamps |

## 3. Core Supporting Tables
- **`users`**: User accounts (`username`, `email`, `hashed_password` via bcrypt, `role` in `admin|analyst`, `is_active`).
- **`model_versions`**: Registered ML versions, serialized metrics JSON, training feature baseline JSON, global SHAP importance, explainer `base_value`, documentation JSON, `is_active`, `health_status`.
- **`credit_predictions`** *(Append-Only)*: Immutable prediction outputs (`model_version_id`, `rescored_from_id` FK linking to prior prediction when re-scored, `rescore_label` e.g. `Re-scored with v1.3.0 on YYYY-MM-DD (synthetic)`, `predicted_default_probability`, `predicted_class`, `risk_category`, `top_contributing_features` JSON with SHAP impacts relative to the portfolio average, `base_value`, `threshold_config`, `is_seeded`, `is_simulation`, `predicted_by`, `predicted_at`, write-once `created_at`). Updates and deletes are disallowed in application code and via SQLite `BEFORE UPDATE` triggers (`trg_credit_predictions_write_once`) so `created_at`, `model_version`, and historical predictions retain their original values.
- **`assessment_reviews`** *(Append-Only)*: Immutable human-in-the-loop assessment review records (`prediction_id` FK -> `credit_predictions.id`, `review_status` in `Reviewed-Agreed|Reviewed-Overridden|Escalated`, `review_comment`, `reviewed_by`, `reviewed_at`). Protected by ORM append-only listeners and DB trigger `trg_assessment_reviews_write_once`.
- **`risk_assessments`**: Probability × financial impact matrix records (`potential_financial_impact`, `impact_tier`, `matrix_quadrant`, `recommended_action`).
- **`anomaly_alerts`**: Isolation Forest & rule flags (`anomaly_score`, `is_potential_anomaly`, `detection_method`, `flag_reasons` JSON, `review_status`, `reviewer_notes`).
- **`application_reviews`**: Human analyst workflow transitions (`previous_status`, `new_status`, `decision_rationale`, `override_model_risk`).
- **`audit_logs`** *(Append-Only)*: Immutable internal-control audit trail (`user_id`, `username`, `action`, `entity_type`, `entity_id`, `application_id`, `model_version`, `previous_values`, `updated_values`, `timestamp`, write-once `created_at`). Updates and deletes are blocked in application code and via DB trigger `trg_audit_logs_write_once`. What-If simulations use a separate `SIM-` prefix (`applicant_id` / `assessment_id`) and `N/A - Simulation` status, and are excluded from portfolio analytics and default review queues.

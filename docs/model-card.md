# Model Card — CreditGuard AI Default Risk Classifier (`v1.3.0`)

## 1. Model Details
- **Model Name:** CreditGuard AI Credit Default Risk Predictor
- **Model Version:** `v1.3.0` (`HistGradientBoostingClassifier` selected)
- **Candidate Algorithms Evaluated:** Logistic Regression, Random Forest Classifier, Monotonic HistGradientBoosting Classifier
- **Selection Criterion:** Weighted governance composite score (`0.55 * ROC-AUC + 0.45 * Default-Class Recall - 0.50 * Monotonicity Violation Rate`) with 5-fold Stratified Cross-Validation and GridSearchCV hyperparameter tuning, plus F2-optimal cutoff calibration on out-of-fold probabilities.
- **Explainability Engine:** SHAP (`shap.TreeExplainer` for `HistGradientBoostingClassifier` / tree ensembles; `shap.LinearExplainer` for linear models), aggregated from one-hot encoded features back to original applicant attributes.

## 2. Intended Use & Out-of-Scope Applications
- **Intended Use:** Decision-support triage, portfolio risk analytics, SHAP explanation review, What-If sensitivity analysis, and AI governance demonstration.
- **Out-of-Scope:** Fully automated credit origination, adverse-action notices without human review, regulatory capital calculation, or deployment on real customer records without institutional re-validation.

## 3. Training Data (`synthetic_credit_inr_v1.3`)
- **Nature:** 100% synthetic INR dataset (1,250 deduplicated records; 80/20 stratified train-test split; `20.60%` training default rate) using synthesized Indian applicant names and realistic INR lending scales (`₹50,000`–`₹25,00,000` loans, `₹2,40,000`–`₹48,00,000` annual income) with domain consistency rules (minimum `Retired` age 58, `employment_duration <= age - 21`, `credit_history_length <= age - 18`) and exact deterministic `DTI = (0.35 * existing_debt + 0.28 * loan_amount) / annual_income`.
- **Empirical Feature Correlations (`default_label`, non-collinear):** `Credit Score` (`-0.409`), `Debt-to-Income Ratio` (`+0.320`), `Loan-to-Income` (`+0.247`), `Previous Defaults` (`+0.221`), `Annual Income` (`-0.183`), `Requested Loan Amount` (`+0.073`), `Existing Debt` (`+0.065`).
- **Disclaimer:** Data does not represent real customers, actual banking institutions, or historical macroeconomic cycles.
- **Preprocessing:** Duplicate removal on `applicant_id`, median imputation (numeric), most-frequent imputation (categorical), IQR outlier diagnostics, `StandardScaler`, and fixed-category `OneHotEncoder(handle_unknown="ignore")`.

## 4. Investigation Findings: Partial Dependence, Monotonicity & Calibration (`v1.2.0` -> `v1.3.0`)
- **Prior Issue (`v1.2.0`):** Auditing partial dependence on `v1.2.0` showed increasing `loan_amount` (+50%) or `existing_debt` (+₹2L) decreased predicted default probability in `46.8%` and `34.8%` of test profiles respectively. Two root causes were identified:
  1. Generating debt and loan sizes purely proportionally to `annual_income` confounded larger balances with lower-risk, high-income profiles (`corr(loan_amount, default) = -0.028`, `corr(existing_debt, default) = -0.018`).
  2. Multicollinearity between `DTI`, `existing_debt`, `loan_amount`, and `annual_income` caused unconstrained linear/forest models to assign inverse weights/splits.
- **Remediation (`v1.3.0`):**
  1. Updated `dataset_generator.py` with independent debt/loan dispersion and explicit `DTI`, `LTI`, `loan_amount`, `existing_debt`, `credit_score`, and `previous_defaults` risk terms + stochastic noise (no perfect correlations).
  2. Trained `HistGradientBoostingClassifier` with explicit domain `monotonic_cst` (`+1` on `loan_amount`, `existing_debt`, `debt_to_income_ratio`, `previous_defaults`, `existing_loans_count`; `-1` on `credit_score`, `annual_income`, `credit_history_length`, `employment_duration`; `0` on `age` and categoricals).
  3. **Verified `v1.3.0` Performance & Monotonicity:** Held-out `ROC-AUC = 0.8017`, `Recall = 0.7059`, `Brier Score = 0.1334`, and **`0.00%` monotonicity violation rate** (`0/250` violations across `loan_amount +50%`, `existing_debt +₹2L`, and `DTI +0.25`, with positive average shifts `+2.90 pp`, `+1.16 pp`, `+7.58 pp`).
- **How SHAP Baseline Is Computed:** `shap.TreeExplainer` computes `expected_value = -1.8592` log-odds (`p_base = sigmoid(-1.8592) = 13.48%`) over the unweighted training distribution (`class_weight=None`). Note that `sigmoid(E[log-odds])` (`13.48%`) differs slightly from the empirical train default rate (`20.60%`) due to Jensen's inequality across skewed log-odds, while `class_weight=None` preserves empirical probability calibration (`Brier = 0.1334`).
- **Exact Additivity:** Displayed per-applicant SHAP explanations include an `All other features (n)` residual row so `baseline_log_odds + sum(SHAP contributions) == final_log_odds` exactly, with $\sigma(\text{final\_log\_odds}) = \text{predicted\_default\_probability}$. Individual explanations quantify shifts **relative to the portfolio average**.
- **Held-Out Test Set Performance (`v1.3.0`, 250 samples / 20% stratified test split):**

| Candidate Model | Selection Score | ROC-AUC | PR-AUC | Recall (Default) | Precision | F1-Score | Accuracy | Brier Score | Monotonicity Violation Rate | Cutoff |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **HistGradientBoostingClassifier (Selected)** | **0.7586** | **0.8017** | 0.4896 | 70.59% | 41.38% | 0.5217 | 73.60% | 0.1334 | **0.00%** | 0.19 |
| RandomForestClassifier | 0.7270 | 0.8062 | 0.5102 | 78.43% | 38.83% | 0.5195 | 70.40% | 0.1291 | 13.87% | 0.15 |
| LogisticRegression | 0.4664 | 0.7963 | 0.4875 | 80.39% | 40.20% | 0.5359 | 71.60% | 0.1372 | 66.67% | 0.16 |

- **Selected Model Confusion Matrix (Held-Out Test Set, `n = 250` at threshold `0.19`):** `TN = 148`, `FP = 51`, `FN = 15`, `TP = 36` (`5-fold CV ROC-AUC = 0.8199`).
- **Live Production Accuracy Policy:** CreditGuard AI explicitly refuses to report live accuracy unless at least 30 verified post-origination default outcomes (`is_synthetic = False` and `actual_default_label IS NOT NULL`) exist in the database.
- **Data Drift Monitoring:** Incoming application distributions are compared against training baselines via Population Stability Index (PSI) and Kolmogorov-Smirnov (KS) two-sample tests (`PSI >= 0.10` Warning; `PSI >= 0.25` Drift Alert).

## 5. Known Biases & Remaining Limitations
1. **Synthetic Priors:** Employment and regional default effects reflect assumed simulation priors, not empirical demographics.
2. **Fairness & Proxy Attribute Notice (`Region`, `Loan Purpose`):** `Region` and `Loan Purpose` are included strictly for synthetic portfolio stratification and risk-driver explainability demonstration. In regulated credit underwriting (e.g., ECOA / RBI Fair Practices Code), geographic `Region` can act as a proxy for protected socioeconomic or demographic attributes, and `Loan Purpose` sensitivities require disparity testing. Production deployment must perform formal disparate-impact / fairness audits or exclude geographic `Region` from automated scoring features.
3. **Tree-Path SHAP & Implicit LTI Interaction:** `Loan-to-Income` (`loan_amount / annual_income`) is modeled via monotonic splits over `loan_amount`, `annual_income`, and `debt_to_income_ratio` rather than a separate column; categorical variables (`Region`, `Loan Purpose`, `Employment Status`) and `Age` remain unconstrained (`monotonic_cst = 0`).
4. **Thin-File Sensitivity:** Shorter credit history and lower credit scores receive higher risk weights, which could penalize younger applicants in real-world populations.
5. **Correlation ≠ Causation:** SHAP attributions reflect statistical model sensitivity rather than causal drivers of repayment behavior.
6. **Missing Macroeconomic Variables:** Interest rates, inflation, and industry-specific shocks are excluded.

## 6. Human Oversight Requirements
Every `High` risk prediction, manual risk override, or `Potential Anomaly` alert requires documented analyst review (`application_reviews` / `anomaly_alerts`) logged in `audit_logs`.

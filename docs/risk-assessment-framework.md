# Credit Risk Assessment Framework — CreditGuard AI

## 1. Purpose & Governance Philosophy
CreditGuard AI provides an end-to-end decision-support framework for evaluating retail and SME loan applications. In alignment with financial risk consulting best practices, machine learning models act **strictly as analytical decision-support tools**—they never issue automated approvals or rejections without human credit officer review.

## 2. Configurable Risk Tiers (Non-Regulatory)
Predicted default probabilities ($PD \in [0, 1]$) are mapped to triage tiers using configurable environment parameters (`RISK_THRESHOLD_LOW_MAX`, `RISK_THRESHOLD_MEDIUM_MAX`):

| Risk Category | Default Probability Range | Recommended Triage Workflow |
| :--- | :--- | :--- |
| **Low Risk** | $PD < 0.30$ | Standard analyst verification & automated documentation check |
| **Medium Risk** | $0.30 \le PD < 0.65$ | Enhanced Due Diligence (income & existing debt verification) |
| **High Risk** | $PD \ge 0.65$ | Mandatory Senior Credit Committee review & collateral assessment |

> **Important Disclaimer:** These thresholds (`0.30` and `0.65`) are illustrative, configurable parameters created for demonstration purposes. They do **not** represent Basel III/IV regulatory capital weights, IFRS 9 staging rules, or institutional banking standards.

## 3. Debt-to-Income Ratio (DTI) & Financial Impact Matrix
In CreditGuard AI, the annualized Debt-to-Income proxy is computed and documented consistently across applicant profiles, SHAP explainability, and What-If simulations:

$$\text{DTI Ratio} = \frac{(\text{Existing Debt} \times 0.35) + (\text{Requested Loan Amount} \times 0.28)}{\text{Annual Income}}$$

To prioritize analyst bandwidth, CreditGuard AI combines predicted probability with an illustrative **Potential Financial Impact** proxy:

$$\text{Potential Financial Impact (INR)} = \text{Loan Amount (INR)} \times \text{LGD Proxy (0.45)}$$

| Impact Tier | Potential Financial Impact (INR ₹) |
| :--- | :--- |
| **Low** | $< ₹1{,}00{,}000$ |
| **Medium** | $₹1{,}00{,}000 - ₹2{,}49{,}999$ |
| **High** | $₹2{,}50{,}000 - ₹4{,}99{,}999$ |
| **Critical** | $\ge ₹5{,}00{,}000$ |

## 4. Asymmetric Cost of Errors (False Negatives vs. False Positives)
In credit risk assessment:
- **False Negative (Missed Default):** Approving a borrower who defaults results in direct principal loss (Loss Given Default) plus collection expenses.
- **False Positive (Flagged Non-Default):** Flagging a creditworthy borrower triggers secondary human review or delayed origination—far less costly than principal loss.

Accordingly, model evaluation and decision-threshold tuning optimize **ROC-AUC** alongside **F2-score** (weighting default-class **Recall** twice as heavily as Precision).

## 5. Potential Anomaly Screening Limitations
The anomaly detection module combines **Isolation Forest**, **Z-score outlier checks**, and **domain consistency rules** (e.g., loan-to-income > 1.8x, or `Unemployed` status paired with multi-year tenure). Flagged records are labeled strictly as **Potential Anomaly**—never confirmed fraud—because unusual financial profiles can arise from legitimate edge cases (e.g., lump-sum asset sales or data-entry errors).

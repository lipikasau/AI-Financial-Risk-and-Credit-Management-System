from datetime import datetime, timezone
import json
import math
from app.core.config import settings
from app.ml.predictor import format_inr_indian


def test_ml_model_validation_metrics():
    meta_files = sorted(settings.model_artifacts_path.glob("model_metadata_v*.json"))
    assert meta_files, "Trained model metadata JSON must exist."
    meta_path = meta_files[-1]
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    metrics = meta["metrics"]

    assert len(metrics["comparison_table"]) == 3
    assert metrics["roc_auc"] >= 0.70
    assert metrics["recall"] >= 0.50
    assert "brier_score" in metrics
    assert metrics["brier_score"] < 0.25
    assert "base_value" in meta and meta["base_value"] is not None
    calib = metrics["calibration_and_shap_baseline"]
    assert abs(calib["shap_baseline_probability"] - calib["empirical_train_default_rate"]) <= 0.10
    # Verify class balancing does not force an artificial 50% SHAP baseline
    assert abs(calib["shap_baseline_probability"] - 0.50) > 0.10
    assert "shap_baseline_methodology" in meta["documentation"]
    assert any("Region" in b and "Loan Purpose" in b for b in meta["documentation"]["known_biases"])
    assert len(meta["global_feature_importance"]) >= 10


def test_indian_inr_formatting():
    assert format_inr_indian(50000) == "INR 50,000"
    assert format_inr_indian(100000) == "INR 1,00,000"
    assert format_inr_indian(1450000) == "INR 14,50,000"
    assert format_inr_indian(4800000) == "INR 48,00,000"


def test_synthetic_inr_dataset_consistency_rules():
    import pandas as pd
    clean_df = pd.read_csv(settings.datasets_path / "synthetic_credit_applications_clean.csv")
    assert len(clean_df) >= 1000
    # Realistic INR scale check (median income >= INR 3,00,000, realistic INR loans)
    assert clean_df["annual_income"].median() >= 300000
    assert clean_df["loan_amount"].median() >= 100000
    # Retired applicants must all be >= 58 years old
    retired = clean_df[clean_df["employment_status"] == "Retired"]
    assert len(retired) > 0
    assert (retired["age"] >= 58).all()
    # Employment duration <= age - 21 and credit history <= age - 18
    assert (clean_df["employment_duration"] <= clean_df["age"] - 21.0 + 1e-6).all()
    assert (clean_df["credit_history_length"] <= clean_df["age"] - 18.0 + 1e-6).all()
    # Varied timestamps (not all identical midnight/run time)
    assert clean_df["created_at"].nunique() > 500
    # Exact deterministic DTI formula: (existing_debt * 0.35 + loan_amount * 0.28) / annual_income
    expected_dti = (
        clean_df["existing_debt"] * 0.35 + clean_df["loan_amount"] * 0.28
    ) / clean_df["annual_income"]
    assert (clean_df["debt_to_income_ratio"] - expected_dti).abs().max() < 1e-3
    # Specific check for APP-10525
    row_10525 = clean_df[clean_df["applicant_id"] == "APP-10525"].iloc[0]
    calc_10525 = (row_10525["existing_debt"] * 0.35 + row_10525["loan_amount"] * 0.28) / row_10525["annual_income"]
    assert abs(row_10525["debt_to_income_ratio"] - calc_10525) < 1e-3


def test_prediction_shap_and_anomaly_detection(client, analyst_headers, admin_headers):
    # Create an extreme anomalous application (realistic INR scale)
    anomalous_payload = {
        "applicant_id": "APP-ANOM-999",
        "applicant_name": "Rohan Deshmukh",
        "age": 29,
        "annual_income": 320000,
        "employment_status": "Unemployed",
        "employment_duration": 18.0,  # inconsistent with Unemployed
        "loan_amount": 1450000,  # > 4x annual income
        "loan_purpose": "Business",
        "existing_debt": 750000,
        "credit_history_length": 4.0,
        "previous_defaults": 3,
        "existing_loans_count": 7,
        "debt_to_income_ratio": 1.65,
        "credit_score": 450,
        "region": "East",
    }
    res = client.post("/api/applications", json=anomalous_payload, headers=analyst_headers)
    assert res.status_code == 201
    app_id = res.json()["id"]

    # Run explicit prediction with SHAP
    pred_res = client.post(
        "/api/predictions",
        json={"application_id": app_id},
        headers=analyst_headers,
    )
    assert pred_res.status_code == 200
    pred = pred_res.json()
    assert pred["assessment_id"].startswith("ASM-")
    assert pred["application_status"] == "Pending Review"
    assert pred["assessment_review_status"] == "Pending Human Review"
    assert pred["human_review_status"] == "Pending Human Review"
    assert pred["run_by_username"] == "testanalyst"
    assert pred["is_seeded"] is False
    assert pred["is_simulation"] is False
    assert pred["applicant_profile"]["applicant_id"] == "APP-ANOM-999"
    assert pred["applicant_profile"]["existing_debt"] == 750000
    assert pred["applicant_profile"]["loan_purpose"] == "Business"
    assert pred["applicant_profile"]["region"] == "East"
    assert pred["shap_output_scale"] in ("log_odds", "probability")
    assert 0.0 <= pred["predicted_default_probability"] <= 1.0
    assert pred["risk_category"] in ("Low", "Medium", "High")
    assert len(pred["top_contributing_features"]) >= 3

    # Verify "All other features (n)" row exists and exact scale-consistent reconciliation
    feature_names = [f["feature"] for f in pred["top_contributing_features"]]
    assert "__other_features__" in feature_names
    other_row = [f for f in pred["top_contributing_features"] if f["feature"] == "__other_features__"][0]
    assert other_row["display_name"].startswith("All other features (")
    shap_sum = sum(f["shap_value"] for f in pred["top_contributing_features"])

    if pred["shap_output_scale"] == "log_odds":
        final_lo = pred["base_value"] + shap_sum
        assert abs(final_lo - pred["final_log_odds"]) < 1e-4
        assert abs((1.0 / (1.0 + math.exp(-final_lo))) - pred["predicted_default_probability"]) < 1e-4
        assert abs((1.0 / (1.0 + math.exp(-pred["base_value"]))) - pred["baseline_probability"]) < 1e-4
        for f in pred["top_contributing_features"]:
            assert "reduced predicted default risk by -" not in f["explanation"]
            assert "log-odds" in f["explanation"].lower()
            assert "percentage points" not in f["explanation"].lower()
    else:
        assert abs((pred["base_value"] + shap_sum) - pred["predicted_default_probability"]) < 1e-4
        for f in pred["top_contributing_features"]:
            assert "reduced predicted default risk by -" not in f["explanation"]
            assert "percentage points" in f["explanation"].lower()
            assert "log-odds" not in f["explanation"].lower()

    # Verify timestamp is returned with explicit UTC offset and is close to current UTC
    parsed_dt = datetime.fromisoformat(pred["predicted_at"].replace("Z", "+00:00"))
    assert parsed_dt.tzinfo is not None
    assert abs((datetime.now(timezone.utc) - parsed_dt).total_seconds()) < 60

    # Verify ModelVersion stores real base_value matching explainer baseline
    models_res = client.get("/api/models", headers=analyst_headers)
    assert models_res.status_code == 200
    active_m = [m for m in models_res.json() if m["version"] == pred["model_version"]][0]
    assert active_m["base_value"] is not None
    assert abs(active_m["base_value"] - pred["base_value"]) < 1e-4

    # Verify deterministic scoring: same applicant + same model version => identical probability & SHAP
    before_pf = client.get("/api/analytics/portfolio", headers=analyst_headers).json()
    pred2_res = client.post(
        "/api/predictions",
        json={"application_id": app_id},
        headers=analyst_headers,
    )
    assert pred2_res.status_code == 200
    pred2 = pred2_res.json()
    assert pred2["predicted_default_probability"] == pred["predicted_default_probability"]
    assert pred2["top_contributing_features"] == pred["top_contributing_features"]
    after_pf = client.get("/api/analytics/portfolio", headers=analyst_headers).json()
    assert after_pf["scored_applications"] == before_pf["scored_applications"]

    assert "decision-support" in pred["decision_support_notice"].lower()
    assert "causal" in pred["causation_disclaimer"].lower()

    # Self-review by the same analyst who ran the assessment is blocked by default
    self_rev = client.put(
        f"/api/predictions/{pred['id']}/review",
        json={
            "decision": "Agree",
            "review_status": "Reviewed-Agreed",
            "review_comment": "Concur with High-Risk triage due to prior defaults and DTI.",
        },
        headers=analyst_headers,
    )
    assert self_rev.status_code == 403
    assert "self-review" in self_rev.json()["detail"].lower()

    # Independent human review of the assessment by another reviewer (does not overwrite application_status)
    rev_res = client.put(
        f"/api/predictions/{pred['id']}/review",
        json={
            "decision": "Agree",
            "review_status": "Reviewed-Agreed",
            "review_comment": "Concur with High-Risk triage due to prior defaults and DTI.",
        },
        headers=admin_headers,
    )
    assert rev_res.status_code == 200
    rev_data = rev_res.json()
    assert rev_data["assessment_review_status"] == "Reviewed-Agreed"
    assert rev_data["application_status"] == "Pending Review"
    assert rev_data["reviewed_by_username"] == "testadmin"
    assert rev_data["reviewer_id"] != rev_data["run_by_id"]
    assert "ASSESSMENT_REVIEWED" in [
        item["action"]
        for item in client.get(
            "/api/audit-logs?action=ASSESSMENT_REVIEWED", headers=admin_headers
        ).json()["items"]
    ]

    # Check prediction audit feed filters & per-applicant history
    feed = client.get(
        f"/api/predictions?search=APP-ANOM-999&model_version={pred['model_version']}&page_size=25",
        headers=analyst_headers,
    )
    assert feed.status_code == 200
    feed_data = feed.json()
    # Verify Result Header, Profile Card, and Audit Feed share exact same source-of-truth statuses
    app_detail = client.get(f"/api/applications/{app_id}", headers=analyst_headers).json()
    feed_row = [i for i in feed_data["items"] if i["id"] == pred["id"]][0]
    assert app_detail["application_status"] == rev_data["application_status"] == feed_row["application_status"]
    assert rev_data["assessment_review_status"] == feed_row["assessment_review_status"] == "Reviewed-Agreed"
    assert feed_data["page_size"] == 25
    assert pred["model_version"] in feed_data["available_model_versions"]

    hist = client.get(
        f"/api/predictions?application_id={app_id}&page_size=10",
        headers=analyst_headers,
    )
    assert hist.status_code == 200
    assert hist.json()["total"] >= 2

    # Export individual persisted assessment PDF
    pdf_exp = client.get(
        f"/api/predictions/{pred['id']}/export?format=pdf",
        headers=analyst_headers,
    )
    assert pdf_exp.status_code == 200
    assert pdf_exp.headers["content-type"] == "application/pdf"
    assert pdf_exp.content[:4] == b"%PDF"

    # Check anomaly alert was flagged as Potential Anomaly
    anom_res = client.get("/api/anomalies", headers=analyst_headers)
    assert anom_res.status_code == 200
    alerts = anom_res.json()["items"]
    matching = [a for a in alerts if a["application_id"] == app_id]
    assert len(matching) >= 1
    alert = matching[0]
    assert alert["is_potential_anomaly"] is True
    assert len(alert["flag_reasons"]) >= 2

    # Update anomaly review status
    upd = client.put(
        f"/api/anomalies/{alert['id']}/status",
        json={"review_status": "Under Review", "reviewer_notes": "Checking employment records."},
        headers=analyst_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["review_status"] == "Under Review"


def test_what_if_simulation_without_persist(client, analyst_headers, admin_headers):
    from app.ml.dataset_generator import compute_dti_ratio

    base_inputs = {
        "applicant_name": "Parity Applicant",
        "age": 42,
        "annual_income": 1500000,
        "employment_status": "Employed",
        "employment_duration": 12,
        "loan_amount": 220000,
        "loan_purpose": "Auto",
        "existing_debt": 90000,
        "credit_history_length": 16,
        "previous_defaults": 0,
        "existing_loans_count": 1,
        "credit_score": 780,
        "region": "South",
    }
    derived_dti = compute_dti_ratio(
        base_inputs["existing_debt"], base_inputs["loan_amount"], base_inputs["annual_income"]
    )
    app_res = client.post(
        "/api/applications?run_prediction=false",
        json={
            "applicant_id": "APP-PARITY-01",
            "debt_to_income_ratio": derived_dti,
            **base_inputs,
        },
        headers=analyst_headers,
    )
    assert app_res.status_code == 201
    prod_res = client.post(
        "/api/predictions",
        json={"application_id": app_res.json()["id"], "is_simulation": False},
        headers=analyst_headers,
    )
    assert prod_res.status_code == 200
    prod_data = prod_res.json()

    # Simulator without persist must derive exact same DTI and match production prediction identically
    res = client.post(
        "/api/predictions",
        json={
            **base_inputs,
            "debt_to_income_ratio": 0.99,  # Deliberately mismatched; backend must derive from debt/loan/income
            "persist": False,
            "is_simulation": True,
        },
        headers=analyst_headers,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["applicant_id"].startswith("SIM-")
    assert data["assessment_id"].startswith("SIM-")
    assert data["application_status"] == "N/A - Simulation"
    assert data["assessment_review_status"] == "N/A - Simulation"
    assert data["is_simulation"] is True
    assert data["risk_category"] == prod_data["risk_category"] == "Low"
    assert data["predicted_default_probability"] == prod_data["predicted_default_probability"]
    assert data["base_value"] == prod_data["base_value"]
    assert data["top_contributing_features"] == prod_data["top_contributing_features"]
    assert abs(data["applicant_profile"]["debt_to_income_ratio"] - derived_dti) < 1e-4

    # SHAP reconciliation holds on simulated inputs
    sim_shap_sum = sum(f["shap_value"] for f in data["top_contributing_features"])
    if data["shap_output_scale"] == "log_odds":
        assert abs((data["base_value"] + sim_shap_sum) - data["final_log_odds"]) < 1e-4
    else:
        assert abs((data["base_value"] + sim_shap_sum) - data["predicted_default_probability"]) < 1e-4

    # Lightweight audit-log entry must be written even when persist=False
    sim_audits = client.get(
        "/api/audit-logs?action=WHAT_IF_SIMULATION_EVALUATED", headers=admin_headers
    )
    assert sim_audits.status_code == 200
    assert sim_audits.json()["total"] >= 1

    # Consistency validation returns 422 on invalid simulation inputs
    for invalid_patch in [
        {"age": 16},
        {"employment_duration": 30},  # > age - 16 (42 - 16 = 26)
        {"credit_history_length": 28},  # > age - 18 (42 - 18 = 24)
        {"annual_income": -500},
        {"loan_amount": 0},
        {"credit_score": 250},
    ]:
        bad = client.post(
            "/api/predictions",
            json={**base_inputs, **invalid_patch, "persist": False, "is_simulation": True},
            headers=analyst_headers,
        )
        assert bad.status_code == 422

    # Worse profile yields strictly higher default probability
    worse_res = client.post(
        "/api/predictions",
        json={
            **base_inputs,
            "credit_score": 430,
            "previous_defaults": 3,
            "loan_amount": 1200000,
            "annual_income": 320000,
            "existing_debt": 450000,
            "employment_status": "Unemployed",
            "employment_duration": 0.5,
            "persist": False,
            "is_simulation": True,
        },
        headers=analyst_headers,
    )
    assert worse_res.status_code == 200
    assert worse_res.json()["predicted_default_probability"] > data["predicted_default_probability"]

    # Persisted What-If simulation must NEVER appear in Overview, Portfolio/Risk Analytics, default feed, or review queue
    before_ov = client.get("/api/analytics/overview", headers=analyst_headers).json()
    before_pf = client.get("/api/analytics/portfolio", headers=analyst_headers).json()
    before_apps = client.get("/api/applications", headers=analyst_headers).json()
    before_feed = client.get("/api/predictions", headers=analyst_headers).json()

    persisted_sim = client.post(
        "/api/predictions",
        json={
            "applicant_name": "Persisted What-If Check",
            "age": 24,
            "annual_income": 300000,
            "employment_status": "Unemployed",
            "employment_duration": 0.5,
            "loan_amount": 950000,
            "loan_purpose": "Business",
            "existing_debt": 420000,
            "credit_history_length": 1.0,
            "previous_defaults": 3,
            "existing_loans_count": 5,
            "credit_score": 430,
            "region": "East",
            "persist": True,
            "is_simulation": True,
        },
        headers=analyst_headers,
    )
    assert persisted_sim.status_code == 200
    sim_p = persisted_sim.json()
    assert sim_p["is_simulation"] is True
    assert sim_p["assessment_id"].startswith("SIM-")
    assert sim_p["applicant_id"].startswith("SIM-")
    assert sim_p["application_status"] == "N/A - Simulation"
    assert sim_p["assessment_review_status"] == "N/A - Simulation"
    assert sim_p["predicted_default_probability"] > data["predicted_default_probability"]

    # Attempting to review a simulation must be rejected
    bad_rev = client.put(
        f"/api/predictions/{sim_p['id']}/review",
        json={"review_status": "Reviewed-Agreed", "review_comment": "Should fail"},
        headers=analyst_headers,
    )
    assert bad_rev.status_code == 400

    # Overview, Risk Analytics, Review Queue, and default prediction feed count must all exclude the persisted simulation
    after_ov = client.get("/api/analytics/overview", headers=analyst_headers).json()
    after_pf = client.get("/api/analytics/portfolio", headers=analyst_headers).json()
    after_apps = client.get("/api/applications", headers=analyst_headers).json()
    after_feed = client.get("/api/predictions", headers=analyst_headers).json()

    assert after_ov["kpis"]["total_applications"] == before_ov["kpis"]["total_applications"]
    assert after_ov["kpis"]["pending_review_applications"] == before_ov["kpis"]["pending_review_applications"]
    assert after_ov["kpis"]["unscored_applications"] == before_ov["kpis"]["unscored_applications"]
    assert after_pf["scored_applications"] == before_pf["scored_applications"]
    assert after_pf["total_exposure"] == before_pf["total_exposure"]
    assert after_apps["total"] == before_apps["total"]
    assert after_feed["total"] == before_feed["total"]

    # Toggling include_simulations=true reveals the persisted simulation in the feed
    with_sims = client.get("/api/predictions?include_simulations=true", headers=analyst_headers).json()
    assert with_sims["total"] == before_feed["total"] + 1
    assert any(item["id"] == sim_p["id"] for item in with_sims["items"])

    # Export simulation PDF
    sim_pdf = client.post(
        "/api/predictions/export-pdf",
        json={
            "assessment_id": sim_p["assessment_id"],
            "applicant_id": sim_p["applicant_id"],
            "applicant_name": sim_p["applicant_name"],
            "human_review_status": sim_p["assessment_review_status"],
            "model_version": sim_p["model_version"],
            "predicted_default_probability": sim_p["predicted_default_probability"],
            "risk_category": sim_p["risk_category"],
            "base_value": sim_p["base_value"],
            "shap_output_scale": sim_p["shap_output_scale"],
            "threshold_config": sim_p["threshold_config"],
            "top_contributing_features": sim_p["top_contributing_features"],
            "applicant_profile": sim_p["applicant_profile"],
        },
        headers=analyst_headers,
    )
    assert sim_pdf.status_code == 200
    assert sim_pdf.content[:4] == b"%PDF"


def test_monotonicity_for_debt_loan_and_dti():
    import numpy as np
    import pandas as pd
    from app.ml.dataset_generator import compute_dti_ratio
    from app.ml.pipeline import ALL_FEATURES
    from app.ml.predictor import load_model_bundle

    meta_files = sorted(settings.model_artifacts_path.glob("model_metadata_v*.json"))
    meta = json.loads(meta_files[-1].read_text(encoding="utf-8"))
    bundle = load_model_bundle(meta["version"], meta["artifact_path"])

    clean_df = pd.read_csv(settings.datasets_path / "synthetic_credit_applications_clean.csv")
    sample = clean_df.iloc[:250][ALL_FEATURES].copy()
    assert len(sample) >= 200

    # Verify non-trivial correlations exist in the synthetic data without perfect collinearity
    corrs = clean_df[["debt_to_income_ratio", "credit_score", "previous_defaults", "default_label"]].corr()["default_label"]
    assert corrs["debt_to_income_ratio"] > 0.15
    assert corrs["credit_score"] < -0.25
    assert corrs["previous_defaults"] > 0.10
    assert abs(corrs["debt_to_income_ratio"]) < 0.85

    tol = 1e-4
    base_probs = bundle.pipeline.predict_proba(sample)[:, 1]

    # 1. Increasing existing debt (all other inputs fixed) must not decrease PD
    inc_debt = sample.copy()
    inc_debt["existing_debt"] = inc_debt["existing_debt"] + 200000.0
    p_debt = bundle.pipeline.predict_proba(inc_debt)[:, 1]
    assert (p_debt >= base_probs - tol).all()
    assert float(np.mean(p_debt - base_probs)) > 0.0

    # 2. Increasing requested loan amount (all other inputs fixed) must not decrease PD
    inc_loan = sample.copy()
    inc_loan["loan_amount"] = inc_loan["loan_amount"] * 1.5
    p_loan = bundle.pipeline.predict_proba(inc_loan)[:, 1]
    assert (p_loan >= base_probs - tol).all()
    assert float(np.mean(p_loan - base_probs)) > 0.0

    # 3. Increasing DTI (all other inputs fixed) must not decrease PD
    inc_dti = sample.copy()
    inc_dti["debt_to_income_ratio"] = inc_dti["debt_to_income_ratio"] + 0.25
    p_dti = bundle.pipeline.predict_proba(inc_dti)[:, 1]
    assert (p_dti >= base_probs - tol).all()
    assert float(np.mean(p_dti - base_probs)) > 0.0

    # 4. Increasing loan amount with derived DTI updated simultaneously must not decrease PD
    inc_combo = sample.copy()
    inc_combo["loan_amount"] = inc_combo["loan_amount"] * 1.5
    inc_combo["debt_to_income_ratio"] = [
        compute_dti_ratio(d, l, inc)
        for d, l, inc in zip(inc_combo["existing_debt"], inc_combo["loan_amount"], inc_combo["annual_income"])
    ]
    p_combo = bundle.pipeline.predict_proba(inc_combo)[:, 1]
    assert (p_combo >= base_probs - tol).all()


def test_rescore_preserves_history_and_append_only(client, analyst_headers, admin_headers, TestingSessionLocal):
    import pytest
    from app.models import AssessmentReview, AuditLog, CreditPrediction, ModelVersion

    app_payload = {
        "applicant_id": "APP-RESCORE-100",
        "applicant_name": "Kavita Krishnan",
        "age": 38,
        "annual_income": 1500000,
        "employment_status": "Employed",
        "employment_duration": 9.0,
        "loan_amount": 600000,
        "loan_purpose": "Home Improvement",
        "existing_debt": 200000,
        "credit_history_length": 11.0,
        "previous_defaults": 0,
        "existing_loans_count": 2,
        "debt_to_income_ratio": 0.16,
        "credit_score": 745,
        "region": "South",
    }
    app_res = client.post("/api/applications", json=app_payload, headers=analyst_headers)
    assert app_res.status_code == 201
    app_id = app_res.json()["id"]

    pred_res = client.post("/api/predictions", json={"application_id": app_id}, headers=analyst_headers)
    assert pred_res.status_code == 200
    orig_pred = pred_res.json()
    orig_id = orig_pred["id"]
    orig_version = orig_pred["model_version"]
    orig_ts = orig_pred["predicted_at"]

    # SHAP explanation must explicitly state relative to the portfolio average
    assert all(
        "relative to the portfolio average" in f["explanation"]
        for f in orig_pred["top_contributing_features"]
    )

    # Independent human review appends to AssessmentReview without modifying CreditPrediction row
    rev_res = client.put(
        f"/api/predictions/{orig_id}/review",
        json={"decision": "Agree", "review_status": "Reviewed-Agreed", "review_comment": "Verified supporting docs"},
        headers=admin_headers,
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["assessment_review_status"] == "Reviewed-Agreed"

    db = TestingSessionLocal()
    try:
        pred_row = db.query(CreditPrediction).filter(CreditPrediction.id == orig_id).one()
        assert pred_row.assessment_review_status == "Pending Human Review"
        reviews = db.query(AssessmentReview).filter(AssessmentReview.prediction_id == orig_id).all()
        assert len(reviews) == 1
        assert reviews[0].review_status == "Reviewed-Agreed"

        # Append-only guard: mutating or deleting CreditPrediction / AuditLog must fail
        pred_row.predicted_default_probability = 0.99
        with pytest.raises(RuntimeError, match="append-only"):
            db.flush()
        db.rollback()

        pred_row = db.query(CreditPrediction).filter(CreditPrediction.id == orig_id).one()
        db.delete(pred_row)
        with pytest.raises(RuntimeError, match="append-only"):
            db.flush()
        db.rollback()

        audit_row = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
        assert audit_row is not None
        audit_row.details = "tampered"
        with pytest.raises(RuntimeError, match="append-only"):
            db.flush()
        db.rollback()

        # Register a second ModelVersion pointing to the active artifact and append-only re-score
        base_mv = db.query(ModelVersion).filter(ModelVersion.version == orig_version).one()
        mv2 = ModelVersion(
            version="v1.3.1-test",
            algorithm=base_mv.algorithm,
            dataset_version="synthetic_credit_inr_v1.3.1",
            training_date=datetime.now(timezone.utc),
            is_active=False,
            health_status="Healthy",
            metrics=base_mv.metrics,
            feature_baseline=base_mv.feature_baseline,
            global_feature_importance=base_mv.global_feature_importance,
            base_value=base_mv.base_value,
            artifact_path=base_mv.artifact_path,
            documentation=base_mv.documentation,
        )
        db.add(mv2)
        db.commit()
    finally:
        db.close()

    before_feed = client.get(f"/api/predictions?application_id={app_id}&limit=20", headers=analyst_headers)
    assert before_feed.status_code == 200
    before_items = [item for item in before_feed.json()["items"] if item["application_id"] == app_id]

    rescore_res = client.post("/api/predictions/rescore?model_version=v1.3.1-test", headers=admin_headers)
    assert rescore_res.status_code == 200
    assert rescore_res.json()["rescored_count"] >= 1

    feed = client.get(f"/api/predictions?application_id={app_id}&limit=20", headers=analyst_headers)
    assert feed.status_code == 200
    items = [item for item in feed.json()["items"] if item["application_id"] == app_id]
    assert len(items) == len(before_items) + 1

    old_rows = [i for i in items if i["id"] == orig_id]
    new_rows = [i for i in items if i["model_version"] == "v1.3.1-test"]
    assert len(old_rows) == 1 and len(new_rows) == 1

    old_row, new_row = old_rows[0], new_rows[0]
    assert old_row["model_version"] == orig_version
    assert old_row["predicted_at"] == orig_ts
    assert old_row["rescored_from_id"] is None

    assert new_row["model_version"] == "v1.3.1-test"
    assert new_row["rescored_from_id"] == orig_id
    assert new_row["rescore_label"] and new_row["rescore_label"].startswith("Re-scored with v1.3.1-test on ")

    # Verify zero orphaned credit_prediction references in audit_logs
    db = TestingSessionLocal()
    try:
        pred_ids = [r[0] for r in db.query(CreditPrediction.id).all()]
        valid_refs = {str(pid) for pid in pred_ids} | {f"SIM-{pid}" for pid in pred_ids} | {f"ASM-{pid}" for pid in pred_ids} | {"SIM-LIVE"}
        orphan_ids = [
            log.entity_id
            for log in db.query(AuditLog).filter(AuditLog.entity_type == "credit_prediction").all()
            if log.entity_id and str(log.entity_id) not in valid_refs
        ]
        assert orphan_ids == []
    finally:
        db.close()


def test_seed_twice_preserves_timestamps_and_write_once_trigger(tmp_path):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, event, text
    from sqlalchemy.exc import DBAPIError
    from sqlalchemy.orm import sessionmaker
    import pytest

    from app.database.session import get_db
    from app.ml.dataset_generator import SYNTHETIC_REFERENCE_TIMESTAMP
    from app.models import AuditLog, CreditPrediction, ModelVersion
    from main import app
    from scripts.train_and_seed import seed_database

    db_file = tmp_path / "seed_twice.db"

    def _new_engine_and_session():
        eng = create_engine(
            f"sqlite:///{db_file.as_posix()}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(eng, "connect")
        def _pragma(dbapi_conn, _):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return eng, sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def _query_525_via_api(session_factory):
        def _override():
            s = session_factory()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = _override
        try:
            with TestClient(app) as client:
                tok = client.post(
                    "/api/auth/login",
                    json={"username": "analyst", "password": "Analyst@1234"},
                ).json()["access_token"]
                resp = client.get(
                    "/api/predictions?search=APP-10525",
                    headers={"Authorization": f"Bearer {tok}"},
                )
                assert resp.status_code == 200
                return resp.json()["items"][0]
        finally:
            app.dependency_overrides.clear()

    iso_engine1, IsoSession1 = _new_engine_and_session()

    # First seed
    seed_database(
        reset=False,
        version="v1.3.0",
        dataset_version="synthetic_credit_inr_v1.3",
        db_session_factory=IsoSession1,
        db_engine=iso_engine1,
    )

    with IsoSession1() as db:
        first_preds = [
            (
                row.id,
                row.model_version.version,
                row.predicted_default_probability,
                row.created_at,
                row.predicted_at,
                row.rescore_label,
                row.model_version.training_date,
            )
            for row in db.query(CreditPrediction).join(ModelVersion).order_by(CreditPrediction.id.asc()).all()
        ]
        first_raw_bytes = [
            (
                r[0],
                str(r[1]).encode("utf-8"),
                r[2],
                str(r[3]).encode("utf-8"),
            )
            for r in db.execute(
                text(
                    "SELECT cp.id, mv.version, cp.predicted_default_probability, CAST(cp.created_at AS TEXT) "
                    "FROM credit_predictions cp JOIN model_versions mv ON cp.model_version_id = mv.id "
                    "ORDER BY cp.id ASC"
                )
            ).fetchall()
        ]
        assert len(first_preds) == 1250
        assert len(first_raw_bytes) == 1250
        # Chronological audit check: MODEL_VERSION_REGISTERED <= all predictions < SYNTHETIC_PORTFOLIO_SEEDED
        from app.services.audit_service import verify_audit_log_chain

        seed_audits = db.query(AuditLog).order_by(AuditLog.sequence_no.asc()).all()
        assert len(seed_audits) >= 2
        reg_log = [a for a in seed_audits if a.action == "MODEL_VERSION_REGISTERED"][0]
        batch_log = [a for a in seed_audits if a.action == "SYNTHETIC_PORTFOLIO_SEEDED"][0]
        reg_cmp = reg_log.timestamp.replace(tzinfo=None) if getattr(reg_log.timestamp, "tzinfo", None) else reg_log.timestamp
        batch_cmp = batch_log.timestamp.replace(tzinfo=None) if getattr(batch_log.timestamp, "tzinfo", None) else batch_log.timestamp
        min_pred_ts = min(
            c_at.replace(tzinfo=None) if getattr(c_at, "tzinfo", None) else c_at
            for _, _, _, c_at, _, _, _ in first_preds
        )
        max_pred_ts = max(
            c_at.replace(tzinfo=None) if getattr(c_at, "tzinfo", None) else c_at
            for _, _, _, c_at, _, _, _ in first_preds
        )
        assert reg_cmp <= min_pred_ts
        assert max_pred_ts < batch_cmp
        assert verify_audit_log_chain(db)["valid"] is True

        # Timestamps must be bounded relative to fixed reference date (not "now minus offset"),
        # and every seeded prediction timestamp must be strictly after the model registration date
        ref_naive = SYNTHETIC_REFERENCE_TIMESTAMP.replace(tzinfo=None)
        for _, ver, _, c_at, _, r_label, m_reg in first_preds:
            c_cmp = c_at.replace(tzinfo=None) if getattr(c_at, "tzinfo", None) else c_at
            m_cmp = m_reg.replace(tzinfo=None) if getattr(m_reg, "tzinfo", None) else m_reg
            assert m_cmp < c_cmp < ref_naive
            assert r_label == f"Re-scored with {ver} (synthetic)"

    first_525 = _query_525_via_api(IsoSession1)
    # Simulate full app & DB engine restart
    iso_engine1.dispose()

    iso_engine2, IsoSession2 = _new_engine_and_session()

    # Second seed after restart (must be idempotent: zero changes to prediction id, model_version, probability, or created_at)
    seed_database(
        reset=False,
        version="v1.3.0",
        dataset_version="synthetic_credit_inr_v1.3",
        db_session_factory=IsoSession2,
        db_engine=iso_engine2,
    )

    second_525 = _query_525_via_api(IsoSession2)
    assert second_525["id"] == first_525["id"]
    assert second_525["created_at"] == first_525["created_at"]
    assert second_525["predicted_at"] == first_525["predicted_at"]
    assert second_525["predicted_default_probability"] == first_525["predicted_default_probability"]

    with IsoSession2() as db:
        second_preds = [
            (
                row.id,
                row.model_version.version,
                row.predicted_default_probability,
                row.created_at,
                row.predicted_at,
                row.rescore_label,
                row.model_version.training_date,
            )
            for row in db.query(CreditPrediction).join(ModelVersion).order_by(CreditPrediction.id.asc()).all()
        ]
        second_raw_bytes = [
            (
                r[0],
                str(r[1]).encode("utf-8"),
                r[2],
                str(r[3]).encode("utf-8"),
            )
            for r in db.execute(
                text(
                    "SELECT cp.id, mv.version, cp.predicted_default_probability, CAST(cp.created_at AS TEXT) "
                    "FROM credit_predictions cp JOIN model_versions mv ON cp.model_version_id = mv.id "
                    "ORDER BY cp.id ASC"
                )
            ).fetchall()
        ]
        assert second_preds == first_preds
        assert second_raw_bytes == first_raw_bytes

        # Application-level write-once guard on created_at
        pred_sample = db.query(CreditPrediction).order_by(CreditPrediction.id.asc()).first()
        with pytest.raises(ValueError, match="write-once"):
            pred_sample.created_at = SYNTHETIC_REFERENCE_TIMESTAMP
        db.rollback()

        audit_sample = db.query(AuditLog).order_by(AuditLog.id.asc()).first()
        with pytest.raises(ValueError, match="write-once"):
            audit_sample.created_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
        db.rollback()

        # DB-level trigger test: raw SQL UPDATE on credit_predictions.created_at & audit_logs.created_at must abort
        with pytest.raises(DBAPIError, match="write-once"):
            db.execute(
                text("UPDATE credit_predictions SET created_at = '2020-01-01 00:00:00' WHERE id = :pid"),
                {"pid": first_preds[0][0]},
            )
        db.rollback()

        first_audit_id = db.query(AuditLog.id).order_by(AuditLog.id.asc()).first()[0]
        with pytest.raises(DBAPIError, match="write-once"):
            db.execute(
                text("UPDATE audit_logs SET created_at = '2020-01-01 00:00:00' WHERE id = :aid"),
                {"aid": first_audit_id},
            )
        db.rollback()

    iso_engine2.dispose()


def test_review_workflow_override_self_review_and_append_only(
    client, analyst_headers, admin_headers, TestingSessionLocal
):
    from app.models import AssessmentReview, AuditLog

    app_res = client.post(
        "/api/applications",
        json={
            "applicant_id": "APP-REV-500",
            "applicant_name": "Neha Kulkarni",
            "age": 34,
            "annual_income": 1200000,
            "employment_status": "Employed",
            "employment_duration": 6.0,
            "loan_amount": 500000,
            "loan_purpose": "Business",
            "existing_debt": 150000,
            "credit_history_length": 8.0,
            "previous_defaults": 0,
            "existing_loans_count": 1,
            "debt_to_income_ratio": 0.16,
            "credit_score": 730,
            "region": "West",
        },
        headers=analyst_headers,
    )
    assert app_res.status_code == 201
    app_id = app_res.json()["id"]

    pred_res = client.post("/api/predictions", json={"application_id": app_id}, headers=analyst_headers)
    assert pred_res.status_code == 200
    pred = pred_res.json()
    pred_id = pred["id"]

    # 1. Self-review blocked by default (403 clear error)
    self_res = client.put(
        f"/api/predictions/{pred_id}/review",
        json={"decision": "Agree", "review_comment": "Trying to review my own prediction"},
        headers=analyst_headers,
    )
    assert self_res.status_code == 403
    assert "self-review" in self_res.json()["detail"].lower()

    # 2. Override validation: requires final_risk_tier, reason_category, and comment >= 15 chars
    missing_tier = client.put(
        f"/api/predictions/{pred_id}/review",
        json={
            "decision": "Override",
            "reason_category": "Additional information",
            "review_comment": "Verified additional collateral statements on file.",
        },
        headers=admin_headers,
    )
    assert missing_tier.status_code == 422

    missing_reason = client.put(
        f"/api/predictions/{pred_id}/review",
        json={
            "decision": "Override",
            "final_risk_tier": "Medium",
            "review_comment": "Verified additional collateral statements on file.",
        },
        headers=admin_headers,
    )
    assert missing_reason.status_code == 422

    short_comment = client.put(
        f"/api/predictions/{pred_id}/review",
        json={
            "decision": "Override",
            "final_risk_tier": "Medium",
            "reason_category": "Additional information",
            "review_comment": "Too short",
        },
        headers=admin_headers,
    )
    assert short_comment.status_code == 422

    model_tier = pred["risk_category"]
    alt_tier_1 = "Medium" if model_tier != "Medium" else "High"
    alt_tier_2 = "High" if model_tier != "High" and alt_tier_1 != "High" else "Low"

    # Agree with final_risk_tier != model_tier must be rejected (422)
    agree_mismatch = client.put(
        f"/api/predictions/{pred_id}/review",
        json={
            "decision": "Agree",
            "final_risk_tier": alt_tier_1,
            "review_comment": "Trying to agree while passing a different risk tier.",
        },
        headers=admin_headers,
    )
    assert agree_mismatch.status_code == 422
    assert "match the model risk tier" in agree_mismatch.json()["detail"].lower()

    # Override with final_risk_tier == model_tier must be rejected (422)
    override_same_tier = client.put(
        f"/api/predictions/{pred_id}/review",
        json={
            "decision": "Override",
            "final_risk_tier": model_tier,
            "reason_category": "Additional information",
            "review_comment": "Attempting override without actually changing the risk tier.",
        },
        headers=admin_headers,
    )
    assert override_same_tier.status_code == 422
    assert "different from the model risk tier" in override_same_tier.json()["detail"].lower()

    # 3. Valid Override by independent reviewer succeeds & stores reviewer_id + reviewed_at separately
    override_res = client.put(
        f"/api/predictions/{pred_id}/review",
        json={
            "decision": "Override",
            "final_risk_tier": alt_tier_1,
            "reason_category": "Additional information",
            "review_comment": "Verified additional fixed deposit collateral held with bank.",
        },
        headers=admin_headers,
    )
    assert override_res.status_code == 200
    ov = override_res.json()
    assert ov["review_decision"] == "Override"
    assert ov["assessment_review_status"] == "Reviewed-Overridden"
    assert ov["final_risk_tier"] == alt_tier_1
    assert ov["override_reason_category"] == "Additional information"
    assert ov["reviewed_by_username"] == "testadmin"
    assert ov["run_by_username"] == "testanalyst"
    assert ov["reviewer_id"] is not None and ov["run_by_id"] is not None
    assert ov["reviewer_id"] != ov["run_by_id"]
    assert ov["reviewed_at"] is not None

    # 4. Updating a review appends a NEW AssessmentReview row and NEW AuditLog entry (with previous + updated values)
    update_res = client.put(
        f"/api/predictions/{pred_id}/review",
        json={
            "decision": "Override",
            "final_risk_tier": alt_tier_2,
            "reason_category": "Policy exception",
            "review_comment": "Escalated under commercial exposure policy cap after committee check.",
        },
        headers=admin_headers,
    )
    assert update_res.status_code == 200
    up = update_res.json()
    assert up["final_risk_tier"] == alt_tier_2
    assert up["override_reason_category"] == "Policy exception"

    db = TestingSessionLocal()
    try:
        revs = (
            db.query(AssessmentReview)
            .filter(AssessmentReview.prediction_id == pred_id)
            .order_by(AssessmentReview.id.asc())
            .all()
        )
        assert len(revs) == 2
        assert revs[0].final_risk_tier == alt_tier_1
        assert revs[0].override_reason_category == "Additional information"
        assert revs[1].final_risk_tier == alt_tier_2
        assert revs[1].override_reason_category == "Policy exception"

        logs = (
            db.query(AuditLog)
            .filter(AuditLog.action == "ASSESSMENT_REVIEWED", AuditLog.entity_id == str(pred_id))
            .order_by(AuditLog.id.asc())
            .all()
        )
        assert len(logs) == 2
        assert logs[0].previous_values["assessment_review_status"] == "Pending Human Review"
        assert logs[0].updated_values["final_risk_tier"] == alt_tier_1
        assert logs[0].updated_values["reason_category"] == "Additional information"
        assert logs[0].updated_values["reviewed_at_ist"].endswith("IST")
        assert logs[0].updated_values["is_update"] is False

        assert logs[1].previous_values["final_risk_tier"] == alt_tier_1
        assert logs[1].previous_values["reason_category"] == "Additional information"
        assert logs[1].updated_values["final_risk_tier"] == alt_tier_2
        assert logs[1].updated_values["reason_category"] == "Policy exception"
        assert logs[1].updated_values["is_update"] is True
        assert logs[1].updated_values["username"] == "testadmin"
    finally:
        db.close()

    # 5. Self-review configurability: disabling BLOCK_SELF_REVIEW permits self-review cleanly
    orig_flag = settings.BLOCK_SELF_REVIEW
    try:
        settings.BLOCK_SELF_REVIEW = False
        allowed_self = client.put(
            f"/api/predictions/{pred_id}/review",
            json={
                "decision": "Agree",
                "review_comment": "Analyst sign-off when self-review guard disabled.",
            },
            headers=analyst_headers,
        )
        assert allowed_self.status_code == 200
        assert allowed_self.json()["reviewed_by_username"] == "testanalyst"
    finally:
        settings.BLOCK_SELF_REVIEW = orig_flag


def test_audit_log_hash_chain_triggers_and_action_coverage(
    client, analyst_headers, admin_headers, TestingSessionLocal, tmp_path
):
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import DBAPIError
    from sqlalchemy.orm import sessionmaker
    import pytest

    from app.database.base import Base
    from app.models import AuditLog, User
    from app.services.audit_service import log_audit_event, verify_audit_log_chain

    # 1. Verify current chain is valid and sequence numbers are strictly continuous
    verify_res = client.get("/api/audit-logs/verify-chain", headers=admin_headers)
    assert verify_res.status_code == 200
    assert verify_res.json()["valid"] is True

    # Helper asserting exact single audit entry emitted for an action
    def _assert_single_log(expected_action: str, fn):
        db = TestingSessionLocal()
        try:
            last = db.query(AuditLog.sequence_no).order_by(AuditLog.sequence_no.desc()).first()
            prev_seq = last[0] if last else 0
        finally:
            db.close()

        result = fn()

        db = TestingSessionLocal()
        try:
            new_rows = (
                db.query(AuditLog)
                .filter(AuditLog.sequence_no > prev_seq)
                .order_by(AuditLog.sequence_no.asc())
                .all()
            )
            matching = [r for r in new_rows if r.action == expected_action]
            assert len(matching) == 1, f"Expected 1 '{expected_action}' log, got {[r.action for r in new_rows]}"
            assert len(new_rows) == 1, f"Expected single action log for '{expected_action}', got {[r.action for r in new_rows]}"
            return result, matching[0]
        finally:
            db.close()

    # 2. Failed login creates exactly 1 log entry
    def _failed_login():
        r = client.post("/api/auth/login", json={"username": "testanalyst", "password": "WrongPassword999!"})
        assert r.status_code == 401
        return r

    _, fail_log = _assert_single_log("USER_LOGIN_FAILED", _failed_login)
    assert fail_log.user_role == "analyst"

    # 3. Role / permission change creates exactly 1 log entry
    db = TestingSessionLocal()
    try:
        target_user_id = db.query(User.id).filter(User.username == "testanalyst").one()[0]
    finally:
        db.close()

    _, role_log = _assert_single_log(
        "USER_ROLE_UPDATED",
        lambda: client.put(f"/api/auth/users/{target_user_id}", json={"role": "admin"}, headers=admin_headers),
    )
    assert role_log.user_role == "admin"
    assert role_log.previous_values["role"] == "analyst"
    assert role_log.updated_values["role"] == "admin"
    # Restore role cleanly
    client.put(f"/api/auth/users/{target_user_id}", json={"role": "analyst"}, headers=admin_headers)

    # 4. What-If simulation always logs exactly 1 entry
    sim_payload = {
        "applicant_name": "Audit Sim Check",
        "age": 30,
        "annual_income": 400000,
        "employment_status": "Unemployed",
        "employment_duration": 8.0,
        "loan_amount": 1100000,
        "loan_purpose": "Business",
        "existing_debt": 500000,
        "credit_history_length": 4.0,
        "previous_defaults": 2,
        "existing_loans_count": 4,
        "credit_score": 480,
        "region": "North",
        "persist": False,
        "is_simulation": True,
    }
    _assert_single_log(
        "WHAT_IF_SIMULATION_EVALUATED",
        lambda: client.post("/api/predictions", json=sim_payload, headers=analyst_headers),
    )

    # 5. Application create (without auto-prediction) logs exactly 1 APPLICATION_CREATED entry
    create_res, _ = _assert_single_log(
        "APPLICATION_CREATED",
        lambda: client.post(
            "/api/applications?run_prediction=false",
            json={
                "applicant_id": "APP-AUD-900",
                "applicant_name": "Vikram Audit",
                "age": 31,
                "annual_income": 310000,
                "employment_status": "Unemployed",
                "employment_duration": 9.0,  # anomalous so alert is created on scoring
                "loan_amount": 1350000,
                "loan_purpose": "Business",
                "existing_debt": 700000,
                "credit_history_length": 3.0,
                "previous_defaults": 3,
                "existing_loans_count": 6,
                "debt_to_income_ratio": 2.01,
                "credit_score": 460,
                "region": "West",
            },
            headers=analyst_headers,
        ),
    )
    assert create_res.status_code == 201
    app_id = create_res.json()["id"]

    # 6. Assessment run logs exactly 1 RISK_PREDICTION_GENERATED entry
    pred_res, _ = _assert_single_log(
        "RISK_PREDICTION_GENERATED",
        lambda: client.post("/api/predictions", json={"application_id": app_id}, headers=analyst_headers),
    )
    assert pred_res.status_code == 200
    pred_id = pred_res.json()["id"]

    # 7. Application field edit logs exactly 1 APPLICATION_MODIFIED entry
    _assert_single_log(
        "APPLICATION_MODIFIED",
        lambda: client.put(f"/api/applications/{app_id}", json={"loan_amount": 1300000}, headers=analyst_headers),
    )

    # 8. Application review status transition logs exactly 1 APPLICATION_REVIEWED entry
    _assert_single_log(
        "APPLICATION_REVIEWED",
        lambda: client.put(
            f"/api/applications/{app_id}",
            json={"application_status": "Under Review", "decision_rationale": "Escalated for income check"},
            headers=analyst_headers,
        ),
    )

    # 9. Assessment review logs exactly 1 ASSESSMENT_REVIEWED entry with structured reason/category
    _, rev_log = _assert_single_log(
        "ASSESSMENT_REVIEWED",
        lambda: client.put(
            f"/api/predictions/{pred_id}/review",
            json={
                "decision": "Override",
                "final_risk_tier": "Medium",
                "reason_category": "Model limitation",
                "review_comment": "Verified guarantor income covers loan obligations cleanly.",
            },
            headers=admin_headers,
        ),
    )
    assert rev_log.updated_values["reason_category"] == "Model limitation"
    assert rev_log.updated_values["final_risk_tier"] == "Medium"

    # 10. Anomaly status change logs exactly 1 ANOMALY_STATUS_UPDATED entry
    anomalies = client.get("/api/anomalies", headers=analyst_headers).json()["items"]
    alert_id = [a["id"] for a in anomalies if a["application_id"] == app_id][0]
    _assert_single_log(
        "ANOMALY_STATUS_UPDATED",
        lambda: client.put(
            f"/api/anomalies/{alert_id}/status",
            json={"review_status": "Under Review", "reviewer_notes": "Investigating unemployment anomaly"},
            headers=analyst_headers,
        ),
    )

    # 11. Report exports log exactly 1 REPORT_GENERATED entry each
    _assert_single_log(
        "REPORT_GENERATED",
        lambda: client.get("/api/reports/export?format=csv", headers=analyst_headers),
    )
    _assert_single_log(
        "REPORT_GENERATED",
        lambda: client.get(f"/api/predictions/{pred_id}/export?format=pdf", headers=analyst_headers),
    )

    # 12. Application delete logs exactly 1 APPLICATION_DELETED entry without mutating audit_logs
    _assert_single_log(
        "APPLICATION_DELETED",
        lambda: client.delete(f"/api/applications/{app_id}", headers=admin_headers),
    )

    # 13. Filters work (`entity_type`, `date_from`, `date_to`, `search_id`) and chain stays valid
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    filtered = client.get(
        f"/api/audit-logs?entity_type=loan_application&search_id=APP-AUD-900&date_from={today_str}&date_to={today_str}",
        headers=admin_headers,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] >= 4
    assert all(item["user_role"] in ("analyst", "admin") for item in filtered.json()["items"])

    final_verify = client.get("/api/audit-logs/verify-chain", headers=admin_headers)
    assert final_verify.status_code == 200
    fv = final_verify.json()
    assert fv["valid"] is True
    assert fv["entries_checked"] >= 1
    assert fv["first_broken_sequence_no"] is None
    assert "verified" in fv["message"].lower()

    # 14. DB-level triggers prevent UPDATE and DELETE on audit_logs & verify-chain detects tampering in isolated DB
    from fastapi.testclient import TestClient
    from app.core.security import get_password_hash
    from app.database.session import get_db
    from main import app

    tamper_db = tmp_path / "tamper_test.db"
    t_engine = create_engine(f"sqlite:///{tamper_db.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=t_engine)
    TSession = sessionmaker(autocommit=False, autoflush=False, bind=t_engine)

    with TSession() as tdb:
        t_admin = User(
            username="tamperadmin",
            email="tamperadmin@creditguard.ai",
            full_name="Tamper Admin",
            hashed_password=get_password_hash("AdminPass123!"),
            role="admin",
            is_active=True,
        )
        tdb.add(t_admin)
        tdb.flush()
        log_audit_event(tdb, action="TEST_INIT", entity_type="system", entity_id="1", user=t_admin, details="Genesis entry")
        log_audit_event(tdb, action="TEST_NEXT", entity_type="system", entity_id="2", user=t_admin, details="Second entry")
        tdb.commit()
        untouched = verify_audit_log_chain(tdb)
        assert untouched["valid"] is True
        assert untouched["entries_checked"] == 2
        assert untouched["first_broken_sequence_no"] is None

        with pytest.raises(DBAPIError, match="UPDATE is prohibited"):
            tdb.execute(text("UPDATE audit_logs SET details = 'tampered' WHERE sequence_no = 1"))
        tdb.rollback()

        with pytest.raises(DBAPIError, match="DELETE is prohibited"):
            tdb.execute(text("DELETE FROM audit_logs WHERE sequence_no = 1"))
        tdb.rollback()

        # Simulate out-of-band DB corruption on sequence_no = 2 -> endpoint must return valid=False & first_broken_sequence_no=2
        tdb.execute(text("DROP TRIGGER trg_audit_logs_write_once"))
        tdb.execute(text("UPDATE audit_logs SET details = 'out-of-band-tamper' WHERE sequence_no = 2"))
        tdb.commit()

    def _override_tamper_db():
        s = TSession()
        try:
            yield s
        finally:
            s.close()

    prev_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_tamper_db
    try:
        with TestClient(app) as tclient:
            tok = tclient.post(
                "/api/auth/login",
                json={"username": "tamperadmin", "password": "AdminPass123!"},
            ).json()["access_token"]
            tamper_res = tclient.get(
                "/api/audit-logs/verify-chain",
                headers={"Authorization": f"Bearer {tok}"},
            )
            assert tamper_res.status_code == 200
            tdata = tamper_res.json()
            assert tdata["valid"] is False
            assert tdata["first_broken_sequence_no"] == 2
            assert tdata["entries_checked"] >= 2
            assert "sequence_no #2" in tdata["message"]
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)

    t_engine.dispose()

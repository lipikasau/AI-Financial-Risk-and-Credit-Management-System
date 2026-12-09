def test_analytics_governance_and_reports(client, analyst_headers, admin_headers):
    # Create an unscored application (run_prediction=false) to verify missing predictions are isolated
    unscored_res = client.post(
        "/api/applications?run_prediction=false",
        json={
            "applicant_id": "APP-UNSCORED-01",
            "applicant_name": "Unscored Applicant",
            "age": 32,
            "annual_income": 55000,
            "employment_status": "Contract",
            "employment_duration": 3.0,
            "loan_amount": 45000,
            "loan_purpose": "Business",
            "existing_debt": 9000,
            "credit_history_length": 6.0,
            "previous_defaults": 0,
            "existing_loans_count": 1,
            "debt_to_income_ratio": 0.30,
            "credit_score": 665,
            "region": "North",
        },
        headers=analyst_headers,
    )
    assert unscored_res.status_code == 201

    # Overview analytics
    ov = client.get("/api/analytics/overview", headers=analyst_headers)
    assert ov.status_code == 200
    ov_data = ov.json()
    assert "kpis" in ov_data
    assert ov_data["kpis"]["unscored_applications"] >= 1
    assert ov_data["kpis"]["total_loan_exposure"] >= 45000
    assert ov_data["kpis"]["average_loan_amount"] > 0
    assert "high_risk_loan_exposure" in ov_data["kpis"]
    assert "risk_distribution" in ov_data
    assert "regional_risk" in ov_data

    # Monthly trends must contain exactly 12 months with rejection_rate and high_risk_pct
    assert len(ov_data["monthly_trends"]) == 12
    for m in ov_data["monthly_trends"]:
        assert "rejection_rate" in m
        assert "high_risk_pct" in m

    # Overview employment risk must include counts and 100% stacked percentages
    for emp in ov_data["risk_by_employment"]:
        if emp["scored_total"] > 0:
            assert abs((emp["low_pct"] + emp["medium_pct"] + emp["high_pct"]) - 100.0) <= 0.1

    # Overview regional risk must include applications and total_exposure
    for reg in ov_data["regional_risk"]:
        assert "applications" in reg
        assert "total_exposure" in reg
        assert "Synthetic" in reg["region_label"]

    # Portfolio analytics
    pf = client.get("/api/analytics/portfolio", headers=analyst_headers)
    assert pf.status_code == 200
    pf_data = pf.json()
    assert "risk_matrix_heatmap" in pf_data
    assert len(pf_data["risk_matrix_heatmap"]) == 12
    assert pf_data["missing_predictions_count"] >= 1
    assert pf_data["missing_predictions_exposure"] >= 45000

    # Verify employment 100% stacked percentages and counts
    assert len(pf_data["employment_risk_analysis"]) >= 1
    for emp in pf_data["employment_risk_analysis"]:
        if emp["scored_total"] > 0:
            pct_sum = emp["low_pct"] + emp["medium_pct"] + emp["high_pct"]
            assert abs(pct_sum - 100.0) <= 0.1

    # Verify credit score bands
    assert len(pf_data["credit_score_distribution"]) == 6
    assert all("range_label" in b for b in pf_data["credit_score_distribution"])

    # Verify synthetic regional labeling
    assert len(pf_data["regional_comparison"]) >= 1
    assert all("Synthetic" in r["region_label"] for r in pf_data["regional_comparison"])

    # Verify portfolio filters work across all fields
    filtered_pf = client.get(
        "/api/analytics/portfolio?employment_status=Contract&risk_category=Unscored",
        headers=analyst_headers,
    )
    assert filtered_pf.status_code == 200
    f_data = filtered_pf.json()
    assert f_data["missing_predictions_count"] >= 1
    assert f_data["scored_applications"] == 0

    # Governance & Drift
    perf = client.get("/api/models/performance", headers=analyst_headers)
    assert perf.status_code == 200
    assert perf.json()["runtime_monitoring"]["live_accuracy_available"] is False

    drift = client.get("/api/models/drift", headers=analyst_headers)
    assert drift.status_code == 200
    assert "overall_drift_status" in drift.json()

    # Reports summary, PDF & CSV export
    rep_sum = client.get("/api/reports/summary", headers=analyst_headers)
    assert rep_sum.status_code == 200

    pdf_res = client.get("/api/reports/export?format=pdf", headers=analyst_headers)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content[:4] == b"%PDF"

    csv_res = client.get("/api/reports/export?format=csv", headers=analyst_headers)
    assert csv_res.status_code == 200
    assert "applicant_id,applicant_name" in csv_res.text

    # Audit log verified for REPORT_GENERATED
    audit_res = client.get("/api/audit-logs?action=REPORT_GENERATED", headers=admin_headers)
    assert audit_res.status_code == 200
    assert audit_res.json()["total"] >= 2

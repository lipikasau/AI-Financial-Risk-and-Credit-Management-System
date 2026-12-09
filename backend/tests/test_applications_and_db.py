def test_application_validation_errors(client, analyst_headers):
    bad_payload = {
        "applicant_name": "Invalid Score",
        "age": 16,  # < 18 invalid
        "annual_income": -100,  # negative invalid
        "employment_status": "Employed",
        "employment_duration": 2.0,
        "loan_amount": 10000,
        "loan_purpose": "Personal",
        "existing_debt": 1000,
        "credit_history_length": 2.0,
        "previous_defaults": 0,
        "existing_loans_count": 1,
        "debt_to_income_ratio": 0.2,
        "credit_score": 999,  # > 850 invalid
        "region": "Central",
    }
    res = client.post("/api/applications", json=bad_payload, headers=analyst_headers)
    assert res.status_code == 422


def test_application_crud_and_review_audit(client, analyst_headers, admin_headers):
    payload = {
        "applicant_id": "APP-TEST-001",
        "applicant_name": "Rohan Test",
        "age": 36,
        "annual_income": 92000,
        "employment_status": "Employed",
        "employment_duration": 7.5,
        "loan_amount": 22000,
        "loan_purpose": "Home Improvement",
        "existing_debt": 12000,
        "credit_history_length": 11.0,
        "previous_defaults": 0,
        "existing_loans_count": 2,
        "debt_to_income_ratio": 0.22,
        "credit_score": 745,
        "region": "West",
    }
    create_res = client.post("/api/applications", json=payload, headers=analyst_headers)
    assert create_res.status_code == 201
    created = create_res.json()
    app_id = created["id"]
    assert created["applicant_id"] == "APP-TEST-001"
    assert created["latest_risk_category"] in ("Low", "Medium", "High")
    assert 0.0 <= created["latest_default_probability"] <= 1.0

    # Search & list
    list_res = client.get("/api/applications?search=APP-TEST-001", headers=analyst_headers)
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1

    # Update & human review
    upd_res = client.put(
        f"/api/applications/{app_id}",
        json={
            "application_status": "Approved",
            "decision_rationale": "Strong credit score and verified income.",
            "override_model_risk": False,
        },
        headers=analyst_headers,
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["application_status"] == "Approved"

    # Detail check includes review history
    det_res = client.get(f"/api/applications/{app_id}", headers=analyst_headers)
    assert det_res.status_code == 200
    assert len(det_res.json()["reviews"]) == 1

    # Analyst cannot delete; Admin can delete
    assert client.delete(f"/api/applications/{app_id}", headers=analyst_headers).status_code == 403
    del_res = client.delete(f"/api/applications/{app_id}", headers=admin_headers)
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True

    # Audit log recorded deletion
    audit_res = client.get("/api/audit-logs?action=APPLICATION_DELETED", headers=admin_headers)
    assert audit_res.status_code == 200
    assert audit_res.json()["total"] >= 1

def test_health_endpoint(client):
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["app"] == "CreditGuard AI"


def test_unauthenticated_access_rejected(client):
    assert client.get("/api/applications").status_code == 401
    assert client.get("/api/audit-logs").status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_register_cannot_escalate_to_admin(client):
    res = client.post(
        "/api/auth/register",
        json={
            "username": "new_analyst_1",
            "email": "new_analyst_1@example.com",
            "full_name": "New Analyst",
            "password": "SecurePassword123!",
            "role": "admin",  # attempted escalation
        },
    )
    assert res.status_code == 201
    assert res.json()["role"] == "analyst"


def test_login_invalid_credentials(client):
    res = client.post(
        "/api/auth/login",
        json={"username": "testadmin", "password": "WrongPassword"},
    )
    assert res.status_code == 401


def test_role_based_access_control(client, admin_headers, analyst_headers):
    # Analyst can view applications and analytics
    assert client.get("/api/applications", headers=analyst_headers).status_code == 200
    assert client.get("/api/analytics/overview", headers=analyst_headers).status_code == 200

    models = client.get("/api/models", headers=analyst_headers).json()
    active_ver = models[0]["version"]

    # Analyst cannot access Admin-only endpoints
    assert client.get("/api/audit-logs", headers=analyst_headers).status_code == 403
    assert client.get("/api/auth/users", headers=analyst_headers).status_code == 403
    assert (
        client.post(f"/api/models/{active_ver}/activate", headers=analyst_headers).status_code == 403
    )

    # Admin can access Admin-only endpoints
    assert client.get("/api/audit-logs", headers=admin_headers).status_code == 200
    assert client.get("/api/auth/users", headers=admin_headers).status_code == 200
    assert client.post(f"/api/models/{active_ver}/activate", headers=admin_headers).status_code == 200

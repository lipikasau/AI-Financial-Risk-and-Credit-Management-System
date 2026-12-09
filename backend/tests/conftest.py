from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings
from app.core.security import get_password_hash
from app.database.base import Base
from app.database.session import get_db
from app.models import ModelVersion, User
from main import app


@pytest.fixture(scope="session")
def test_engine(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("db") / "test_creditguard.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _pragma(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def TestingSessionLocal(test_engine):
    return sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(scope="session", autouse=True)
def seed_test_db(TestingSessionLocal):
    db = TestingSessionLocal()
    try:
        admin = User(
            username="testadmin",
            email="testadmin@creditguard.ai",
            full_name="Test Admin",
            hashed_password=get_password_hash("AdminPass123!"),
            role="admin",
            is_active=True,
        )
        analyst = User(
            username="testanalyst",
            email="testanalyst@creditguard.ai",
            full_name="Test Analyst",
            hashed_password=get_password_hash("AnalystPass123!"),
            role="analyst",
            is_active=True,
        )
        db.add_all([admin, analyst])

        meta_files = sorted(settings.model_artifacts_path.glob("model_metadata_v*.json"))
        meta_path = meta_files[-1] if meta_files else (settings.model_artifacts_path / "model_metadata_v1.0.0.json")
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            mv = ModelVersion(
                version=meta["version"],
                algorithm=meta["algorithm"],
                dataset_version=meta["dataset_version"],
                training_date=datetime.fromisoformat(meta["training_date"]),
                is_active=True,
                health_status="Healthy",
                metrics=meta["metrics"],
                feature_baseline=meta["feature_baseline"],
                global_feature_importance=meta["global_feature_importance"],
                base_value=meta.get("base_value"),
                artifact_path=meta["artifact_path"],
                documentation=meta["documentation"],
            )
            db.add(mv)

        db.commit()
    finally:
        db.close()


@pytest.fixture()
def client(TestingSessionLocal):
    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def admin_headers(client):
    res = client.post(
        "/api/auth/login",
        json={"username": "testadmin", "password": "AdminPass123!"},
    )
    assert res.status_code == 200
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def analyst_headers(client):
    res = client.post(
        "/api/auth/login",
        json={"username": "testanalyst", "password": "AnalystPass123!"},
    )
    assert res.status_code == 200
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

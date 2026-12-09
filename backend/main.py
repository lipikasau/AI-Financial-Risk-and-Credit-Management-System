from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    analytics,
    anomalies,
    applications,
    audit,
    auth,
    models_governance,
    predictions,
    reports,
)
from app.core.config import settings

app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "AI-Powered Financial Risk & Credit Assessment System — "
        "Decision-support credit scoring, SHAP explainability, Isolation Forest anomaly detection, "
        "model governance, and internal controls."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api_prefix = settings.API_V1_PREFIX
app.include_router(auth.router, prefix=api_prefix)
app.include_router(applications.router, prefix=api_prefix)
app.include_router(predictions.router, prefix=api_prefix)
app.include_router(analytics.router, prefix=api_prefix)
app.include_router(anomalies.router, prefix=api_prefix)
app.include_router(models_governance.router, prefix=api_prefix)
app.include_router(audit.router, prefix=api_prefix)
app.include_router(reports.router, prefix=api_prefix)


@app.get("/health", tags=["Health"])
def health_check():
    """Service health endpoint."""
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "tagline": settings.APP_TAGLINE,
        "thresholds": {
            "low_max": settings.RISK_THRESHOLD_LOW_MAX,
            "medium_max": settings.RISK_THRESHOLD_MEDIUM_MAX,
        },
    }

const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api";

class ApiError extends Error {
  constructor(message, status, data) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

function getToken() {
  return localStorage.getItem("creditguard_token");
}

async function request(path, options = {}) {
  const token = getToken();
  const headers = {
    ...(options.body ? { "Content-Type": "application/json" } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  };

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new ApiError(
      "Cannot reach CreditGuard AI backend server on port 8000. Please start the FastAPI backend (uvicorn main:app --host 127.0.0.1 --port 8000).",
      0,
      null
    );
  }

  if (!response.ok) {
    let errData = null;
    try {
      errData = await response.json();
    } catch {
      if (response.status >= 500) {
        errData = {
          detail:
            "Backend server is not reachable on port 8000. Please start FastAPI (python -m uvicorn main:app --host 127.0.0.1 --port 8000).",
        };
      } else {
        errData = { detail: response.statusText };
      }
    }
    const detail =
      typeof errData?.detail === "string"
        ? errData.detail
        : Array.isArray(errData?.detail)
        ? errData.detail.map((e) => `${e.loc?.slice(-1)[0]}: ${e.msg}`).join("; ")
        : "An unexpected server error occurred.";

    if (response.status === 401 && path !== "/auth/login") {
      localStorage.removeItem("creditguard_token");
      localStorage.removeItem("creditguard_user");
    }
    throw new ApiError(detail, response.status, errData);
  }

  if (response.status === 204) return null;
  return response.json();
}

export async function downloadFile(path, filename) {
  const token = getToken();
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
  } catch {
    throw new ApiError(
      "Cannot reach CreditGuard AI backend server on port 8000.",
      0,
      null
    );
  }
  if (!response.ok) {
    throw new ApiError("Failed to export report.", response.status, null);
  }
  const blob = await response.blob();
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}

function buildQuery(params = {}) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "" && v !== "All") {
      qs.set(k, String(v));
    }
  });
  const s = qs.toString();
  return s ? `?${s}` : "";
}

export const api = {
  // Auth
  login: (payload) =>
    request("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  register: (payload) =>
    request("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  getMe: () => request("/auth/me"),
  listUsers: () => request("/auth/users"),
  createUser: (payload) =>
    request("/auth/users", { method: "POST", body: JSON.stringify(payload) }),
  updateUser: (id, payload) =>
    request(`/auth/users/${id}`, { method: "PUT", body: JSON.stringify(payload) }),

  // Applications
  listApplications: (params) => request(`/applications${buildQuery(params)}`),
  getApplication: (id) => request(`/applications/${id}`),
  createApplication: (payload, runPrediction = true) =>
    request(`/applications?run_prediction=${runPrediction}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateApplication: (id, payload) =>
    request(`/applications/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteApplication: (id) => request(`/applications/${id}`, { method: "DELETE" }),

  // Predictions & SHAP
  runPrediction: (payload) =>
    request("/predictions", { method: "POST", body: JSON.stringify(payload) }),
  reviewPrediction: (predictionId, payload) =>
    request(`/predictions/${predictionId}/review`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  listPredictions: (params) => request(`/predictions${buildQuery(params)}`),
  getPrediction: (id) => request(`/predictions/${id}`),
  exportPredictionPdf: (predictionId, filename) =>
    downloadFile(`/predictions/${predictionId}/export?format=pdf`, filename),
  exportSimulationPdf: async (payload, filename) => {
    const token = getToken();
    const response = await fetch(`${API_BASE}/predictions/export-pdf`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      throw new ApiError("Failed to export simulation PDF.", response.status, null);
    }
    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },

  // Analytics
  getOverviewAnalytics: (params) => request(`/analytics/overview${buildQuery(params)}`),
  getPortfolioAnalytics: (params) => request(`/analytics/portfolio${buildQuery(params)}`),

  // Anomalies
  listAnomalies: (params) => request(`/anomalies${buildQuery(params)}`),
  updateAnomalyStatus: (id, payload) =>
    request(`/anomalies/${id}/status`, { method: "PUT", body: JSON.stringify(payload) }),

  // Governance & Models
  listModels: () => request("/models"),
  activateModel: (version) => request(`/models/${version}/activate`, { method: "POST" }),
  getModelPerformance: () => request("/models/performance"),
  getModelDrift: () => request("/models/drift"),

  // Audit
  listAuditLogs: (params) => request(`/audit-logs${buildQuery(params)}`),
  verifyAuditChain: () => request("/audit-logs/verify-chain"),

  // Reports
  getReportSummary: () => request("/reports/summary"),
  exportReport: (format) =>
    downloadFile(
      `/reports/export?format=${format}`,
      `creditguard_report.${format}`
    ),
};

export { ApiError };

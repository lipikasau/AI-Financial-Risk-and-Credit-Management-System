import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./hooks/useAuth";
import { ToastProvider } from "./hooks/useToast";
import { DashboardLayout } from "./layouts/DashboardLayout";
import { LoadingSpinner } from "./components/Feedback";
import { LoginPage } from "./pages/LoginPage";
import { OverviewPage } from "./pages/OverviewPage";
import { LoanApplicationsPage } from "./pages/LoanApplicationsPage";
import { CreditRiskAssessmentPage } from "./pages/CreditRiskAssessmentPage";
import { RiskAnalyticsPage } from "./pages/RiskAnalyticsPage";
import { AnomalyDetectionPage } from "./pages/AnomalyDetectionPage";
import { ModelPerformancePage } from "./pages/ModelPerformancePage";
import { ExplainabilityPage } from "./pages/ExplainabilityPage";
import { AuditLogsPage } from "./pages/AuditLogsPage";
import { ReportsPage } from "./pages/ReportsPage";
import { SettingsPage } from "./pages/SettingsPage";

class AppErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }
  static getDerivedStateFromError(error) {
    return { error };
  }
  render() {
    if (this.state.error) {
      return (
        <div className="min-h-screen flex items-center justify-center bg-slate-50 p-6">
          <div className="max-w-md w-full bg-white rounded-2xl border border-rose-200 shadow-lg p-6 space-y-3">
            <h2 className="text-lg font-bold text-rose-800">Something went wrong</h2>
            <p className="text-xs text-slate-600 font-mono break-words">
              {this.state.error?.message || "Unexpected UI error."}
            </p>
            <button
              onClick={() => {
                this.setState({ error: null });
                window.location.reload();
              }}
              className="px-4 py-2 rounded-xl bg-navy-900 text-white text-xs font-semibold"
            >
              Reload Application
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

function ProtectedRoute({ children }) {
  const { isAuthenticated, loading } = useAuth();
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <LoadingSpinner label="Verifying session..." />
      </div>
    );
  }
  return isAuthenticated ? children : <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <AppErrorBoundary>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route
                path="/"
                element={
                  <ProtectedRoute>
                    <DashboardLayout />
                  </ProtectedRoute>
                }
              >
                <Route index element={<OverviewPage />} />
                <Route path="applications" element={<LoanApplicationsPage />} />
                <Route path="risk-assessment" element={<CreditRiskAssessmentPage />} />
                <Route path="analytics" element={<RiskAnalyticsPage />} />
                <Route path="anomalies" element={<AnomalyDetectionPage />} />
                <Route path="model-performance" element={<ModelPerformancePage />} />
                <Route path="explainability" element={<ExplainabilityPage />} />
                <Route path="audit-logs" element={<AuditLogsPage />} />
                <Route path="reports" element={<ReportsPage />} />
                <Route path="settings" element={<SettingsPage />} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </AppErrorBoundary>
  );
}

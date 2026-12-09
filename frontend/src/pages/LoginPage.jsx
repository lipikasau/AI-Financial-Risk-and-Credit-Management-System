import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Lock, ShieldCheck, User as UserIcon, ArrowRight } from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import { useToast } from "../hooks/useToast";

export function LoginPage() {
  const { login, register } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();

  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({
    username: "",
    password: "",
    email: "",
    full_name: "",
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      if (mode === "login") {
        const user = await login(form.username, form.password);
        addToast(`Welcome back, ${user.full_name}`, "success");
      } else {
        const user = await register({
          username: form.username,
          email: form.email,
          full_name: form.full_name,
          password: form.password,
        });
        addToast(`Account created for ${user.full_name}`, "success");
      }
      navigate("/");
    } catch (err) {
      setError(err.message || "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const quickLogin = async (u, p) => {
    setForm((prev) => ({ ...prev, username: u, password: p }));
    setError("");
    setSubmitting(true);
    try {
      const user = await login(u, p);
      addToast(`Signed in as ${user.full_name}`, "success");
      navigate("/");
    } catch (err) {
      setError(err.message || "Demo sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-navy-950 flex flex-col lg:flex-row">
      {/* Left Brand Panel */}
      <div className="lg:w-1/2 p-8 sm:p-12 lg:p-16 flex flex-col justify-between bg-gradient-to-br from-navy-950 via-navy-900 to-navy-800 text-white">
        <div className="flex items-center gap-3">
          <div className="h-11 w-11 rounded-xl bg-sky-500/20 border border-sky-400/30 flex items-center justify-center text-sky-400">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <div>
            <span className="text-xl font-bold tracking-tight">CreditGuard AI</span>
            <p className="text-xs text-slate-400">
              Intelligent Credit Risk Assessment & Monitoring
            </p>
          </div>
        </div>

        <div className="my-12 space-y-6 max-w-lg">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-sky-500/10 border border-sky-400/20 text-xs font-medium text-sky-300">
            Risk Consulting & AI Governance Platform
          </div>
          <h2 className="text-3xl sm:text-4xl font-bold leading-tight">
            Explainable Credit Risk, Anomaly Screening & Model Controls.
          </h2>
          <p className="text-slate-300 text-sm sm:text-base leading-relaxed">
            Built for credit risk analysts and governance teams to evaluate default
            probabilities with SHAP explanations, detect potential application anomalies,
            monitor data drift, and maintain immutable audit trails.
          </p>
          <div className="grid grid-cols-2 gap-4 pt-2">
            <div className="rounded-xl bg-white/5 border border-white/10 p-4">
              <p className="text-xs text-slate-400">Explainable ML</p>
              <p className="text-sm font-semibold mt-1">SHAP Feature Attributions</p>
            </div>
            <div className="rounded-xl bg-white/5 border border-white/10 p-4">
              <p className="text-xs text-slate-400">Internal Controls</p>
              <p className="text-sm font-semibold mt-1">RBAC & Full Audit Logs</p>
            </div>
          </div>
        </div>

        <p className="text-xs text-slate-400">
          Notice: All applicant records and analytics in this platform use 100% synthetic
          data for portfolio demonstration. Outputs are decision-support only.
        </p>
      </div>

      {/* Right Auth Form */}
      <div className="lg:w-1/2 flex items-center justify-center p-6 sm:p-12 bg-slate-50">
        <div className="w-full max-w-md bg-white rounded-2xl border border-slate-200 shadow-xl p-8">
          <div className="flex gap-2 p-1 bg-slate-100 rounded-xl mb-6">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError("");
              }}
              className={`flex-1 py-2 text-sm font-semibold rounded-lg transition ${
                mode === "login"
                  ? "bg-navy-900 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError("");
              }}
              className={`flex-1 py-2 text-sm font-semibold rounded-lg transition ${
                mode === "register"
                  ? "bg-navy-900 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Register Analyst
            </button>
          </div>

          <h3 className="text-xl font-bold text-slate-900">
            {mode === "login" ? "Access CreditGuard Console" : "Create Analyst Account"}
          </h3>
          <p className="text-xs text-slate-500 mt-1 mb-5">
            {mode === "login"
              ? "Authenticate with your Risk Admin or Credit Analyst credentials."
              : "Self-registered accounts receive standard Credit Analyst permissions."}
          </p>

          {error && (
            <div className="mb-4 rounded-xl bg-rose-50 border border-rose-200 px-4 py-3 text-xs font-medium text-rose-700">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "register" && (
              <>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Full Name
                  </label>
                  <input
                    type="text"
                    required
                    value={form.full_name}
                    onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                    placeholder="e.g., Rohan Kapoor"
                    className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-navy-800"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Work Email
                  </label>
                  <input
                    type="email"
                    required
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                    placeholder="rohan@creditguard.ai"
                    className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-navy-800"
                  />
                </div>
              </>
            )}

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Username
              </label>
              <div className="relative">
                <UserIcon className="h-4 w-4 text-slate-400 absolute left-3.5 top-3" />
                <input
                  type="text"
                  required
                  value={form.username}
                  onChange={(e) => setForm({ ...form, username: e.target.value })}
                  placeholder="admin or analyst"
                  className="w-full rounded-xl border border-slate-300 pl-10 pr-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-navy-800"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Password
              </label>
              <div className="relative">
                <Lock className="h-4 w-4 text-slate-400 absolute left-3.5 top-3" />
                <input
                  type="password"
                  required
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  placeholder="••••••••"
                  className="w-full rounded-xl border border-slate-300 pl-10 pr-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-navy-800"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full flex items-center justify-center gap-2 rounded-xl bg-navy-900 hover:bg-navy-800 text-white font-semibold text-sm py-2.5 transition disabled:opacity-60"
            >
              {submitting
                ? "Authenticating..."
                : mode === "login"
                ? "Sign In"
                : "Create Account"}
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>

          {mode === "login" && (
            <div className="mt-6 pt-5 border-t border-slate-200">
              <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">
                Quick Demo Access (Seeded Accounts)
              </p>
              <div className="grid grid-cols-2 gap-3">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => quickLogin("admin", "Admin@1234")}
                  className="px-3 py-2 rounded-xl border border-slate-200 hover:border-navy-800 hover:bg-slate-50 text-left transition"
                >
                  <p className="text-xs font-bold text-navy-900">Risk Admin</p>
                  <p className="text-[11px] text-slate-500">admin / Admin@1234</p>
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => quickLogin("analyst", "Analyst@1234")}
                  className="px-3 py-2 rounded-xl border border-slate-200 hover:border-navy-800 hover:bg-slate-50 text-left transition"
                >
                  <p className="text-xs font-bold text-navy-900">Credit Analyst</p>
                  <p className="text-[11px] text-slate-500">analyst / Analyst@1234</p>
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

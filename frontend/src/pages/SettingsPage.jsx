import React, { useCallback, useEffect, useState } from "react";
import { Shield, UserPlus } from "lucide-react";
import { api } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import { useToast } from "../hooks/useToast";
import { RiskBadge } from "../components/RiskBadge";

export function SettingsPage() {
  const { user, isAdmin } = useAuth();
  const { addToast } = useToast();
  const [users, setUsers] = useState([]);
  const [newUser, setNewUser] = useState({
    username: "",
    email: "",
    full_name: "",
    password: "",
    role: "analyst",
  });

  const loadUsers = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const res = await api.listUsers();
      setUsers(res);
    } catch {
      // handled gracefully
    }
  }, [isAdmin]);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  const handleCreateUser = async (e) => {
    e.preventDefault();
    try {
      await api.createUser(newUser);
      addToast(`Created user '${newUser.username}'`, "success");
      setNewUser({ username: "", email: "", full_name: "", password: "", role: "analyst" });
      loadUsers();
    } catch (err) {
      addToast(err.message || "Failed to create user", "error");
    }
  };

  const toggleRole = async (u) => {
    const nextRole = u.role === "admin" ? "analyst" : "admin";
    try {
      await api.updateUser(u.id, { role: nextRole });
      addToast(`Updated ${u.username} role to ${nextRole}`, "success");
      loadUsers();
    } catch (err) {
      addToast(err.message || "Update failed", "error");
    }
  };

  const toggleActive = async (u) => {
    try {
      await api.updateUser(u.id, { is_active: !u.is_active });
      addToast(`Updated active status for ${u.username}`, "success");
      loadUsers();
    } catch (err) {
      addToast(err.message || "Update failed", "error");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">Settings & Access Controls</h2>
        <p className="text-sm text-slate-500">
          Configurable decision-support thresholds, RBAC permissions matrix, and user administration.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
          <h3 className="text-sm font-bold text-slate-900">
            Configurable Risk & Drift Thresholds
          </h3>
          <p className="text-xs text-slate-500">
            Configured via environment variables. Illustrative decision-support boundaries only — not banking standards.
          </p>
          <div className="space-y-2 text-xs">
            <div className="flex justify-between p-2.5 rounded-lg bg-slate-50 border border-slate-100">
              <span>Low Risk Upper Bound (PD)</span>
              <strong className="font-mono">&lt; 30.0% (0.30)</strong>
            </div>
            <div className="flex justify-between p-2.5 rounded-lg bg-slate-50 border border-slate-100">
              <span>Medium Risk Range (PD)</span>
              <strong className="font-mono">30.0% – 64.9%</strong>
            </div>
            <div className="flex justify-between p-2.5 rounded-lg bg-slate-50 border border-slate-100">
              <span>High Risk Lower Bound (PD)</span>
              <strong className="font-mono">≥ 65.0% (0.65)</strong>
            </div>
            <div className="flex justify-between p-2.5 rounded-lg bg-slate-50 border border-slate-100">
              <span>Data Drift PSI Warning / Alert</span>
              <strong className="font-mono">0.10 / 0.25</strong>
            </div>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
          <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <Shield className="h-4 w-4 text-navy-900" />
            Active Session & Role Permissions
          </h3>
          <div className="p-3 rounded-xl bg-navy-900 text-white text-xs space-y-1">
            <p><strong>Signed In:</strong> {user?.full_name} ({user?.username})</p>
            <p><strong>Role:</strong> {user?.role?.toUpperCase()}</p>
            <p><strong>Email:</strong> {user?.email}</p>
          </div>
          <div className="text-xs text-slate-600 space-y-1">
            <p><strong>Admin:</strong> Manage users, view/delete applications, access audit logs, activate model versions, generate reports.</p>
            <p><strong>Analyst:</strong> View/add/review applications, generate ML predictions, triage anomaly alerts, view analytics, export reports.</p>
          </div>
        </div>
      </div>

      {isAdmin && (
        <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-5">
          <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
            <UserPlus className="h-4 w-4 text-navy-900" />
            User Administration (Admin Only)
          </h3>

          <form onSubmit={handleCreateUser} className="grid grid-cols-1 sm:grid-cols-5 gap-3">
            <input
              type="text"
              required
              placeholder="Username"
              value={newUser.username}
              onChange={(e) => setNewUser({ ...newUser, username: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
            <input
              type="text"
              required
              placeholder="Full Name"
              value={newUser.full_name}
              onChange={(e) => setNewUser({ ...newUser, full_name: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
            <input
              type="email"
              required
              placeholder="Email"
              value={newUser.email}
              onChange={(e) => setNewUser({ ...newUser, email: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
            <input
              type="password"
              required
              minLength={8}
              placeholder="Password (8+ chars)"
              value={newUser.password}
              onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
            <div className="flex gap-2">
              <select
                value={newUser.role}
                onChange={(e) => setNewUser({ ...newUser, role: e.target.value })}
                className="rounded-lg border border-slate-300 px-2 py-2 text-xs bg-white"
              >
                <option value="analyst">Analyst</option>
                <option value="admin">Admin</option>
              </select>
              <button
                type="submit"
                className="flex-1 rounded-lg bg-navy-900 text-white text-xs font-semibold px-3 py-2"
              >
                Add
              </button>
            </div>
          </form>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 uppercase text-slate-500">
                  <th className="px-3 py-2">Username</th>
                  <th className="px-3 py-2">Name</th>
                  <th className="px-3 py-2">Email</th>
                  <th className="px-3 py-2">Role</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2 text-right">Controls</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="px-3 py-2.5 font-mono font-semibold">{u.username}</td>
                    <td className="px-3 py-2.5">{u.full_name}</td>
                    <td className="px-3 py-2.5 text-slate-500">{u.email}</td>
                    <td className="px-3 py-2.5 uppercase font-semibold">{u.role}</td>
                    <td className="px-3 py-2.5">
                      <RiskBadge label={u.is_active ? "Healthy" : "Open"} />
                    </td>
                    <td className="px-3 py-2.5 text-right space-x-2">
                      <button
                        onClick={() => toggleRole(u)}
                        className="px-2.5 py-1 rounded border border-slate-200 hover:bg-slate-50 font-semibold"
                      >
                        Switch Role
                      </button>
                      <button
                        onClick={() => toggleActive(u)}
                        className="px-2.5 py-1 rounded border border-slate-200 hover:bg-slate-50 font-semibold"
                      >
                        {u.is_active ? "Deactivate" : "Activate"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

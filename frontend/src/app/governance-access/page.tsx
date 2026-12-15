"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  ShieldCheck,
  UserPlus,
  Users,
  History,
  AlertCircle,
  CheckCircle2,
  RefreshCw,
  KeyRound,
  Pencil,
  UserCheck,
  UserX,
  Eye,
  EyeOff,
  Search,
  X,
} from "lucide-react";
import { api, User } from "@/lib/api";
import { useApp } from "@/context/AppContext";
import { ChangePasswordModal } from "@/components/auth/ChangePasswordModal";

type RoleOption = "Administrator" | "SuperAdmin" | "SOC_Manager" | "SOC Analyst" | "Read-Only Viewer";

export default function GovernanceAccessPage() {
  const { user: currentUser, refreshUser } = useApp();

  const [users, setUsers] = useState<User[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [activeTab, setActiveTab] = useState<"users" | "audit">("users");
  const [isLoading, setIsLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");

  // Self-service password modal
  const [showMyPasswordModal, setShowMyPasswordModal] = useState(false);

  // New user form state
  const [newUsername, setNewUsername] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newFullName, setNewFullName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newConfirmPassword, setNewConfirmPassword] = useState("");
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [newRole, setNewRole] = useState<RoleOption>("SOC Analyst");
  const [newCustomer, setNewCustomer] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [formSuccess, setFormSuccess] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);

  // Table action feedback
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [togglingUserId, setTogglingUserId] = useState<string | null>(null);

  // Admin Reset Password Modal
  const [resetTargetUser, setResetTargetUser] = useState<User | null>(null);
  const [resetPasswordVal, setResetPasswordVal] = useState("");
  const [resetConfirmVal, setResetConfirmVal] = useState("");
  const [showResetPassword, setShowResetPassword] = useState(false);
  const [resetError, setResetError] = useState<string | null>(null);
  const [isResetting, setIsResetting] = useState(false);

  // Edit User Modal
  const [editTargetUser, setEditTargetUser] = useState<User | null>(null);
  const [editEmail, setEditEmail] = useState("");
  const [editFullName, setEditFullName] = useState("");
  const [editRole, setEditRole] = useState<RoleOption>("SOC Analyst");
  const [editCustomer, setEditCustomer] = useState("");
  const [editIsActive, setEditIsActive] = useState(true);
  const [editError, setEditError] = useState<string | null>(null);
  const [isSavingEdit, setIsSavingEdit] = useState(false);

  const isAdmin = currentUser?.role === "Administrator";

  const loadData = async () => {
    if (currentUser?.role !== "Administrator") {
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    try {
      const [uList, logsRes] = await Promise.all([
        api.getUsers().catch(() => []),
        api.getAuditLogs({ page: 1, page_size: 50 }).catch(() => ({ items: [] })),
      ]);
      setUsers(uList);
      setAuditLogs(logsRes.items || []);
    } catch (err) {
      console.error(err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [currentUser?.role]);

  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (resetTargetUser && !isResetting) setResetTargetUser(null);
      if (editTargetUser && !isSavingEdit) setEditTargetUser(null);
    };
    window.addEventListener("keydown", handleEsc);
    return () => window.removeEventListener("keydown", handleEsc);
  }, [resetTargetUser, isResetting, editTargetUser, isSavingEdit]);

  const filteredUsers = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return users;
    return users.filter(
      (u) =>
        u.username.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q) ||
        (u.full_name || "").toLowerCase().includes(q) ||
        u.role.toLowerCase().includes(q) ||
        (u.customer || "").toLowerCase().includes(q)
    );
  }, [users, searchQuery]);

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setFormSuccess(null);

    if (newPassword.length < 8) {
      setFormError("Password must be at least 8 characters.");
      return;
    }
    if (newConfirmPassword && newPassword !== newConfirmPassword) {
      setFormError("Passwords do not match.");
      return;
    }

    setIsCreating(true);
    try {
      await api.createUser({
        username: newUsername.trim(),
        email: newEmail.trim(),
        full_name: newFullName.trim(),
        password: newPassword,
        role: newRole,
        customer: newCustomer.trim() || null,
      });
      setFormSuccess(`User '${newUsername.trim()}' created successfully.`);
      setNewUsername("");
      setNewEmail("");
      setNewFullName("");
      setNewPassword("");
      setNewConfirmPassword("");
      setNewCustomer("");
      loadData();
    } catch (err: any) {
      setFormError(err.message || "Failed to create user");
    } finally {
      setIsCreating(false);
    }
  };

  const openResetPasswordModal = (u: User) => {
    setResetTargetUser(u);
    setResetPasswordVal("");
    setResetConfirmVal("");
    setShowResetPassword(false);
    setResetError(null);
  };

  const handleResetPasswordSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resetTargetUser) return;
    setResetError(null);

    if (resetPasswordVal.length < 8) {
      setResetError("Password must be at least 8 characters long.");
      return;
    }
    if (resetPasswordVal !== resetConfirmVal) {
      setResetError("Passwords do not match.");
      return;
    }

    setIsResetting(true);
    try {
      await api.updateUser(resetTargetUser.id, { password: resetPasswordVal });
      setActionError(null);
      setActionSuccess(`Password updated for '${resetTargetUser.username}'.`);
      setResetTargetUser(null);
      loadData();
    } catch (err: any) {
      setResetError(err.message || "Failed to update password");
    } finally {
      setIsResetting(false);
    }
  };

  const openEditModal = (u: User) => {
    setEditTargetUser(u);
    setEditEmail(u.email);
    setEditFullName(u.full_name || "");
    setEditRole(u.role);
    setEditCustomer(u.customer || "");
    setEditIsActive(u.is_active);
    setEditError(null);
  };

  const handleEditUserSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editTargetUser) return;
    setEditError(null);
    setIsSavingEdit(true);

    try {
      await api.updateUser(editTargetUser.id, {
        email: editEmail.trim(),
        full_name: editFullName.trim(),
        role: editRole,
        customer: editCustomer.trim() || null,
        is_active: editIsActive,
      });
      setActionError(null);
      setActionSuccess(`Account '${editTargetUser.username}' updated successfully.`);
      const editedSelf = editTargetUser.id === currentUser?.id;
      setEditTargetUser(null);
      await loadData();
      if (editedSelf) {
        await refreshUser();
      }
    } catch (err: any) {
      setEditError(err.message || "Failed to update account");
    } finally {
      setIsSavingEdit(false);
    }
  };

  const handleToggleActive = async (u: User) => {
    setActionError(null);
    setActionSuccess(null);
    setTogglingUserId(u.id);
    try {
      const nextActive = !u.is_active;
      await api.updateUser(u.id, { is_active: nextActive });
      setActionSuccess(
        `Account '${u.username}' ${nextActive ? "activated" : "deactivated"}.`
      );
      loadData();
    } catch (err: any) {
      setActionError(err.message || "Failed to change account status");
    } finally {
      setTogglingUserId(null);
    }
  };

  const formatEpoch = (isoStr: string) => {
    return new Date(isoStr).toLocaleString();
  };

  return (
    <div className="space-y-2.5 w-full">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-lg sm:text-xl font-bold tracking-tight text-slate-100 flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-cyan-400" />
            Governance &amp; Access
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            User provisioning, password &amp; account management, role-based access control (RBAC), and immutable security audit controls
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {currentUser && (
            <button
              type="button"
              onClick={() => setShowMyPasswordModal(true)}
              data-testid="governance-change-my-password-btn"
              className="inline-flex items-center gap-1.5 rounded-md border border-cyan-800/80 bg-cyan-950/50 px-3 py-1.5 text-xs font-medium text-cyan-300 hover:bg-cyan-900/60 transition-colors"
            >
              <KeyRound className="h-3.5 w-3.5" />
              Change My Password
            </button>
          )}
          <a
            href="/verdict-intelligence?tab=pilot"
            className="inline-flex items-center gap-1.5 rounded-md border border-indigo-800 bg-indigo-950/60 px-3 py-1.5 text-xs font-medium text-indigo-300 hover:bg-indigo-900/60"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            Open SOC Pilot Governance &amp; Audit
          </a>
        </div>
      </div>

      {/* Role Enforcement Matrix Summary */}
      <div className="rounded-lg border border-slate-800 bg-slate-950/80 p-3 text-[11px] text-slate-300 flex flex-wrap gap-4">
        <span><strong className="text-rose-300">Administrator:</strong> Manage users, reset passwords, activate/pause/disable/rollback SOC Pilot, perform independent supervisor verification.</span>
        <span><strong className="text-amber-300">SOC_Manager:</strong> Independent GT-3 conflict adjudication, review reopening, and analyst governance.</span>
        <span><strong className="text-cyan-300">SOC Analyst:</strong> Inspect investigations, submit analyst verdicts &amp; feedback, run controlled pilot batches.</span>
        <span><strong className="text-slate-400">Read-Only Viewer:</strong> Read-only access across dashboards and pilot metrics; all mutations blocked.</span>
      </div>

      {/* Non-admin RBAC notice */}
      {currentUser && !isAdmin && (
        <div className="rounded-xl border border-amber-800/70 bg-amber-950/30 p-3.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-xs">
          <div className="flex items-start gap-2.5 text-amber-200">
            <AlertCircle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">Administrator Privileges Required for Account Provisioning</p>
              <p className="text-[11px] text-amber-300/80 mt-0.5">
                Signed in as <span className="font-mono">{currentUser.username}</span> ({currentUser.role}). You can still update your own password at any time.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setShowMyPasswordModal(true)}
            className="shrink-0 inline-flex items-center gap-1.5 rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500"
          >
            <KeyRound className="h-3.5 w-3.5" />
            Change My Password
          </button>
        </div>
      )}

      {/* Tabs */}
      {isAdmin && (
        <div className="flex border-b border-slate-800 space-x-1 text-xs font-medium">
          <button
            onClick={() => setActiveTab("users")}
            className={`px-3 py-1.5 border-b-2 transition-colors flex items-center gap-1.5 text-xs ${
              activeTab === "users"
                ? "border-cyan-500 text-cyan-300 font-semibold"
                : "border-transparent text-slate-400 hover:text-slate-200"
            }`}
          >
            <Users className="h-3.5 w-3.5" />
            User Management ({users.length})
          </button>
          <button
            onClick={() => setActiveTab("audit")}
            className={`px-3 py-1.5 border-b-2 transition-colors flex items-center gap-1.5 text-xs ${
              activeTab === "audit"
                ? "border-cyan-500 text-cyan-300 font-semibold"
                : "border-transparent text-slate-400 hover:text-slate-200"
            }`}
          >
            <History className="h-3.5 w-3.5" />
            Security Audit Trail ({auditLogs.length})
          </button>
        </div>
      )}

      {/* Tab 1: Users */}
      {isAdmin && activeTab === "users" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-3.5">
          {/* User List */}
          <div className="lg:col-span-2 rounded-xl border border-slate-800 bg-slate-950 p-3 sm:p-3.5 space-y-2.5">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Provisioned Accounts
              </h2>
              <div className="flex items-center gap-2">
                <div className="relative">
                  <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-3 w-3 text-slate-500" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Filter users..."
                    className="w-44 rounded border border-slate-800 bg-slate-900 pl-6 pr-2 py-1 text-[11px] text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                  />
                </div>
                <button
                  type="button"
                  onClick={loadData}
                  className="flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200 px-1.5 py-1 rounded border border-slate-800 hover:border-slate-700"
                  title="Refresh users"
                >
                  <RefreshCw className={`h-3 w-3 ${isLoading ? "animate-spin" : ""}`} />
                </button>
              </div>
            </div>

            {actionError && (
              <div className="flex items-start justify-between gap-2 rounded border border-rose-800 bg-rose-950/40 p-2 text-rose-300 text-[11px]">
                <div className="flex items-start gap-1.5">
                  <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                  <span>{actionError}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setActionError(null)}
                  className="text-rose-400 hover:text-rose-200"
                  aria-label="Dismiss error"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            {actionSuccess && (
              <div className="flex items-start justify-between gap-2 rounded border border-emerald-800 bg-emerald-950/40 p-2 text-emerald-300 text-[11px]">
                <div className="flex items-start gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                  <span>{actionSuccess}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setActionSuccess(null)}
                  className="text-emerald-400 hover:text-emerald-200"
                  aria-label="Dismiss notice"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 font-mono text-slate-500 text-[10px] uppercase">
                    <th className="pb-1.5 pr-2">Username</th>
                    <th className="pb-1.5 pr-2">Role</th>
                    <th className="pb-1.5 pr-2">Email</th>
                    <th className="pb-1.5 pr-2">Status</th>
                    <th className="pb-1.5 pr-2 text-right">Created</th>
                    <th className="pb-1.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 font-mono">
                  {filteredUsers.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="py-6 text-center text-slate-500 font-sans text-xs">
                        {users.length === 0 ? "No provisioned accounts found." : "No accounts match your filter."}
                      </td>
                    </tr>
                  ) : (
                    filteredUsers.map((u) => {
                      const isSelf = currentUser?.id === u.id;
                      return (
                        <tr key={u.id} className="hover:bg-slate-900/40">
                          <td className="py-1.5 pr-2 font-bold text-slate-200 text-xs">
                            <div className="flex items-center gap-1.5">
                              <span>{u.username}</span>
                              {isSelf && (
                                <span className="rounded bg-cyan-950 border border-cyan-800/80 px-1 py-0 text-[9px] font-normal text-cyan-300">
                                  You
                                </span>
                              )}
                            </div>
                            {u.full_name && (
                              <span className="block text-[10px] text-slate-400 font-normal">
                                {u.full_name}
                              </span>
                            )}
                          </td>
                          <td className="py-1.5 pr-2">
                            <span
                              className={`px-1.5 py-0.2 rounded text-[9px] font-bold border whitespace-nowrap ${
                                u.role === "Administrator"
                                  ? "bg-rose-950 text-rose-300 border-rose-800"
                                  : u.role === "SOC Analyst"
                                  ? "bg-cyan-950 text-cyan-300 border-cyan-800"
                                  : "bg-slate-900 text-slate-400 border-slate-800"
                              }`}
                            >
                              {u.role}
                            </span>
                          </td>
                          <td className="py-1.5 pr-2 text-slate-400 text-[11px]">
                            <div>{u.email}</div>
                            {u.customer && (
                              <span className="text-[9px] text-indigo-300/90">
                                Tenant: {u.customer}
                              </span>
                            )}
                          </td>
                          <td className="py-1.5 pr-2">
                            <span
                              className={`px-1.5 py-0.2 rounded text-[9px] font-semibold border whitespace-nowrap ${
                                u.is_active
                                  ? "bg-emerald-950/70 text-emerald-300 border-emerald-800/80"
                                  : "bg-slate-900 text-rose-300 border-rose-900/70"
                              }`}
                            >
                              {u.is_active ? "Active" : "Deactivated"}
                            </span>
                          </td>
                          <td className="py-1.5 pr-2 text-right text-slate-500 text-[10px] whitespace-nowrap">
                            {formatEpoch(u.created_at)}
                          </td>
                          <td className="py-1.5 text-right whitespace-nowrap">
                            <div className="inline-flex items-center justify-end gap-1">
                              <button
                                type="button"
                                onClick={() => openResetPasswordModal(u)}
                                data-testid={`user-reset-password-${u.username}`}
                                className="inline-flex items-center gap-1 rounded border border-slate-700/80 bg-slate-900/90 px-1.5 py-1 text-[10px] font-sans font-medium text-cyan-300 hover:border-cyan-600/80 hover:bg-cyan-950/50 transition-colors"
                                title={`Change password for ${u.username}`}
                                aria-label={`Change password for ${u.username}`}
                              >
                                <KeyRound className="h-3 w-3" />
                                <span className="hidden xl:inline">Password</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => openEditModal(u)}
                                data-testid={`user-edit-${u.username}`}
                                className="inline-flex items-center gap-1 rounded border border-slate-700/80 bg-slate-900/90 px-1.5 py-1 text-[10px] font-sans font-medium text-slate-200 hover:border-slate-500 hover:bg-slate-800 transition-colors"
                                title={`Edit account details for ${u.username}`}
                                aria-label={`Edit account details for ${u.username}`}
                              >
                                <Pencil className="h-3 w-3" />
                                <span className="hidden xl:inline">Edit</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => handleToggleActive(u)}
                                disabled={isSelf || togglingUserId === u.id}
                                data-testid={`user-toggle-active-${u.username}`}
                                className={`inline-flex items-center gap-1 rounded border px-1.5 py-1 text-[10px] font-sans font-medium transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${
                                  u.is_active
                                    ? "border-rose-900/70 bg-rose-950/30 text-rose-300 hover:bg-rose-950/70"
                                    : "border-emerald-800/80 bg-emerald-950/30 text-emerald-300 hover:bg-emerald-950/70"
                                }`}
                                title={
                                  isSelf
                                    ? "You cannot deactivate your own account"
                                    : u.is_active
                                    ? `Deactivate ${u.username}`
                                    : `Activate ${u.username}`
                                }
                                aria-label={
                                  u.is_active
                                    ? `Deactivate ${u.username}`
                                    : `Activate ${u.username}`
                                }
                              >
                                {u.is_active ? (
                                  <UserX className="h-3 w-3" />
                                ) : (
                                  <UserCheck className="h-3 w-3" />
                                )}
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Create User Form */}
          <div className="rounded-xl border border-slate-800 bg-slate-950 p-3 sm:p-3.5 space-y-2.5 text-xs">
            <h2 className="font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5 text-xs">
              <UserPlus className="h-3.5 w-3.5 text-cyan-400" />
              Create New User
            </h2>

            {formError && (
              <div className="rounded border border-rose-800 bg-rose-950/40 p-2 text-rose-300 text-[10px]">
                {formError}
              </div>
            )}

            {formSuccess && (
              <div className="rounded border border-emerald-800 bg-emerald-950/40 p-2 text-emerald-300 text-[10px]">
                {formSuccess}
              </div>
            )}

            <form onSubmit={handleCreateUser} className="space-y-2 font-sans">
              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">Username</label>
                <input
                  type="text"
                  required
                  minLength={3}
                  maxLength={64}
                  value={newUsername}
                  onChange={(e) => setNewUsername(e.target.value)}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                  placeholder="e.g. analyst_smith"
                />
              </div>

              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">Full Name</label>
                <input
                  type="text"
                  value={newFullName}
                  onChange={(e) => setNewFullName(e.target.value)}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                  placeholder="e.g. Jane Smith"
                />
              </div>

              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">Email</label>
                <input
                  type="email"
                  required
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                  placeholder="e.g. jane@soc.internal"
                />
              </div>

              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">Password</label>
                <div className="relative">
                  <input
                    type={showNewPassword ? "text" : "password"}
                    required
                    minLength={8}
                    maxLength={128}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1 pr-8 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                    placeholder="Minimum 8 characters"
                  />
                  <button
                    type="button"
                    onClick={() => setShowNewPassword(!showNewPassword)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
                    aria-label={showNewPassword ? "Hide password" : "Show password"}
                  >
                    {showNewPassword ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                  </button>
                </div>
              </div>

              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">Confirm Password</label>
                <input
                  type={showNewPassword ? "text" : "password"}
                  required
                  minLength={8}
                  maxLength={128}
                  value={newConfirmPassword}
                  onChange={(e) => setNewConfirmPassword(e.target.value)}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                  placeholder="Re-enter password"
                />
              </div>

              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">Role</label>
                <select
                  value={newRole}
                  onChange={(e) => setNewRole(e.target.value as RoleOption)}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                >
                  <option value="SOC Analyst">SOC Analyst</option>
                  <option value="SOC_Manager">SOC_Manager</option>
                  <option value="Administrator">Administrator</option>
                  <option value="Read-Only Viewer">Read-Only Viewer</option>
                </select>
              </div>

              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">
                  Customer / Tenant <span className="text-slate-500">(Optional)</span>
                </label>
                <input
                  type="text"
                  maxLength={128}
                  value={newCustomer}
                  onChange={(e) => setNewCustomer(e.target.value)}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                  placeholder="Leave blank for global access"
                />
              </div>

              <button
                type="submit"
                disabled={isCreating}
                className="w-full rounded bg-cyan-600 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50 mt-1"
              >
                {isCreating ? "Provisioning..." : "Create Account"}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Tab 2: Audit Trail */}
      {isAdmin && activeTab === "audit" && (
        <div className="rounded-xl border border-slate-800 bg-slate-950 p-3 sm:p-3.5 space-y-2.5">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
              Security Audit Event Log
            </h2>
            <button
              onClick={loadData}
              className="flex items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200"
            >
              <RefreshCw className={`h-3 w-3 ${isLoading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] text-slate-500 uppercase">
                  <th className="pb-1.5">Action</th>
                  <th className="pb-1.5">User</th>
                  <th className="pb-1.5">Resource</th>
                  <th className="pb-1.5">Target ID</th>
                  <th className="pb-1.5">Details</th>
                  <th className="pb-1.5 text-right">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 text-[11px]">
                {auditLogs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-slate-500 font-sans text-xs">
                      No audit events recorded yet.
                    </td>
                  </tr>
                ) : (
                  auditLogs.map((log) => (
                    <tr key={log.id} className="hover:bg-slate-900/40">
                      <td className="py-1.5 font-bold text-slate-200 text-xs">{log.action}</td>
                      <td className="py-1.5 text-cyan-400">{log.username || "system"}</td>
                      <td className="py-1.5 text-slate-400">{log.resource_type}</td>
                      <td className="py-1.5 text-slate-300 truncate max-w-[140px]">{log.resource_id}</td>
                      <td className="py-1.5 text-slate-400 truncate max-w-[200px]" title={JSON.stringify(log.details)}>
                        {JSON.stringify(log.details)}
                      </td>
                      <td className="py-1.5 text-right text-slate-500 text-[10px]">
                        {formatEpoch(log.created_at)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Self-service Change My Password Modal */}
      <ChangePasswordModal
        isOpen={showMyPasswordModal}
        onClose={() => {
          setShowMyPasswordModal(false);
          loadData();
        }}
        username={currentUser?.username}
      />

      {/* Admin Reset User Password Modal */}
      {resetTargetUser && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 backdrop-blur-sm p-4"
          onClick={() => {
            if (!isResetting) setResetTargetUser(null);
          }}
          role="dialog"
          aria-modal="true"
          aria-labelledby="reset-user-password-title"
        >
          <div
            className="w-full max-w-md rounded-xl border border-slate-800 bg-slate-950 p-4 sm:p-5 shadow-2xl space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-2 border-b border-slate-800/80 pb-2.5">
              <div>
                <h2
                  id="reset-user-password-title"
                  className="text-sm font-bold text-slate-100 flex items-center gap-2"
                >
                  <KeyRound className="h-4 w-4 text-cyan-400" />
                  Reset Account Password
                </h2>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  Target account:{" "}
                  <span className="font-mono text-cyan-300">{resetTargetUser.username}</span>{" "}
                  ({resetTargetUser.role})
                </p>
              </div>
              <button
                type="button"
                onClick={() => setResetTargetUser(null)}
                disabled={isResetting}
                className="rounded p-1 text-slate-400 hover:bg-slate-900 hover:text-slate-200 disabled:opacity-50"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {resetError && (
              <div className="flex items-start gap-2 rounded border border-rose-800 bg-rose-950/40 p-2.5 text-[11px] text-rose-300">
                <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                <span>{resetError}</span>
              </div>
            )}

            <form onSubmit={handleResetPasswordSubmit} className="space-y-2.5 text-xs">
              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">
                  New Password
                </label>
                <div className="relative">
                  <input
                    type={showResetPassword ? "text" : "password"}
                    required
                    minLength={8}
                    maxLength={128}
                    value={resetPasswordVal}
                    onChange={(e) => setResetPasswordVal(e.target.value)}
                    className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1.5 pr-8 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                    placeholder="Minimum 8 characters"
                    autoComplete="new-password"
                  />
                  <button
                    type="button"
                    onClick={() => setShowResetPassword(!showResetPassword)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
                    aria-label={showResetPassword ? "Hide password" : "Show password"}
                  >
                    {showResetPassword ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                  </button>
                </div>
              </div>

              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">
                  Confirm New Password
                </label>
                <input
                  type={showResetPassword ? "text" : "password"}
                  required
                  minLength={8}
                  maxLength={128}
                  value={resetConfirmVal}
                  onChange={(e) => setResetConfirmVal(e.target.value)}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                  placeholder="Re-enter new password"
                  autoComplete="new-password"
                />
              </div>

              <p className="text-[10px] text-slate-400">
                This immediately replaces the user&apos;s password and records a{" "}
                <span className="font-mono text-slate-300">USER_UPDATE</span> event in the Security Audit Trail.
              </p>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-800/80">
                <button
                  type="button"
                  onClick={() => setResetTargetUser(null)}
                  disabled={isResetting}
                  className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800 disabled:opacity-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isResetting}
                  className="rounded bg-cyan-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
                >
                  {isResetting ? "Updating..." : "Update Password"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Admin Edit Account Modal */}
      {editTargetUser && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 backdrop-blur-sm p-4"
          onClick={() => {
            if (!isSavingEdit) setEditTargetUser(null);
          }}
          role="dialog"
          aria-modal="true"
          aria-labelledby="edit-user-modal-title"
        >
          <div
            className="w-full max-w-md rounded-xl border border-slate-800 bg-slate-950 p-4 sm:p-5 shadow-2xl space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-2 border-b border-slate-800/80 pb-2.5">
              <div>
                <h2
                  id="edit-user-modal-title"
                  className="text-sm font-bold text-slate-100 flex items-center gap-2"
                >
                  <Pencil className="h-4 w-4 text-cyan-400" />
                  Edit Account Details
                </h2>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  Username: <span className="font-mono text-cyan-300">{editTargetUser.username}</span>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditTargetUser(null)}
                disabled={isSavingEdit}
                className="rounded p-1 text-slate-400 hover:bg-slate-900 hover:text-slate-200 disabled:opacity-50"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {editError && (
              <div className="flex items-start gap-2 rounded border border-rose-800 bg-rose-950/40 p-2.5 text-[11px] text-rose-300">
                <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                <span>{editError}</span>
              </div>
            )}

            <form onSubmit={handleEditUserSubmit} className="space-y-2.5 text-xs">
              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">Full Name</label>
                <input
                  type="text"
                  value={editFullName}
                  onChange={(e) => setEditFullName(e.target.value)}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                  placeholder="e.g. Jane Smith"
                />
              </div>

              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">Email</label>
                <input
                  type="email"
                  required
                  value={editEmail}
                  onChange={(e) => setEditEmail(e.target.value)}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">Role</label>
                <select
                  value={editRole}
                  onChange={(e) => setEditRole(e.target.value as RoleOption)}
                  disabled={editTargetUser.id === currentUser?.id}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none disabled:opacity-60"
                >
                  <option value="SOC Analyst">SOC Analyst</option>
                  <option value="SOC_Manager">SOC_Manager</option>
                  <option value="Administrator">Administrator</option>
                  <option value="Read-Only Viewer">Read-Only Viewer</option>
                </select>
                {editTargetUser.id === currentUser?.id && (
                  <p className="text-[10px] text-slate-500 mt-0.5">
                    You cannot change your own Administrator role.
                  </p>
                )}
              </div>

              <div>
                <label className="block text-[10px] font-medium text-slate-400 mb-0.5">
                  Customer / Tenant <span className="text-slate-500">(Optional)</span>
                </label>
                <input
                  type="text"
                  maxLength={128}
                  value={editCustomer}
                  onChange={(e) => setEditCustomer(e.target.value)}
                  className="w-full rounded border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                  placeholder="Leave blank for global access"
                />
              </div>

              <div className="flex items-center justify-between rounded border border-slate-800 bg-slate-900/60 px-3 py-2">
                <div>
                  <div className="text-xs font-medium text-slate-200">Account Active</div>
                  <div className="text-[10px] text-slate-400">
                    Deactivated accounts cannot sign in.
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={editIsActive}
                  onChange={(e) => setEditIsActive(e.target.checked)}
                  disabled={editTargetUser.id === currentUser?.id}
                  className="h-4 w-4 accent-cyan-500 disabled:opacity-50"
                  aria-label="Account Active"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-800/80">
                <button
                  type="button"
                  onClick={() => setEditTargetUser(null)}
                  disabled={isSavingEdit}
                  className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800 disabled:opacity-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSavingEdit}
                  className="rounded bg-cyan-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
                >
                  {isSavingEdit ? "Saving..." : "Save Changes"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

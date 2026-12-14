"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  ExternalLink,
  RefreshCw,
} from "lucide-react";
import { ais32Api } from "@/lib/api";

interface ManualActionCenterPanelProps {
  isAdmin: boolean;
  userCustomer?: string | null;
  onNavigateTarget?: (navigationPath: string, action: Record<string, unknown>) => boolean | void;
}

const CATEGORIES = [
  "ALL",
  "RULE_CONTRACT_CERTIFICATION",
  "ORGANIZATIONAL_AUTHORIZATION",
  "FORTISIEM_DEPENDENCY_GAP",
  "UNSUPPORTED_RULE_SEMANTICS",
  "GROUND_TRUTH_CONFLICT",
  "MISSING_AUTHORITATIVE_EVIDENCE",
  "DEPLOYMENT_APPROVAL",
];

export function ManualActionCenterPanel({
  isAdmin,
  userCustomer,
  onNavigateTarget,
}: ManualActionCenterPanelProps) {
  const [actions, setActions] = useState<Array<Record<string, any>>>([]);
  const [summary, setSummary] = useState<Record<string, any> | null>(null);
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [priorityFilter, setPriorityFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("OPEN");
  const [loading, setLoading] = useState(false);
  const [reconciling, setReconciling] = useState(false);
  const [notesByAction, setNotesByAction] = useState<Record<string, string>>({});
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const loadActions = useCallback(async () => {
    setLoading(true);
    try {
      const res = await ais32Api.listManualActions({
        category: categoryFilter,
        priority: priorityFilter,
        status: statusFilter,
        customer: !isAdmin && userCustomer && userCustomer !== "DEFAULT" ? userCustomer : undefined,
      });
      setActions(res.items || []);
      setSummary(res.summary || null);
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Failed to load manual actions" });
    } finally {
      setLoading(false);
    }
  }, [categoryFilter, priorityFilter, statusFilter, isAdmin, userCustomer]);

  useEffect(() => {
    loadActions();
  }, [loadActions]);

  const handleReconcile = async () => {
    setReconciling(true);
    setFeedback(null);
    try {
      const res = await ais32Api.reconcileManualActions();
      setFeedback({
        type: "ok",
        text: `Reconciled Manual Action Center: ${res.opened ?? 0} opened, ${res.updated ?? 0} updated, ${res.auto_resolved ?? 0} auto-resolved.`,
      });
      await loadActions();
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Reconciliation failed" });
    } finally {
      setReconciling(false);
    }
  };

  const handleResolve = async (actionId: string, resolutionStatus: "RESOLVED" | "DISMISSED") => {
    const notes = (notesByAction[actionId] || "").trim();
    if (notes.length < 3) {
      setFeedback({ type: "err", text: "Provide supporting evidence or resolution notes (>= 3 chars) before resolving." });
      return;
    }
    setFeedback(null);
    try {
      await ais32Api.resolveManualAction(actionId, {
        resolution_status: resolutionStatus,
        notes,
      });
      setFeedback({ type: "ok", text: `Action ${actionId} marked ${resolutionStatus}.` });
      await loadActions();
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Action update failed" });
    }
  };

  return (
    <div className="p-4 rounded-xl border border-slate-800 bg-slate-950/80 space-y-3" data-testid="manual-action-center-panel">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
        <div className="flex items-center gap-2">
          <ClipboardList className="w-4 h-4 text-amber-400" />
          <span className="text-sm font-bold text-slate-100">
            Centralized Manual Action Center
          </span>
          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-950/70 border border-amber-800 text-amber-300">
            {summary?.open ?? 0} Open • {summary?.auto_resolved ?? 0} Auto-Resolved • {summary?.resolved ?? 0} Resolved
          </span>
        </div>
        <div className="flex items-center gap-2">
          {isAdmin && (
            <button
              type="button"
              onClick={handleReconcile}
              disabled={reconciling}
              className="px-2.5 py-1 rounded bg-cyan-700 hover:bg-cyan-600 disabled:opacity-50 text-white text-xs font-semibold inline-flex items-center gap-1"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${reconciling ? "animate-spin" : ""}`} />
              Reconcile &amp; Auto-Resolve
            </button>
          )}
          <button
            type="button"
            onClick={loadActions}
            className="p-1.5 rounded border border-slate-800 bg-slate-900 hover:bg-slate-800 text-slate-300"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {feedback && (
        <div
          className={`p-2 rounded text-xs border ${
            feedback.type === "ok"
              ? "bg-emerald-950/40 border-emerald-800 text-emerald-300"
              : "bg-rose-950/40 border-rose-800 text-rose-300"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <select
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
        >
          {CATEGORIES.map((c) => <option key={c} value={c}>{c === "ALL" ? "All Categories" : c}</option>)}
        </select>
        <select
          value={priorityFilter}
          onChange={(e) => setPriorityFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
        >
          <option value="ALL">All Priorities</option>
          {["P0", "P1", "P2", "P3"].map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
        >
          <option value="OPEN">Open Actions</option>
          <option value="AUTO_RESOLVED">Auto-Resolved</option>
          <option value="RESOLVED">Human Resolved</option>
          <option value="ALL">All Statuses</option>
        </select>
      </div>

      {actions.length === 0 ? (
        <div className="p-6 rounded-lg border border-slate-800 bg-slate-900/40 text-center text-xs text-slate-400">
          {loading ? "Loading consolidated manual actions..." : "No manual actions match the selected filters."}
        </div>
      ) : (
        <div className="space-y-2.5">
          {actions.map((a) => (
            <div key={a.action_id} className="p-3 rounded-lg border border-slate-800 bg-slate-900/60 space-y-2 text-xs">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-cyan-300">
                      {a.action_id}
                    </span>
                    <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-amber-950 border border-amber-800 text-amber-300">
                      {a.priority}
                    </span>
                    <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-indigo-950 border border-indigo-800 text-indigo-300">
                      Tenant: {a.tenant}
                    </span>
                    <span className="font-mono text-[10px] text-slate-400">{a.category}</span>
                    <span
                      className={`font-mono text-[10px] px-1.5 py-0.5 rounded ${
                        a.status === "OPEN"
                          ? "bg-rose-950 text-rose-300"
                          : "bg-emerald-950 text-emerald-300"
                      }`}
                    >
                      {a.status}
                    </span>
                  </div>
                  <h4 className="font-bold text-slate-100 mt-1">{a.title}</h4>
                </div>
                <Link
                  href={a.navigation_path || "/agent-intelligence-studio"}
                  prefetch={false}
                  onClick={(e) => {
                    const targetPath = a.navigation_path || "/agent-intelligence-studio";
                    if (
                      onNavigateTarget &&
                      !e.metaKey &&
                      !e.ctrlKey &&
                      !e.shiftKey &&
                      !e.altKey &&
                      e.button === 0
                    ) {
                      const handled = onNavigateTarget(targetPath, a);
                      if (handled) {
                        e.preventDefault();
                      }
                    }
                  }}
                  className="px-2.5 py-1 rounded border border-cyan-800 bg-cyan-950/60 hover:bg-cyan-900 text-cyan-200 text-[11px] font-semibold inline-flex items-center gap-1 shrink-0"
                >
                  Open Target View <ExternalLink className="w-3 h-3" />
                </Link>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px] text-slate-300">
                <div className="min-w-0 break-words [overflow-wrap:anywhere]">
                  <span className="text-slate-500">Blocking Reason:</span> {a.blocking_reason}
                </div>
                <div className="min-w-0 break-words [overflow-wrap:anywhere]">
                  <span className="text-slate-500">Required Evidence:</span> {a.required_evidence}
                </div>
                <div className="min-w-0 break-words [overflow-wrap:anywhere]">
                  <span className="text-slate-500">Recommended Resolution:</span> {a.recommended_resolution}
                </div>
                <div className="min-w-0 break-words [overflow-wrap:anywhere] font-mono text-[10px] text-slate-400">
                  Role: {a.responsible_role} • Coverage Impact: {a.incident_coverage_impact} incident(s) • Rules: {(a.affected_rules || []).slice(0, 4).join(", ") || "N/A"}
                </div>
              </div>

              {isAdmin && a.status === "OPEN" && (
                <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-slate-800/70">
                  <input
                    type="text"
                    value={notesByAction[a.action_id] || ""}
                    onChange={(e) => setNotesByAction((prev) => ({ ...prev, [a.action_id]: e.target.value }))}
                    placeholder="Supporting evidence / ticket ref / resolution notes..."
                    className="flex-1 min-w-[220px] px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200 text-[11px]"
                  />
                  <button
                    type="button"
                    onClick={() => handleResolve(a.action_id, "RESOLVED")}
                    className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-white text-[11px] font-semibold inline-flex items-center gap-1"
                  >
                    <CheckCircle2 className="w-3 h-3" /> Mark Resolved
                  </button>
                  <button
                    type="button"
                    onClick={() => handleResolve(a.action_id, "DISMISSED")}
                    className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] inline-flex items-center gap-1"
                  >
                    <AlertTriangle className="w-3 h-3" /> Dismiss
                  </button>
                </div>
              )}

              {(a.audit_history || []).length > 0 && (
                <details className="text-[10px] text-slate-400">
                  <summary className="cursor-pointer hover:text-slate-200">
                    Audit History ({a.audit_history.length} event(s))
                  </summary>
                  <ul className="mt-1 space-y-0.5 pl-3 list-disc font-mono">
                    {a.audit_history.map((h: any, idx: number) => (
                      <li key={idx}>
                        {h.timestamp} • {h.actor} • {h.event} {h.notes ? `— ${h.notes}` : ""}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

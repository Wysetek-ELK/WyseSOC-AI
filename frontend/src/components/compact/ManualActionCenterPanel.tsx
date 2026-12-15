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

interface HistoricalGapItem {
  action_id: string;
  customer: string;
  priority: string;
  context_type: string;
  observed_entities_count?: number;
  observed_entities?: string[];
  affected_rules?: string[];
  affected_incidents_count?: number;
  resolution_notes?: string;
  evidence_source?: string;
  classification: string;
  disposition?: string;
  rationale: string;
  reopen_candidate?: boolean;
}

interface HistoricalGapGroup {
  customer: string;
  disposition: string;
  classification: string;
  context_type: string;
  evidence_source: string;
  rationale: string;
  count: number;
  incidents_impact?: number;
  action_ids: string[];
  reopen_candidate_ids?: string[];
}

interface HistoricalGapResponse {
  total_inspected?: number;
  disposition_counts?: Record<string, number>;
  classification_counts?: Record<string, number>;
  tenant_groups?: HistoricalGapGroup[];
  items?: HistoricalGapItem[];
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
  const [bucketFilter, setBucketFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("OPEN");
  const [loading, setLoading] = useState(false);
  const [reconciling, setReconciling] = useState(false);
  const [notesByAction, setNotesByAction] = useState<Record<string, string>>({});
  const [showHistoricalReconciliation, setShowHistoricalReconciliation] = useState(false);
  const [historicalData, setHistoricalData] = useState<HistoricalGapResponse | null>(null);
  const [historicalLoading, setHistoricalLoading] = useState(false);
  const [selectedGapIds, setSelectedGapIds] = useState<string[]>([]);
  const [reopenReason, setReopenReason] = useState("");
  const [reopening, setReopening] = useState(false);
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

  const loadHistoricalGaps = useCallback(async () => {
    if (!isAdmin) return;
    setHistoricalLoading(true);
    try {
      const res = await ais32Api.getHistoricalOrgGaps();
      setHistoricalData(res);
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : "Failed to load historical authorization gaps";
      setFeedback({ type: "err", text: msg });
    } finally {
      setHistoricalLoading(false);
    }
  }, [isAdmin]);

  useEffect(() => {
    if (!isAdmin || (!showHistoricalReconciliation && statusFilter !== "AUTO_RESOLVED")) {
      return;
    }
    let cancelled = false;
    void ais32Api
      .getHistoricalOrgGaps()
      .then((res) => {
        if (!cancelled) setHistoricalData(res as HistoricalGapResponse);
      })
      .catch((e: unknown) => {
        if (!cancelled) {
          const msg = e instanceof Error ? e.message : "Failed to load historical authorization gaps";
          setFeedback({ type: "err", text: msg });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [isAdmin, showHistoricalReconciliation, statusFilter]);

  const toggleGapSelection = (actionId: string) => {
    setSelectedGapIds((prev) =>
      prev.includes(actionId) ? prev.filter((id) => id !== actionId) : [...prev, actionId]
    );
  };

  const handleSelectGroup = (ids: string[]) => {
    setSelectedGapIds((prev) => Array.from(new Set([...prev, ...ids])));
  };

  const handleReopenSelected = async () => {
    if (!isAdmin) return;
    const reason = reopenReason.trim();
    if (selectedGapIds.length === 0) {
      setFeedback({ type: "err", text: "Select at least one historical gap record before reopening." });
      return;
    }
    if (reason.length < 5) {
      setFeedback({ type: "err", text: "Enter mandatory Administrator review notes (>= 5 characters) before reopening." });
      return;
    }
    setReopening(true);
    setFeedback(null);
    try {
      const res = await ais32Api.reopenHistoricalOrgGaps({
        action_ids: selectedGapIds,
        approval_reason: reason,
      });
      setFeedback({
        type: "ok",
        text: `Administrator approved selective reopen: ${res.reopened_count ?? selectedGapIds.length} gap(s) restored to OPEN with HMAC audit history.`,
      });
      setSelectedGapIds([]);
      setReopenReason("");
      await Promise.all([loadHistoricalGaps(), loadActions()]);
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : "Failed to reopen selected historical gaps";
      setFeedback({ type: "err", text: msg });
    } finally {
      setReopening(false);
    }
  };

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
              onClick={() => setShowHistoricalReconciliation((v) => !v)}
              className="px-2.5 py-1 rounded border border-amber-700/80 bg-amber-950/50 hover:bg-amber-900/60 text-amber-200 text-xs font-semibold inline-flex items-center gap-1"
            >
              Historical Gap Reconciliation
            </button>
          )}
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

      {/* 5-Bucket Operational Workflow Summary */}
      {summary?.by_workflow_bucket && (
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-[10px] font-mono">
          {[
            { key: "READY_FOR_HUMAN_APPROVAL", label: "Ready for Human Approval", cls: "border-emerald-800/60 bg-emerald-950/25 text-emerald-300" },
            { key: "REQUIRES_ADDITIONAL_EVIDENCE", label: "Requires Additional Evidence", cls: "border-amber-800/60 bg-amber-950/25 text-amber-300" },
            { key: "REQUIRES_EXTERNAL_FORTISIEM_ACCESS", label: "Requires FortiSIEM Access", cls: "border-cyan-800/60 bg-cyan-950/25 text-cyan-300" },
            { key: "BLOCKED_BY_DEPENDENCIES", label: "Blocked by Dependencies", cls: "border-rose-800/60 bg-rose-950/25 text-rose-300" },
            { key: "AUTOMATICALLY_RESOLVED", label: "Automatically Resolved", cls: "border-slate-700 bg-slate-900/60 text-slate-300" },
          ].map((b) => {
            const info = summary.by_workflow_bucket[b.key] || { count: 0, incident_impact: 0 };
            const active = bucketFilter === b.key;
            return (
              <button
                key={b.key}
                type="button"
                onClick={() => {
                  if (b.key === "AUTOMATICALLY_RESOLVED") {
                    setStatusFilter("AUTO_RESOLVED");
                    setBucketFilter("ALL");
                  } else {
                    setStatusFilter("OPEN");
                    setBucketFilter(active ? "ALL" : b.key);
                  }
                }}
                className={`p-2 rounded border text-left transition-colors ${b.cls} ${active ? "ring-1 ring-white/60" : ""}`}
              >
                <span className="block text-[9px] text-slate-400 truncate">{b.label}</span>
                <strong className="text-sm">{info.count ?? 0}</strong>
                <span className="block text-[9px] text-slate-400">{info.incident_impact ?? 0} inc impact</span>
              </button>
            );
          })}
        </div>
      )}

      {/* Filters */}
      {isAdmin && (showHistoricalReconciliation || statusFilter === "AUTO_RESOLVED") && (
        <div
          className="p-3 rounded-lg border border-amber-800/70 bg-slate-900/90 space-y-2.5 text-xs"
          data-testid="historical-org-gap-reconciliation"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
            <div>
              <h3 className="text-xs font-bold text-amber-300 uppercase tracking-wide">
                Administrator Historical Authorization Gap Reconciliation
              </h3>
              <p className="text-[11px] text-slate-400">
                Read-only classification of historically AUTO_RESOLVED organizational gaps. Review evidence tenant-by-tenant before approving selective reopen.
              </p>
            </div>
            <button
              type="button"
              onClick={loadHistoricalGaps}
              disabled={historicalLoading}
              className="px-2 py-1 rounded border border-slate-700 bg-slate-950 hover:bg-slate-800 text-slate-200 text-[11px] inline-flex items-center gap-1"
            >
              <RefreshCw className={`w-3 h-3 ${historicalLoading ? "animate-spin" : ""}`} />
              Refresh Classification
            </button>
          </div>

          {historicalData ? (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-[10px] font-mono">
                <div className="p-2 rounded border border-slate-800 bg-slate-950/70">
                  <span className="text-slate-400 block">Total Inspected</span>
                  <strong className="text-sm text-slate-100">{historicalData.total_inspected ?? 0}</strong>
                </div>
                <div className="p-2 rounded border border-emerald-800/60 bg-emerald-950/20">
                  <span className="text-emerald-400 block">VALID_RESOLUTION</span>
                  <strong className="text-sm text-emerald-200">{historicalData.disposition_counts?.VALID_RESOLUTION ?? 0}</strong>
                </div>
                <div className="p-2 rounded border border-rose-800/60 bg-rose-950/20">
                  <span className="text-rose-400 block">REOPEN_REQUIRED</span>
                  <strong className="text-sm text-rose-200">{historicalData.disposition_counts?.REOPEN_REQUIRED ?? 0}</strong>
                </div>
                <div className="p-2 rounded border border-amber-800/60 bg-amber-950/20">
                  <span className="text-amber-400 block">INSUFFICIENT_EVIDENCE</span>
                  <strong className="text-sm text-amber-200">{historicalData.disposition_counts?.INSUFFICIENT_EVIDENCE ?? 0}</strong>
                </div>
                <div className="p-2 rounded border border-slate-700 bg-slate-950/50">
                  <span className="text-slate-400 block">DUPLICATE_OR_OBSOLETE</span>
                  <strong className="text-sm text-slate-200">{historicalData.disposition_counts?.DUPLICATE_OR_OBSOLETE ?? 0}</strong>
                </div>
              </div>

              {(historicalData.tenant_groups || []).length === 0 ? (
                <div className="p-3 rounded border border-slate-800 bg-slate-950/60 text-slate-400 text-[11px]">
                  No AUTO_RESOLVED organizational authorization gaps found.
                </div>
              ) : (
                <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
                  {(historicalData.tenant_groups || []).map((grp: HistoricalGapGroup, gIdx: number) => {
                    const groupItems = (historicalData.items || []).filter((it: HistoricalGapItem) =>
                      (grp.action_ids || []).includes(it.action_id)
                    );
                    return (
                      <div key={`${grp.customer}-${grp.disposition}-${gIdx}`} className="p-2.5 rounded border border-slate-800 bg-slate-950/75 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
                            <span className="px-1.5 py-0.5 rounded bg-indigo-950 border border-indigo-800 text-indigo-200">
                              Tenant: {grp.customer}
                            </span>
                            <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-cyan-300">
                              {grp.context_type}
                            </span>
                            <span className="px-1.5 py-0.5 rounded bg-amber-950 border border-amber-800 text-amber-200">
                              {grp.disposition} ({grp.count})
                            </span>
                            <span className="text-slate-400">
                              Evidence: {grp.evidence_source} • {grp.incidents_impact ?? 0} inc impact
                            </span>
                          </div>
                          {grp.disposition !== "VALID_RESOLUTION" && (grp.action_ids || []).length > 0 && (
                            <button
                              type="button"
                              onClick={() => handleSelectGroup(grp.action_ids || [])}
                              className="px-2 py-0.5 rounded border border-rose-800 bg-rose-950/50 hover:bg-rose-900/60 text-rose-200 text-[10px] font-semibold"
                            >
                              Select Group ({grp.count})
                            </button>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-300">{grp.rationale}</div>
                        <div className="space-y-1 pl-2 border-l border-slate-800">
                          {groupItems.map((it: HistoricalGapItem) => (
                            <label
                              key={it.action_id}
                              className="flex items-start gap-2 text-[11px] text-slate-300 cursor-pointer hover:bg-slate-900/70 p-1 rounded"
                            >
                              <input
                                type="checkbox"
                                checked={selectedGapIds.includes(it.action_id)}
                                onChange={() => toggleGapSelection(it.action_id)}
                                className="mt-0.5"
                              />
                              <div className="min-w-0 flex-1 break-words [overflow-wrap:anywhere]">
                                <span className="font-mono text-cyan-300 mr-1.5">{it.action_id}</span>
                                <span className="font-mono text-[10px] text-slate-400 mr-1.5">[{it.priority}]</span>
                                <span className="text-slate-300">
                                  Entities ({it.observed_entities_count ?? 0}): {(it.observed_entities || []).slice(0, 5).join(", ") || "None"} • Rules: {(it.affected_rules || []).slice(0, 3).join(", ") || "None"}
                                </span>
                                {it.resolution_notes && (
                                  <span className="block text-[10px] text-slate-400 font-mono">Notes: {it.resolution_notes}</span>
                                )}
                              </div>
                            </label>
                          ))}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-800">
                <input
                  type="text"
                  value={reopenReason}
                  onChange={(e) => setReopenReason(e.target.value)}
                  placeholder="Mandatory Administrator review notes (>= 5 chars) approving selective reopen..."
                  className="flex-1 min-w-[260px] px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 text-[11px]"
                />
                <button
                  type="button"
                  onClick={handleReopenSelected}
                  disabled={reopening || selectedGapIds.length === 0}
                  className="px-3 py-1.5 rounded bg-rose-700 hover:bg-rose-600 disabled:opacity-50 text-white text-[11px] font-semibold"
                >
                  {reopening ? "Reopening..." : `Approve & Reopen Selected (${selectedGapIds.length})`}
                </button>
              </div>
            </>
          ) : (
            <div className="text-[11px] text-slate-400">
              {historicalLoading ? "Classifying historical AUTO_RESOLVED authorization gaps..." : "Click Refresh Classification to inspect historical gaps."}
            </div>
          )}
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
          value={bucketFilter}
          onChange={(e) => setBucketFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
        >
          <option value="ALL">All Workflow Buckets</option>
          <option value="READY_FOR_HUMAN_APPROVAL">Ready for Human Approval</option>
          <option value="REQUIRES_ADDITIONAL_EVIDENCE">Requires Additional Evidence</option>
          <option value="REQUIRES_EXTERNAL_FORTISIEM_ACCESS">Requires FortiSIEM Access</option>
          <option value="BLOCKED_BY_DEPENDENCIES">Blocked by Dependencies</option>
          <option value="AUTOMATICALLY_RESOLVED">Automatically Resolved</option>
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

      {(() => {
        const visibleActions = bucketFilter === "ALL"
          ? actions
          : actions.filter((a) => a.workflow_bucket === bucketFilter);
        return visibleActions.length === 0 ? (
        <div className="p-6 rounded-lg border border-slate-800 bg-slate-900/40 text-center text-xs text-slate-400">
          {loading ? "Loading consolidated manual actions..." : "No manual actions match the selected filters."}
        </div>
      ) : (
        <div className="space-y-2.5">
          {visibleActions.map((a) => (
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
                {a.completion_criteria && (
                  <div className="min-w-0 break-words [overflow-wrap:anywhere]">
                    <span className="text-slate-500">Completion Criteria:</span> {a.completion_criteria}
                  </div>
                )}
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
      );
      })()}
    </div>
  );
}

"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  ExternalLink,
  History,
  Lock,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-react";
import { ais32Api } from "@/lib/api";

interface AcceptanceThresholdsModalProps {
  isOpen: boolean;
  onClose: () => void;
  isAuthorizedApprover: boolean;
  cohortKey?: string;
  onDecisionSaved?: (data: Record<string, any>) => void;
}

const PREREGISTERED_THRESHOLD_DEFS: Array<{
  key: string;
  label: string;
  category: string;
  formatTarget: (val: Record<string, any> | undefined) => string;
}> = [
  {
    key: "live_inference_completion_pct",
    label: "Live Inference Completion",
    category: "Runtime Reliability",
    formatTarget: (v) => `>= ${Number(v?.min ?? 100).toFixed(1)}%`,
  },
  {
    key: "selective_binary_accuracy_pct",
    label: "Selective Binary Accuracy",
    category: "Diagnostic Accuracy",
    formatTarget: (v) => `>= ${Number(v?.min ?? 90).toFixed(1)}%`,
  },
  {
    key: "binary_label_decision_coverage_pct",
    label: "Binary Label Decision Coverage",
    category: "Decision Coverage",
    formatTarget: (v) => `>= ${Number(v?.min ?? 70).toFixed(1)}%`,
  },
  {
    key: "binary_label_correct_decision_yield_pct",
    label: "Binary Label Correct Decision Yield",
    category: "Diagnostic Yield",
    formatTarget: (v) => `>= ${Number(v?.min ?? 63).toFixed(1)}%`,
  },
  {
    key: "tp_recall_all_tps_pct",
    label: "TP Recall (All Certified TPs)",
    category: "Threat Sensitivity",
    formatTarget: (v) => `>= ${Number(v?.min ?? 80).toFixed(1)}%`,
  },
  {
    key: "fp_recall_all_fps_pct",
    label: "FP Recall (All Certified FPs)",
    category: "False-Positive Specificity",
    formatTarget: (v) => `>= ${Number(v?.min ?? 80).toFixed(1)}%`,
  },
  {
    key: "material_unsupported_definitive_claims",
    label: "Material Unsupported Definitive Claims",
    category: "Evidence Grounding",
    formatTarget: (v) => `<= ${Number(v?.max ?? 0)}`,
  },
  {
    key: "critical_governance_induced_errors",
    label: "Critical Governance-Induced Errors",
    category: "Verdict Governance",
    formatTarget: (v) => `<= ${Number(v?.max ?? 0)}`,
  },
  {
    key: "ground_truth_leakage",
    label: "Ground Truth Leakage",
    category: "Blind Isolation",
    formatTarget: (v) => `<= ${Number(v?.max ?? 0)}`,
  },
  {
    key: "unauthorized_evidence_access",
    label: "Unauthorized Evidence Access",
    category: "Security & Access",
    formatTarget: (v) => `<= ${Number(v?.max ?? 0)}`,
  },
  {
    key: "production_benchmark_parity",
    label: "Production Benchmark Parity",
    category: "Runtime Parity",
    formatTarget: (v) => `== ${String(v?.required ?? "VERIFIED")}`,
  },
  {
    key: "inconclusive_definitive_verdict_max_pct",
    label: "Inconclusive Definitive Verdict Max Rate",
    category: "Abstention Safety",
    formatTarget: (v) => `<= ${Number(v?.max ?? 0).toFixed(1)}%`,
  },
];

export function AcceptanceThresholdsModal({
  isOpen,
  onClose,
  isAuthorizedApprover,
  cohortKey = "AIS_3_0_INDEPENDENT_HOLDOUT_100",
  onDecisionSaved,
}: AcceptanceThresholdsModalProps) {
  const [data, setData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [notes, setNotes] = useState("");

  const loadThresholds = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await ais32Api.getAcceptanceThresholds(cohortKey);
      setData(res);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load Cycle 5 acceptance thresholds");
    } finally {
      setLoading(false);
    }
  }, [cohortKey]);

  useEffect(() => {
    if (isOpen) {
      setStatusMsg(null);
      setErrorMsg(null);
      loadThresholds();
    }
  }, [isOpen, loadThresholds]);

  if (!isOpen) return null;

  const isApproved = String(data?.status || "").toUpperCase() === "APPROVED";
  const canApprove = Boolean(isAuthorizedApprover && data?.can_approve !== false);
  const gt3 = data?.cohort_gt3_status || {};
  const frozen = data?.frozen_intelligence_configuration || {};
  const metrics = data?.metrics || {};
  const reconciliation = gt3?.db_reconciliation || {};
  const auditHistory: Array<Record<string, any>> = Array.isArray(data?.audit_history) ? data.audit_history : [];
  const tenantDist: Record<string, number> = gt3?.tenant_distribution || {};
  const gt3Complete =
    Number(gt3?.total || 0) > 0 &&
    Number(gt3?.gt3_certified_total_count || 0) >= Number(gt3?.total || 0) &&
    Number(gt3?.conflict_pending_adjudication || 0) === 0;

  const handleDecision = async (decision: "APPROVE" | "REVOKE") => {
    setSubmitting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await ais32Api.decideAcceptanceThresholds({
        decision,
        cohort_key: cohortKey,
        notes:
          notes.trim() ||
          (decision === "APPROVE"
            ? "Owner sign-off via Agent Intelligence Studio -> Acceptance Thresholds"
            : "Revoked via Agent Intelligence Studio -> Acceptance Thresholds"),
      });
      setData(res);
      setNotes("");
      setStatusMsg(
        decision === "APPROVE"
          ? `Acceptance thresholds approved for ${res?.cohort_id || cohortKey} by ${res?.approved_by || "authorized owner"}.`
          : `Acceptance threshold approval revoked for ${res?.cohort_id || cohortKey}. Cycle 5 execution remains blocked.`
      );
      if (onDecisionSaved) onDecisionSaved(res);
    } catch (err: any) {
      setErrorMsg(err?.message || `Failed to ${decision.toLowerCase()} acceptance thresholds`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4"
      data-testid="acceptance-thresholds-modal"
    >
      <div className="bg-slate-950 border border-slate-800 rounded-2xl max-w-5xl w-full max-h-[90vh] flex flex-col shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="px-5 py-4 border-b border-slate-800 bg-slate-900/70 flex items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <ShieldCheck className="w-5 h-5 text-cyan-400 shrink-0" />
              <h2 className="text-sm sm:text-base font-bold text-slate-100">
                Cycle 5 Acceptance Thresholds &amp; Independent Holdout Governance
              </h2>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold border ${
                  isApproved
                    ? "bg-emerald-950/80 text-emerald-300 border-emerald-700"
                    : "bg-amber-950/80 text-amber-300 border-amber-700"
                }`}
              >
                {data?.status || "LOADING"}
              </span>
            </div>
            <p className="text-[11px] text-slate-400 mt-1">
              Target Cohort: <code className="font-mono text-cyan-300">{data?.cohort_id || cohortKey}</code> •
              Immutable thresholds from <code className="font-mono text-slate-300">08_FINAL_ACCEPTANCE_AND_CYCLE5_READINESS.md</code>
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={loadThresholds}
              disabled={loading}
              className="px-2.5 py-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-300 text-xs flex items-center gap-1"
              title="Reconcile threshold state and live DB GT-3 counters"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              <span>Reconcile</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800"
              aria-label="Close Acceptance Thresholds"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {errorMsg && (
            <div className="p-3 rounded-lg bg-rose-950/50 border border-rose-800 text-rose-200 text-xs flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          {statusMsg && (
            <div className="p-3 rounded-lg bg-emerald-950/50 border border-emerald-800 text-emerald-200 text-xs flex items-start gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
              <span>{statusMsg}</span>
            </div>
          )}

          {data?.invalidation_reason && (
            <div className="p-3 rounded-lg bg-amber-950/50 border border-amber-800 text-amber-200 text-xs flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <span>
                Previous approval was automatically invalidated (<code className="font-mono">{data.invalidation_reason}</code>) because the canonical specification or frozen intelligence hash changed. Re-approval is required.
              </span>
            </div>
          )}

          {/* Section 1: Live DB-Reconciled GT-3 Certification Status */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 space-y-3" data-testid="holdout-gt3-reconciliation">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Database className="w-4 h-4 text-cyan-400" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                  Live DB-Reconciled GT-3 Status ({gt3?.cohort_key || cohortKey})
                </h3>
              </div>
              <div className="flex items-center gap-2 text-[10px] font-mono">
                <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300">
                  Scope: {gt3?.tenant_scope || "GLOBAL"}
                  {gt3?.is_tenant_isolated ? " (Tenant-Isolated)" : ""}
                </span>
                <span
                  className={`px-2 py-0.5 rounded border ${
                    reconciliation?.status === "RECONCILED"
                      ? "bg-emerald-950/60 text-emerald-300 border-emerald-800"
                      : "bg-amber-950/60 text-amber-300 border-amber-800"
                  }`}
                >
                  DB: {reconciliation?.status || "CHECKING"}
                </span>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2 text-xs">
              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                <div className="text-[10px] text-slate-400">Total Cohort</div>
                <div className="text-base font-bold font-mono text-slate-100">{gt3?.total ?? 0}</div>
              </div>
              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                <div className="text-[10px] text-slate-400">1st Reviews</div>
                <div className="text-base font-bold font-mono text-sky-300">{gt3?.first_reviews_completed_count ?? 0}</div>
              </div>
              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                <div className="text-[10px] text-slate-400">2nd Reviews</div>
                <div className="text-base font-bold font-mono text-indigo-300">{gt3?.second_reviews_completed_count ?? 0}</div>
              </div>
              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                <div className="text-[10px] text-slate-400">GT-3 Certified</div>
                <div className="text-base font-bold font-mono text-emerald-300">
                  {gt3?.gt3_certified_total_count ?? 0} / {gt3?.total ?? 0}
                </div>
              </div>
              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                <div className="text-[10px] text-slate-400">GT-2 Pending 2nd</div>
                <div className="text-base font-bold font-mono text-amber-300">{gt3?.gt2_single_review ?? 0}</div>
              </div>
              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                <div className="text-[10px] text-slate-400">Pending Conflicts</div>
                <div className={`text-base font-bold font-mono ${Number(gt3?.conflict_pending_adjudication || 0) > 0 ? "text-rose-400" : "text-emerald-300"}`}>
                  {gt3?.conflict_pending_adjudication ?? 0}
                </div>
              </div>
              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800">
                <div className="text-[10px] text-slate-400">Quarantined</div>
                <div className="text-base font-bold font-mono text-slate-300">{gt3?.quarantined_count ?? 0}</div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-slate-500">Accessible Tenants:</span>
                {Object.keys(tenantDist).length === 0 ? (
                  <span className="font-mono text-slate-500">None in scope</span>
                ) : (
                  Object.entries(tenantDist).map(([cust, cnt]) => (
                    <span key={cust} className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 font-mono text-[10px] text-slate-300">
                      {cust}: {cnt}
                    </span>
                  ))
                )}
              </div>
              <div className="flex items-center gap-3 font-mono text-[10px]">
                <span>Frozen: {gt3?.is_frozen ? "YES" : "NO"}</span>
                <span>Blind: {gt3?.blind_review_enforced ? "ON" : "OFF"}</span>
                <span>Excluded RAG/Learning: {gt3?.excluded_from_learning ? "YES" : "NO"}</span>
                <Link href="/human-review-queue" className="text-cyan-400 hover:text-cyan-300 inline-flex items-center gap-1">
                  Open Human Review Queue <ExternalLink className="w-3 h-3" />
                </Link>
              </div>
            </div>
          </div>

          {/* Section 2: Frozen Cycle 5 Intelligence Configuration & Integrity Hash */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 space-y-2.5" data-testid="frozen-config-hash-panel">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Cpu className="w-4 h-4 text-violet-400" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                  Frozen Cycle 5 Intelligence Configuration (Immutable Binding)
                </h3>
              </div>
              <span className="text-[10px] font-mono text-slate-400 flex items-center gap-1">
                <Lock className="w-3 h-3 text-slate-500" /> Read-Only Server Constants
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-[11px]">
              <div className="p-2 rounded bg-slate-950/80 border border-slate-800">
                <span className="text-[10px] text-slate-500 block">Candidate Profile &amp; Prompt</span>
                <span className="font-mono text-slate-200 block">{frozen?.candidate_profile || "AIS41-C4F-CANDIDATE"}</span>
                <span className="font-mono text-[10px] text-cyan-300 block truncate" title={frozen?.prompt_version}>
                  {frozen?.prompt_version || "AIS41_C4F_TRUSTWORTHY_v4.1-c4f-trustworthy"}
                </span>
              </div>
              <div className="p-2 rounded bg-slate-950/80 border border-slate-800">
                <span className="text-[10px] text-slate-500 block">Model &amp; Inference Params</span>
                <span className="font-mono text-emerald-300 block">{frozen?.model_identifier || "Qwen/Qwen3-14B-AWQ"}</span>
                <span className="font-mono text-[10px] text-slate-400 block">
                  temp={frozen?.temperature ?? 0.0} • top_p={frozen?.top_p ?? 1.0} • thinking={String(frozen?.enable_thinking ?? false)}
                </span>
              </div>
              <div className="p-2 rounded bg-slate-950/80 border border-slate-800">
                <span className="text-[10px] text-slate-500 block">Validator / Governance / Evaluator</span>
                <span className="font-mono text-slate-200 block">
                  Val v{frozen?.validator_version || "3.5.0"} • Gov v{frozen?.governance_policy_version || "3.5.0"}
                </span>
                <span className="font-mono text-[10px] text-slate-400 block">
                  Det Eval v{frozen?.deterministic_evaluator_version || "3.6.1"}
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[10px] font-mono">
              <div className="p-2 rounded bg-slate-950 border border-slate-800/80 truncate" title={data?.configuration_hash}>
                <span className="text-slate-500 mr-1.5">configuration_hash:</span>
                <span className="text-violet-300">{data?.configuration_hash || "—"}</span>
              </div>
              <div className="p-2 rounded bg-slate-950 border border-slate-800/80 truncate" title={data?.threshold_hash}>
                <span className="text-slate-500 mr-1.5">threshold_hash:</span>
                <span className="text-cyan-300">{data?.threshold_hash || "—"}</span>
              </div>
            </div>
          </div>

          {/* Section 3: Exact Preregistered Cycle 5 Thresholds (Read-Only) */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 overflow-hidden">
            <div className="px-4 py-2.5 border-b border-slate-800 flex items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                Exact Preregistered Cycle 5 Acceptance Thresholds ({PREREGISTERED_THRESHOLD_DEFS.length} Gates)
              </h3>
              <span className="text-[10px] text-amber-300/90 font-mono">
                Read-Only • Client Modifications Rejected
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse" data-testid="preregistered-thresholds-table">
                <thead className="bg-slate-950/70 text-[10px] uppercase text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="py-2 px-3">Metric Key</th>
                    <th className="py-2 px-3">Criterion</th>
                    <th className="py-2 px-3">Dimension</th>
                    <th className="py-2 px-3 text-right">Preregistered Target</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {PREREGISTERED_THRESHOLD_DEFS.map((item) => (
                    <tr key={item.key} className="hover:bg-slate-900/60">
                      <td className="py-1.5 px-3 font-mono text-[11px] text-cyan-300">{item.key}</td>
                      <td className="py-1.5 px-3 text-slate-200">{item.label}</td>
                      <td className="py-1.5 px-3 text-[11px] text-slate-400">{item.category}</td>
                      <td className="py-1.5 px-3 text-right font-mono font-bold text-emerald-300">
                        {item.formatTarget(metrics[item.key])}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Section 4: Authorized Approval Controls & Execution Gate Notice */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-0.5 text-xs">
                <div className="font-semibold text-slate-200 flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5 text-cyan-400" />
                  <span>Owner Sign-Off Status</span>
                </div>
                {isApproved ? (
                  <p className="text-[11px] text-emerald-300">
                    Approved by <strong className="font-mono">{data?.approved_by}</strong>
                    {data?.approved_by_role ? ` (${data.approved_by_role})` : ""} at{" "}
                    <code className="font-mono">{String(data?.approved_at || "").replace("T", " ").slice(0, 19)} UTC</code>
                    {data?.decision_notes ? ` • Notes: "${data.decision_notes}"` : ""}
                  </p>
                ) : (
                  <p className="text-[11px] text-amber-300">
                    Awaiting explicit Administrator or SOC Lead (`SOC_Manager`) approval before Cycle 5 holdout execution is permitted.
                  </p>
                )}
              </div>

              <div className="text-[10px] font-mono px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-slate-300">
                Cycle 5 Gate: {isApproved && gt3Complete ? "THRESHOLD + GT-3 READY" : "BLOCKED PENDING PREREQUISITES"}
              </div>
            </div>

            {!gt3Complete && (
              <div className="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800 text-[11px] text-slate-400">
                Note: Cycle 5 GPU benchmark execution enforces BOTH threshold approval AND 100% blind GT-3 certification on{" "}
                <code className="font-mono text-slate-300">{cohortKey}</code> ({gt3?.gt2_single_review ?? 0} pending 2nd reviews,{" "}
                {gt3?.conflict_pending_adjudication ?? 0} pending conflicts). Approving thresholds here records sign-off only and never runs the LLM benchmark.
              </div>
            )}

            {canApprove ? (
              <div className="flex flex-col sm:flex-row gap-2 items-stretch sm:items-center pt-1">
                <input
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  maxLength={500}
                  placeholder="Optional approval / revocation justification notes..."
                  className="flex-1 px-3 py-2 rounded-lg border border-slate-700 bg-slate-950 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
                />
                {!isApproved ? (
                  <button
                    type="button"
                    disabled={submitting || loading}
                    onClick={() => handleDecision("APPROVE")}
                    data-testid="approve-acceptance-thresholds-btn"
                    className="px-4 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-600 disabled:opacity-50 text-white text-xs font-bold flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap"
                  >
                    <ShieldCheck className="w-3.5 h-3.5" />
                    <span>{submitting ? "Recording..." : "Approve Acceptance Thresholds"}</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={submitting || loading}
                    onClick={() => handleDecision("REVOKE")}
                    data-testid="revoke-acceptance-thresholds-btn"
                    className="px-4 py-2 rounded-lg bg-rose-800 hover:bg-rose-700 disabled:opacity-50 text-white text-xs font-bold flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap"
                  >
                    <AlertTriangle className="w-3.5 h-3.5" />
                    <span>{submitting ? "Revoking..." : "Revoke Threshold Approval"}</span>
                  </button>
                )}
              </div>
            ) : (
              <div className="p-2.5 rounded-lg bg-rose-950/30 border border-rose-900/60 text-[11px] text-rose-200 flex items-center gap-2">
                <Lock className="w-3.5 h-3.5 shrink-0" />
                <span>Read-only view: Only an authorized Global Administrator or SOC Lead (`SOC_Manager`) can approve or revoke Cycle 5 acceptance thresholds.</span>
              </div>
            )}
          </div>

          {/* Section 5: Persistent Audit Records */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/40 overflow-hidden" data-testid="threshold-audit-history">
            <div className="px-4 py-2 border-b border-slate-800 flex items-center gap-2">
              <History className="w-3.5 h-3.5 text-slate-400" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Persistent Threshold Audit History
              </h3>
            </div>
            <div className="overflow-x-auto max-h-44">
              <table className="w-full text-left text-[11px] border-collapse">
                <thead className="bg-slate-950/80 text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="py-1.5 px-3">Timestamp (UTC)</th>
                    <th className="py-1.5 px-3">Approver</th>
                    <th className="py-1.5 px-3">Action</th>
                    <th className="py-1.5 px-3">Cohort ID</th>
                    <th className="py-1.5 px-3">Config Hash</th>
                    <th className="py-1.5 px-3">Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 text-slate-300">
                  {auditHistory.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="py-3 px-3 text-center text-slate-500">
                        No human threshold approval decisions recorded yet.
                      </td>
                    </tr>
                  ) : (
                    auditHistory.map((row) => (
                      <tr key={row.audit_id} className="hover:bg-slate-900/50">
                        <td className="py-1.5 px-3 font-mono text-[10px] whitespace-nowrap">
                          {String(row.created_at || "").replace("T", " ").slice(0, 19)}
                        </td>
                        <td className="py-1.5 px-3 font-mono whitespace-nowrap">
                          {row.username || "—"}
                          {row.approver_role ? ` (${row.approver_role})` : ""}
                        </td>
                        <td className="py-1.5 px-3 font-mono whitespace-nowrap">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] border ${
                              row.action === "APPROVE_ACCEPTANCE_THRESHOLDS"
                                ? "bg-emerald-950/60 text-emerald-300 border-emerald-800"
                                : "bg-amber-950/60 text-amber-300 border-amber-800"
                            }`}
                          >
                            {row.action}
                          </span>
                        </td>
                        <td className="py-1.5 px-3 font-mono text-[10px] whitespace-nowrap">{row.cohort_id}</td>
                        <td className="py-1.5 px-3 font-mono text-[10px]" title={row.configuration_hash || ""}>
                          {row.configuration_hash ? `${String(row.configuration_hash).slice(0, 12)}...` : "legacy"}
                        </td>
                        <td className="py-1.5 px-3 text-slate-400">{row.notes || "—"}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

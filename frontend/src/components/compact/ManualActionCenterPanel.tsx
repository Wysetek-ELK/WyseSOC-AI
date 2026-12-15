"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  CopyCheck,
  ExternalLink,
  History,
  Layers,
  Play,
  RefreshCw,
  ShieldAlert,
  Sparkles,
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

interface ScoreBreakdown {
  security_risk_score?: number;
  incident_impact_score?: number;
  verdict_accuracy_impact_score?: number;
  definitive_coverage_impact_score?: number;
  incident_recurrence_score?: number;
  evidence_availability_score?: number;
}

interface GuidedOrgWorkflow {
  missing_authorization_evidence?: string;
  target_entity_activity_tenant?: {
    tenant?: string;
    context_type?: string;
    activity_scope?: string;
    observed_entities?: string[];
    observed_entities_status?: Record<string, string>;
  };
  required_authoritative_evidence?: {
    accepted_evidence_types?: string[];
    requires_attestation?: boolean;
    requires_validity_period?: boolean;
    auto_authorization_blocked?: boolean;
    inventory_records_present?: number;
  };
  related_incidents?: string[];
  related_rules?: string[];
  recommended_next_action?: string;
  authorization_scope?: {
    allowed_rules?: string[];
    allowed_targets?: string[];
    allowed_ports?: string[];
  };
}

interface MeasuredImpact {
  impact_basis?: string;
  measured_at_utc?: string;
  incidents_identified?: number;
  incidents_eligible?: number;
  protected_holdout_skipped?: number;
  re_evaluated_count?: number;
  before_sufficient_count?: number;
  after_sufficient_count?: number | null;
  evidence_sufficiency_delta?: number;
  before_definitive_count?: number;
  after_definitive_count?: number | null;
  definitive_verdict_coverage_delta?: number;
}

interface RecoveryProvenance {
  last_recovery_at?: string;
  sources_checked?: string[];
  sources_succeeded?: string[];
  sources_unavailable_skipped?: string[];
  recovered_evidence_refs?: string[];
  unresolved_requirements?: string[];
  escalated_to_human?: boolean;
  outcome?: string;
}

interface AuditEntry {
  timestamp?: string;
  actor?: string;
  event?: string;
  notes?: string;
}

interface ActionItem extends Record<string, unknown> {
  action_id: string;
  category: string;
  workflow_domain?: string;
  priority: string;
  workflow_bucket: string;
  completion_criteria?: string;
  tenant: string;
  title: string;
  blocking_reason: string;
  required_evidence: string;
  recommended_resolution: string;
  responsible_role: string;
  navigation_path?: string;
  affected_rules?: string[];
  affected_incidents?: string[];
  incident_coverage_impact?: number;
  estimated_benefiting_incidents?: number;
  impact_basis?: string;
  measured_improvement?: MeasuredImpact | null;
  priority_score?: number;
  score_breakdown?: ScoreBreakdown;
  why_important?: string;
  equivalence_group?: string;
  guided_workflow?: GuidedOrgWorkflow | null;
  recovery_provenance?: RecoveryProvenance | null;
  permission_control?: {
    approval_domain?: string;
    separate_permission_required?: boolean;
    batch_eligible?: boolean;
  };
  metadata?: Record<string, unknown>;
  status: string;
  resolved_by?: string | null;
  resolved_at?: string | null;
  resolution_notes?: string;
  audit_history?: AuditEntry[];
}

interface ActionSummary {
  total?: number;
  open?: number;
  auto_resolved?: number;
  resolved?: number;
  available_tenants?: string[];
  by_workflow_bucket?: Record<string, { count?: number; incident_impact?: number }>;
}

interface GroupedCluster {
  equivalence_group: string;
  customer: string;
  category: string;
  primary_action_id: string;
  action_ids: string[];
  action_count: number;
  max_priority_score: number;
  why_important?: string;
  estimated_benefiting_incidents: number;
  rule_scope?: string;
  entity_scope?: string;
  authorization_scope?: string;
  evidence_requirements?: string;
  title: string;
}

interface DuplicateInspectionResponse {
  total_open_inspected?: number;
  verified_complete_duplicates_count?: number;
  partial_overlap_kept_open_count?: number;
  uncertain_kept_open_count?: number;
  verified_duplicates?: Array<{
    action_id: string;
    customer: string;
    category: string;
    title: string;
    superseding_action_id: string;
    superseding_title: string;
  }>;
  partial_overlaps?: Array<{
    action_id: string;
    customer: string;
    title: string;
    reason: string;
  }>;
  uncertain_records?: Array<{
    action_id: string;
    customer: string;
    title: string;
    reason: string;
  }>;
}

interface AssistedDraft {
  selectedEntities: string[];
  evidenceType: string;
  authoritativeSource: string;
  evidenceReference: string;
  validUntil: string;
  reason: string;
  attestationConfirmed: boolean;
  historicalPeriodVerified: boolean;
}

const CATEGORIES = [
  { value: "ALL", label: "All Categories" },
  { value: "ORGANIZATIONAL_AUTHORIZATION", label: "Organizational Authorization" },
  { value: "MISSING_AUTHORITATIVE_EVIDENCE", label: "Missing Authoritative Evidence" },
  { value: "RULE_CONTRACT_CERTIFICATION", label: "Rule Contract Certification" },
  { value: "FORTISIEM_DEPENDENCY_GAP", label: "FortiSIEM Dependency Gaps" },
  { value: "UNSUPPORTED_RULE_SEMANTICS", label: "Unsupported Rule Semantics" },
  { value: "GROUND_TRUTH_CONFLICT", label: "Human Verdict Review" },
  { value: "DEPLOYMENT_APPROVAL", label: "Administrative & Deployment Approvals" },
];

const WORKFLOW_STEPS = [
  "1. Understand Blocker",
  "2. Inspect Evidence",
  "3. Recommended Action",
  "4. Approve or Investigate",
  "5. Re-evaluate Affected Incidents",
];

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function ManualActionCenterPanel({
  isAdmin,
  userCustomer,
  onNavigateTarget,
}: ManualActionCenterPanelProps) {
  const isTenantLocked = !isAdmin && Boolean(userCustomer) && userCustomer !== "DEFAULT";
  const [actions, setActions] = useState<ActionItem[]>([]);
  const [summary, setSummary] = useState<ActionSummary | null>(null);
  const [viewMode, setViewMode] = useState<"queue" | "grouped" | "duplicates" | "history">("queue");
  const [tenantFilter, setTenantFilter] = useState<string>(
    isTenantLocked && userCustomer ? userCustomer : "ALL"
  );
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [priorityFilter, setPriorityFilter] = useState("ALL");
  const [bucketFilter, setBucketFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("OPEN");
  const [loading, setLoading] = useState(false);
  const [reconciling, setReconciling] = useState(false);
  const [recovering, setRecovering] = useState(false);
  const [reEvaluatingId, setReEvaluatingId] = useState<string | null>(null);
  const [notesByAction, setNotesByAction] = useState<Record<string, string>>({});
  const [deployConfirmByAction, setDeployConfirmByAction] = useState<Record<string, boolean>>({});
  const [expandedAssistedId, setExpandedAssistedId] = useState<string | null>(null);
  const [assistedDrafts, setAssistedDrafts] = useState<Record<string, AssistedDraft>>({});
  const [workloadGroups, setWorkloadGroups] = useState<GroupedCluster[]>([]);
  const [workloadMetrics, setWorkloadMetrics] = useState<Record<string, unknown> | null>(null);
  const [duplicateData, setDuplicateData] = useState<DuplicateInspectionResponse | null>(null);
  const [duplicateNotes, setDuplicateNotes] = useState("");
  const [consolidatingDuplicates, setConsolidatingDuplicates] = useState(false);
  const [showHistoricalReconciliation, setShowHistoricalReconciliation] = useState(false);
  const [historicalData, setHistoricalData] = useState<HistoricalGapResponse | null>(null);
  const [historicalLoading, setHistoricalLoading] = useState(false);
  const [selectedGapIds, setSelectedGapIds] = useState<string[]>([]);
  const [reopenReason, setReopenReason] = useState("");
  const [reopening, setReopening] = useState(false);
  const [batchReason, setBatchReason] = useState("");
  const [batchEvidenceRef, setBatchEvidenceRef] = useState("");
  const [batchSource, setBatchSource] = useState("ITSM_CMDB");
  const [batchAttest, setBatchAttest] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const effectiveCustomer = isTenantLocked && userCustomer ? userCustomer : tenantFilter;

  const loadActions = useCallback(async () => {
    setLoading(true);
    try {
      const effectiveStatus = viewMode === "history" ? "ALL" : statusFilter;
      const res = await ais32Api.listManualActions({
        category: categoryFilter,
        priority: priorityFilter,
        status: effectiveStatus,
        customer: effectiveCustomer !== "ALL" ? effectiveCustomer : undefined,
      });
      setActions((res.items || []) as ActionItem[]);
      setSummary((res.summary || null) as ActionSummary | null);
    } catch (e: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(e, "Failed to load unified actions") });
    } finally {
      setLoading(false);
    }
  }, [categoryFilter, priorityFilter, statusFilter, viewMode, effectiveCustomer]);

  const loadGroupedWorkload = useCallback(async () => {
    try {
      const res = await ais32Api.getManualActionWorkloadOptimization(
        effectiveCustomer !== "ALL" ? effectiveCustomer : undefined
      );
      setWorkloadGroups((res.grouped_clusters || []) as GroupedCluster[]);
      setWorkloadMetrics(res);
    } catch {
      // Non-fatal
    }
  }, [effectiveCustomer]);

  const loadDuplicates = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const res = await ais32Api.inspectManualActionDuplicates(
        effectiveCustomer !== "ALL" ? effectiveCustomer : undefined
      );
      setDuplicateData(res as DuplicateInspectionResponse);
    } catch (e: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(e, "Failed to inspect duplicate candidates") });
    }
  }, [isAdmin, effectiveCustomer]);

  useEffect(() => {
    let cancelled = false;
    const effectiveStatus = viewMode === "history" ? "ALL" : statusFilter;
    void ais32Api
      .listManualActions({
        category: categoryFilter,
        priority: priorityFilter,
        status: effectiveStatus,
        customer: effectiveCustomer !== "ALL" ? effectiveCustomer : undefined,
      })
      .then((res) => {
        if (!cancelled) {
          setActions((res.items || []) as ActionItem[]);
          setSummary((res.summary || null) as ActionSummary | null);
        }
      })
      .catch((e: unknown) => {
        if (!cancelled) {
          setFeedback({ type: "err", text: getErrorMessage(e, "Failed to load unified actions") });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [categoryFilter, priorityFilter, statusFilter, viewMode, effectiveCustomer]);

  useEffect(() => {
    let cancelled = false;
    if (viewMode === "grouped") {
      void ais32Api
        .getManualActionWorkloadOptimization(effectiveCustomer !== "ALL" ? effectiveCustomer : undefined)
        .then((res) => {
          if (!cancelled) {
            setWorkloadGroups((res.grouped_clusters || []) as GroupedCluster[]);
            setWorkloadMetrics(res);
          }
        })
        .catch(() => undefined);
    } else if (viewMode === "duplicates" && isAdmin) {
      void ais32Api
        .inspectManualActionDuplicates(effectiveCustomer !== "ALL" ? effectiveCustomer : undefined)
        .then((res) => {
          if (!cancelled) {
            setDuplicateData(res as DuplicateInspectionResponse);
          }
        })
        .catch((e: unknown) => {
          if (!cancelled) {
            setFeedback({ type: "err", text: getErrorMessage(e, "Failed to inspect duplicate candidates") });
          }
        });
    }
    return () => {
      cancelled = true;
    };
  }, [viewMode, effectiveCustomer, isAdmin]);

  const loadHistoricalGaps = useCallback(async () => {
    if (!isAdmin) return;
    setHistoricalLoading(true);
    try {
      const res = await ais32Api.getHistoricalOrgGaps();
      setHistoricalData(res as HistoricalGapResponse);
    } catch (e: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(e, "Failed to load historical authorization gaps") });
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
          setFeedback({ type: "err", text: getErrorMessage(e, "Failed to load historical authorization gaps") });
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
      setFeedback({ type: "err", text: getErrorMessage(e, "Failed to reopen selected historical gaps") });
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
        text: `Reconciled Unified Action Center: ${res.opened ?? 0} opened, ${res.updated ?? 0} updated, ${res.auto_resolved ?? 0} auto-resolved, ${res.preserved_open ?? 0} preserved open.`,
      });
      await loadActions();
    } catch (e: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(e, "Reconciliation failed") });
    } finally {
      setReconciling(false);
    }
  };

  const handleSafeRecovery = async () => {
    if (!isAdmin) return;
    setRecovering(true);
    setFeedback(null);
    try {
      const res = await ais32Api.runManualActionSafeRecovery({
        customer: effectiveCustomer !== "ALL" ? effectiveCustomer : undefined,
        allow_live_siem_query: false,
        dry_run: false,
      });
      setFeedback({
        type: "ok",
        text: `Automated read-only recovery: ${res.recovered_count ?? 0} resolved, ${res.enriched_count ?? 0} enriched with inventory, ${res.escalated_count ?? 0} escalated to human review.`,
      });
      await loadActions();
    } catch (e: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(e, "Safe evidence recovery failed") });
    } finally {
      setRecovering(false);
    }
  };

  const handleResolve = async (action: ActionItem, resolutionStatus: "RESOLVED" | "DISMISSED") => {
    const notes = (notesByAction[action.action_id] || "").trim();
    if (notes.length < 3) {
      setFeedback({ type: "err", text: "Provide supporting evidence or resolution notes (>= 3 chars) before resolving." });
      return;
    }
    const needsDeployConfirm = action.category === "DEPLOYMENT_APPROVAL" && resolutionStatus === "RESOLVED";
    if (needsDeployConfirm && !deployConfirmByAction[action.action_id]) {
      setFeedback({
        type: "err",
        text: "Deployment and security approvals require separate explicit confirmation checkbox.",
      });
      return;
    }
    setFeedback(null);
    try {
      await ais32Api.resolveManualAction(action.action_id, {
        resolution_status: resolutionStatus,
        notes,
        deployment_approval_confirmed: Boolean(deployConfirmByAction[action.action_id]),
      });
      setFeedback({ type: "ok", text: `Action ${action.action_id} marked ${resolutionStatus}.` });
      await loadActions();
    } catch (e: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(e, "Action update failed") });
    }
  };

  const initAssistedDraft = (action: ActionItem): AssistedDraft => {
    const existing = assistedDrafts[action.action_id];
    if (existing) return existing;
    const entities = action.guided_workflow?.target_entity_activity_tenant?.observed_entities || [];
    return {
      selectedEntities: entities,
      evidenceType: "ITSM_CHANGE_TICKET",
      authoritativeSource: "ITSM_CMDB",
      evidenceReference: "",
      validUntil: "",
      reason: "",
      attestationConfirmed: false,
      historicalPeriodVerified: false,
    };
  };

  const updateAssistedDraft = (action: ActionItem, patch: Partial<AssistedDraft>) => {
    setAssistedDrafts((prev) => ({
      ...prev,
      [action.action_id]: { ...initAssistedDraft(action), ...patch },
    }));
  };

  const handleAssistedDecision = async (
    action: ActionItem,
    decision: "YES_AUTHORIZED" | "NO_NOT_AUTHORIZED" | "UNKNOWN_REQUEST_EVIDENCE"
  ) => {
    const draft = initAssistedDraft(action);
    if (decision === "YES_AUTHORIZED") {
      if (!draft.attestationConfirmed || !draft.evidenceReference.trim()) {
        setFeedback({
          type: "err",
          text: "Authorizing requires authoritative evidence reference and explicit human attestation.",
        });
        return;
      }
    }
    setFeedback(null);
    try {
      await ais32Api.decideAssistedOnboarding({
        decision,
        action_id: action.action_id,
        selected_entities: draft.selectedEntities,
        reason: draft.reason.trim() || draft.evidenceReference.trim() || decision,
        attestation_confirmed: draft.attestationConfirmed,
        evidence_type: draft.evidenceType,
        authoritative_source: draft.authoritativeSource,
        evidence_reference: draft.evidenceReference.trim(),
        valid_until: draft.validUntil ? `${draft.validUntil}T23:59:59Z` : null,
        historical_period_verified: draft.historicalPeriodVerified,
      });
      setFeedback({
        type: "ok",
        text: `Assisted organizational decision (${decision}) recorded for ${action.action_id}.`,
      });
      setExpandedAssistedId(null);
      await loadActions();
    } catch (e: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(e, "Assisted authorization decision failed") });
    }
  };

  const handleReEvaluate = async (actionId: string) => {
    setReEvaluatingId(actionId);
    setFeedback(null);
    try {
      const res = await ais32Api.reEvaluateManualActionIncidents(actionId, {
        provider_type: "OPENAI_COMPATIBLE",
        max_incidents: 25,
        dry_run: false,
      });
      const mi = (res.measured_impact || {}) as MeasuredImpact;
      setFeedback({
        type: "ok",
        text: `Re-evaluated ${mi.re_evaluated_count ?? 0} eligible incident(s) for ${actionId} (Sufficiency delta: ${mi.evidence_sufficiency_delta ?? 0}, Definitive coverage delta: ${mi.definitive_verdict_coverage_delta ?? 0}; ${mi.protected_holdout_skipped ?? 0} holdout skipped).`,
      });
      await loadActions();
    } catch (e: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(e, "Affected incident re-evaluation failed") });
    } finally {
      setReEvaluatingId(null);
    }
  };

  const handleConsolidateDuplicates = async () => {
    if (!isAdmin) return;
    if (duplicateNotes.trim().length < 5) {
      setFeedback({ type: "err", text: "Enter mandatory review notes (>= 5 chars) before consolidating verified duplicates." });
      return;
    }
    setConsolidatingDuplicates(true);
    setFeedback(null);
    try {
      const res = await ais32Api.consolidateManualActionDuplicates({
        customer: effectiveCustomer !== "ALL" ? effectiveCustomer : undefined,
        notes: duplicateNotes.trim(),
        dry_run: false,
      });
      setFeedback({
        type: "ok",
        text: `Consolidated ${res.consolidated_count ?? 0} verified complete duplicate(s); kept ${res.kept_open_partial_count ?? 0} partial and ${res.kept_open_uncertain_count ?? 0} uncertain record(s) OPEN.`,
      });
      setDuplicateNotes("");
      await Promise.all([loadDuplicates(), loadActions()]);
    } catch (e: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(e, "Duplicate consolidation failed") });
    } finally {
      setConsolidatingDuplicates(false);
    }
  };

  const handleBatchApproveCluster = async (grp: GroupedCluster) => {
    if (!isAdmin) return;
    if (batchReason.trim().length < 5) {
      setFeedback({ type: "err", text: "Enter mandatory batch review notes (>= 5 chars) first." });
      return;
    }
    setFeedback(null);
    try {
      const isOrg = grp.category === "ORGANIZATIONAL_AUTHORIZATION";
      const res = await ais32Api.batchApproveManualActions({
        action_ids: grp.action_ids,
        reason: batchReason.trim(),
        attestation_confirmed: isOrg ? batchAttest : false,
        evidence_type: isOrg ? "ITSM_CHANGE_TICKET" : undefined,
        authoritative_source: isOrg ? batchSource : undefined,
        evidence_reference: isOrg ? batchEvidenceRef.trim() : undefined,
        idempotency_key: `batch-${grp.equivalence_group}-${grp.action_ids.length}`,
      });
      setFeedback({
        type: "ok",
        text: `Batch approved ${res.approved_count ?? grp.action_ids.length} equivalent action(s) in ${grp.customer}.`,
      });
      await Promise.all([loadGroupedWorkload(), loadActions()]);
    } catch (e: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(e, "Batch approval blocked") });
    }
  };

  const visibleActions = actions.filter((a) => {
    if (viewMode === "history" && a.status === "OPEN") return false;
    if (bucketFilter !== "ALL" && a.workflow_bucket !== bucketFilter) return false;
    return true;
  });

  return (
    <div className="p-4 rounded-xl border border-slate-800 bg-slate-950/80 space-y-3" data-testid="manual-action-center-panel">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
        <div className="flex flex-wrap items-center gap-2">
          <ClipboardList className="w-4 h-4 text-amber-400" />
          <span className="text-sm font-bold text-slate-100">
            Unified Action Center
          </span>
          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-950/70 border border-amber-800 text-amber-300">
            {summary?.open ?? 0} Open • {summary?.auto_resolved ?? 0} Auto-Resolved • {summary?.resolved ?? 0} Resolved
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {isAdmin && (
            <button
              type="button"
              onClick={handleSafeRecovery}
              disabled={recovering}
              className="px-2.5 py-1 rounded border border-emerald-700/80 bg-emerald-950/50 hover:bg-emerald-900/60 disabled:opacity-50 text-emerald-200 text-xs font-semibold inline-flex items-center gap-1"
            >
              <Sparkles className={`w-3.5 h-3.5 ${recovering ? "animate-pulse" : ""}`} />
              {recovering ? "Recovering..." : "Run Safe Recovery"}
            </button>
          )}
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

      {/* 5-Step Guided Operator Workflow */}
      <div className="flex flex-wrap items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-800/80 bg-slate-900/50 text-[10px] font-mono text-slate-300" data-testid="unified-workflow-stepper">
        <span className="text-cyan-400 font-bold mr-1">Operator Flow:</span>
        {WORKFLOW_STEPS.map((step, idx) => (
          <React.Fragment key={step}>
            <span className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800">{step}</span>
            {idx < WORKFLOW_STEPS.length - 1 && <span className="text-slate-600">→</span>}
          </React.Fragment>
        ))}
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

      {/* View Switcher */}
      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-800 pb-2 text-xs">
        {[
          { id: "queue", label: "Priority Work Queue", icon: ClipboardList },
          { id: "grouped", label: "Grouped Actions", icon: Layers },
          ...(isAdmin ? [{ id: "duplicates", label: "Duplicate Consolidation", icon: CopyCheck }] : []),
          { id: "history", label: "Resolution History", icon: History },
        ].map((tab) => {
          const Icon = tab.icon;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setViewMode(tab.id as "queue" | "grouped" | "duplicates" | "history")}
              className={`px-2.5 py-1 rounded font-semibold inline-flex items-center gap-1.5 border ${
                viewMode === tab.id
                  ? "border-cyan-500/70 bg-cyan-950/50 text-cyan-200"
                  : "border-slate-800 bg-slate-900/60 text-slate-400 hover:text-slate-200"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {tab.label}
            </button>
          );
        })}
      </div>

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
            const info = summary.by_workflow_bucket?.[b.key] || { count: 0, incident_impact: 0 };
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
                <span className="block text-[9px] text-slate-400">{info.incident_impact ?? 0} est. inc impact</span>
              </button>
            );
          })}
        </div>
      )}

      {/* Historical Org Gap Reconciliation (Admin only) */}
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
          aria-label="Tenant Filter"
          disabled={isTenantLocked}
          value={effectiveCustomer}
          onChange={(e) => setTenantFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200 disabled:opacity-70"
        >
          {!isTenantLocked && <option value="ALL">All Tenants</option>}
          {(summary?.available_tenants || (effectiveCustomer !== "ALL" ? [effectiveCustomer] : [])).map((t) => (
            <option key={t} value={t}>{t}</option>
          ))}
        </select>
        <select
          aria-label="Category Filter"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
        >
          {CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
        </select>
        <select
          aria-label="Priority Filter"
          value={priorityFilter}
          onChange={(e) => setPriorityFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
        >
          <option value="ALL">All Priorities</option>
          {["P0", "P1", "P2", "P3"].map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
        <select
          aria-label="Workflow Bucket Filter"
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
        {viewMode !== "history" && (
          <select
            aria-label="Status Filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
          >
            <option value="OPEN">Open Actions</option>
            <option value="AUTO_RESOLVED">Auto-Resolved</option>
            <option value="RESOLVED">Human Resolved</option>
            <option value="ALL">All Statuses</option>
          </select>
        )}
      </div>

      {/* View Mode: Duplicate Consolidation */}
      {viewMode === "duplicates" && isAdmin && (
        <div className="p-3 rounded-lg border border-slate-800 bg-slate-900/70 space-y-2.5 text-xs" data-testid="duplicate-consolidation-view">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h4 className="font-bold text-slate-100">Verified Duplicate Consolidation (Complete Coverage Required)</h4>
              <p className="text-[11px] text-slate-400">
                Consolidates ONLY records with 100% verified tenant, context type, activity scope, entity, rule, and incident coverage. Uncertain or partial overlaps remain OPEN.
              </p>
            </div>
            <button
              type="button"
              onClick={loadDuplicates}
              className="px-2 py-1 rounded border border-slate-700 bg-slate-950 text-slate-200 text-[11px]"
            >
              Re-scan Duplicates
            </button>
          </div>
          {duplicateData && (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[10px] font-mono">
                <div className="p-2 rounded border border-slate-800 bg-slate-950/60">
                  <span className="text-slate-400 block">Open Inspected</span>
                  <strong className="text-sm text-slate-100">{duplicateData.total_open_inspected ?? 0}</strong>
                </div>
                <div className="p-2 rounded border border-emerald-800/60 bg-emerald-950/20">
                  <span className="text-emerald-400 block">Verified Complete Duplicates</span>
                  <strong className="text-sm text-emerald-200">{duplicateData.verified_complete_duplicates_count ?? 0}</strong>
                </div>
                <div className="p-2 rounded border border-amber-800/60 bg-amber-950/20">
                  <span className="text-amber-400 block">Partial Overlap (Kept OPEN)</span>
                  <strong className="text-sm text-amber-200">{duplicateData.partial_overlap_kept_open_count ?? 0}</strong>
                </div>
                <div className="p-2 rounded border border-rose-800/60 bg-rose-950/20">
                  <span className="text-rose-400 block">Uncertain (Kept OPEN)</span>
                  <strong className="text-sm text-rose-200">{duplicateData.uncertain_kept_open_count ?? 0}</strong>
                </div>
              </div>
              {(duplicateData.verified_duplicates || []).length > 0 && (
                <div className="space-y-1.5 max-h-60 overflow-y-auto">
                  {(duplicateData.verified_duplicates || []).map((dup) => (
                    <div key={dup.action_id} className="p-2 rounded border border-emerald-800/40 bg-slate-950/70 text-[11px]">
                      <span className="font-mono text-cyan-300">{dup.action_id}</span> ({dup.customer}) → supersedes into{" "}
                      <span className="font-mono text-emerald-300">{dup.superseding_action_id}</span>
                      <div className="text-slate-400 text-[10px]">{dup.title}</div>
                    </div>
                  ))}
                  <div className="flex flex-wrap items-center gap-2 pt-2">
                    <input
                      type="text"
                      value={duplicateNotes}
                      onChange={(e) => setDuplicateNotes(e.target.value)}
                      placeholder="Mandatory review notes (>= 5 chars) to consolidate verified duplicates..."
                      className="flex-1 min-w-[240px] px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 text-[11px]"
                    />
                    <button
                      type="button"
                      onClick={handleConsolidateDuplicates}
                      disabled={consolidatingDuplicates}
                      className="px-3 py-1.5 rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-50 text-white text-[11px] font-semibold"
                    >
                      {consolidatingDuplicates ? "Consolidating..." : "Consolidate Verified Duplicates"}
                    </button>
                  </div>
                </div>
              )}
              {((duplicateData.partial_overlaps || []).length > 0 || (duplicateData.uncertain_records || []).length > 0) && (
                <div className="text-[11px] text-amber-300 font-mono">
                  {(duplicateData.partial_overlaps || []).length + (duplicateData.uncertain_records || []).length} uncertain/partial item(s) intentionally kept OPEN to prevent evidence or coverage loss.
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* View Mode: Grouped Actions */}
      {viewMode === "grouped" && (
        <div className="space-y-2 text-xs" data-testid="grouped-actions-view">
          {workloadMetrics && (
            <div className="p-2.5 rounded border border-slate-800 bg-slate-900/60 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-slate-300">
              <span>
                Raw Open: <strong>{String((workloadMetrics.grouping_and_deduplication as Record<string, unknown>)?.raw_open_actions ?? 0)}</strong> •
                Grouped Units: <strong>{String((workloadMetrics.grouping_and_deduplication as Record<string, unknown>)?.grouped_equivalent_clusters ?? 0)}</strong> •
                Est. Benefiting Incidents: <strong>{String((workloadMetrics.grouping_and_deduplication as Record<string, unknown>)?.estimated_total_benefiting_incidents ?? 0)}</strong>
              </span>
              <span className="text-emerald-300">
                Measured Re-Evaluated: <strong>{String((workloadMetrics.measured_verdict_impact as Record<string, unknown>)?.re_evaluated_incidents ?? 0)}</strong>
              </span>
            </div>
          )}
          {isAdmin && (
            <div className="p-2.5 rounded border border-slate-800 bg-slate-900/70 flex flex-wrap items-center gap-2 text-[11px]">
              <input
                type="text"
                value={batchReason}
                onChange={(e) => setBatchReason(e.target.value)}
                placeholder="Batch review notes (>= 5 chars)..."
                className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 min-w-[200px] flex-1"
              />
              <input
                type="text"
                value={batchEvidenceRef}
                onChange={(e) => setBatchEvidenceRef(e.target.value)}
                placeholder="Authoritative ticket / evidence ref (for org groups)..."
                className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 min-w-[200px]"
              />
              <input
                type="text"
                value={batchSource}
                onChange={(e) => setBatchSource(e.target.value)}
                placeholder="Source (e.g. ITSM_CMDB)"
                className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 w-32"
              />
              <label className="inline-flex items-center gap-1 text-slate-300">
                <input type="checkbox" checked={batchAttest} onChange={(e) => setBatchAttest(e.target.checked)} />
                Attest Org Auth
              </label>
            </div>
          )}
          {workloadGroups.length === 0 ? (
            <div className="p-4 rounded border border-slate-800 bg-slate-900/40 text-center text-slate-400">
              No grouped action clusters available for current filter.
            </div>
          ) : (
            workloadGroups.map((grp) => (
              <div key={grp.equivalence_group} className="p-3 rounded-lg border border-slate-800 bg-slate-900/60 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
                    <span className="px-1.5 py-0.5 rounded bg-indigo-950 border border-indigo-800 text-indigo-200">
                      Tenant: {grp.customer}
                    </span>
                    <span className="px-1.5 py-0.5 rounded bg-amber-950 border border-amber-800 text-amber-200">
                      Score: {grp.max_priority_score}
                    </span>
                    <span className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-cyan-300">
                      {grp.action_count} action(s) • Est. {grp.estimated_benefiting_incidents} incident(s)
                    </span>
                  </div>
                  {isAdmin &&
                    (grp.category === "ORGANIZATIONAL_AUTHORIZATION" || grp.category === "RULE_CONTRACT_CERTIFICATION") && (
                      <button
                        type="button"
                        onClick={() => handleBatchApproveCluster(grp)}
                        className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-white text-[11px] font-semibold"
                      >
                        Safe Batch Approve ({grp.action_count})
                      </button>
                    )}
                </div>
                <div className="font-semibold text-slate-100">{grp.title}</div>
                <div className="text-[11px] text-slate-400">
                  Rule Scope: {grp.rule_scope} • Entity Scope: {grp.entity_scope} • Auth Scope: {grp.authorization_scope}
                </div>
                {grp.why_important && <div className="text-[11px] text-slate-300">{grp.why_important}</div>}
              </div>
            ))
          )}
        </div>
      )}

      {/* Priority Queue & Resolution History Cards */}
      {(viewMode === "queue" || viewMode === "history") && (
        visibleActions.length === 0 ? (
          <div className="p-6 rounded-lg border border-slate-800 bg-slate-900/40 text-center text-xs text-slate-400">
            {loading ? "Loading unified actions..." : "No actions match the selected filters."}
          </div>
        ) : (
          <div className="space-y-2.5">
            {visibleActions.map((a) => {
              const guided = a.guided_workflow;
              const draft = initAssistedDraft(a);
              const isDeployGate = a.category === "DEPLOYMENT_APPROVAL";
              const affIncs = a.affected_incidents || [];
              return (
                <div key={a.action_id} className="p-3 rounded-lg border border-slate-800 bg-slate-900/60 space-y-2 text-xs">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-cyan-300">
                          {a.action_id}
                        </span>
                        <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-amber-950 border border-amber-800 text-amber-300">
                          {a.priority} {typeof a.priority_score === "number" ? `(Score ${a.priority_score})` : ""}
                        </span>
                        <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-indigo-950 border border-indigo-800 text-indigo-300">
                          Tenant: {a.tenant}
                        </span>
                        <span className="font-mono text-[10px] text-slate-400">{a.category}</span>
                        {a.permission_control?.separate_permission_required && (
                          <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-rose-950 border border-rose-800 text-rose-200 inline-flex items-center gap-1">
                            <ShieldAlert className="w-3 h-3" /> Separate Security/Deploy Permission
                          </span>
                        )}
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
                      {a.why_important && (
                        <p className="text-[11px] text-cyan-200/90 mt-0.5">{a.why_important}</p>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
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
                        className="px-2.5 py-1 rounded border border-cyan-800 bg-cyan-950/60 hover:bg-cyan-900 text-cyan-200 text-[11px] font-semibold inline-flex items-center gap-1"
                      >
                        Open Target View <ExternalLink className="w-3 h-3" />
                      </Link>
                    </div>
                  </div>

                  {/* Blocker, Evidence, Recommendation, Completion Criteria */}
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
                    <div className="min-w-0 break-words [overflow-wrap:anywhere] font-mono text-[10px] text-slate-400 md:col-span-2">
                      Role: {a.responsible_role} • Estimated Benefit: {a.estimated_benefiting_incidents ?? a.incident_coverage_impact ?? 0} incident(s) (estimate) • Rules: {(a.affected_rules || []).slice(0, 4).join(", ") || "N/A"}
                    </div>
                  </div>

                  {/* Direct Navigation to Affected Incidents */}
                  {affIncs.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono">
                      <span className="text-slate-500">Affected Incidents:</span>
                      {affIncs.slice(0, 8).map((incId) => (
                        <Link
                          key={incId}
                          href={`/ai-triage-workbench/${encodeURIComponent(incId)}`}
                          prefetch={false}
                          className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 hover:border-cyan-600 text-cyan-300"
                        >
                          #{incId}
                        </Link>
                      ))}
                      {affIncs.length > 8 && <span className="text-slate-500">+{affIncs.length - 8} more</span>}
                    </div>
                  )}

                  {/* Recovery Provenance & Measured Verdict Impact */}
                  {(a.recovery_provenance || a.measured_improvement) && (
                    <div className="p-2 rounded border border-slate-800 bg-slate-950/60 text-[10px] font-mono space-y-1">
                      {a.recovery_provenance && (
                        <div className="text-slate-300">
                          Recovery Provenance: outcome=<strong>{a.recovery_provenance.outcome}</strong> • checked=[{(a.recovery_provenance.sources_checked || []).join(", ")}] • refs=[{(a.recovery_provenance.recovered_evidence_refs || []).slice(0, 4).join(", ") || "none"}]
                        </div>
                      )}
                      {a.measured_improvement && (
                        <div className="text-emerald-300">
                          Measured Verdict Impact ({a.measured_improvement.impact_basis}): re-evaluated={a.measured_improvement.re_evaluated_count ?? 0} • sufficiency Δ={a.measured_improvement.evidence_sufficiency_delta ?? 0} • definitive coverage Δ={a.measured_improvement.definitive_verdict_coverage_delta ?? 0}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Assisted Organizational Intelligence Workflow */}
                  {isAdmin && a.status === "OPEN" && guided && (
                    <div className="pt-1 border-t border-slate-800/70 space-y-2">
                      <button
                        type="button"
                        onClick={() => setExpandedAssistedId(expandedAssistedId === a.action_id ? null : a.action_id)}
                        className="px-2.5 py-1 rounded border border-indigo-700/70 bg-indigo-950/50 hover:bg-indigo-900/60 text-indigo-200 text-[11px] font-semibold"
                      >
                        {expandedAssistedId === a.action_id ? "Hide Guided Authorization Workflow" : "Open Guided Authorization Workflow"}
                      </button>
                      {expandedAssistedId === a.action_id && (
                        <div className="p-2.5 rounded border border-indigo-800/60 bg-slate-950/80 space-y-2 text-[11px]" data-testid="guided-org-workflow">
                          <div className="text-indigo-200 font-semibold">{guided.missing_authorization_evidence}</div>
                          <div className="text-slate-300">{guided.recommended_next_action}</div>
                          {(guided.target_entity_activity_tenant?.observed_entities || []).length > 0 && (
                            <div className="flex flex-wrap gap-2">
                              {(guided.target_entity_activity_tenant?.observed_entities || []).map((ent) => (
                                <label key={ent} className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 font-mono text-[10px]">
                                  <input
                                    type="checkbox"
                                    checked={draft.selectedEntities.includes(ent)}
                                    onChange={() => {
                                      const next = draft.selectedEntities.includes(ent)
                                        ? draft.selectedEntities.filter((x) => x !== ent)
                                        : [...draft.selectedEntities, ent];
                                      updateAssistedDraft(a, { selectedEntities: next });
                                    }}
                                  />
                                  {ent}
                                </label>
                              ))}
                            </div>
                          )}
                          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                            <input
                              type="text"
                              value={draft.evidenceType}
                              onChange={(e) => updateAssistedDraft(a, { evidenceType: e.target.value })}
                              placeholder="Evidence Type (e.g. ITSM_CHANGE_TICKET)"
                              className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                            />
                            <input
                              type="text"
                              value={draft.authoritativeSource}
                              onChange={(e) => updateAssistedDraft(a, { authoritativeSource: e.target.value })}
                              placeholder="Authoritative Source (e.g. ServiceNow CMDB)"
                              className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                            />
                            <input
                              type="text"
                              value={draft.evidenceReference}
                              onChange={(e) => updateAssistedDraft(a, { evidenceReference: e.target.value })}
                              placeholder="Ticket / Evidence Reference (required to approve)"
                              className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                            />
                          </div>
                          <div className="flex flex-wrap items-center gap-2">
                            <label className="text-slate-400">
                              Valid Until:
                              <input
                                type="date"
                                value={draft.validUntil}
                                onChange={(e) => updateAssistedDraft(a, { validUntil: e.target.value })}
                                className="ml-1.5 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                              />
                            </label>
                            <label className="inline-flex items-center gap-1.5 text-slate-200">
                              <input
                                type="checkbox"
                                checked={draft.attestationConfirmed}
                                onChange={(e) => updateAssistedDraft(a, { attestationConfirmed: e.target.checked })}
                              />
                              Confirm human attestation (incident observation alone never authorizes)
                            </label>
                            <label className="inline-flex items-center gap-1.5 text-slate-300">
                              <input
                                type="checkbox"
                                checked={draft.historicalPeriodVerified}
                                onChange={(e) => updateAssistedDraft(a, { historicalPeriodVerified: e.target.checked })}
                              />
                              Verified ticket covered historical incident window
                            </label>
                          </div>
                          <div className="flex flex-wrap items-center gap-2">
                            <button
                              type="button"
                              onClick={() => handleAssistedDecision(a, "YES_AUTHORIZED")}
                              className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-white font-semibold"
                            >
                              Approve Authorization
                            </button>
                            <button
                              type="button"
                              onClick={() => handleAssistedDecision(a, "NO_NOT_AUTHORIZED")}
                              className="px-2.5 py-1 rounded bg-rose-700 hover:bg-rose-600 text-white font-semibold"
                            >
                              Deny (Not Authorized)
                            </button>
                            <button
                              type="button"
                              onClick={() => handleAssistedDecision(a, "UNKNOWN_REQUEST_EVIDENCE")}
                              className="px-2.5 py-1 rounded bg-amber-700 hover:bg-amber-600 text-white font-semibold"
                            >
                              Request Evidence
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Standard Action Resolution + Re-Evaluation Controls */}
                  {a.status === "OPEN" && isAdmin && (
                    <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-slate-800/70">
                      <input
                        type="text"
                        value={notesByAction[a.action_id] || ""}
                        onChange={(e) => setNotesByAction((prev) => ({ ...prev, [a.action_id]: e.target.value }))}
                        placeholder="Supporting evidence / ticket ref / mandatory review notes..."
                        className="flex-1 min-w-[220px] px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200 text-[11px]"
                      />
                      {isDeployGate && (
                        <label className="inline-flex items-center gap-1 text-[11px] text-rose-200">
                          <input
                            type="checkbox"
                            checked={Boolean(deployConfirmByAction[a.action_id])}
                            onChange={(e) =>
                              setDeployConfirmByAction((prev) => ({ ...prev, [a.action_id]: e.target.checked }))
                            }
                          />
                          Confirm Security/Deploy Gate
                        </label>
                      )}
                      <button
                        type="button"
                        onClick={() => handleResolve(a, "RESOLVED")}
                        className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-white text-[11px] font-semibold inline-flex items-center gap-1"
                      >
                        <CheckCircle2 className="w-3 h-3" /> Mark Resolved
                      </button>
                      <button
                        type="button"
                        onClick={() => handleResolve(a, "DISMISSED")}
                        className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] inline-flex items-center gap-1"
                      >
                        <AlertTriangle className="w-3 h-3" /> Dismiss
                      </button>
                      {affIncs.length > 0 && (
                        <button
                          type="button"
                          onClick={() => handleReEvaluate(a.action_id)}
                          disabled={reEvaluatingId === a.action_id}
                          className="px-2.5 py-1 rounded bg-indigo-700 hover:bg-indigo-600 disabled:opacity-50 text-white text-[11px] font-semibold inline-flex items-center gap-1"
                        >
                          <Play className="w-3 h-3" />
                          {reEvaluatingId === a.action_id ? "Re-evaluating..." : "Re-evaluate Affected Incidents"}
                        </button>
                      )}
                    </div>
                  )}

                  {a.status !== "OPEN" && affIncs.length > 0 && (
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-slate-800/70">
                      <span className="text-[11px] text-slate-400">
                        Resolved by {a.resolved_by || "system"} {a.resolution_notes ? `— ${a.resolution_notes}` : ""}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleReEvaluate(a.action_id)}
                        disabled={reEvaluatingId === a.action_id}
                        className="px-2.5 py-1 rounded bg-indigo-700 hover:bg-indigo-600 disabled:opacity-50 text-white text-[11px] font-semibold inline-flex items-center gap-1"
                      >
                        <Play className="w-3 h-3" />
                        {reEvaluatingId === a.action_id ? "Re-evaluating..." : "Re-evaluate Affected Incidents"}
                      </button>
                    </div>
                  )}

                  {(a.audit_history || []).length > 0 && (
                    <details className="text-[10px] text-slate-400">
                      <summary className="cursor-pointer hover:text-slate-200">
                        Audit History ({a.audit_history?.length ?? 0} event(s))
                      </summary>
                      <ul className="mt-1 space-y-0.5 pl-3 list-disc font-mono">
                        {(a.audit_history || []).map((h, idx) => (
                          <li key={idx}>
                            {h.timestamp} • {h.actor} • {h.event} {h.notes ? `— ${h.notes}` : ""}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                </div>
              );
            })}
          </div>
        )
      )}
    </div>
  );
}

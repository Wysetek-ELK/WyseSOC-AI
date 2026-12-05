"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cpu,
  Database,
  ExternalLink,
  FileText,
  Lock,
  Plus,
  RefreshCw,
  Scale,
  Shield,
  ShieldCheck,
  X,
} from "lucide-react";
import { ais32Api, Ais32ContractSummary, Ais32OrgContextItem } from "@/lib/api";

interface Ais32IntelligencePanelProps {
  variant: "overview" | "accuracy";
  isAdmin: boolean;
  isViewer?: boolean;
  selectedRuleId?: string | null;
}

export function Ais32IntelligencePanel({
  variant,
  isAdmin,
  isViewer = false,
  selectedRuleId,
}: Ais32IntelligencePanelProps) {
  const [overview, setOverview] = useState<Record<string, any> | null>(null);
  const [contracts, setContracts] = useState<Ais32ContractSummary[]>([]);
  const [orgTypes, setOrgTypes] = useState<string[]>([]);
  const [orgItems, setOrgItems] = useState<Ais32OrgContextItem[]>([]);
  const [ais33Plan, setAis33Plan] = useState<Record<string, any> | null>(null);
  const [evalModeA, setEvalModeA] = useState<Record<string, any> | null>(null);
  const [evalModeB, setEvalModeB] = useState<Record<string, any> | null>(null);
  const [threeWayEval, setThreeWayEval] = useState<Record<string, any> | null>(null);
  const [repeatabilitySummary, setRepeatabilitySummary] = useState<{
    runCount: number;
    runKeys: string[];
    totalIncidents: number;
    exactAgreementCount: number;
    agreementPct: number | null;
    stableCorrectCount: number;
    binaryTotal: number;
  } | null>(null);
  const [evidenceGaps, setEvidenceGaps] = useState<{
    cohort_key: string;
    dependencies?: { required_count?: number; resolved_count?: number; unresolved_count?: number };
    organizational_context?: { approved_verified_records?: number };
  } | null>(null);
  const [runKeyInput, setRunKeyInput] = useState("");
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [expandedRuleTable, setExpandedRuleTable] = useState(true);

  // Contract Drawer state
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerDetail, setDrawerDetail] = useState<Record<string, any> | null>(null);
  const [drawerHistory, setDrawerHistory] = useState<Array<Record<string, any>>>([]);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [approvingContract, setApprovingContract] = useState(false);
  const [contractReviewNote, setContractReviewNote] = useState("");

  // Org Context Modal state
  const [orgModalOpen, setOrgModalOpen] = useState(false);
  const [newCustomer, setNewCustomer] = useState("DEFAULT");
  const [newType, setNewType] = useState("AUTHORIZED_SCANNER");
  const [newValue, setNewValue] = useState("");
  const [newPattern, setNewPattern] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newEvidence, setNewEvidence] = useState("");
  const [newValidUntil, setNewValidUntil] = useState("");
  const [newAllowedRules, setNewAllowedRules] = useState("");
  const [orgTenantFilter, setOrgTenantFilter] = useState("ALL");
  const [orgStatusFilter, setOrgStatusFilter] = useState("ALL");
  const [savingOrg, setSavingOrg] = useState(false);
  const [discoveringOrg, setDiscoveringOrg] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const ov = await ais32Api.getOverview();
      setOverview(ov);
      setAis33Plan(ov?.ais33_readiness || null);

      if (variant === "overview") {
        const [cRes, tRes, oRes] = await Promise.all([
          ais32Api.listContracts(),
          ais32Api.getOrgContextTypes(),
          ais32Api.listOrgContext(),
        ]);
        setContracts(cRes.items || []);
        setOrgTypes(tRes.supported_types || []);
        setOrgItems(oRes.items || []);
      } else {
        const latest = ov?.latest_run_summary;
        if (latest?.run_key) {
          setRunKeyInput(latest.run_key);
          try {
            const ev = await ais32Api.evaluateRun(latest.run_key, latest.mode);
            if (latest.mode === "MODE_A") setEvalModeA(ev);
            else setEvalModeB(ev);
            if (isAdmin && ev?.cohort_key) {
              ais32Api.getContextDependencyGaps(ev.cohort_key).then(setEvidenceGaps).catch(() => {});
            }
          } catch {
            // Non-fatal if latest run eval restricted to Admin
          }
        }
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not load AIS 3.2 intelligence metadata");
    } finally {
      setLoading(false);
    }
  }, [variant]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleOpenContract = async (ruleId: string) => {
    setDrawerOpen(true);
    setDrawerLoading(true);
    setContractReviewNote("");
    try {
      const [d, h] = await Promise.all([
        ais32Api.getContractDetail(ruleId),
        ais32Api.getContractHistory(ruleId).catch(() => ({ history: [] })),
      ]);
      setDrawerDetail(d);
      setDrawerHistory(h.history || []);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load dynamic rule contract");
    } finally {
      setDrawerLoading(false);
    }
  };

  const handleContractAction = async (
    ruleId: string,
    action: "APPROVE" | "REJECT" | "REQUEST_CORRECTION"
  ) => {
    setApprovingContract(true);
    try {
      const updated = await ais32Api.saveContract(ruleId, {
        overrides: {},
        approve: action === "APPROVE",
        action,
        review_notes: contractReviewNote.trim(),
      });
      setDrawerDetail((prev) => ({ ...(prev || {}), ...updated }));
      const h = await ais32Api.getContractHistory(ruleId).catch(() => ({ history: [] }));
      setDrawerHistory(h.history || []);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || `Contract ${action.toLowerCase()} failed`);
    } finally {
      setApprovingContract(false);
    }
  };

  const handleCreateOrgContext = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newValue.trim()) return;
    setSavingOrg(true);
    try {
      const rulesScope = newAllowedRules
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const metaPayload: Record<string, any> = {};
      if (newEvidence.trim()) metaPayload.supporting_evidence = newEvidence.trim();
      if (rulesScope.length > 0) metaPayload.allowed_rules = rulesScope;
      await ais32Api.createOrgContext({
        customer: newCustomer.trim() || "DEFAULT",
        context_type: newType,
        context_value: newValue.trim(),
        match_pattern: newPattern.trim() || newValue.trim(),
        description: newDesc.trim(),
        valid_until: newValidUntil.trim() ? new Date(newValidUntil).toISOString() : null,
        metadata_json: metaPayload,
        auto_approve: isAdmin,
      });
      setNewValue("");
      setNewPattern("");
      setNewDesc("");
      setNewEvidence("");
      setNewValidUntil("");
      setNewAllowedRules("");
      const oRes = await ais32Api.listOrgContext();
      setOrgItems(oRes.items || []);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to create organizational context");
    } finally {
      setSavingOrg(false);
    }
  };

  const handleDecideOrg = async (id: string, action: "APPROVE" | "REJECT" | "REVOKE" | "UNKNOWN") => {
    try {
      await ais32Api.decideOrgContext(id, { action });
      const oRes = await ais32Api.listOrgContext();
      setOrgItems(oRes.items || []);
    } catch (err: any) {
      setErrorMsg(err?.message || "Decision update failed");
    }
  };

  const handleDiscoverOrgProposals = async () => {
    setDiscoveringOrg(true);
    setErrorMsg(null);
    try {
      await ais32Api.discoverOrgContextProposals("AIS_4_1_DEV20");
      const oRes = await ais32Api.listOrgContext();
      setOrgItems(oRes.items || []);
    } catch (err: any) {
      setErrorMsg(err?.message || "Auto-discovery of proposed context failed");
    } finally {
      setDiscoveringOrg(false);
    }
  };

  const handleThresholdDecision = async (decision: "APPROVE" | "REVOKE") => {
    try {
      await ais32Api.decideAcceptanceThresholds({
        decision,
        notes: decision === "APPROVE" ? "Owner sign-off via Agent Intelligence Studio UI" : "Revoked via Agent Intelligence Studio UI",
      });
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || `Threshold ${decision.toLowerCase()} failed`);
    }
  };

  const formatMetricPct = (val: unknown, metricsObj?: Record<string, any>) => {
    if (val === null || val === undefined) {
      if (metricsObj && Number(metricsObj.binary_gt_incidents || 0) > 0 && Number(metricsObj.conclusive_decisions || 0) === 0) {
        return "N/A";
      }
      return "N/A — insufficient certified ground truth";
    }
    return `${val}%`;
  };

  const handleEvaluateRunKey = async () => {
    if (!runKeyInput.trim()) return;
    setErrorMsg(null);
    setRepeatabilitySummary(null);
    try {
      const keys = runKeyInput.split(",").map((s) => s.trim()).filter(Boolean);
      const rk = keys[0];
      const [resA, resB, res3] = await Promise.allSettled([
        ais32Api.evaluateRun(rk, "MODE_A"),
        ais32Api.evaluateRun(rk, "MODE_B"),
        ais32Api.evaluateThreeWay(rk),
      ]);
      if (resA.status === "fulfilled") setEvalModeA(resA.value);
      if (resB.status === "fulfilled") {
        setEvalModeB(resB.value);
        if (isAdmin && resB.value?.cohort_key) {
          ais32Api.getContextDependencyGaps(resB.value.cohort_key).then(setEvidenceGaps).catch(() => {});
        }
      }
      if (res3.status === "fulfilled") setThreeWayEval(res3.value);
      if (keys.length >= 2 && resB.status === "fulfilled") {
        const extraRuns = await Promise.allSettled(
          keys.slice(1).map((k) => ais32Api.evaluateRun(k, "MODE_B"))
        );
        const allModeB = [resB.value, ...extraRuns.filter((r): r is PromiseFulfilledResult<Record<string, any>> => r.status === "fulfilled").map((r) => r.value)];
        if (allModeB.length >= 2) {
          const byFid: Record<string, string[]> = {};
          const gtByFid: Record<string, string> = {};
          allModeB.forEach((run) => {
            const itemsList = (run.incident_results || []) as Array<{
              fortisiem_incident_id?: string;
              validated_verdict?: string;
              human_gt_verdict?: string;
            }>;
            itemsList.forEach((it) => {
              const fid = String(it.fortisiem_incident_id || "");
              if (!fid) return;
              byFid[fid] = byFid[fid] || [];
              byFid[fid].push(String(it.validated_verdict || "REQUIRES_ATTENTION"));
              if (it.human_gt_verdict) gtByFid[fid] = String(it.human_gt_verdict);
            });
          });
          const fids = Object.keys(byFid);
          const agreed = fids.filter((f) => new Set(byFid[f]).size === 1).length;
          const binFids = fids.filter((f) => gtByFid[f] === "TRUE_POSITIVE" || gtByFid[f] === "FALSE_POSITIVE");
          const stableCorrect = binFids.filter((f) => byFid[f].length === allModeB.length && byFid[f].every((v) => v === gtByFid[f])).length;
          setRepeatabilitySummary({
            runCount: allModeB.length,
            runKeys: allModeB.map((r) => r.run_key),
            totalIncidents: fids.length,
            exactAgreementCount: agreed,
            agreementPct: fids.length > 0 ? Math.round((agreed / fids.length) * 10000) / 100 : null,
            stableCorrectCount: stableCorrect,
            binaryTotal: binFids.length,
          });
        }
      }
      if (resA.status === "rejected" && resB.status === "rejected") {
        setErrorMsg(`No evaluation results found for run key '${rk}'`);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "Run evaluation failed");
    }
  };

  if (loading && !overview) {
    return (
      <div className="p-3 rounded-xl border border-slate-800 bg-slate-900/50 text-xs text-slate-400 flex items-center gap-2">
        <RefreshCw className="w-3.5 h-3.5 animate-spin text-cyan-400" />
        Loading AIS 3.2 Universal Rule Intelligence...
      </div>
    );
  }

  return (
    <div className="space-y-3" data-testid={`ais32-panel-${variant}`}>
      {errorMsg && (
        <div className="p-2.5 rounded-lg border border-rose-800/70 bg-rose-950/30 text-xs text-rose-300 flex items-center justify-between">
          <span>{errorMsg}</span>
          <button type="button" onClick={() => setErrorMsg(null)} className="text-rose-200 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {variant === "overview" && (
        <>
          {/* Compact AIS 3.2 Overview Strip */}
          <div className="p-3.5 rounded-xl border border-slate-800 bg-slate-950/80 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-2">
              <div className="flex items-center gap-2">
                <Scale className="w-4 h-4 text-cyan-400" />
                <span className="text-xs font-bold text-slate-100">
                  AIS 3.2 Universal Rule Intelligence Overview
                </span>
                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-cyan-950/70 border border-cyan-800/70 text-cyan-300">
                  Engine {overview?.engine_version || "3.2.0"} • Validator {overview?.validator_version || "3.2.0"}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setOrgModalOpen(true)}
                  className="px-2.5 py-1 rounded-md border border-indigo-700/70 bg-indigo-950/60 hover:bg-indigo-900/70 text-indigo-200 text-[11px] font-semibold flex items-center gap-1"
                >
                  <Building2 className="w-3.5 h-3.5" />
                  Org Context ({orgItems.filter((i) => i.approval_status === "APPROVED").length} approved)
                </button>
                <button
                  type="button"
                  onClick={loadAll}
                  className="p-1.5 rounded-md border border-slate-800 bg-slate-900 hover:bg-slate-800 text-slate-300"
                  title="Refresh AIS 3.2 overview"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-6 gap-2 text-xs">
              <div className="p-2 rounded-lg bg-slate-900/80 border border-slate-800">
                <span className="text-[10px] text-slate-400 block">Live Model Status</span>
                <strong className={`font-mono text-xs ${overview?.live_model_status?.online ? "text-emerald-300" : "text-amber-300"}`}>
                  {overview?.live_model_status?.online ? "ONLINE" : "OFFLINE / UNVERIFIED"}
                </strong>
                <span className="text-[10px] text-slate-500 block truncate" title={overview?.live_model_status?.model_name}>
                  {overview?.live_model_status?.model_name || "Qwen/Qwen3-14B-AWQ"}
                </span>
              </div>
              <div className="p-2 rounded-lg bg-slate-900/80 border border-slate-800">
                <span className="text-[10px] text-slate-400 block">Rule Readiness</span>
                <strong className="font-mono text-sm text-cyan-300">
                  {overview?.rule_contract_readiness?.executable_ast_supported ?? overview?.mapped_rules ?? 0} / {overview?.total_rules ?? 0}
                </strong>
                <span className="text-[10px] text-slate-500 block">
                  {overview?.approved_contracts ?? 0} Appr / {overview?.provisional_contracts ?? 0} Prov
                </span>
              </div>
              <div className="p-2 rounded-lg bg-slate-900/80 border border-slate-800">
                <span className="text-[10px] text-slate-400 block">Benchmark Cohort</span>
                <strong className="font-mono text-xs text-slate-100 truncate block">
                  {overview?.benchmark_cohort || "AIS_2_6E_FROZEN_20"}
                </strong>
                <span className="text-[10px] text-slate-500 block">
                  {overview?.latest_three_way_summary?.executed_at
                    ? `Last live: ${String(overview.latest_three_way_summary.executed_at).slice(0, 10)}`
                    : "Last live: Not measured"}
                </span>
              </div>
              <div className="p-2 rounded-lg bg-slate-900/80 border border-slate-800">
                <span className="text-[10px] text-slate-400 block">3-Way Selective Acc</span>
                <strong className="font-mono text-xs text-emerald-300 block">
                  {overview?.latest_three_way_summary
                    ? `A:${formatMetricPct(overview.latest_three_way_summary.mode_a_standalone?.selective_binary_accuracy_pct ?? overview.latest_three_way_summary.mode_a_standalone?.conclusive_accuracy_pct, overview.latest_three_way_summary.mode_a_standalone)} (${overview.latest_three_way_summary.mode_a_standalone?.denominator_labels?.selective_binary_accuracy ?? "N/A"}) C:${formatMetricPct(overview.latest_three_way_summary.mode_c_governed_hybrid?.selective_binary_accuracy_pct ?? overview.latest_three_way_summary.mode_c_governed_hybrid?.conclusive_accuracy_pct, overview.latest_three_way_summary.mode_c_governed_hybrid)} (${overview.latest_three_way_summary.mode_c_governed_hybrid?.denominator_labels?.selective_binary_accuracy ?? "N/A"})`
                    : "Not measured"}
                </strong>
                <span className="text-[10px] text-slate-500 block">
                  {overview?.latest_three_way_summary
                    ? `Full Cov:${overview.latest_three_way_summary.mode_c_governed_hybrid?.full_cohort_decision_coverage_pct ?? overview.latest_three_way_summary.mode_c_governed_hybrid?.decision_coverage_pct ?? "N/A"}% (${overview.latest_three_way_summary.mode_c_governed_hybrid?.denominator_labels?.full_cohort_decision_coverage ?? "N/A"}) • Fail:${overview.latest_three_way_summary.mode_b_hybrid_llm?.failed_inference_requests ?? 0} (Ovfl:${overview.latest_three_way_summary.mode_b_hybrid_llm?.context_budget_rejection_count ?? 0})`
                    : "Cov / Yield: Not measured"}
                </span>
              </div>
              <div className="p-2 rounded-lg bg-slate-900/80 border border-slate-800">
                <span className="text-[10px] text-slate-400 block">Governance &amp; Holdouts</span>
                <strong className="font-mono text-xs text-indigo-300 block">
                  {overview?.latest_three_way_summary?.governance_effectiveness
                    ? `Fix:${overview.latest_three_way_summary.governance_effectiveness.incorrect_verdicts_corrected ?? 0} Hold:${overview.latest_three_way_summary.governance_effectiveness.assessments_held ?? 0}`
                    : "Gov: Not measured"}
                </strong>
                <span className="text-[10px] text-slate-500 block">
                  AIS 2.6e ({overview?.protected_cohorts?.AIS_2_6E_FROZEN_20?.item_count ?? 0}) Locked
                </span>
              </div>
              <div className="p-2 rounded-lg bg-slate-900/80 border border-slate-800">
                <span className="text-[10px] text-slate-400 block">Acceptance Status</span>
                <strong className={`font-mono text-xs ${overview?.latest_three_way_summary ? "text-cyan-300" : "text-amber-300"}`}>
                  {overview?.overall_acceptance_status || "Not measured"}
                </strong>
                <span className="text-[10px] text-slate-500 block">Advisory only (HITL)</span>
              </div>
            </div>

            {/* Compact AIS 3.5 4-Step Pilot Readiness Checklist (Strictly Authoritative Backend State) */}
            {(overview?.org_context_readiness || overview?.pilot_certification_readiness) && (
              <div className="space-y-2 border-t border-slate-800/80 pt-2">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-[11px]">
                  <div className="p-2 rounded-lg bg-slate-900/60 border border-slate-800">
                    <span className="text-[10px] text-slate-400 block">Org Context Registry</span>
                    <strong className="font-mono text-slate-100">
                      {overview?.org_context_readiness?.approved ?? 0} Approved
                    </strong>
                    <span className="text-[10px] text-slate-500 block">
                      {overview?.org_context_readiness?.pending ?? 0} Pending • {overview?.org_context_readiness?.expired ?? 0} Expired
                    </span>
                  </div>
                  <div className="p-2 rounded-lg bg-slate-900/60 border border-slate-800">
                    <span className="text-[10px] text-slate-400 block">Pilot Blind Certification (GT-3)</span>
                    <strong className="font-mono text-slate-100">
                      {overview?.pilot_certification_readiness?.gt3_certified ?? 0} / {overview?.pilot_certification_readiness?.cohort_size ?? 0} Certified
                    </strong>
                    <span className="text-[10px] text-slate-500 block">
                      1st:{overview?.pilot_certification_readiness?.first_reviews_completed ?? 0} • 2nd:{overview?.pilot_certification_readiness?.second_reviews_completed ?? 0} • Disagr:{overview?.pilot_certification_readiness?.disagreements ?? 0}
                    </span>
                  </div>
                  <div className="p-2 rounded-lg bg-slate-900/60 border border-slate-800">
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-[10px] text-slate-400 block">AIS 3.5 Pilot Benchmark Readiness</span>
                      {isAdmin && (
                        <button
                          type="button"
                          onClick={() =>
                            handleThresholdDecision(
                              overview?.threshold_approval_status === "APPROVED" ? "REVOKE" : "APPROVE"
                            )
                          }
                          className="text-[10px] px-1.5 py-0.5 rounded border border-slate-700 bg-slate-800 hover:bg-slate-700 text-cyan-300"
                        >
                          {overview?.threshold_approval_status === "APPROVED"
                            ? "Revoke Thresholds"
                            : "Approve Thresholds"}
                        </button>
                      )}
                    </div>
                    <strong className={`font-mono ${overview?.ready_for_final_benchmark ? "text-emerald-300" : "text-amber-300"}`}>
                      {overview?.ready_for_final_benchmark ? "READY_FOR_BENCHMARK" : "BLOCKED_PENDING_GATES"}
                    </strong>
                    <span className="text-[10px] text-slate-500 block truncate" title={(overview?.blocking_reasons || []).join("; ")}>
                      Pilot rules:{overview?.pilot_certification_readiness?.pilot_relevant_approved_contracts ?? 0}/{overview?.pilot_certification_readiness?.pilot_relevant_rules ?? 0} • Thresholds:{overview?.threshold_approval_status ?? "PENDING"}
                      {overview?.preregistered_thresholds?.approved_by ? ` (${overview.preregistered_thresholds.approved_by})` : ""}
                    </span>
                  </div>
                </div>

                {/* 4-Step Guided Operational Owner Checklist */}
                <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-[10px]">
                  <div className="p-2 rounded-lg bg-slate-900/40 border border-slate-800/80 flex flex-col justify-between gap-1">
                    <div>
                      <span className="font-semibold text-cyan-300 block">1. Authoritative Rule XML</span>
                      <span className="text-slate-400 block">
                        XML imported: {overview?.xml_import_summary?.xml_imported_rules_count ?? 0} ({overview?.xml_import_summary?.batches_count ?? 0} batches)
                      </span>
                      <span className="text-slate-500 block">
                        Missing pilot defs: {overview?.pilot_certification_readiness?.pilot_relevant_missing_definitions ?? 0}
                      </span>
                    </div>
                    <Link
                      href="/detection-intelligence"
                      className="inline-flex items-center gap-1 text-cyan-400 hover:text-cyan-300 font-semibold"
                    >
                      Open Detection Intelligence <ExternalLink className="w-3 h-3" />
                    </Link>
                  </div>

                  <div className="p-2 rounded-lg bg-slate-900/40 border border-slate-800/80 flex flex-col justify-between gap-1">
                    <div>
                      <span className="font-semibold text-indigo-300 block">2. Org Knowledge Onboarding</span>
                      <span className="text-slate-400 block">
                        {overview?.context_readiness_ok ? "At least 1 approved record" : "No approved records yet"}
                      </span>
                      <span className="text-slate-500 block">
                        Scanners, allowlists &amp; exceptions required before pilot
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setOrgModalOpen(true)}
                      className="inline-flex items-center gap-1 text-indigo-300 hover:text-indigo-200 font-semibold text-left"
                    >
                      Manage Org Knowledge <ExternalLink className="w-3 h-3" />
                    </button>
                  </div>

                  <div className="p-2 rounded-lg bg-slate-900/40 border border-slate-800/80 flex flex-col justify-between gap-1">
                    <div>
                      <span className="font-semibold text-amber-300 block">3. Blind GT-3 Certification</span>
                      <span className="text-slate-400 block">
                        {overview?.human_certification_ok ? "Dual blind review complete" : `${overview?.pilot_certification_readiness?.pending_reviews ?? 0} pilot items pending GT-3`}
                      </span>
                      <span className="text-slate-500 block">
                        Zero historical labels exposed during review
                      </span>
                    </div>
                    <Link
                      href="/human-review-queue"
                      className="inline-flex items-center gap-1 text-amber-300 hover:text-amber-200 font-semibold"
                    >
                      Open Blind Review Queue <ExternalLink className="w-3 h-3" />
                    </Link>
                  </div>

                  <div className="p-2 rounded-lg bg-slate-900/40 border border-slate-800/80 flex flex-col justify-between gap-1">
                    <div>
                      <span className="font-semibold text-slate-200 block">4. Protected Pilot Gate</span>
                      <span className="text-slate-400 block">
                        {overview?.ready_for_final_benchmark ? "All readiness gates satisfied" : "Locked (owner sign-off & GT-3 needed)"}
                      </span>
                      <span className="text-slate-500 block truncate" title={(overview?.pilot_certification_readiness?.pilot_rule_ids || []).join(", ")}>
                        Rules: {(overview?.pilot_certification_readiness?.pilot_rule_ids || []).length} pilot rule(s)
                      </span>
                    </div>
                    <span className="inline-flex items-center gap-1 font-mono text-slate-400">
                      <Lock className="w-3 h-3" />
                      {overview?.ready_for_final_benchmark ? "UNLOCKED" : "FAIL-CLOSED LOCKED"}
                    </span>
                  </div>
                </div>
              </div>
            )}

            {/* Compact Rule Intelligence Table */}
            <div className="border-t border-slate-800/80 pt-2">
              <button
                type="button"
                onClick={() => setExpandedRuleTable((v) => !v)}
                className="w-full flex items-center justify-between text-xs font-semibold text-slate-200 hover:text-cyan-300 py-1"
              >
                <span className="flex items-center gap-1.5">
                  <FileText className="w-3.5 h-3.5 text-cyan-400" />
                  Rule Intelligence &amp; Dynamic Contracts ({contracts.length} synchronized FortiSIEM rules)
                </span>
                {expandedRuleTable ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              </button>

              {expandedRuleTable && (
                <div className="mt-2 overflow-x-auto max-h-72 overflow-y-auto rounded-lg border border-slate-800">
                  <table className="w-full text-left text-[11px] border-collapse">
                    <thead className="sticky top-0 bg-slate-900 text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="p-2">FortiSIEM Rule</th>
                        <th className="p-2">Archetype</th>
                        <th className="p-2">Contract</th>
                        <th className="p-2">Mandatory Evidence</th>
                        <th className="p-2">Org Context Needed</th>
                        <th className="p-2">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70 text-slate-300">
                      {contracts.map((c) => {
                        const isSelected = selectedRuleId && (c.fortisiem_rule_id === selectedRuleId || c.rule_db_id === selectedRuleId);
                        return (
                          <tr key={c.rule_db_id} className={isSelected ? "bg-cyan-950/30" : "hover:bg-slate-900/50"}>
                            <td className="p-2 font-medium text-slate-200 max-w-xs truncate" title={c.fortisiem_rule_id}>
                              {c.rule_name}
                              <span className="block text-[10px] font-mono text-slate-500">{c.fortisiem_rule_id}</span>
                            </td>
                            <td className="p-2 font-mono">
                              <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-cyan-300 text-[10px]">
                                {c.rule_archetype}
                              </span>
                            </td>
                            <td className="p-2 font-mono text-[10px]">
                              <span
                                className={`px-1.5 py-0.5 rounded border ${
                                  c.approval_state === "APPROVED"
                                    ? "bg-emerald-950/70 border-emerald-800 text-emerald-300"
                                    : "bg-amber-950/60 border-amber-800 text-amber-300"
                                }`}
                              >
                                {c.approval_state} v{c.contract_version}
                              </span>
                            </td>
                            <td className="p-2 font-mono text-[10px] text-slate-400 max-w-[180px] truncate">
                              {(c.mandatory_evidence_fields || []).slice(0, 3).join(", ") || "None"}
                            </td>
                            <td className="p-2 font-mono text-[10px] text-slate-400 max-w-[180px] truncate">
                              {(c.approved_organizational_context_types || []).slice(0, 2).join(", ") || "None"}
                            </td>
                            <td className="p-2">
                              <button
                                type="button"
                                onClick={() => handleOpenContract(c.fortisiem_rule_id)}
                                className="px-2 py-0.5 rounded border border-cyan-800 bg-cyan-950/60 hover:bg-cyan-900 text-cyan-200 text-[10px] font-semibold"
                              >
                                Inspect Contract
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </>
      )}

      {variant === "accuracy" && (
        <div className="p-4 rounded-xl border border-slate-800 bg-slate-950/80 space-y-3" data-testid="ais32-accuracy-evaluation">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
            <div className="flex items-center gap-2">
              <Activity className="w-4 h-4 text-emerald-400" />
              <span className="text-xs font-bold text-slate-100">
                AIS 3.2 Paired Evaluation — Mode A (Baseline) vs Mode B (Rule-Aware)
              </span>
              <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-950/70 border border-amber-800 text-amber-300">
                Candidate Benchmark Only — Production Policy Isolated (Not GT-3 Certified)
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              <input
                type="text"
                value={runKeyInput}
                onChange={(e) => setRunKeyInput(e.target.value)}
                placeholder="Run Key(s) (comma-sep for repeatability)"
                className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs font-mono text-slate-200 w-60"
              />
              <button
                type="button"
                onClick={handleEvaluateRunKey}
                className="px-2.5 py-1 rounded bg-cyan-700 hover:bg-cyan-600 text-white text-xs font-semibold"
              >
                Load Run
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            {[
              { label: "Mode A — Neutral Baseline", data: evalModeA, metricsOverride: threeWayEval?.mode_a_standalone },
              { label: "Mode B — Universal Rule-Aware Engine", data: evalModeB, metricsOverride: threeWayEval?.mode_b_hybrid_llm, validatedOverride: threeWayEval?.mode_b_validated_app },
              { label: "Mode C — Governed Hybrid Intelligence", data: evalModeB, metricsOverride: threeWayEval?.mode_c_governed_hybrid || evalModeB?.effective_operational_metrics },
            ].map((slot) => {
              const rawM = slot.metricsOverride || slot.data?.raw_llm_metrics;
              const valM = (slot as any).validatedOverride || slot.data?.validated_app_metrics;
              const effM = slot.data?.effective_operational_metrics;
              const displayMetrics = slot.label.startsWith("Mode C") ? effM || rawM : (slot.label.startsWith("Mode B") ? valM || rawM : rawM);
              return (
                <div key={slot.label} className="p-3 rounded-lg border border-slate-800 bg-slate-900/70 space-y-2">
                  <div className="flex items-center justify-between">
                    <strong className="text-slate-200">{slot.label}</strong>
                    <span className="text-[10px] font-mono text-slate-400">
                      {slot.data ? slot.data.run_key : "No run loaded"}
                    </span>
                  </div>
                  {slot.data ? (
                    <div className="space-y-2">
                      <div className="overflow-x-auto">
                        <table className="w-full text-[11px] font-mono text-left">
                          <thead>
                            <tr className="text-slate-400 border-b border-slate-800">
                              <th className="py-1">Layer</th>
                              <th className="py-1">Cov%</th>
                              <th className="py-1">Conc Acc%</th>
                              <th className="py-1">Yield%</th>
                              <th className="py-1">TP / FP Rec%</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-800/60 text-slate-200">
                            {[
                              { name: "Raw LLM", m: rawM },
                              { name: "Validated App", m: valM },
                              { name: "Effective Op", m: effM },
                            ].map((row) => (
                              <tr key={row.name}>
                                <td className="py-1 font-sans">{row.name}</td>
                                <td className="py-1">{row.m?.decision_coverage_pct ?? "N/A"}</td>
                                <td className="py-1">{row.m?.conclusive_accuracy_pct ?? "N/A"}</td>
                                <td className="py-1">{row.m?.end_to_end_correct_binary_rate_pct ?? "N/A"}</td>
                                <td className="py-1">
                                  {row.m?.tp_recall_all_tps_pct ?? "N/A"} / {row.m?.fp_recall_all_fps_pct ?? "N/A"}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      <div className="grid grid-cols-2 gap-1.5 text-[10px] font-mono text-slate-300 pt-1 border-t border-slate-800/70">
                        <div>Sample N: <span className="text-white">{displayMetrics?.human_certified_sample_count ?? displayMetrics?.total_eligible_incidents ?? "N/A"}</span></div>
                        <div>Selective Acc: <span className="text-emerald-300">{displayMetrics?.selective_binary_accuracy_pct != null ? `${displayMetrics.selective_binary_accuracy_pct}%` : (Number(displayMetrics?.binary_gt_incidents || 0) > 0 && Number(displayMetrics?.conclusive_decisions || 0) === 0 ? "N/A (0 binary verdicts)" : "N/A — insufficient certified ground truth")}</span></div>
                        <div>Overall Binary (Yield): <span className="text-cyan-300">{displayMetrics?.binary_label_correct_decision_yield_pct != null ? `${displayMetrics.binary_label_correct_decision_yield_pct}% (${displayMetrics?.denominator_labels?.binary_label_correct_decision_yield ?? "N/A"})` : "N/A"}</span></div>
                        <div>3-Class Overall Acc: <span className="text-cyan-300">{displayMetrics?.three_class_agreement_pct != null ? `${displayMetrics.three_class_agreement_pct}%` : "N/A"}</span></div>
                        <div>TP Prec / Rec / F1: <span className="text-emerald-300">{displayMetrics?.tp_precision_pct != null ? `${displayMetrics.tp_precision_pct}%` : "N/A"} / {displayMetrics?.tp_recall_all_tps_pct != null ? `${displayMetrics.tp_recall_all_tps_pct}%` : "N/A"} / {displayMetrics?.tp_f1_pct != null ? `${displayMetrics.tp_f1_pct}%` : "N/A"}</span></div>
                        <div>Decision Cov: <span className="text-cyan-300">{displayMetrics?.decision_coverage_pct ?? "N/A"}% ({displayMetrics?.denominator_labels?.binary_label_decision_coverage ?? "N/A"})</span></div>
                        <div>Valid Struct: <span className="text-cyan-300">{displayMetrics?.valid_structured_outputs ?? 0}/{displayMetrics?.successful_inference_requests ?? 0} (1st:{displayMetrics?.first_attempt_valid_outputs ?? 0}, Trunc:{displayMetrics?.final_truncations ?? 0})</span></div>
                        <div>Analyst Review: <span className="text-amber-300">{displayMetrics?.analyst_review_rate_pct ?? "N/A"}% (Model:{displayMetrics?.model_abstention_count ?? 0}, Gov:{displayMetrics?.governance_abstention_count ?? 0})</span></div>
                        <div>Upstream Fail: <span className="text-rose-300">{displayMetrics?.failed_inference_requests ?? 0} (Ovfl:{displayMetrics?.context_budget_rejection_count ?? 0})</span></div>
                        <div>HOLD Rate: <span className="text-rose-300">{displayMetrics?.hold_rate_pct ?? "0"}% (Held:{displayMetrics?.governance_hold_count ?? 0}, NotIssued:{displayMetrics?.not_issued_count ?? 0})</span></div>
                        <div>Published: <span className="text-cyan-300">{displayMetrics?.published_verdict_count ?? "N/A"} (Def:{displayMetrics?.published_definitive_verdict_count ?? 0}, Rev:{displayMetrics?.published_analyst_review_count ?? 0})</span></div>
                        <div>Unsupported Claims: <span className="text-slate-200">{displayMetrics?.unsupported_claim_total ?? 0}</span></div>
                        <div>GPU Req / Retries: <span className="text-slate-200">{displayMetrics?.total_gpu_requests ?? displayMetrics?.successful_inference_requests ?? 0} / {displayMetrics?.total_retries ?? 0}</span></div>
                        <div>Max Prompt / Limit: <span className="text-slate-200">{displayMetrics?.max_single_request_prompt_tokens ?? 0} / {displayMetrics?.configured_context_limit ?? 8192}</span></div>
                        <div className="col-span-2">Cumulative Tokens: <span className="text-slate-200">{displayMetrics?.cumulative_tokens ?? ((displayMetrics?.total_prompt_tokens ?? 0) + (displayMetrics?.total_completion_tokens ?? 0))} (P:{displayMetrics?.total_prompt_tokens ?? 0} + C:{displayMetrics?.total_completion_tokens ?? 0})</span></div>
                        <div className="col-span-2">Abstentions (TP/FP/Inc): <span className="text-amber-200">{displayMetrics?.tp_abstentions ?? 0}/{displayMetrics?.fp_abstentions ?? 0}/{displayMetrics?.inconclusive_escalated ?? 0}</span></div>
                      </div>
                    </div>
                  ) : (
                    <p className="text-[11px] text-slate-500">
                      Execute or enter an AIS 3.2/3.2a development run key to inspect separated Raw, Validated, and Governed metrics.
                    </p>
                  )}
                </div>
              );
            })}
          </div>

          {(repeatabilitySummary || evidenceGaps) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px]">
              {repeatabilitySummary && (
                <div className="p-2.5 rounded-lg border border-cyan-900/60 bg-cyan-950/20 text-slate-200 space-y-1">
                  <div className="font-semibold text-cyan-300">
                    Mode B Repeatability ({repeatabilitySummary.runCount} Runs)
                  </div>
                  <div className="font-mono text-[10px]">
                    Exact Agreement: {repeatabilitySummary.exactAgreementCount}/{repeatabilitySummary.totalIncidents} ({repeatabilitySummary.agreementPct}%) • Stable-Correct Binary: {repeatabilitySummary.stableCorrectCount}/{repeatabilitySummary.binaryTotal}
                  </div>
                </div>
              )}
              {evidenceGaps && (
                <div className="p-2.5 rounded-lg border border-amber-900/60 bg-amber-950/20 text-slate-200 space-y-1">
                  <div className="font-semibold text-amber-300">
                    Unresolved Evidence Blockers ({evidenceGaps.cohort_key})
                  </div>
                  <div className="font-mono text-[10px]">
                    FortiSIEM Deps: {evidenceGaps.dependencies?.resolved_count ?? 0}/{evidenceGaps.dependencies?.required_count ?? 0} resolved ({evidenceGaps.dependencies?.unresolved_count ?? 0} missing) • Approved Org Context: {evidenceGaps.organizational_context?.approved_verified_records ?? 0}
                  </div>
                </div>
              )}
            </div>
          )}

          {ais33Plan && (
            <div className="p-2.5 rounded-lg border border-slate-800 bg-slate-900/50 text-[11px] text-slate-300 flex flex-wrap items-center justify-between gap-2">
              <div>
                <strong className="text-cyan-300">AIS 3.3 Fresh Holdout Target:</strong> Independent pilot {ais33Plan.pilot_target_min ?? 20}–{ais33Plan.pilot_target_max ?? 40} previously unseen incidents (scale certification: N&ge;{ais33Plan.recommended_minimum_total}, min {ais33Plan.recommended_min_tp_incidents} TPs), blind human certified, strict SHA-256 &amp; ID isolation.
                {!overview?.ready_for_final_benchmark && (overview?.blocking_reasons || []).length > 0 && (
                  <span className="block text-[10px] text-amber-300 mt-0.5">
                    Final AIS 3.4 benchmark disabled until gates complete: {(overview?.blocking_reasons || []).join(" | ")}
                  </span>
                )}
              </div>
              <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-amber-300">
                {overview?.ready_for_final_benchmark ? "READY_FOR_AIS_3_4" : ais33Plan.status}
              </span>
            </div>
          )}
        </div>
      )}

      {/* Dynamic Rule Contract Inspector Drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 flex justify-end">
          <div className="w-full max-w-xl bg-slate-950 border-l border-slate-800 h-full overflow-y-auto p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-sm font-bold text-slate-100 flex items-center gap-2">
                  <Shield className="w-4 h-4 text-cyan-400" />
                  Dynamic Rule Contract Inspector
                </h3>
                <p className="text-[11px] font-mono text-slate-400">
                  {drawerDetail?.contract_id || "Loading..."}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDrawerOpen(false)}
                className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-300"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {drawerLoading || !drawerDetail ? (
              <div className="text-xs text-slate-400 flex items-center gap-2">
                <RefreshCw className="w-4 h-4 animate-spin" /> Loading contract specification...
              </div>
            ) : (
              <div className="space-y-3 text-xs">
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1">
                  <div className="font-semibold text-slate-100">{drawerDetail.rule_name}</div>
                  <div className="font-mono text-[11px] text-cyan-300">
                    {drawerDetail.rule_archetype} {drawerDetail.secondary_archetype ? `(+ ${drawerDetail.secondary_archetype})` : ""} • Vendor: {drawerDetail.source_vendor}
                  </div>
                  <div className="font-mono text-[10px] text-slate-400">
                    Version {drawerDetail.contract_version} • Approval: {drawerDetail.approval_state} • Contract SHA: {String(drawerDetail.contract_hash || "").slice(0, 16)} • Def SHA: {String(drawerDetail.rule_definition_hash || "").slice(0, 16)}
                  </div>
                </div>

                {drawerDetail.authoritative_definition && (
                  <details className="p-2.5 rounded-lg bg-slate-900/70 border border-slate-800">
                    <summary className="cursor-pointer font-semibold text-slate-300">
                      Authoritative Rule Definition &amp; Support ({drawerDetail.authoritative_definition.support_classification})
                    </summary>
                    <pre className="mt-2 p-2 rounded bg-slate-950 border border-slate-800 text-[10px] font-mono text-slate-300 whitespace-pre-wrap max-h-40 overflow-y-auto">
                      {drawerDetail.authoritative_definition.pattern_logic || drawerDetail.authoritative_definition.raw_rule_text || "No authoritative rule pattern available."}
                    </pre>
                  </details>
                )}

                <div className="p-3 rounded-lg bg-slate-900/70 border border-slate-800 space-y-1">
                  <div className="font-semibold text-slate-300">Detection Objective &amp; Parsed Semantics</div>
                  <p className="text-slate-300 leading-relaxed">{drawerDetail.detection_objective}</p>
                  <div className="font-mono text-[10px] text-slate-400 pt-1">
                    Window: {drawerDetail.time_window || "Unspecified"} • Aggregation: {drawerDetail.aggregation_logic || "None"} • Mandatory Fields: {(drawerDetail.mandatory_evidence_fields || []).join(", ") || "None"}
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-2">
                  <div className="p-2.5 rounded-lg bg-rose-950/20 border border-rose-900/50">
                    <div className="font-semibold text-rose-300 mb-1">TRUE_POSITIVE Criteria</div>
                    <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                      {(drawerDetail.tp_criteria || []).map((c: string, i: number) => <li key={i}>{c}</li>)}
                    </ul>
                  </div>
                  <div className="p-2.5 rounded-lg bg-emerald-950/20 border border-emerald-900/50">
                    <div className="font-semibold text-emerald-300 mb-1">FALSE_POSITIVE Criteria</div>
                    <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                      {(drawerDetail.fp_criteria || []).map((c: string, i: number) => <li key={i}>{c}</li>)}
                    </ul>
                  </div>
                  <div className="p-2.5 rounded-lg bg-amber-950/20 border border-amber-900/50">
                    <div className="font-semibold text-amber-300 mb-1">Authorization, Limitations &amp; Unsupported Semantics</div>
                    <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                      {(drawerDetail.authorization_requirements || []).map((c: string, i: number) => <li key={i}>{c}</li>)}
                      {(drawerDetail.detection_limitations || []).map((c: string, i: number) => <li key={`lim-${i}`} className="text-amber-200">{c}</li>)}
                    </ul>
                  </div>
                </div>

                {isAdmin && !isViewer && (
                  <div className="space-y-2 pt-1 border-t border-slate-800">
                    <input
                      type="text"
                      value={contractReviewNote}
                      onChange={(e) => setContractReviewNote(e.target.value)}
                      placeholder="Reviewer note (optional for approve, recommended for reject/correction)"
                      className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
                    />
                    <div className="grid grid-cols-3 gap-2">
                      <button
                        type="button"
                        disabled={approvingContract || drawerDetail.approval_state === "APPROVED"}
                        onClick={() => handleContractAction(drawerDetail.fortisiem_rule_id, "APPROVE")}
                        className="py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-slate-950 font-bold flex items-center justify-center gap-1"
                      >
                        <ShieldCheck className="w-3.5 h-3.5" />
                        Approve
                      </button>
                      <button
                        type="button"
                        disabled={approvingContract}
                        onClick={() => handleContractAction(drawerDetail.fortisiem_rule_id, "REQUEST_CORRECTION")}
                        className="py-1.5 rounded-lg bg-amber-700 hover:bg-amber-600 disabled:opacity-40 text-white font-semibold"
                      >
                        Request Fix
                      </button>
                      <button
                        type="button"
                        disabled={approvingContract}
                        onClick={() => handleContractAction(drawerDetail.fortisiem_rule_id, "REJECT")}
                        className="py-1.5 rounded-lg bg-rose-800 hover:bg-rose-700 disabled:opacity-40 text-white font-semibold"
                      >
                        Reject
                      </button>
                    </div>
                  </div>
                )}

                {drawerHistory.length > 0 && (
                  <details className="p-2.5 rounded-lg bg-slate-900/50 border border-slate-800">
                    <summary className="cursor-pointer font-semibold text-slate-300">
                      Certification History ({drawerHistory.length} version{drawerHistory.length === 1 ? "" : "s"})
                    </summary>
                    <ul className="mt-2 space-y-1 text-[10px] font-mono text-slate-400">
                      {drawerHistory.map((h) => (
                        <li key={h.id} className="flex justify-between gap-2 border-b border-slate-800/60 pb-1">
                          <span>v{h.contract_version} • {h.approval_state} • {h.reviewer || h.created_by}</span>
                          <span>{String(h.created_at || "").slice(0, 19)}</span>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tenant-Scoped Organizational Context Manager Modal */}
      {orgModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="w-full max-w-6xl bg-slate-950 border border-slate-800 rounded-xl p-5 flex flex-col gap-4 max-h-[90vh]">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3 shrink-0">
              <div className="min-w-0">
                <h3 className="text-sm font-bold text-slate-100 flex items-center gap-2">
                  <Database className="w-4 h-4 text-indigo-400 shrink-0" />
                  Verified Organizational Context Registry (Tenant-Isolated)
                </h3>
                <p className="text-[11px] text-slate-400">
                  Only Administrator-approved, non-expired records enter prompts. Internal IP != authorized; absent context = UNKNOWN.
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {isAdmin && !isViewer && (
                  <button
                    type="button"
                    disabled={discoveringOrg}
                    onClick={handleDiscoverOrgProposals}
                    className="px-2.5 py-1 rounded bg-cyan-800 hover:bg-cyan-700 disabled:opacity-50 text-white text-[11px] font-semibold flex items-center gap-1 whitespace-nowrap"
                  >
                    <RefreshCw className={`w-3 h-3 ${discoveringOrg ? "animate-spin" : ""}`} />
                    {discoveringOrg ? "Discovering..." : "Discover Proposed Context"}
                  </button>
                )}
                <button type="button" onClick={() => setOrgModalOpen(false)} className="text-slate-400 hover:text-white p-1">
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {!isViewer && (
              <form onSubmit={handleCreateOrgContext} className="grid grid-cols-1 md:grid-cols-12 gap-2 p-3 rounded-lg bg-slate-900/70 border border-slate-800 text-xs shrink-0">
                <input
                  type="text"
                  value={newCustomer}
                  onChange={(e) => setNewCustomer(e.target.value)}
                  placeholder="Tenant (Demo-SOC / GDC_NOC)"
                  className="md:col-span-2 w-full min-w-0 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
                />
                <select
                  value={newType}
                  onChange={(e) => setNewType(e.target.value)}
                  className="md:col-span-3 w-full min-w-0 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
                >
                  {(orgTypes.length > 0 ? orgTypes : ["AUTHORIZED_SCANNER"]).map((t) => (
                    <option key={t} value={t}>{t}</option>
                  ))}
                </select>
                <input
                  type="text"
                  value={newValue}
                  onChange={(e) => setNewValue(e.target.value)}
                  placeholder="Context Value (e.g. Corp DNS Resolver)"
                  className="md:col-span-3 w-full min-w-0 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
                />
                <input
                  type="text"
                  value={newPattern}
                  onChange={(e) => setNewPattern(e.target.value)}
                  placeholder="IP/CIDR/Domain/Host Pattern"
                  className="md:col-span-3 w-full min-w-0 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
                />
                <button
                  type="submit"
                  disabled={savingOrg}
                  className="md:col-span-1 w-full px-3 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 text-white font-semibold flex items-center justify-center gap-1 whitespace-nowrap"
                >
                  <Plus className="w-3.5 h-3.5" /> Add
                </button>
                <input
                  type="text"
                  value={newDesc}
                  onChange={(e) => setNewDesc(e.target.value)}
                  placeholder="Purpose / Ownership description..."
                  className="md:col-span-4 w-full min-w-0 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
                />
                <input
                  type="text"
                  value={newEvidence}
                  onChange={(e) => setNewEvidence(e.target.value)}
                  placeholder="Supporting evidence / ticket ref (e.g. CMDB-102 / CHG-441)..."
                  className="md:col-span-4 w-full min-w-0 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
                />
                <input
                  type="text"
                  value={newAllowedRules}
                  onChange={(e) => setNewAllowedRules(e.target.value)}
                  placeholder="Scope rules (comma-sep, optional)"
                  className="md:col-span-2 w-full min-w-0 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
                />
                <input
                  type="date"
                  value={newValidUntil}
                  onChange={(e) => setNewValidUntil(e.target.value)}
                  title="Valid Until (optional)"
                  className="md:col-span-2 w-full min-w-0 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
                />
              </form>
            )}

            <div className="flex flex-wrap items-center gap-2 text-xs shrink-0">
              <select
                value={orgTenantFilter}
                onChange={(e) => setOrgTenantFilter(e.target.value)}
                className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="ALL">All Tenants ({orgItems.length})</option>
                {Array.from(new Set(orgItems.map((i) => i.customer))).sort().map((cust) => (
                  <option key={cust} value={cust}>{cust}</option>
                ))}
              </select>
              <select
                value={orgStatusFilter}
                onChange={(e) => setOrgStatusFilter(e.target.value)}
                className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="ALL">All Statuses</option>
                <option value="PENDING">PENDING</option>
                <option value="APPROVED">APPROVED</option>
                <option value="UNKNOWN">UNKNOWN</option>
                <option value="REJECTED">REJECTED</option>
                <option value="REVOKED">REVOKED</option>
              </select>
              <span className="text-[11px] font-mono text-slate-400">
                Approved: {orgItems.filter((i) => i.approval_status === "APPROVED").length} • Pending: {orgItems.filter((i) => i.approval_status === "PENDING").length} • Unknown: {orgItems.filter((i) => i.approval_status === "UNKNOWN").length}
              </span>
            </div>

            <div className="flex-1 min-h-0 overflow-auto rounded-lg border border-slate-800">
              <table className="w-full text-left text-[11px] border-collapse">
                <thead className="sticky top-0 z-10 bg-slate-900 text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="p-2.5 whitespace-nowrap">Tenant</th>
                    <th className="p-2.5 whitespace-nowrap">Type</th>
                    <th className="p-2.5">Value / Pattern / Provenance</th>
                    <th className="p-2.5 whitespace-nowrap">Status &amp; Approver</th>
                    <th className="p-2.5 whitespace-nowrap">Admin Decision</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70 text-slate-300">
                  {orgItems.filter((item) => (orgTenantFilter === "ALL" || item.customer === orgTenantFilter) && (orgStatusFilter === "ALL" || item.approval_status === orgStatusFilter)).length === 0 ? (
                    <tr>
                      <td colSpan={5} className="p-4 text-center text-slate-500">
                        No organizational context records match current filters (missing context defaults to UNKNOWN).
                      </td>
                    </tr>
                  ) : (
                    orgItems
                      .filter((item) => (orgTenantFilter === "ALL" || item.customer === orgTenantFilter) && (orgStatusFilter === "ALL" || item.approval_status === orgStatusFilter))
                      .map((item) => (
                      <tr key={item.id} className="align-top">
                        <td className="p-2.5 font-mono whitespace-nowrap">{item.customer}</td>
                        <td className="p-2.5 font-mono text-cyan-300 whitespace-nowrap">{item.context_type}</td>
                        <td className="p-2.5 min-w-[260px] break-words">
                          <span className="font-semibold">{item.context_value}</span>
                          <span className="block font-mono text-[10px] text-slate-500 break-all">{item.match_pattern}</span>
                          <span className="block text-[10px] text-slate-400">
                            Source: <code className="text-slate-300">{item.source_system}</code> • Verif: <code className="text-slate-300">{item.verification_status}</code>
                            {item.valid_until ? ` • Valid until: ${String(item.valid_until).slice(0, 10)}` : ""}
                          </span>
                          {item.metadata_json?.supporting_evidence && (
                            <span className="block text-[10px] text-cyan-300/90 mt-0.5">
                              Evidence: {String(item.metadata_json.supporting_evidence)}
                            </span>
                          )}
                          {Array.isArray(item.metadata_json?.allowed_rules) && item.metadata_json.allowed_rules.length > 0 && (
                            <span className="block text-[10px] text-indigo-300/90 font-mono">
                              Scope Rules: {item.metadata_json.allowed_rules.join(", ")}
                            </span>
                          )}
                          {item.description && (
                            <span className="block text-[10px] text-slate-500 mt-0.5">{item.description}</span>
                          )}
                        </td>
                        <td className="p-2.5 font-mono whitespace-nowrap">
                          <span className={`inline-block px-1.5 py-0.5 rounded text-[10px] ${
                            item.approval_status === "APPROVED"
                              ? "bg-emerald-950 text-emerald-300"
                              : item.approval_status === "UNKNOWN"
                              ? "bg-slate-800 text-slate-300"
                              : (item.approval_status === "REJECTED" || item.approval_status === "REVOKED" ? "bg-rose-950 text-rose-300" : "bg-amber-950 text-amber-300")
                          }`}>
                            {item.approval_status}
                          </span>
                          {item.approved_by && (
                            <span className="block text-[9px] text-slate-400 mt-0.5">
                              By: {item.approved_by}{item.approved_at ? ` (${String(item.approved_at).slice(0, 10)})` : ""}
                            </span>
                          )}
                        </td>
                        <td className="p-2.5 whitespace-nowrap">
                          <div className="flex items-center gap-1.5">
                            {isAdmin && item.approval_status !== "APPROVED" && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => handleDecideOrg(item.id, "APPROVE")}
                                  className="px-2 py-0.5 rounded bg-emerald-700 hover:bg-emerald-600 text-white text-[10px]"
                                >
                                  Approve
                                </button>
                                {item.approval_status !== "UNKNOWN" && (
                                  <button
                                    type="button"
                                    onClick={() => handleDecideOrg(item.id, "UNKNOWN")}
                                    className="px-2 py-0.5 rounded bg-slate-700 hover:bg-slate-600 text-slate-100 text-[10px]"
                                  >
                                    Unknown
                                  </button>
                                )}
                                {item.approval_status !== "REJECTED" && (
                                  <button
                                    type="button"
                                    onClick={() => handleDecideOrg(item.id, "REJECT")}
                                    className="px-2 py-0.5 rounded bg-rose-800 hover:bg-rose-700 text-white text-[10px]"
                                  >
                                    Reject
                                  </button>
                                )}
                              </>
                            )}
                            {isAdmin && item.approval_status === "APPROVED" && (
                              <button
                                type="button"
                                onClick={() => handleDecideOrg(item.id, "REVOKE")}
                                className="px-2 py-0.5 rounded bg-rose-800 hover:bg-rose-700 text-white text-[10px]"
                              >
                                Revoke
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

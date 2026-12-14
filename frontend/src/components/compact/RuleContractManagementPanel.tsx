"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  History,
  Layers,
  ListChecks,
  RefreshCw,
  Search,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import { ais32Api } from "@/lib/api";

interface RuleContractManagementPanelProps {
  isAdmin: boolean;
  selectedRuleId?: string | null;
  onInspectContract: (ruleId: string) => void;
  onContractsChanged?: () => void;
}

interface PendingConfirmAction {
  action: "CERTIFY" | "REJECT";
  ruleIds: string[];
  excludedIds: string[];
  hashes: Record<string, string>;
  itemsPreview: Array<Record<string, any>>;
  groupKey?: string;
  sourceLabel: string;
}

export function RuleContractManagementPanel({
  isAdmin,
  selectedRuleId,
  onInspectContract,
  onContractsChanged,
}: RuleContractManagementPanelProps) {
  const [subView, setSubView] = useState<"priority_queue" | "contracts" | "batch_groups" | "coverage" | "history">("priority_queue");
  const [loading, setLoading] = useState(false);
  const [reconciling, setReconciling] = useState(false);
  const [actingBatch, setActingBatch] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // Priority Certification Queue state
  const [queuePriority, setQueuePriority] = useState<"P0" | "P1" | "P2" | "P3">("P0");
  const [priorityQueueData, setPriorityQueueData] = useState<Record<string, any> | null>(null);
  const [selectedQueueIds, setSelectedQueueIds] = useState<Record<string, boolean>>({});
  const [expandedPreviewId, setExpandedPreviewId] = useState<string | null>(null);

  // Server-side paginated contracts state
  const [page, setPage] = useState(1);
  const [pageSize] = useState(20);
  const [search, setSearch] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("PENDING_ACTION");
  const [archetypeFilter, setArchetypeFilter] = useState("ALL");
  const [riskFilter, setRiskFilter] = useState("ALL");
  const [depFilter, setDepFilter] = useState("ALL");
  const [sortBy, setSortBy] = useState("incident_count");
  const [sortDir, setSortDir] = useState("desc");

  const [contractsData, setContractsData] = useState<Record<string, any> | null>(null);
  const [selectedRuleIds, setSelectedRuleIds] = useState<Record<string, boolean>>({});
  const [selectedFilterHashes, setSelectedFilterHashes] = useState<Record<string, string>>({});
  const [selectedFilterItems, setSelectedFilterItems] = useState<Record<string, Record<string, any>>>({});
  const [selectingAllEligible, setSelectingAllEligible] = useState(false);

  // Batch groups, coverage report & history
  const [batchGroupsData, setBatchGroupsData] = useState<Record<string, any> | null>(null);
  const [onlyEligibleGroups, setOnlyEligibleGroups] = useState(true);
  const [batchGroupPriority, setBatchGroupPriority] = useState("ALL");
  const [selectedGroupKeys, setSelectedGroupKeys] = useState<Record<string, boolean>>({});
  const [expandedGroupKey, setExpandedGroupKey] = useState<string | null>(null);
  const [excludedInGroup, setExcludedInGroup] = useState<Record<string, Record<string, boolean>>>({});
  const [coverageData, setCoverageData] = useState<Record<string, any> | null>(null);
  const [batchHistory, setBatchHistory] = useState<Array<Record<string, any>>>([]);

  // Dedicated confirmation dialog state
  const [confirmDialog, setConfirmDialog] = useState<PendingConfirmAction | null>(null);
  const [confirmReviewNote, setConfirmReviewNote] = useState("");

  const loadPriorityQueue = useCallback(async () => {
    setLoading(true);
    try {
      const res = await ais32Api.getPriorityCertificationQueue(queuePriority);
      setPriorityQueueData(res);
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Failed to load priority certification queue" });
    } finally {
      setLoading(false);
    }
  }, [queuePriority]);

  const loadContracts = useCallback(async () => {
    setLoading(true);
    try {
      const res = await ais32Api.listContractsPaginated({
        page,
        pageSize,
        search: search.trim() || undefined,
        status: statusFilter,
        archetype: archetypeFilter !== "ALL" ? archetypeFilter : undefined,
        riskTier: riskFilter !== "ALL" ? riskFilter : undefined,
        priorityTier: priorityFilter !== "ALL" ? priorityFilter : undefined,
        dependencyStatus: depFilter !== "ALL" ? depFilter : undefined,
        pendingOnly: statusFilter === "PENDING_ACTION",
        sortBy,
        sortDir,
      });
      setContractsData(res);
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Failed to load rule contracts" });
    } finally {
      setLoading(false);
    }
  }, [page, pageSize, search, statusFilter, archetypeFilter, riskFilter, priorityFilter, depFilter, sortBy, sortDir]);

  const loadBatchGroups = useCallback(async () => {
    setLoading(true);
    try {
      const res = await ais32Api.getContractBatchGroups(
        onlyEligibleGroups,
        batchGroupPriority !== "ALL" ? batchGroupPriority : undefined
      );
      setBatchGroupsData(res);
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Failed to load batch groups" });
    } finally {
      setLoading(false);
    }
  }, [onlyEligibleGroups, batchGroupPriority]);

  const loadCoverageAndHistory = useCallback(async () => {
    setLoading(true);
    try {
      const [cov, hist] = await Promise.all([
        ais32Api.getContractsCoverageReport(),
        ais32Api.listBatchCertificationHistory(30),
      ]);
      setCoverageData(cov);
      setBatchHistory(hist.items || []);
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Failed to load coverage report" });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (subView === "priority_queue") loadPriorityQueue();
    else if (subView === "contracts") loadContracts();
    else if (subView === "batch_groups") loadBatchGroups();
    else loadCoverageAndHistory();
  }, [subView, loadPriorityQueue, loadContracts, loadBatchGroups, loadCoverageAndHistory]);

  // Also load summary counts once on initial mount if starting in priority_queue
  useEffect(() => {
    loadContracts();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleReconcileAll = async () => {
    setReconciling(true);
    setFeedback(null);
    try {
      const res = await ais32Api.reconcileContractsInventory(true);
      await ais32Api.reconcileManualActions().catch(() => null);
      setFeedback({
        type: "ok",
        text: `Reconciled ${res.processed ?? 0} rule contracts (${res.created ?? 0} created, ${res.updated ?? 0} updated, ${res.preserved_certified ?? 0} certified preserved).`,
      });
      await Promise.all([loadPriorityQueue(), loadContracts(), loadBatchGroups()]);
      if (onContractsChanged) onContractsChanged();
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Reconciliation failed" });
    } finally {
      setReconciling(false);
    }
  };

  const handleExport = async (fmt: "json" | "csv") => {
    try {
      const blob = await ais32Api.exportContractsInventory(fmt);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `verdictum_rule_contracts.${fmt}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Export failed" });
    }
  };

  const handleSelectAllEligibleInFilter = async () => {
    setSelectingAllEligible(true);
    setFeedback(null);
    try {
      const res = await ais32Api.getEligibleContractSelection({
        search: search.trim() || undefined,
        status: statusFilter,
        archetype: archetypeFilter !== "ALL" ? archetypeFilter : undefined,
        riskTier: riskFilter !== "ALL" ? riskFilter : undefined,
        priorityTier: priorityFilter !== "ALL" ? priorityFilter : undefined,
        dependencyStatus: depFilter !== "ALL" ? depFilter : undefined,
        pendingOnly: statusFilter === "PENDING_ACTION",
      });
      const rids: string[] = res.rule_ids || [];
      if (rids.length === 0) {
        setFeedback({ type: "err", text: "No batch-eligible contracts match the active filter." });
        return;
      }
      const selMap: Record<string, boolean> = {};
      const itemMap: Record<string, Record<string, any>> = {};
      for (const rid of rids) selMap[rid] = true;
      for (const it of (res.items || [])) itemMap[it.fortisiem_rule_id] = it;
      setSelectedRuleIds(selMap);
      setSelectedFilterHashes(res.contract_hashes || {});
      setSelectedFilterItems(itemMap);
      setFeedback({
        type: "ok",
        text: `Selected ${rids.length} batch-eligible contract(s) matching the active filter (${res.total_incident_coverage ?? 0} incident(s) covered).`,
      });
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Failed to select eligible contracts" });
    } finally {
      setSelectingAllEligible(false);
    }
  };

  const openConfirmDialog = (payload: PendingConfirmAction) => {
    if (!payload.ruleIds.length) return;
    setConfirmReviewNote("");
    setConfirmDialog(payload);
  };

  const handleConfirmBatchAction = async () => {
    if (!confirmDialog) return;
    const notes = confirmReviewNote.trim();
    if (notes.length < 5) {
      setFeedback({ type: "err", text: "Mandatory review notes (>= 5 characters) are required before confirming." });
      return;
    }
    setActingBatch(true);
    setFeedback(null);
    try {
      const res = await ais32Api.executeContractBatchAction({
        rule_ids: confirmDialog.ruleIds,
        excluded_rule_ids: confirmDialog.excludedIds,
        expected_contract_hashes: confirmDialog.hashes,
        action: confirmDialog.action,
        review_notes: notes,
        equivalence_group_key: confirmDialog.groupKey || null,
      });
      await ais32Api.reconcileManualActions().catch(() => null);
      setFeedback({
        type: "ok",
        text: `Batch ${res.batch_id}: ${res.processed_count} contract(s) ${confirmDialog.action === "CERTIFY" ? "certified" : "rejected"} (${res.skipped_ineligible_count ?? 0} ineligible skipped). Manual Action Center reconciled.`,
      });
      setConfirmDialog(null);
      setConfirmReviewNote("");
      setSelectedRuleIds({});
      setSelectedFilterHashes({});
      setSelectedFilterItems({});
      setSelectedQueueIds({});
      setSelectedGroupKeys({});
      await Promise.all([loadPriorityQueue(), loadContracts(), loadBatchGroups(), loadCoverageAndHistory()]);
      if (onContractsChanged) onContractsChanged();
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Batch certification failed" });
    } finally {
      setActingBatch(false);
    }
  };

  const counts = contractsData?.summary_counts || {};
  const items: Array<Record<string, any>> = contractsData?.items || [];
  const selectedIdsList = Object.entries(selectedRuleIds).filter(([, v]) => v).map(([k]) => k);
  const selectedHashes: Record<string, string> = { ...selectedFilterHashes };
  const selectedItemsMap: Record<string, Record<string, any>> = { ...selectedFilterItems };
  for (const it of items) {
    if (selectedRuleIds[it.fortisiem_rule_id]) {
      if (it.contract_hash) selectedHashes[it.fortisiem_rule_id] = it.contract_hash;
      selectedItemsMap[it.fortisiem_rule_id] = it;
    }
  }

  const queueEligibleItems: Array<Record<string, any>> = priorityQueueData?.batch_eligible || [];
  const queueSelectedList = queueEligibleItems.filter((x) => selectedQueueIds[x.fortisiem_rule_id]);
  const queueSelectedHashes: Record<string, string> = {};
  for (const it of queueSelectedList) {
    if (it.contract_hash) queueSelectedHashes[it.fortisiem_rule_id] = it.contract_hash;
  }

  const batchGroupsList: Array<Record<string, any>> = batchGroupsData?.groups || [];
  const selectedGroups = batchGroupsList.filter((g) => selectedGroupKeys[g.group_key]);

  return (
    <div className="border-t border-slate-800/80 pt-3 space-y-2.5" data-testid="rule-contract-management-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <FileText className="w-4 h-4 text-cyan-400" />
          <span className="text-xs font-bold text-slate-100">
            Centralized Rule Contract Management &amp; Risk-Based Batch Certification
          </span>
          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-cyan-300">
            {counts.total_rules ?? 0} total rules
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {isAdmin && (
            <button
              type="button"
              onClick={handleReconcileAll}
              disabled={reconciling}
              className="px-2.5 py-1 rounded bg-cyan-700 hover:bg-cyan-600 disabled:opacity-50 text-white text-[11px] font-semibold inline-flex items-center gap-1"
            >
              <RefreshCw className={`w-3 h-3 ${reconciling ? "animate-spin" : ""}`} />
              {reconciling ? "Verifying All Rules..." : "Inventory & Verify All Rules"}
            </button>
          )}
          <button
            type="button"
            onClick={() => handleExport("json")}
            className="px-2 py-1 rounded border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-300 text-[11px] inline-flex items-center gap-1"
          >
            <Download className="w-3 h-3" /> JSON
          </button>
          <button
            type="button"
            onClick={() => handleExport("csv")}
            className="px-2 py-1 rounded border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-300 text-[11px] inline-flex items-center gap-1"
          >
            <Download className="w-3 h-3" /> CSV
          </button>
        </div>
      </div>

      {/* Live Backend DB Lifecycle Counts */}
      <div className="grid grid-cols-3 sm:grid-cols-9 gap-1.5 text-[10px] font-mono">
        {[
          { label: "Total", val: counts.total_rules ?? 0, cls: "text-slate-200" },
          { label: "Certified", val: counts.certified ?? 0, cls: "text-emerald-300" },
          { label: "Pending Human", val: counts.human_approval_pending ?? 0, cls: "text-cyan-300" },
          { label: "Machine Verified", val: counts.machine_verified ?? 0, cls: "text-sky-300" },
          { label: "Batch Eligible", val: counts.batch_eligible ?? 0, cls: "text-indigo-300" },
          { label: "Blocked", val: counts.blocked ?? 0, cls: "text-rose-300" },
          { label: "Stale", val: counts.stale ?? 0, cls: "text-amber-300" },
          { label: "Provisional", val: counts.provisional ?? 0, cls: "text-slate-400" },
          { label: "Rejected", val: counts.rejected ?? 0, cls: "text-rose-400" },
        ].map((c) => (
          <div key={c.label} className="p-1.5 rounded bg-slate-900/70 border border-slate-800">
            <span className="text-[9px] text-slate-500 block">{c.label}</span>
            <strong className={c.cls}>{c.val}</strong>
          </div>
        ))}
      </div>

      {feedback && (
        <div
          className={`p-2 rounded text-[11px] border ${
            feedback.type === "ok"
              ? "bg-emerald-950/40 border-emerald-800 text-emerald-300"
              : "bg-rose-950/40 border-rose-800 text-rose-300"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* Sub-navigation */}
      <div className="flex flex-wrap gap-1 border-b border-slate-800 pb-1.5 text-[11px]">
        {[
          { id: "priority_queue", label: `Priority Certification Queue (${queuePriority})`, icon: ListChecks },
          { id: "contracts", label: "Contracts Registry (Paginated)", icon: FileText },
          { id: "batch_groups", label: "Risk-Based Batch Certification", icon: Layers },
          { id: "coverage", label: "Incident-Weighted Coverage", icon: ShieldCheck },
          { id: "history", label: "Batch Certification History", icon: History },
        ].map((t) => {
          const Icon = t.icon;
          return (
            <button
              key={t.id}
              type="button"
              data-testid={`contracts-subtab-${t.id}`}
              onClick={() => setSubView(t.id as any)}
              className={`px-2.5 py-1 rounded-md font-semibold inline-flex items-center gap-1.5 ${
                subView === t.id
                  ? "bg-cyan-950/80 border border-cyan-700 text-cyan-200"
                  : "bg-slate-900/60 border border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              <Icon className="w-3 h-3" />
              {t.label}
            </button>
          );
        })}
      </div>

      {subView === "priority_queue" && (
        <div className="space-y-3" data-testid="priority-certification-queue">
          <div className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-lg border border-cyan-900/50 bg-slate-900/60 text-[11px]">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-cyan-200">Priority Tier:</span>
              {(["P0", "P1", "P2", "P3"] as const).map((tier) => (
                <button
                  key={tier}
                  type="button"
                  onClick={() => {
                    setQueuePriority(tier);
                    setSelectedQueueIds({});
                  }}
                  className={`px-2 py-0.5 rounded font-mono font-semibold border ${
                    queuePriority === tier
                      ? "bg-cyan-700 border-cyan-500 text-white"
                      : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {tier}
                </button>
              ))}
              <span className="font-mono text-[10px] text-slate-400">
                Reconciled Live: {priorityQueueData?.total_rules ?? 0} rule(s) • {priorityQueueData?.total_incidents ?? 0} incident(s)
              </span>
            </div>
            <button
              type="button"
              onClick={loadPriorityQueue}
              className="px-2 py-1 rounded border border-slate-700 bg-slate-950 text-slate-300 text-[10px] inline-flex items-center gap-1"
            >
              <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} /> Reconcile Live Counts
            </button>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-[10px] font-mono">
            <div className="p-2 rounded bg-emerald-950/30 border border-emerald-800/60">
              <span className="text-slate-400 block">Already Certified ({queuePriority})</span>
              <strong className="text-sm text-emerald-300">{priorityQueueData?.counts?.certified ?? 0}</strong>
              <span className="text-slate-400 block">{priorityQueueData?.incident_weighted_coverage?.certified_incidents ?? 0} inc</span>
            </div>
            <div className="p-2 rounded bg-indigo-950/30 border border-indigo-800/60">
              <span className="text-slate-400 block">Batch-Eligible ({queuePriority})</span>
              <strong className="text-sm text-indigo-300">{priorityQueueData?.counts?.batch_eligible ?? 0}</strong>
              <span className="text-slate-400 block">{priorityQueueData?.incident_weighted_coverage?.batch_eligible_incidents ?? 0} inc</span>
            </div>
            <div className="p-2 rounded bg-amber-950/30 border border-amber-800/60">
              <span className="text-slate-400 block">Individual Review ({queuePriority})</span>
              <strong className="text-sm text-amber-300">{priorityQueueData?.counts?.individual_review_required ?? 0}</strong>
              <span className="text-slate-400 block">{priorityQueueData?.incident_weighted_coverage?.individual_review_incidents ?? 0} inc</span>
            </div>
            <div className="p-2 rounded bg-rose-950/30 border border-rose-800/60">
              <span className="text-slate-400 block">Blocked ({queuePriority})</span>
              <strong className="text-sm text-rose-300">{priorityQueueData?.counts?.blocked ?? 0}</strong>
              <span className="text-slate-400 block">{priorityQueueData?.incident_weighted_coverage?.blocked_incidents ?? 0} inc</span>
            </div>
            <div className="p-2 rounded bg-slate-900 border border-slate-800">
              <span className="text-slate-400 block">Incident-Weighted Cov</span>
              <strong className="text-sm text-cyan-300">{priorityQueueData?.incident_weighted_coverage?.certified_pct ?? 0}%</strong>
              <span className="text-slate-400 block">
                Projected: {priorityQueueData?.incident_weighted_coverage?.projected_if_batch_certified_pct ?? 0}%
              </span>
            </div>
          </div>

          {/* Batch-Eligible Priority Section */}
          <div className="p-2.5 rounded-lg border border-indigo-900/50 bg-slate-900/40 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-3.5 h-3.5 text-indigo-400" />
                <span className="font-semibold text-slate-100">
                  Batch-Eligible {queuePriority} Contracts ({queueEligibleItems.length})
                </span>
              </div>
              {isAdmin && queueEligibleItems.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      const allSelected = queueEligibleItems.every((x) => selectedQueueIds[x.fortisiem_rule_id]);
                      if (allSelected) {
                        setSelectedQueueIds({});
                      } else {
                        const next: Record<string, boolean> = {};
                        queueEligibleItems.forEach((x) => { next[x.fortisiem_rule_id] = true; });
                        setSelectedQueueIds(next);
                      }
                    }}
                    className="px-2 py-1 rounded border border-indigo-700 bg-indigo-950/60 hover:bg-indigo-900 text-indigo-200 text-[10px] font-semibold"
                  >
                    {queueEligibleItems.every((x) => selectedQueueIds[x.fortisiem_rule_id])
                      ? "Clear Selection"
                      : `Select All Eligible ${queuePriority} (${queueEligibleItems.length})`}
                  </button>
                  <button
                    type="button"
                    disabled={queueSelectedList.length === 0 || actingBatch}
                    onClick={() =>
                      openConfirmDialog({
                        action: "CERTIFY",
                        ruleIds: queueSelectedList.map((x) => x.fortisiem_rule_id),
                        excludedIds: [],
                        hashes: queueSelectedHashes,
                        itemsPreview: queueSelectedList,
                        sourceLabel: `Priority Queue (${queuePriority})`,
                      })
                    }
                    className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-40 text-white text-[10px] font-semibold"
                  >
                    Review &amp; Certify Selected ({queueSelectedList.length})
                  </button>
                </div>
              )}
            </div>

            {queueEligibleItems.length === 0 ? (
              <div className="p-3 text-center text-[11px] text-slate-500">
                No batch-eligible {queuePriority} contracts pending certification.
              </div>
            ) : (
              <div className="overflow-x-auto rounded border border-slate-800">
                <table className="w-full text-left text-[11px] border-collapse">
                  <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
                    <tr>
                      {isAdmin && <th className="p-2 w-6">Sel</th>}
                      <th className="p-2">Rule</th>
                      <th className="p-2">Archetype</th>
                      <th className="p-2">Incidents</th>
                      <th className="p-2">Checks / Deps</th>
                      <th className="p-2">Preview / Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70 text-slate-300">
                    {queueEligibleItems.map((it) => {
                      const prevOpen = expandedPreviewId === it.fortisiem_rule_id;
                      return (
                        <React.Fragment key={it.fortisiem_rule_id}>
                          <tr className="hover:bg-slate-900/50">
                            {isAdmin && (
                              <td className="p-2">
                                <input
                                  type="checkbox"
                                  checked={Boolean(selectedQueueIds[it.fortisiem_rule_id])}
                                  onChange={(e) =>
                                    setSelectedQueueIds((prev) => ({
                                      ...prev,
                                      [it.fortisiem_rule_id]: e.target.checked,
                                    }))
                                  }
                                />
                              </td>
                            )}
                            <td className="p-2 max-w-[240px]">
                              <span className="font-medium text-slate-100 block truncate">{it.rule_name}</span>
                              <span className="font-mono text-[10px] text-slate-500 block truncate">{it.fortisiem_rule_id}</span>
                            </td>
                            <td className="p-2 font-mono text-[10px] text-cyan-300">{it.semantic_archetype || it.rule_archetype}</td>
                            <td className="p-2 font-mono text-[10px] text-amber-300">{it.incident_count}</td>
                            <td className="p-2 font-mono text-[10px]">
                              <span className="text-emerald-300">{it.checks_passed}/{it.checks_total}</span> • {it.dependency_status}
                            </td>
                            <td className="p-2 whitespace-nowrap space-x-1.5">
                              <button
                                type="button"
                                onClick={() => setExpandedPreviewId(prevOpen ? null : it.fortisiem_rule_id)}
                                className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900 text-slate-200 text-[10px]"
                              >
                                {prevOpen ? "Hide Semantics" : "Semantics"}
                              </button>
                              <button
                                type="button"
                                onClick={() => onInspectContract(it.fortisiem_rule_id)}
                                className="px-2 py-0.5 rounded border border-cyan-800 bg-cyan-950/60 text-cyan-200 text-[10px] font-semibold"
                              >
                                Inspect
                              </button>
                            </td>
                          </tr>
                          {prevOpen && (
                            <tr className="bg-slate-950/70">
                              <td colSpan={isAdmin ? 6 : 5} className="p-2.5 text-[10px] text-slate-300 space-y-1">
                                <div><strong className="text-cyan-300">Semantics:</strong> {it.common_detection_semantics || "Deterministic archetype policy"}</div>
                                <div><strong className="text-slate-400">Mandatory Evidence:</strong> {(it.mandatory_evidence_fields || []).join(", ") || "None"}</div>
                                <div><strong className="text-slate-400">Org Context Types:</strong> {(it.approved_organizational_context_types || []).join(", ") || "None"}</div>
                                <div className="font-mono text-slate-500">Contract v{it.contract_version} • Hash: {String(it.contract_hash || "").slice(0, 16)}</div>
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Individual Review + Blocked + Certified Summary */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-[11px]">
            <div className="p-2.5 rounded-lg border border-amber-900/50 bg-slate-900/40 space-y-1.5">
              <div className="font-semibold text-amber-300 flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5" />
                Requires Individual Review ({(priorityQueueData?.individual_review_required || []).length}) — Never Batch Auto-Certified
              </div>
              {(priorityQueueData?.individual_review_required || []).length === 0 ? (
                <p className="text-[10px] text-slate-500">None in {queuePriority}.</p>
              ) : (
                <div className="space-y-1 max-h-48 overflow-y-auto">
                  {(priorityQueueData?.individual_review_required || []).map((it: any) => (
                    <div key={it.fortisiem_rule_id} className="p-1.5 rounded bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-2 text-[10px]">
                      <div className="min-w-0">
                        <span className="font-mono text-slate-200 block truncate">{it.fortisiem_rule_id}</span>
                        <span className="text-amber-300/90 block truncate">{(it.blockers || []).join(", ") || "Individual human review required"} ({it.incident_count} inc)</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => onInspectContract(it.fortisiem_rule_id)}
                        className="px-2 py-0.5 rounded border border-amber-800 bg-amber-950/60 text-amber-200 shrink-0"
                      >
                        Review
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="p-2.5 rounded-lg border border-rose-900/50 bg-slate-900/40 space-y-1.5">
              <div className="font-semibold text-rose-300 flex items-center gap-1.5">
                <XCircle className="w-3.5 h-3.5" />
                Blocked {queuePriority} Contracts ({(priorityQueueData?.blocked || []).length})
              </div>
              {(priorityQueueData?.blocked || []).length === 0 ? (
                <p className="text-[10px] text-slate-500">No blocked contracts in {queuePriority}.</p>
              ) : (
                <div className="space-y-1 max-h-48 overflow-y-auto">
                  {(priorityQueueData?.blocked || []).map((it: any) => (
                    <div key={it.fortisiem_rule_id} className="p-1.5 rounded bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-2 text-[10px]">
                      <div className="min-w-0">
                        <span className="font-mono text-slate-200 block truncate">{it.fortisiem_rule_id}</span>
                        <span className="text-rose-300/90 block truncate">
                          Deps: {it.dependency_status} • {(it.blockers || []).join("; ") || "BLOCKED"} ({it.incident_count} inc)
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => onInspectContract(it.fortisiem_rule_id)}
                        className="px-2 py-0.5 rounded border border-rose-800 bg-rose-950/60 text-rose-200 shrink-0"
                      >
                        Inspect
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {(priorityQueueData?.already_certified || []).length > 0 && (
            <details className="p-2.5 rounded-lg border border-emerald-900/40 bg-slate-900/30 text-[11px]">
              <summary className="cursor-pointer font-semibold text-emerald-300">
                Already Certified {queuePriority} Contracts ({(priorityQueueData?.already_certified || []).length} • {priorityQueueData?.incident_weighted_coverage?.certified_incidents ?? 0} inc)
              </summary>
              <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-[10px] font-mono">
                {(priorityQueueData?.already_certified || []).map((it: any) => (
                  <div key={it.fortisiem_rule_id} className="p-1.5 rounded bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-2">
                    <span className="truncate text-slate-200">{it.fortisiem_rule_id} (v{it.contract_version}, {it.incident_count} inc)</span>
                    <button type="button" onClick={() => onInspectContract(it.fortisiem_rule_id)} className="text-cyan-400 hover:underline shrink-0">Inspect</button>
                  </div>
                ))}
              </div>
            </details>
          )}
        </div>
      )}

      {subView === "contracts" && (
        <div className="space-y-2">
          {/* Filters */}
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <div className="relative flex-1 min-w-[180px]">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => { setSearch(e.target.value); setPage(1); }}
                placeholder="Search rule name or ID..."
                className="w-full pl-7 pr-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
              />
            </div>
            <select
              aria-label="Priority Tier Filter"
              value={priorityFilter}
              onChange={(e) => { setPriorityFilter(e.target.value); setPage(1); }}
              className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
            >
              <option value="ALL">All Priorities (P0-P3)</option>
              <option value="P0">P0 (Critical Coverage)</option>
              <option value="P1">P1 (High)</option>
              <option value="P2">P2 (Medium)</option>
              <option value="P3">P3 (Zero-Incident)</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
              className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
            >
              <option value="PENDING_ACTION">Actionable Pending (Default)</option>
              <option value="ALL">All Lifecycle States</option>
              <option value="HUMAN_APPROVAL_PENDING">Human Approval Pending</option>
              <option value="ELIGIBLE_MACHINE_VERIFIED">Eligible Machine-Verified</option>
              <option value="CERTIFIED">Certified</option>
              <option value="BLOCKED">Blocked</option>
              <option value="STALE">Stale</option>
              <option value="PROVISIONAL">Provisional</option>
            </select>
            <select
              value={archetypeFilter}
              onChange={(e) => { setArchetypeFilter(e.target.value); setPage(1); }}
              className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
            >
              <option value="ALL">All Archetypes</option>
              {[
                "FIREWALL_SECURITY", "NETWORK_RECONNAISSANCE", "AUTHENTICATION_SECURITY",
                "WEB_FILTER_POLICY", "DNS_SECURITY", "DATA_TRANSFER", "CONFIGURATION_MONITORING",
                "OPERATIONAL_MONITORING", "IPS_IDS", "THREAT_INTELLIGENCE", "ENDPOINT_SECURITY", "GENERIC_UNKNOWN",
              ].map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
            <select
              value={riskFilter}
              onChange={(e) => { setRiskFilter(e.target.value); setPage(1); }}
              className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
            >
              <option value="ALL">All Risk Tiers</option>
              {["CRITICAL", "HIGH", "MEDIUM", "LOW"].map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
            <select
              value={depFilter}
              onChange={(e) => { setDepFilter(e.target.value); setPage(1); }}
              className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
            >
              <option value="ALL">All Dependencies</option>
              {["NONE_REQUIRED", "RESOLVED", "PARTIAL", "MISSING", "UNKNOWN"].map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
            <select
              value={`${sortBy}:${sortDir}`}
              onChange={(e) => {
                const [sb, sd] = e.target.value.split(":");
                setSortBy(sb);
                setSortDir(sd);
                setPage(1);
              }}
              className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
            >
              <option value="incident_count:desc">Sort: Incident Volume (High-Low)</option>
              <option value="priority:asc">Sort: Priority (P0-P3)</option>
              <option value="rule_name:asc">Sort: Rule Name (A-Z)</option>
            </select>
            {isAdmin && (
              <button
                type="button"
                disabled={selectingAllEligible}
                onClick={handleSelectAllEligibleInFilter}
                className="px-2.5 py-1 rounded border border-indigo-700 bg-indigo-950/60 hover:bg-indigo-900 disabled:opacity-50 text-indigo-200 font-semibold"
              >
                {selectingAllEligible ? "Selecting..." : "Select All Eligible (Filter)"}
              </button>
            )}
          </div>

          {isAdmin && selectedIdsList.length > 0 && (
            <div className="p-2 rounded-lg border border-cyan-800/70 bg-cyan-950/30 flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <span className="text-cyan-200 font-semibold">
                {selectedIdsList.length} contract(s) selected for batch certification/rejection
              </span>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setSelectedRuleIds({});
                    setSelectedFilterHashes({});
                    setSelectedFilterItems({});
                  }}
                  className="px-2 py-1 rounded border border-slate-700 bg-slate-900 text-slate-300"
                >
                  Clear
                </button>
                <button
                  type="button"
                  disabled={actingBatch}
                  onClick={() =>
                    openConfirmDialog({
                      action: "CERTIFY",
                      ruleIds: selectedIdsList,
                      excludedIds: [],
                      hashes: selectedHashes,
                      itemsPreview: selectedIdsList.map((id) => selectedItemsMap[id] || { fortisiem_rule_id: id }),
                      sourceLabel: `Contracts Registry (${priorityFilter}/${statusFilter})`,
                    })
                  }
                  className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-50 text-white font-semibold"
                >
                  Review &amp; Certify Eligible Selected ({selectedIdsList.length})
                </button>
                <button
                  type="button"
                  disabled={actingBatch}
                  onClick={() =>
                    openConfirmDialog({
                      action: "REJECT",
                      ruleIds: selectedIdsList,
                      excludedIds: [],
                      hashes: selectedHashes,
                      itemsPreview: selectedIdsList.map((id) => selectedItemsMap[id] || { fortisiem_rule_id: id }),
                      sourceLabel: `Contracts Registry (${priorityFilter}/${statusFilter})`,
                    })
                  }
                  className="px-2.5 py-1 rounded bg-rose-800 hover:bg-rose-700 disabled:opacity-50 text-white font-semibold"
                >
                  Reject Selected
                </button>
              </div>
            </div>
          )}

          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-[11px] border-collapse">
              <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
                <tr>
                  {isAdmin && <th className="p-2 w-6">Sel</th>}
                  <th className="p-2">FortiSIEM Rule</th>
                  <th className="p-2">Archetype</th>
                  <th className="p-2">Prio / Inc</th>
                  <th className="p-2">Lifecycle</th>
                  <th className="p-2">Deps / Risk</th>
                  <th className="p-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 text-slate-300">
                {loading && items.length === 0 ? (
                  <tr><td colSpan={7} className="p-4 text-center text-slate-500">Loading rule contracts...</td></tr>
                ) : items.length === 0 ? (
                  <tr><td colSpan={7} className="p-4 text-center text-slate-500">No contracts match the selected filters.</td></tr>
                ) : (
                  items.map((c) => {
                    const isSel = selectedRuleId && (c.fortisiem_rule_id === selectedRuleId || c.rule_db_id === selectedRuleId);
                    return (
                      <tr key={c.rule_db_id} className={isSel ? "bg-cyan-950/30" : "hover:bg-slate-900/50"}>
                        {isAdmin && (
                          <td className="p-2">
                            <input
                              type="checkbox"
                              checked={Boolean(selectedRuleIds[c.fortisiem_rule_id])}
                              onChange={(e) =>
                                setSelectedRuleIds((prev) => ({ ...prev, [c.fortisiem_rule_id]: e.target.checked }))
                              }
                            />
                          </td>
                        )}
                        <td className="p-2 max-w-[230px] truncate" title={c.fortisiem_rule_id}>
                          <span className="font-medium text-slate-200">{c.rule_name}</span>
                          <span className="block text-[10px] font-mono text-slate-500">{c.fortisiem_rule_id}</span>
                        </td>
                        <td className="p-2 font-mono text-[10px]">
                          <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-cyan-300">
                            {c.semantic_archetype || c.rule_archetype}
                          </span>
                        </td>
                        <td className="p-2 font-mono text-[10px] whitespace-nowrap">
                          <span className="text-amber-300 font-bold">{c.priority_tier}</span> • {c.incident_count ?? 0} inc
                        </td>
                        <td className="p-2 font-mono text-[10px]">
                          <span
                            className={`px-1.5 py-0.5 rounded border ${
                              c.lifecycle_state === "CERTIFIED"
                                ? "bg-emerald-950/70 border-emerald-800 text-emerald-300"
                                : c.lifecycle_state === "BLOCKED" || c.lifecycle_state === "STALE"
                                ? "bg-rose-950/70 border-rose-800 text-rose-300"
                                : c.lifecycle_state === "HUMAN_APPROVAL_PENDING"
                                ? "bg-cyan-950/70 border-cyan-800 text-cyan-300"
                                : "bg-amber-950/60 border-amber-800 text-amber-300"
                            }`}
                          >
                            {c.lifecycle_state} v{c.contract_version}
                          </span>
                          {c.batch_eligible && (
                            <span className="ml-1 text-[9px] text-indigo-300">[Batch OK]</span>
                          )}
                        </td>
                        <td className="p-2 font-mono text-[10px] whitespace-nowrap">
                          <span>{c.dependency_status}</span> • <span className="text-slate-400">{c.risk_tier}</span>
                        </td>
                        <td className="p-2">
                          <button
                            type="button"
                            onClick={() => onInspectContract(c.fortisiem_rule_id)}
                            className="px-2 py-0.5 rounded border border-cyan-800 bg-cyan-950/60 hover:bg-cyan-900 text-cyan-200 text-[10px] font-semibold"
                          >
                            Inspect
                          </button>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between text-[11px] text-slate-400">
            <span>
              Showing page {contractsData?.page ?? 1} of {contractsData?.total_pages ?? 1} ({contractsData?.total ?? 0} matching contracts)
            </span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="px-2 py-1 rounded border border-slate-800 bg-slate-900 disabled:opacity-40"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                disabled={page >= (contractsData?.total_pages ?? 1)}
                onClick={() => setPage((p) => p + 1)}
                className="px-2 py-1 rounded border border-slate-800 bg-slate-900 disabled:opacity-40"
              >
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      )}

      {subView === "batch_groups" && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex items-center gap-1.5 text-slate-300">
                <input
                  type="checkbox"
                  checked={onlyEligibleGroups}
                  onChange={(e) => {
                    setOnlyEligibleGroups(e.target.checked);
                    setSelectedGroupKeys({});
                  }}
                />
                Show only batch-eligible groups
              </label>
              <select
                aria-label="Batch Group Priority Filter"
                value={batchGroupPriority}
                onChange={(e) => {
                  setBatchGroupPriority(e.target.value);
                  setSelectedGroupKeys({});
                }}
                className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-200"
              >
                <option value="ALL">All Priorities</option>
                <option value="P0">P0</option>
                <option value="P1">P1</option>
                <option value="P2">P2</option>
                <option value="P3">P3</option>
              </select>
            </div>
            {isAdmin && selectedGroups.length > 0 && (
              <button
                type="button"
                disabled={actingBatch}
                onClick={() => {
                  const combinedRuleIds: string[] = [];
                  const combinedExcluded: string[] = [];
                  const combinedHashes: Record<string, string> = {};
                  const previewItems: Array<Record<string, any>> = [];
                  for (const g of selectedGroups) {
                    const exclMap = excludedInGroup[g.group_key] || {};
                    for (const r of g.rules || []) {
                      if (exclMap[r.fortisiem_rule_id]) {
                        combinedExcluded.push(r.fortisiem_rule_id);
                      } else {
                        combinedRuleIds.push(r.fortisiem_rule_id);
                        if (r.contract_hash) combinedHashes[r.fortisiem_rule_id] = r.contract_hash;
                        previewItems.push(r);
                      }
                    }
                  }
                  openConfirmDialog({
                    action: "CERTIFY",
                    ruleIds: combinedRuleIds,
                    excludedIds: combinedExcluded,
                    hashes: combinedHashes,
                    itemsPreview: previewItems,
                    sourceLabel: `${selectedGroups.length} Selected Batch Group(s)`,
                  });
                }}
                className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-50 text-white font-semibold inline-flex items-center gap-1"
              >
                <CheckCircle2 className="w-3 h-3" /> Review &amp; Certify {selectedGroups.length} Selected Group(s)
              </button>
            )}
          </div>
          {batchGroupsList.length === 0 ? (
            <div className="p-4 rounded border border-slate-800 text-center text-xs text-slate-500">
              No batch certification groups available. Run &quot;Inventory &amp; Verify All Rules&quot; first.
            </div>
          ) : (
            <div className="space-y-2">
              {batchGroupsList.map((g: any) => {
                const isExp = expandedGroupKey === g.group_key;
                const exclMap = excludedInGroup[g.group_key] || {};
                const ruleIds = (g.rules || []).map((r: any) => r.fortisiem_rule_id);
                const excludedIds = ruleIds.filter((rid: string) => exclMap[rid]);
                const hashes: Record<string, string> = {};
                (g.rules || []).forEach((r: any) => {
                  if (r.contract_hash) hashes[r.fortisiem_rule_id] = r.contract_hash;
                });
                return (
                  <div key={g.group_key} className="p-3 rounded-lg border border-slate-800 bg-slate-900/60 space-y-2 text-[11px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          {isAdmin && g.batch_eligible && (
                            <input
                              type="checkbox"
                              checked={Boolean(selectedGroupKeys[g.group_key])}
                              onChange={(e) =>
                                setSelectedGroupKeys((prev) => ({
                                  ...prev,
                                  [g.group_key]: e.target.checked,
                                }))
                              }
                            />
                          )}
                          <strong className="text-cyan-300 font-mono">{g.semantic_archetype}</strong>
                          <span className="font-mono text-[10px] text-slate-500">{g.group_key}</span>
                          {g.batch_eligible ? (
                            <span className="px-1.5 py-0.5 rounded bg-emerald-950 border border-emerald-800 text-emerald-300 text-[10px]">
                              ELIGIBLE ({g.eligible_count}/{g.contract_count})
                            </span>
                          ) : (
                            <span className="px-1.5 py-0.5 rounded bg-rose-950 border border-rose-800 text-rose-300 text-[10px]">
                              INELIGIBLE ({g.blocking_reasons?.join(", ") || "UNVERIFIED"})
                            </span>
                          )}
                        </div>
                        <p className="text-slate-400 text-[10px] mt-0.5">{g.common_detection_semantics}</p>
                        <div className="text-[10px] font-mono text-slate-400 mt-0.5">
                          Incidents Covered: {g.total_incident_coverage} • Risk: {(g.risk_classification || []).join("/")} • Deps: {(g.dependency_status || []).join("/")}
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => setExpandedGroupKey(isExp ? null : g.group_key)}
                          className="px-2 py-1 rounded border border-slate-700 bg-slate-800 text-slate-200 text-[10px]"
                        >
                          {isExp ? "Hide Rules" : `Inspect ${g.contract_count} Rules`}
                        </button>
                        {isAdmin && g.batch_eligible && (
                          <button
                            type="button"
                            disabled={actingBatch}
                            onClick={() =>
                              openConfirmDialog({
                                action: "CERTIFY",
                                ruleIds,
                                excludedIds,
                                hashes,
                                itemsPreview: (g.rules || []).filter((r: any) => !exclMap[r.fortisiem_rule_id]),
                                groupKey: g.group_key,
                                sourceLabel: `Batch Group ${g.semantic_archetype}`,
                              })
                            }
                            className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-50 text-white text-[10px] font-semibold inline-flex items-center gap-1"
                          >
                            <CheckCircle2 className="w-3 h-3" /> Certify Group ({ruleIds.length - excludedIds.length})
                          </button>
                        )}
                        {isAdmin && (
                          <button
                            type="button"
                            disabled={actingBatch}
                            onClick={() =>
                              openConfirmDialog({
                                action: "REJECT",
                                ruleIds,
                                excludedIds,
                                hashes,
                                itemsPreview: (g.rules || []).filter((r: any) => !exclMap[r.fortisiem_rule_id]),
                                groupKey: g.group_key,
                                sourceLabel: `Batch Group ${g.semantic_archetype}`,
                              })
                            }
                            className="px-2 py-1 rounded bg-rose-900 hover:bg-rose-800 disabled:opacity-50 text-rose-100 text-[10px] font-semibold inline-flex items-center gap-1"
                          >
                            <XCircle className="w-3 h-3" /> Reject
                          </button>
                        )}
                      </div>
                    </div>
                    {isExp && (
                      <div className="border-t border-slate-800 pt-2 space-y-1 max-h-56 overflow-y-auto">
                        {(g.rules || []).map((r: any) => (
                          <div key={r.fortisiem_rule_id} className="flex items-center justify-between gap-2 text-[10px] py-1 border-b border-slate-800/50">
                            <div className="flex items-center gap-2 min-w-0">
                              {isAdmin && (
                                <label className="inline-flex items-center gap-1 text-slate-400 shrink-0">
                                  <input
                                    type="checkbox"
                                    checked={!exclMap[r.fortisiem_rule_id]}
                                    onChange={(e) =>
                                      setExcludedInGroup((prev) => ({
                                        ...prev,
                                        [g.group_key]: {
                                          ...(prev[g.group_key] || {}),
                                          [r.fortisiem_rule_id]: !e.target.checked,
                                        },
                                      }))
                                    }
                                  />
                                  Include
                                </label>
                              )}
                              <span className="font-mono text-slate-200 truncate">{r.rule_name} ({r.fortisiem_rule_id})</span>
                            </div>
                            <div className="flex items-center gap-2 shrink-0 font-mono text-slate-400">
                              <span>{r.priority_tier} • {r.incident_count} inc</span>
                              <button
                                type="button"
                                onClick={() => onInspectContract(r.fortisiem_rule_id)}
                                className="text-cyan-400 hover:underline"
                              >
                                Details
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {subView === "coverage" && coverageData && (
        <div className="space-y-2 text-[11px]">
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 font-mono">
            <div className="p-2 rounded bg-slate-900 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Rules w/ Incidents</span>
              <strong className="text-slate-100">{coverageData.rules_associated_with_incidents} / {coverageData.total_rule_count}</strong>
            </div>
            <div className="p-2 rounded bg-slate-900 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Observed Incidents</span>
              <strong className="text-slate-100">{coverageData.total_observed_incidents}</strong>
            </div>
            <div className="p-2 rounded bg-slate-900 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Verified Incident Cov</span>
              <strong className="text-cyan-300">{coverageData.deterministically_verified_incident_coverage_pct}%</strong>
            </div>
            <div className="p-2 rounded bg-slate-900 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Certified Incident Cov</span>
              <strong className="text-emerald-300">{coverageData.certified_incident_coverage_pct}%</strong>
            </div>
            <div className="p-2 rounded bg-slate-900 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Blocked Incident Cov</span>
              <strong className="text-rose-300">{coverageData.blocked_incident_coverage_pct}%</strong>
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            <div className="p-2.5 rounded border border-slate-800 bg-slate-900/50">
              <div className="font-semibold text-slate-200 mb-1">Priority Coverage (P0-P3)</div>
              {Object.entries(coverageData.priority_breakdown || {}).map(([p, d]: [string, any]) => (
                <div key={p} className="flex justify-between font-mono text-[10px] py-0.5 border-b border-slate-800/50">
                  <span className="text-amber-300">{p}</span>
                  <span>{d.rules} rules • {d.incidents} inc ({d.incident_share_pct}% | cum {d.cumulative_incident_coverage_pct}%)</span>
                </div>
              ))}
            </div>
            <div className="p-2.5 rounded border border-slate-800 bg-slate-900/50 max-h-48 overflow-y-auto">
              <div className="font-semibold text-slate-200 mb-1">Archetype Coverage</div>
              {(coverageData.archetype_breakdown || []).map((a: any) => (
                <div key={a.archetype} className="flex justify-between font-mono text-[10px] py-0.5 border-b border-slate-800/50">
                  <span className="text-cyan-300 truncate">{a.archetype}</span>
                  <span>{a.rules} rules • {a.incidents} inc • {a.verified_rules} ver</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {subView === "history" && (
        <div className="overflow-x-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-[11px]">
            <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
              <tr>
                <th className="p-2">Batch ID</th>
                <th className="p-2">Action</th>
                <th className="p-2">Actor</th>
                <th className="p-2">Counts</th>
                <th className="p-2">Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 text-slate-300">
              {batchHistory.length === 0 ? (
                <tr><td colSpan={5} className="p-4 text-center text-slate-500">No batch certification actions recorded yet.</td></tr>
              ) : (
                batchHistory.map((h) => (
                  <tr key={h.batch_id}>
                    <td className="p-2 font-mono text-[10px]">{h.batch_id}</td>
                    <td className="p-2 font-mono text-[10px]">{h.action}</td>
                    <td className="p-2">{h.actor_username}</td>
                    <td className="p-2 font-mono text-[10px]">{h.certified_count} proc / {h.excluded_count} excl</td>
                    <td className="p-2 text-slate-400">{h.review_notes}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Dedicated Certification Confirmation Dialog with Mandatory Review Notes */}
      {confirmDialog && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          data-testid="contract-certification-confirm-dialog"
        >
          <div className="w-full max-w-2xl rounded-xl border border-cyan-800 bg-slate-950 p-4 space-y-3 shadow-2xl text-xs">
            <div className="flex items-center justify-between border-b border-slate-800 pb-2">
              <div className="flex items-center gap-2">
                <ShieldCheck className={`w-4 h-4 ${confirmDialog.action === "CERTIFY" ? "text-emerald-400" : "text-rose-400"}`} />
                <span className="font-bold text-slate-100">
                  Confirm Contract {confirmDialog.action === "CERTIFY" ? "Certification" : "Rejection"} ({confirmDialog.ruleIds.length - confirmDialog.excludedIds.length} contract(s))
                </span>
              </div>
              <button
                type="button"
                onClick={() => setConfirmDialog(null)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-2.5 rounded-lg bg-slate-900/70 border border-slate-800 space-y-1 text-[11px]">
              <div><span className="text-slate-400">Source Scope:</span> <strong className="text-cyan-300">{confirmDialog.sourceLabel}</strong></div>
              <div>
                <span className="text-slate-400">Server-Side Guards:</span>{" "}
                <span className="text-slate-200">
                  Semantic hash verification ({Object.keys(confirmDialog.hashes).length} hash(es)), dependency check, and deterministic eligibility enforced on commit. Individual-review and blocked contracts are excluded.
                </span>
              </div>
              <div className="max-h-40 overflow-y-auto mt-1.5 space-y-1 border-t border-slate-800 pt-1.5 font-mono text-[10px]">
                {confirmDialog.itemsPreview.slice(0, 30).map((it, idx) => (
                  <div key={`${it.fortisiem_rule_id}-${idx}`} className="flex justify-between gap-2 text-slate-300">
                    <span className="truncate">{it.fortisiem_rule_id} ({it.semantic_archetype || it.rule_archetype || "VERIFIED"})</span>
                    <span className="shrink-0 text-slate-400">
                      {it.priority_tier || ""} • {it.incident_count ?? 0} inc • {it.dependency_status || "OK"}
                    </span>
                  </div>
                ))}
                {confirmDialog.itemsPreview.length > 30 && (
                  <div className="text-slate-500">... and {confirmDialog.itemsPreview.length - 30} more</div>
                )}
              </div>
            </div>

            <div className="space-y-1">
              <label className="block font-semibold text-slate-200">
                Mandatory Review Notes <span className="text-rose-400">*</span>
              </label>
              <textarea
                rows={3}
                value={confirmReviewNote}
                onChange={(e) => setConfirmReviewNote(e.target.value)}
                placeholder="Enter verification rationale, evidence checked, and sign-off justification (min 5 chars)..."
                className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-1 border-t border-slate-800">
              <button
                type="button"
                onClick={() => setConfirmDialog(null)}
                className="px-3 py-1.5 rounded border border-slate-700 bg-slate-900 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={actingBatch || confirmReviewNote.trim().length < 5}
                onClick={handleConfirmBatchAction}
                className={`px-3 py-1.5 rounded font-semibold text-white disabled:opacity-40 ${
                  confirmDialog.action === "CERTIFY"
                    ? "bg-emerald-700 hover:bg-emerald-600"
                    : "bg-rose-800 hover:bg-rose-700"
                }`}
              >
                {actingBatch
                  ? "Executing..."
                  : confirmDialog.action === "CERTIFY"
                  ? "Confirm Certification"
                  : "Confirm Rejection"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

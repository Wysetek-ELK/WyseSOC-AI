"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  History,
  Layers,
  RefreshCw,
  Search,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { ais32Api } from "@/lib/api";

interface RuleContractManagementPanelProps {
  isAdmin: boolean;
  selectedRuleId?: string | null;
  onInspectContract: (ruleId: string) => void;
  onContractsChanged?: () => void;
}

export function RuleContractManagementPanel({
  isAdmin,
  selectedRuleId,
  onInspectContract,
  onContractsChanged,
}: RuleContractManagementPanelProps) {
  const [subView, setSubView] = useState<"contracts" | "batch_groups" | "coverage" | "history">("contracts");
  const [loading, setLoading] = useState(false);
  const [reconciling, setReconciling] = useState(false);
  const [actingBatch, setActingBatch] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // Server-side paginated contracts state
  const [page, setPage] = useState(1);
  const [pageSize] = useState(20);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("PENDING_ACTION");
  const [archetypeFilter, setArchetypeFilter] = useState("ALL");
  const [riskFilter, setRiskFilter] = useState("ALL");
  const [depFilter, setDepFilter] = useState("ALL");
  const [sortBy, setSortBy] = useState("incident_count");
  const [sortDir, setSortDir] = useState("desc");

  const [contractsData, setContractsData] = useState<Record<string, any> | null>(null);
  const [selectedRuleIds, setSelectedRuleIds] = useState<Record<string, boolean>>({});
  const [batchReviewNote, setBatchReviewNote] = useState("");

  // Batch groups, coverage report & history
  const [batchGroupsData, setBatchGroupsData] = useState<Record<string, any> | null>(null);
  const [onlyEligibleGroups, setOnlyEligibleGroups] = useState(true);
  const [expandedGroupKey, setExpandedGroupKey] = useState<string | null>(null);
  const [excludedInGroup, setExcludedInGroup] = useState<Record<string, Record<string, boolean>>>({});
  const [coverageData, setCoverageData] = useState<Record<string, any> | null>(null);
  const [batchHistory, setBatchHistory] = useState<Array<Record<string, any>>>([]);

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
  }, [page, pageSize, search, statusFilter, archetypeFilter, riskFilter, depFilter, sortBy, sortDir]);

  const loadBatchGroups = useCallback(async () => {
    setLoading(true);
    try {
      const res = await ais32Api.getContractBatchGroups(onlyEligibleGroups);
      setBatchGroupsData(res);
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Failed to load batch groups" });
    } finally {
      setLoading(false);
    }
  }, [onlyEligibleGroups]);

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
    if (subView === "contracts") loadContracts();
    else if (subView === "batch_groups") loadBatchGroups();
    else loadCoverageAndHistory();
  }, [subView, loadContracts, loadBatchGroups, loadCoverageAndHistory]);

  const handleReconcileAll = async () => {
    setReconciling(true);
    setFeedback(null);
    try {
      const res = await ais32Api.reconcileContractsInventory(true);
      setFeedback({
        type: "ok",
        text: `Reconciled ${res.processed ?? 0} rule contracts (${res.created ?? 0} created, ${res.updated ?? 0} updated, ${res.preserved_certified ?? 0} certified preserved).`,
      });
      await loadContracts();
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

  const handleBatchAction = async (
    ruleIds: string[],
    excludedIds: string[],
    hashes: Record<string, string>,
    action: "CERTIFY" | "REJECT",
    groupKey?: string
  ) => {
    if (!ruleIds.length) return;
    if (action === "REJECT" && !batchReviewNote.trim()) {
      setFeedback({ type: "err", text: "Review notes are required when rejecting contracts." });
      return;
    }
    setActingBatch(true);
    setFeedback(null);
    try {
      const res = await ais32Api.executeContractBatchAction({
        rule_ids: ruleIds,
        excluded_rule_ids: excludedIds,
        expected_contract_hashes: hashes,
        action,
        review_notes: batchReviewNote.trim() || `Batch ${action.toLowerCase()} via Agent Intelligence Studio`,
        equivalence_group_key: groupKey || null,
      });
      setFeedback({
        type: "ok",
        text: `Batch ${res.batch_id}: ${res.processed_count} contract(s) ${action === "CERTIFY" ? "certified" : "rejected"} (${res.skipped_ineligible_count ?? 0} ineligible skipped).`,
      });
      setSelectedRuleIds({});
      setBatchReviewNote("");
      await Promise.all([loadContracts(), loadBatchGroups()]);
      if (onContractsChanged) onContractsChanged();
    } catch (e: any) {
      setFeedback({ type: "err", text: e?.message || "Batch action failed" });
    } finally {
      setActingBatch(false);
    }
  };

  const counts = contractsData?.summary_counts || {};
  const items: Array<Record<string, any>> = contractsData?.items || [];
  const selectedIdsList = Object.entries(selectedRuleIds).filter(([, v]) => v).map(([k]) => k);
  const selectedHashes: Record<string, string> = {};
  for (const it of items) {
    if (selectedRuleIds[it.fortisiem_rule_id] && it.contract_hash) {
      selectedHashes[it.fortisiem_rule_id] = it.contract_hash;
    }
  }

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
          </div>

          {isAdmin && selectedIdsList.length > 0 && (
            <div className="p-2 rounded-lg border border-cyan-800/70 bg-cyan-950/30 flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <span className="text-cyan-200 font-semibold">
                {selectedIdsList.length} contract(s) selected for batch action
              </span>
              <div className="flex flex-wrap items-center gap-1.5">
                <input
                  type="text"
                  value={batchReviewNote}
                  onChange={(e) => setBatchReviewNote(e.target.value)}
                  placeholder="Review notes (required for rejection)..."
                  className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200 w-56"
                />
                <button
                  type="button"
                  disabled={actingBatch}
                  onClick={() => handleBatchAction(selectedIdsList, [], selectedHashes, "CERTIFY")}
                  className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-50 text-white font-semibold"
                >
                  Certify Eligible Selected
                </button>
                <button
                  type="button"
                  disabled={actingBatch}
                  onClick={() => handleBatchAction(selectedIdsList, [], selectedHashes, "REJECT")}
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
            <label className="inline-flex items-center gap-1.5 text-slate-300">
              <input
                type="checkbox"
                checked={onlyEligibleGroups}
                onChange={(e) => setOnlyEligibleGroups(e.target.checked)}
              />
              Show only batch-eligible semantic equivalence groups
            </label>
            <input
              type="text"
              value={batchReviewNote}
              onChange={(e) => setBatchReviewNote(e.target.value)}
              placeholder="Batch certification/rejection review notes..."
              className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200 w-72"
            />
          </div>
          {(batchGroupsData?.groups || []).length === 0 ? (
            <div className="p-4 rounded border border-slate-800 text-center text-xs text-slate-500">
              No batch certification groups available. Run &quot;Inventory &amp; Verify All Rules&quot; first.
            </div>
          ) : (
            <div className="space-y-2">
              {(batchGroupsData?.groups || []).map((g: any) => {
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
                            onClick={() => handleBatchAction(ruleIds, excludedIds, hashes, "CERTIFY", g.group_key)}
                            className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-50 text-white text-[10px] font-semibold inline-flex items-center gap-1"
                          >
                            <CheckCircle2 className="w-3 h-3" /> Certify Group ({ruleIds.length - excludedIds.length})
                          </button>
                        )}
                        {isAdmin && (
                          <button
                            type="button"
                            disabled={actingBatch}
                            onClick={() => handleBatchAction(ruleIds, excludedIds, hashes, "REJECT", g.group_key)}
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
    </div>
  );
}

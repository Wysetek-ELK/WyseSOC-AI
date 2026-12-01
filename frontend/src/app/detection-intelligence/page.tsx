"use client";

import React, { useEffect, useState, useCallback } from "react";
import Link from "next/link";
import {
  FileCode2,
  Search,
  Upload,
  History,
  ShieldCheck,
  AlertTriangle,
  Activity,
  CheckCircle,
  AlertCircle,
  X,
  ChevronRight,
  ChevronLeft,
  Copy,
  Check,
  RotateCcw,
  Layers,
  Code2,
  GitBranch,
  Info,
} from "lucide-react";
import {
  api,
  RuleItem,
  RuleStatsResponse,
  RuleXmlPreviewResponse,
  RuleXmlImportBatchItem,
  RuleVersionItem,
} from "@/lib/api";
import { useApp } from "@/context/AppContext";
import { copyToClipboard } from "@/lib/clipboard";

type DrawerTab = "overview" | "logic" | "dependencies" | "versions" | "xml";

export default function RuleManagementPage() {
  const { user } = useApp();
  const isAdmin = user?.role === "Administrator";

  const [rules, setRules] = useState<RuleItem[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [page, setPage] = useState(1);
  const [pageSize] = useState(20);
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [parseStatusFilter, setParseStatusFilter] = useState("");
  const [readinessFilter, setReadinessFilter] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [ruleStats, setRuleStats] = useState<RuleStatsResponse | null>(null);
  const [isLoadingStats, setIsLoadingStats] = useState(true);
  const [banner, setBanner] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Rule Details Drawer
  const [selectedRule, setSelectedRule] = useState<RuleItem | null>(null);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("overview");
  const [ruleVersions, setRuleVersions] = useState<RuleVersionItem[]>([]);
  const [isLoadingDrawer, setIsLoadingDrawer] = useState(false);
  const [copiedXml, setCopiedXml] = useState(false);
  const [activatingVerId, setActivatingVerId] = useState<string | null>(null);

  // Import XML Dialog
  const [showImportDialog, setShowImportDialog] = useState(false);
  const [importStep, setImportStep] = useState<1 | 2 | 3 | 4>(1);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [orgScope, setOrgScope] = useState("GLOBAL");
  const [isPreviewing, setIsPreviewing] = useState(false);
  const [previewData, setPreviewData] = useState<RuleXmlPreviewResponse | null>(null);
  const [isConfirming, setIsConfirming] = useState(false);
  const [commitResult, setCommitResult] = useState<Record<string, any> | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  // Import History Modal
  const [showHistoryModal, setShowHistoryModal] = useState(false);
  const [historyItems, setHistoryItems] = useState<RuleXmlImportBatchItem[]>([]);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [expandedBatchId, setExpandedBatchId] = useState<string | null>(null);

  const loadRuleStats = useCallback(async () => {
    setIsLoadingStats(true);
    try {
      const stats = await api.getRuleStats();
      setRuleStats(stats);
    } catch (err) {
      console.error("Failed to load rule stats", err);
    } finally {
      setIsLoadingStats(false);
    }
  }, []);

  const loadRules = useCallback(async () => {
    setIsLoading(true);
    try {
      const data = await api.getRules({
        page,
        page_size: pageSize,
        search: search || undefined,
        category: categoryFilter || undefined,
        parse_status: parseStatusFilter || undefined,
      });
      setRules(data.items || []);
      setTotal(data.total || 0);
      setTotalPages(data.total_pages || 1);
    } catch (err) {
      console.error(err);
    } finally {
      setIsLoading(false);
    }
  }, [page, pageSize, search, categoryFilter, parseStatusFilter]);

  useEffect(() => {
    loadRuleStats();
  }, [loadRuleStats]);

  useEffect(() => {
    loadRules();
  }, [loadRules]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    loadRules();
  };

  const openRuleDrawer = async (rule: RuleItem) => {
    setSelectedRule(rule);
    setDrawerTab("overview");
    setIsLoadingDrawer(true);
    setRuleVersions([]);
    try {
      const [detail, verRes] = await Promise.all([
        api.getRuleDetail(rule.id),
        api.getRuleVersions(rule.id).catch(() => ({ versions: [] as RuleVersionItem[] })),
      ]);
      setSelectedRule(detail);
      setRuleVersions(verRes.versions || []);
    } catch (err: any) {
      setBanner({ type: "error", text: err.message || "Failed to load rule details" });
    } finally {
      setIsLoadingDrawer(false);
    }
  };

  const handleActivateVersion = async (versionId: string, versionNumber: number) => {
    if (!selectedRule || !isAdmin) return;
    if (!window.confirm(`Activate immutable version v${versionNumber} for "${selectedRule.name}"?`)) {
      return;
    }
    setActivatingVerId(versionId);
    try {
      await api.activateRuleVersion(selectedRule.id, versionId);
      setBanner({
        type: "success",
        text: `Activated version v${versionNumber} for ${selectedRule.name}.`,
      });
      await openRuleDrawer(selectedRule);
      loadRules();
      loadRuleStats();
    } catch (err: any) {
      setBanner({ type: "error", text: err.message || "Failed to activate rule version" });
    } finally {
      setActivatingVerId(null);
    }
  };

  const openImportModal = () => {
    setShowImportDialog(true);
    setImportStep(1);
    setSelectedFiles([]);
    setPreviewData(null);
    setCommitResult(null);
    setImportError(null);
  };

  const handleFilesSelected = (incoming: FileList | File[] | null) => {
    const picked = incoming ? Array.from(incoming) : [];
    if (picked.length === 0) return;
    setSelectedFiles((prev) => {
      const seen = new Set(prev.map((f) => `${f.name}:${f.size}:${f.lastModified}`));
      const next = [...prev];
      picked.forEach((f) => {
        const key = `${f.name}:${f.size}:${f.lastModified}`;
        if (!seen.has(key)) {
          seen.add(key);
          next.push(f);
        }
      });
      return next;
    });
    setImportError(null);
  };

  const handleRemoveSelectedFile = (index: number) => {
    setSelectedFiles((prev) => prev.filter((_, idx) => idx !== index));
  };

  const formatFileSize = (bytes: number) => {
    if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
    if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${bytes} B`;
  };

  const handleRunPreview = async () => {
    if (selectedFiles.length === 0) {
      setImportError("Select one or more FortiSIEM XML export files first.");
      return;
    }
    setIsPreviewing(true);
    setImportError(null);
    try {
      const res = await api.previewRuleXml(selectedFiles, orgScope);
      setPreviewData(res);
      setImportStep(2);
    } catch (err: any) {
      setImportError(err.message || "Failed to parse and preview XML file(s).");
    } finally {
      setIsPreviewing(false);
    }
  };

  const handleConfirmImport = async () => {
    if (!previewData) return;
    setIsConfirming(true);
    setImportError(null);
    setImportStep(3);
    try {
      const res = await api.confirmRuleXmlImport(previewData.preview_token, previewData.file_sha256);
      setCommitResult(res);
      setImportStep(4);
      loadRules();
      loadRuleStats();
    } catch (err: any) {
      setImportError(err.message || "Failed to commit XML import.");
      setImportStep(2);
    } finally {
      setIsConfirming(false);
    }
  };

  const openImportHistory = async () => {
    setShowHistoryModal(true);
    setIsLoadingHistory(true);
    setExpandedBatchId(null);
    try {
      const res = await api.getRuleImportHistory(50);
      setHistoryItems(res.items || []);
    } catch (err: any) {
      setBanner({ type: "error", text: err.message || "Failed to fetch import history" });
    } finally {
      setIsLoadingHistory(false);
    }
  };

  const getSeverityBadge = (sev: string) => {
    switch (sev?.toUpperCase()) {
      case "CRITICAL":
        return "bg-rose-950 text-rose-300 border-rose-800";
      case "HIGH":
        return "bg-orange-950 text-orange-300 border-orange-800";
      case "MEDIUM":
        return "bg-amber-950 text-amber-300 border-amber-800";
      default:
        return "bg-blue-950 text-blue-300 border-blue-800";
    }
  };

  const getReadinessBadge = (parseStatus?: string) => {
    switch ((parseStatus || "UNPARSED").toUpperCase()) {
      case "EXECUTABLE":
        return { label: "Executable", classes: "bg-emerald-950 text-emerald-300 border-emerald-800" };
      case "DEPENDENCY_REQUIRED":
        return { label: "Dependency Required", classes: "bg-amber-950 text-amber-300 border-amber-800" };
      case "PARTIALLY_SUPPORTED":
        return { label: "Partially Supported", classes: "bg-orange-950 text-orange-300 border-orange-800" };
      case "UNSUPPORTED":
        return { label: "Unsupported Syntax", classes: "bg-rose-950 text-rose-300 border-rose-800" };
      case "INVALID":
        return { label: "Invalid", classes: "bg-rose-950 text-rose-300 border-rose-800" };
      case "METADATA_ONLY":
      case "UNPARSED":
      default:
        return { label: "Needs XML Import", classes: "bg-slate-900 text-slate-300 border-slate-700" };
    }
  };

  const formatDate = (iso?: string | null) => {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleString();
    } catch {
      return iso;
    }
  };

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-base sm:text-lg font-bold tracking-tight text-slate-100 flex items-center gap-2">
            <FileCode2 className="h-4 w-4 text-cyan-400" />
            Rule Management
          </h1>
          <p className="text-xs text-slate-400 mt-0.5 flex items-center gap-1.5">
            <Info className="h-3.5 w-3.5 text-slate-500 shrink-0" />
            <span>Rule definitions are managed through FortiSIEM XML imports.</span>
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={openImportHistory}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium border border-slate-700 bg-slate-900 text-slate-200 hover:bg-slate-800 transition-colors"
          >
            <History className="h-3.5 w-3.5 text-slate-400" />
            <span>Import History</span>
          </button>

          {isAdmin && (
            <button
              type="button"
              onClick={openImportModal}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white transition-colors shadow-sm"
            >
              <Upload className="h-3.5 w-3.5" />
              <span>Import XML</span>
            </button>
          )}
        </div>
      </div>

      {/* Feedback Banner */}
      {banner && (
        <div
          role="status"
          className={`rounded-lg border p-2.5 text-xs flex items-center justify-between gap-3 ${
            banner.type === "success"
              ? "border-emerald-800 bg-emerald-950/40 text-emerald-300"
              : "border-rose-800 bg-rose-950/40 text-rose-300"
          }`}
        >
          <div className="flex items-center gap-2">
            {banner.type === "success" ? (
              <CheckCircle className="h-4 w-4 text-emerald-400 shrink-0" />
            ) : (
              <AlertCircle className="h-4 w-4 text-rose-400 shrink-0" />
            )}
            <span>{banner.text}</span>
          </div>
          <button
            type="button"
            aria-label="Dismiss notification"
            onClick={() => setBanner(null)}
            className="text-slate-400 hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* 4 Summary Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-3 shadow-sm">
          <div className="flex items-center justify-between text-slate-400 text-[11px] font-medium">
            <span>Total Rules</span>
            <FileCode2 className="h-3.5 w-3.5 text-cyan-400" />
          </div>
          <div className="mt-1 text-xl font-bold font-mono text-slate-100">
            {isLoadingStats ? "…" : (ruleStats?.total_rules ?? total).toLocaleString()}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-400">
            {ruleStats?.authoritative_xml_rules ?? 0} authoritative XML
          </div>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950 p-3 shadow-sm">
          <div className="flex items-center justify-between text-slate-400 text-[11px] font-medium">
            <span>Executable Rules</span>
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
          </div>
          <div className="mt-1 text-xl font-bold font-mono text-emerald-400">
            {isLoadingStats ? "…" : (ruleStats?.executable_rules ?? 0).toLocaleString()}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-400">
            Deterministic AST verified
          </div>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950 p-3 shadow-sm">
          <div className="flex items-center justify-between text-slate-400 text-[11px] font-medium">
            <span>Needs Attention</span>
            <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
          </div>
          <div className="mt-1 text-xl font-bold font-mono text-amber-300">
            {isLoadingStats ? "…" : (ruleStats?.needs_attention_rules ?? 0).toLocaleString()}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-400">
            {ruleStats?.dependency_blocked_rules ?? 0} deps · {ruleStats?.unsupported_rules ?? 0} unsupported
          </div>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950 p-3 shadow-sm">
          <div className="flex items-center justify-between text-slate-400 text-[11px] font-medium">
            <span>Incident Mapping Coverage</span>
            <Activity className="h-3.5 w-3.5 text-cyan-400" />
          </div>
          <div className="mt-1 text-xl font-bold font-mono text-cyan-300">
            {isLoadingStats ? "…" : `${ruleStats?.incident_mapping_coverage_pct ?? 0}%`}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-400">
            {ruleStats?.mapped_incidents_count ?? 0} / {ruleStats?.total_incidents_count ?? 0} incidents mapped
          </div>
        </div>
      </div>

      {/* Search & Filters */}
      <div className="flex flex-col md:flex-row gap-2.5 rounded-lg border border-slate-800 bg-slate-950 p-2.5">
        <form onSubmit={handleSearchSubmit} className="flex-1 relative">
          <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            aria-label="Search rules"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search rules by name, event type, or data source..."
            className="w-full rounded-md border border-slate-800 bg-slate-900 py-1.5 pl-8 pr-16 text-xs text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
          <button
            type="submit"
            className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded bg-cyan-600 px-2.5 py-0.5 text-[11px] font-medium text-white hover:bg-cyan-500"
          >
            Search
          </button>
        </form>

        <div className="flex flex-wrap gap-2 items-center">
          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => {
              setCategoryFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 focus:border-cyan-500 focus:outline-none"
          >
            <option value="">All Categories</option>
            <option value="Security">Security</option>
            <option value="Availability">Availability</option>
            <option value="Performance">Performance</option>
            <option value="Change">Change</option>
          </select>

          <select
            aria-label="Filter by readiness"
            value={parseStatusFilter}
            onChange={(e) => {
              setParseStatusFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 focus:border-cyan-500 focus:outline-none"
          >
            <option value="">All Readiness States</option>
            <option value="EXECUTABLE">Executable</option>
            <option value="NEEDS_ATTENTION">Needs Attention</option>
            <option value="DEPENDENCY_REQUIRED">Dependency Required</option>
            <option value="UNSUPPORTED">Unsupported Syntax</option>
            <option value="METADATA_ONLY">Needs XML Import</option>
          </select>

          <select
            aria-label="Filter by production readiness"
            value={readinessFilter}
            onChange={(e) => {
              setReadinessFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 focus:border-cyan-500 focus:outline-none"
          >
            <option value="">All Production Readiness</option>
            <option value="BLOCKED">Blocked / Incomplete</option>
            <option value="READY">Ready for Approval</option>
          </select>
        </div>
      </div>

      {/* Main Rules Table */}
      <div className="rounded-lg border border-slate-800 bg-slate-950 overflow-hidden shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-900/60 text-[11px] text-slate-400">
                <th className="py-2.5 px-3 font-medium">Rule Name</th>
                <th className="py-2.5 px-3 font-medium">Category</th>
                <th className="py-2.5 px-3 font-medium">Severity</th>
                <th className="py-2.5 px-3 font-medium">SIEM Status</th>
                <th className="py-2.5 px-3 font-medium">Version</th>
                <th className="py-2.5 px-3 font-medium">XML Readiness</th>
                <th className="py-2.5 px-3 font-medium">Production Readiness</th>
                <th className="py-2.5 px-3 font-medium">Last Imported</th>
                <th className="py-2.5 px-3 font-medium sticky right-0 bg-slate-900/95 border-l border-slate-800 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {isLoading ? (
                <tr>
                  <td colSpan={9} className="py-10 text-center text-slate-400 text-xs">
                    Loading rules…
                  </td>
                </tr>
              ) : rules.length === 0 ? (
                <tr>
                  <td colSpan={9} className="py-10 text-center text-slate-400 text-xs">
                    No rules found. Click <strong>Import XML</strong> to upload a FortiSIEM rule export.
                  </td>
                </tr>
              ) : (
                rules
                  .filter((rule) => {
                    if (!readinessFilter) return true;
                    const st = (rule.production_readiness_status || "").toUpperCase();
                    const isReady = st === "READY_FOR_APPROVAL" || st === "APPROVED" || st === "ACTIVE";
                    return readinessFilter === "READY" ? isReady : !isReady;
                  })
                  .map((rule) => {
                  const rBadge = getReadinessBadge(rule.parse_status);
                  const category = String(rule.parsed_metadata?.category || "Security");
                  const isSiemActive = (rule.status || "").toUpperCase() !== "INACTIVE" && (rule.status || "").toUpperCase() !== "DISABLED";
                  const gatesPassed = rule.gates_passed_count ?? 0;
                  const missingCount = rule.missing_requirements_count ?? 0;
                  const prodStatus = (rule.production_readiness_status || "INCOMPLETE").toUpperCase();
                  const prodLabel =
                    prodStatus === "ACTIVE"
                      ? "Active"
                      : prodStatus === "APPROVED"
                      ? "Approved"
                      : prodStatus === "READY_FOR_APPROVAL"
                      ? "Ready for Approval"
                      : prodStatus === "BLOCKED"
                      ? "Blocked"
                      : prodStatus === "LEARNING"
                      ? "Learning"
                      : prodStatus === "VALIDATING"
                      ? "Validating"
                      : "Incomplete";
                  const prodColor =
                    prodStatus === "ACTIVE" || prodStatus === "APPROVED"
                      ? "text-emerald-300"
                      : prodStatus === "READY_FOR_APPROVAL"
                      ? "text-cyan-300"
                      : prodStatus === "BLOCKED"
                      ? "text-rose-300"
                      : "text-amber-300";
                  return (
                    <tr
                      key={rule.id}
                      onClick={() => openRuleDrawer(rule)}
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          openRuleDrawer(rule);
                        }
                      }}
                      className="cursor-pointer hover:bg-slate-900/50 transition-colors focus:outline-none focus:bg-slate-900/60"
                    >
                      <td className="py-2.5 px-3">
                        <div className="font-semibold text-slate-100">{rule.name}</div>
                        <div className="text-[11px] text-slate-400 font-mono">{rule.event_type}</div>
                      </td>
                      <td className="py-2.5 px-3 text-slate-300">{category}</td>
                      <td className="py-2.5 px-3">
                        <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${getSeverityBadge(rule.severity)}`}>
                          {rule.severity}
                        </span>
                      </td>
                      <td className="py-2.5 px-3">
                        <span className={`inline-block px-2 py-0.5 rounded border text-[10px] font-semibold ${isSiemActive ? "bg-emerald-950 text-emerald-300 border-emerald-800" : "bg-slate-900 text-slate-400 border-slate-700"}`}>
                          {isSiemActive ? "SIEM ACTIVE" : (rule.status || "INACTIVE")}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 font-mono text-slate-300">
                        {rule.current_version_number && rule.current_version_number > 0
                          ? `v${rule.current_version_number}`
                          : "—"}
                      </td>
                      <td className="py-2.5 px-3">
                        <span className={`inline-block px-2 py-0.5 rounded border text-[10px] font-semibold ${rBadge.classes}`}>
                          {rBadge.label}
                        </span>
                      </td>
                      <td className="py-2.5 px-3">
                        <div className={`text-[11px] font-medium ${prodColor}`}>
                          {prodLabel}
                        </div>
                        <div className="text-[10px] text-slate-400 font-mono">
                          Gates: {gatesPassed}/8 ({missingCount} missing)
                        </div>
                        {rule.readiness_reason && prodStatus !== "ACTIVE" && prodStatus !== "APPROVED" && (
                          <div className="text-[10px] text-slate-400 max-w-[220px] truncate" title={rule.readiness_reason}>
                            {rule.readiness_reason}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-slate-400 text-[11px]">
                        {formatDate(rule.last_imported_at)}
                      </td>
                      <td
                        className="py-2.5 px-3 sticky right-0 bg-slate-950/95 border-l border-slate-800/80 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Link
                          href={`/agent-intelligence-studio?rule_id=${rule.id}`}
                          className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] font-medium text-cyan-300 hover:bg-slate-800"
                        >
                          Studio <ChevronRight className="h-3 w-3" />
                        </Link>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {totalPages > 1 && (
          <div className="flex items-center justify-between border-t border-slate-800 px-3 py-2 text-xs text-slate-400">
            <span>
              Page {page} of {totalPages} ({total} rules)
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 rounded border border-slate-800 bg-slate-900 px-2 py-1 text-xs disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" /> Prev
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="inline-flex items-center gap-1 rounded border border-slate-800 bg-slate-900 px-2 py-1 text-xs disabled:opacity-40"
              >
                Next <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Rule Details Drawer */}
      {selectedRule && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs" role="dialog" aria-modal="true" aria-label="Rule Details">
          <div className="w-full max-w-2xl bg-slate-950 border-l border-slate-800 h-full flex flex-col shadow-2xl">
            <div className="flex items-start justify-between border-b border-slate-800 p-4">
              <div>
                <h2 className="text-sm font-bold text-slate-100">{selectedRule.name}</h2>
                <p className="text-xs font-mono text-cyan-400 mt-0.5">{selectedRule.event_type}</p>
              </div>
              <button
                type="button"
                aria-label="Close rule details"
                onClick={() => setSelectedRule(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-900 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Tabs */}
            <div className="flex border-b border-slate-800 px-4 gap-1 overflow-x-auto text-xs">
              {(
                [
                  { id: "overview", label: "Overview", icon: Info },
                  { id: "logic", label: "Correlation Logic", icon: Layers },
                  { id: "dependencies", label: "Dependencies", icon: AlertTriangle },
                  { id: "versions", label: `Version History (${ruleVersions.length})`, icon: GitBranch },
                  { id: "xml", label: "Original XML", icon: Code2 },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setDrawerTab(tab.id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-2 border-b-2 font-medium whitespace-nowrap transition-colors ${
                    drawerTab === tab.id
                      ? "border-cyan-500 text-cyan-300"
                      : "border-transparent text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <tab.icon className="h-3.5 w-3.5" />
                  <span>{tab.label}</span>
                </button>
              ))}
            </div>

            {/* Drawer Body */}
            <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
              {isLoadingDrawer ? (
                <div className="py-12 text-center text-slate-400">Loading rule details…</div>
              ) : drawerTab === "overview" ? (
                <div className="space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded border border-slate-800 bg-slate-900/50 p-2.5">
                      <div className="text-[11px] text-slate-400">Source Provenance</div>
                      <div className="font-mono text-slate-200 mt-0.5">{selectedRule.source_type || "UNKNOWN"}</div>
                    </div>
                    <div className="rounded border border-slate-800 bg-slate-900/50 p-2.5">
                      <div className="text-[11px] text-slate-400">Readiness / Parse Status</div>
                      <div className="font-mono text-slate-200 mt-0.5">{selectedRule.parse_status || "UNPARSED"}</div>
                    </div>
                    <div className="rounded border border-slate-800 bg-slate-900/50 p-2.5">
                      <div className="text-[11px] text-slate-400">Active Version</div>
                      <div className="font-mono text-slate-200 mt-0.5">
                        {selectedRule.current_version_number ? `v${selectedRule.current_version_number}` : "None"}
                      </div>
                    </div>
                    <div className="rounded border border-slate-800 bg-slate-900/50 p-2.5">
                      <div className="text-[11px] text-slate-400">Linked Incidents</div>
                      <div className="font-mono text-slate-200 mt-0.5">
                        <Link
                          href={`/ai-triage-workbench?rule_id=${encodeURIComponent(selectedRule.event_type)}`}
                          className="text-cyan-400 hover:underline"
                        >
                          {selectedRule.incident_count} incidents →
                        </Link>
                      </div>
                    </div>
                  </div>

                  <div className="rounded border border-slate-800 bg-slate-900/40 p-3 space-y-1">
                    <div className="text-[11px] font-semibold text-slate-300">Description</div>
                    <p className="text-slate-300 leading-relaxed">{selectedRule.description || "No description provided."}</p>
                  </div>

                  {selectedRule.remediation && (
                    <div className="rounded border border-slate-800 bg-slate-900/40 p-3 space-y-1">
                      <div className="text-[11px] font-semibold text-slate-300">Remediation Guidance</div>
                      <p className="text-slate-300 leading-relaxed whitespace-pre-wrap">{selectedRule.remediation}</p>
                    </div>
                  )}

                  {selectedRule.parsed_metadata?.attackTechnique && (
                    <div className="rounded border border-slate-800 bg-slate-900/40 p-3">
                      <div className="text-[11px] font-semibold text-slate-300">MITRE ATT&amp;CK</div>
                      <div className="mt-1 font-mono text-slate-300">
                        Tactic: {selectedRule.parsed_metadata.attackTactic || "—"} | Technique:{" "}
                        {selectedRule.parsed_metadata.attackTechnique}{" "}
                        {selectedRule.parsed_metadata.attackTechniqueName
                          ? `(${selectedRule.parsed_metadata.attackTechniqueName})`
                          : ""}
                      </div>
                    </div>
                  )}
                </div>
              ) : drawerTab === "logic" ? (
                <div className="space-y-3">
                  <div className="rounded border border-slate-800 bg-slate-900/40 p-3 space-y-2">
                    <div className="text-[11px] font-semibold text-slate-300">Trigger Pattern &amp; Correlation Logic</div>
                    <pre className="p-2.5 rounded bg-slate-950 border border-slate-800 font-mono text-[11px] text-slate-200 whitespace-pre-wrap overflow-x-auto">
                      {selectedRule.pattern_logic || "No authoritative correlation pattern imported yet."}
                    </pre>
                  </div>

                  {selectedRule.active_version?.clear_conditions && (
                    <div className="rounded border border-slate-800 bg-slate-900/40 p-3 space-y-2">
                      <div className="text-[11px] font-semibold text-slate-300">
                        Clear Condition (Separated from Trigger)
                      </div>
                      <pre className="p-2.5 rounded bg-slate-950 border border-slate-800 font-mono text-[11px] text-slate-300 whitespace-pre-wrap overflow-x-auto">
                        {JSON.stringify(selectedRule.active_version.clear_conditions, null, 2)}
                      </pre>
                    </div>
                  )}
                </div>
              ) : drawerTab === "dependencies" ? (
                <div className="space-y-2.5">
                  <div className="text-[11px] text-slate-400">
                    External FortiSIEM groups, watchlists, and CMDB attributes referenced by this rule:
                  </div>
                  {!selectedRule.dependencies || selectedRule.dependencies.length === 0 ? (
                    <div className="rounded border border-slate-800 bg-slate-900/40 p-4 text-center text-slate-400">
                      No external group or watchlist dependencies detected.
                    </div>
                  ) : (
                    selectedRule.dependencies.map((dep: any) => (
                      <div
                        key={dep.id}
                        className="rounded border border-slate-800 bg-slate-900/50 p-3 flex items-center justify-between gap-3"
                      >
                        <div>
                          <div className="font-mono font-semibold text-slate-200">{dep.dependency_identifier}</div>
                          <div className="text-[11px] text-slate-400 mt-0.5">Type: {dep.dependency_type}</div>
                        </div>
                        <span
                          className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${
                            dep.resolution_status === "RESOLVED"
                              ? "bg-emerald-950 text-emerald-300 border-emerald-800"
                              : dep.resolution_status === "OUTPUT_ONLY"
                              ? "bg-blue-950 text-blue-300 border-blue-800"
                              : "bg-amber-950 text-amber-300 border-amber-800"
                          }`}
                        >
                          {dep.resolution_status}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              ) : drawerTab === "versions" ? (
                <div className="space-y-2.5">
                  {ruleVersions.length === 0 ? (
                    <div className="rounded border border-slate-800 bg-slate-900/40 p-4 text-center text-slate-400">
                      No immutable XML versions recorded yet.
                    </div>
                  ) : (
                    ruleVersions.map((ver) => (
                      <div key={ver.id} className="rounded border border-slate-800 bg-slate-900/50 p-3 space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-bold text-slate-100">v{ver.version_number}</span>
                            {ver.is_active && (
                              <span className="px-2 py-0.5 rounded border border-emerald-800 bg-emerald-950 text-emerald-300 text-[10px] font-semibold">
                                ACTIVE
                              </span>
                            )}
                            <span className="text-[11px] text-slate-400">{ver.parse_status}</span>
                          </div>
                          {isAdmin && !ver.is_active && (
                            <button
                              type="button"
                              disabled={activatingVerId === ver.id}
                              onClick={() => handleActivateVersion(ver.id, ver.version_number)}
                              className="inline-flex items-center gap-1 rounded border border-cyan-800 bg-cyan-950 px-2 py-0.5 text-[11px] font-medium text-cyan-300 hover:bg-cyan-900 disabled:opacity-50"
                            >
                              <RotateCcw className="h-3 w-3" />
                              <span>{activatingVerId === ver.id ? "Activating…" : "Activate"}</span>
                            </button>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 font-mono space-y-0.5">
                          <div>Imported: {formatDate(ver.import_timestamp)} by {ver.imported_by}</div>
                          <div>Canonical SHA-256: {ver.canonical_definition_sha256.slice(0, 24)}…</div>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              ) : (
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] text-slate-400">Preserved Original FortiSIEM XML</span>
                    <button
                      type="button"
                      onClick={async () => {
                        const txt = selectedRule.active_version?.original_xml || selectedRule.raw_rule_text || "";
                        if (await copyToClipboard(txt)) {
                          setCopiedXml(true);
                          setTimeout(() => setCopiedXml(false), 2000);
                        }
                      }}
                      className="inline-flex items-center gap-1 rounded border border-slate-800 bg-slate-900 px-2 py-1 text-[11px] text-slate-300 hover:text-white"
                    >
                      {copiedXml ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                      <span>{copiedXml ? "Copied" : "Copy XML"}</span>
                    </button>
                  </div>
                  <pre className="p-3 rounded bg-slate-900 border border-slate-800 font-mono text-[11px] text-slate-300 whitespace-pre-wrap overflow-x-auto max-h-[65vh]">
                    {selectedRule.active_version?.original_xml || selectedRule.raw_rule_text || "No XML stored."}
                  </pre>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Import XML 4-Step Dialog */}
      {showImportDialog && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs" role="dialog" aria-modal="true" aria-label="Import FortiSIEM Rule XML">
          <div className="w-full max-w-2xl rounded-xl border border-slate-800 bg-slate-950 shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
              <div>
                <h2 className="text-sm font-bold text-slate-100">Import FortiSIEM XML Rules</h2>
                <p className="text-[11px] text-slate-400">
                  Step {importStep} of 4 —{" "}
                  {importStep === 1
                    ? "Upload XML"
                    : importStep === 2
                    ? "Review Detected Rules"
                    : importStep === 3
                    ? "Confirm & Commit"
                    : "Import Result"}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close import dialog"
                onClick={() => setShowImportDialog(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-900 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="p-4 space-y-4 text-xs max-h-[75vh] overflow-y-auto">
              {importError && (
                <div className="rounded-lg border border-rose-800 bg-rose-950/40 p-3 text-rose-300 flex items-center gap-2">
                  <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
                  <span>{importError}</span>
                </div>
              )}

              {importStep === 1 && (
                <div className="space-y-3">
                  <label className="block">
                    <span className="text-slate-300 font-medium block mb-1">
                      FortiSIEM Rule XML Files (.xml)
                    </span>
                    <input
                      id="xml-files-input"
                      name="xml_files"
                      type="file"
                      multiple
                      accept=".xml,text/xml,application/xml"
                      onChange={(e) => {
                        const snapshot = e.target.files ? Array.from(e.target.files) : [];
                        handleFilesSelected(snapshot);
                        e.target.value = "";
                      }}
                      className="block w-full rounded-md border border-slate-800 bg-slate-900 p-2 text-xs text-slate-200 file:mr-3 file:rounded file:border-0 file:bg-cyan-600 file:px-3 file:py-1 file:text-xs file:font-semibold file:text-white hover:file:bg-cyan-500"
                    />
                    <span className="mt-1 block text-[11px] text-slate-400">
                      Select one or more FortiSIEM XML exports (max 50 files, 10 MB per file). You can add files across multiple picks.
                    </span>
                  </label>

                  {selectedFiles.length > 0 && (
                    <div className="rounded-md border border-slate-800 bg-slate-900/70 p-2.5 space-y-1.5">
                      <div className="flex items-center justify-between text-[11px] text-slate-300">
                        <span className="font-medium">
                          {selectedFiles.length} file{selectedFiles.length === 1 ? "" : "s"} selected (
                          {formatFileSize(selectedFiles.reduce((acc, f) => acc + f.size, 0))} total)
                        </span>
                        <button
                          type="button"
                          onClick={() => setSelectedFiles([])}
                          className="text-slate-400 hover:text-rose-300 text-[11px]"
                        >
                          Clear all
                        </button>
                      </div>
                      <ul className="max-h-32 overflow-y-auto divide-y divide-slate-800/70">
                        {selectedFiles.map((f, idx) => (
                          <li key={`${f.name}-${f.size}-${f.lastModified}`} className="flex items-center justify-between py-1 text-[11px]">
                            <span className="truncate font-mono text-slate-200 pr-2">{f.name}</span>
                            <div className="flex items-center gap-2 shrink-0">
                              <span className="text-slate-400 font-mono">{formatFileSize(f.size)}</span>
                              <button
                                type="button"
                                aria-label={`Remove ${f.name}`}
                                onClick={() => handleRemoveSelectedFile(idx)}
                                className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-rose-300"
                              >
                                <X className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <label className="block">
                    <span className="text-slate-300 font-medium block mb-1">Organization Scope</span>
                    <input
                      id="xml-org-scope-input"
                      name="organization_scope"
                      type="text"
                      value={orgScope}
                      onChange={(e) => setOrgScope(e.target.value)}
                      placeholder="GLOBAL"
                      className="w-full rounded-md border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                    />
                  </label>
                </div>
              )}

              {(importStep === 2 || importStep === 3) && previewData && (
                <div className="space-y-3">
                  {previewData.filenames && previewData.filenames.length > 0 && (
                    <div className="rounded border border-slate-800 bg-slate-900/70 px-2.5 py-1.5 text-[11px] text-slate-300 flex items-center justify-between gap-2">
                      <span className="truncate">
                        Staged from <strong className="text-slate-100">{previewData.files_count || previewData.filenames.length}</strong> XML file{(previewData.files_count || previewData.filenames.length) === 1 ? "" : "s"}:{" "}
                        <span className="font-mono text-slate-400">{previewData.filenames.join(", ")}</span>
                      </span>
                    </div>
                  )}
                  <div className="grid grid-cols-4 gap-2 text-center">
                    <div className="rounded border border-slate-800 bg-slate-900 p-2">
                      <div className="text-[10px] text-slate-400">Detected</div>
                      <div className="text-base font-bold font-mono text-slate-100">{previewData.counts.total_detected}</div>
                    </div>
                    <div className="rounded border border-emerald-900/60 bg-emerald-950/30 p-2">
                      <div className="text-[10px] text-emerald-300">New / Upgraded</div>
                      <div className="text-base font-bold font-mono text-emerald-300">
                        {previewData.counts.new + previewData.counts.metadata_upgrades}
                      </div>
                    </div>
                    <div className="rounded border border-cyan-900/60 bg-cyan-950/30 p-2">
                      <div className="text-[10px] text-cyan-300">Updated / Unchanged</div>
                      <div className="text-base font-bold font-mono text-cyan-300">
                        {previewData.counts.updated} / {previewData.counts.unchanged}
                      </div>
                    </div>
                    <div className="rounded border border-amber-900/60 bg-amber-950/30 p-2">
                      <div className="text-[10px] text-amber-300">Deps / Invalid / Conflicts</div>
                      <div className="text-base font-bold font-mono text-amber-300">
                        {previewData.counts.dependency_warnings} / {previewData.counts.invalid} / {previewData.counts.conflicts}
                      </div>
                    </div>
                  </div>

                  <div className="max-h-60 overflow-y-auto rounded border border-slate-800">
                    <table className="w-full text-left text-[11px]">
                      <thead className="bg-slate-900 text-slate-400 sticky top-0">
                        <tr>
                          <th className="py-1.5 px-2.5">Rule</th>
                          <th className="py-1.5 px-2.5">Action</th>
                          <th className="py-1.5 px-2.5">Parser Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/60">
                        {previewData.items.slice(0, 100).map((it, idx) => (
                          <tr key={`${it.event_type}-${idx}`}>
                            <td className="py-1.5 px-2.5">
                              <div className="font-medium text-slate-200">{it.name}</div>
                              <div className="font-mono text-[10px] text-slate-400">{it.event_type}</div>
                            </td>
                            <td className="py-1.5 px-2.5 font-mono text-cyan-300">{it.action}</td>
                            <td className="py-1.5 px-2.5 font-mono text-slate-300">{it.parse_status || "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {importStep === 4 && commitResult && (
                <div className="space-y-3">
                  <div className="rounded-lg border border-emerald-800 bg-emerald-950/40 p-3 text-emerald-300 flex items-center gap-2">
                    <CheckCircle className="h-4 w-4 shrink-0 text-emerald-400" />
                    <span>
                      Committed batch <strong className="font-mono">{commitResult.batch_code}</strong> ({commitResult.import_status}).
                    </span>
                  </div>
                  <div className="grid grid-cols-3 gap-2 font-mono text-[11px]">
                    <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
                      New: <strong>{commitResult.new_count}</strong> | Upgraded: <strong>{commitResult.metadata_upgrade_count}</strong>
                    </div>
                    <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
                      Updated: <strong>{commitResult.updated_count}</strong> | Unchanged: <strong>{commitResult.unchanged_count}</strong>
                    </div>
                    <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
                      Versions Created: <strong>{commitResult.versions_created}</strong>
                    </div>
                  </div>
                </div>
              )}
            </div>

            <div className="flex items-center justify-end gap-2 border-t border-slate-800 px-4 py-3">
              {importStep === 1 && (
                <>
                  <button
                    type="button"
                    onClick={() => setShowImportDialog(false)}
                    className="rounded border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-900"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={selectedFiles.length === 0 || isPreviewing}
                    onClick={handleRunPreview}
                    className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
                  >
                    {isPreviewing
                      ? `Analyzing ${selectedFiles.length} File${selectedFiles.length === 1 ? "" : "s"}…`
                      : `Preview Import${selectedFiles.length > 1 ? ` (${selectedFiles.length} Files)` : ""}`}
                  </button>
                </>
              )}
              {(importStep === 2 || importStep === 3) && (
                <>
                  <button
                    type="button"
                    disabled={isConfirming}
                    onClick={() => setImportStep(1)}
                    className="rounded border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-900 disabled:opacity-50"
                  >
                    Back
                  </button>
                  <button
                    type="button"
                    disabled={isConfirming}
                    onClick={handleConfirmImport}
                    className="rounded bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                  >
                    {isConfirming ? "Committing…" : "Confirm Import"}
                  </button>
                </>
              )}
              {importStep === 4 && (
                <button
                  type="button"
                  onClick={() => setShowImportDialog(false)}
                  className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500"
                >
                  Done
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Import History Modal */}
      {showHistoryModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs" role="dialog" aria-modal="true" aria-label="XML Import History">
          <div className="w-full max-w-3xl rounded-xl border border-slate-800 bg-slate-950 shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
              <h2 className="text-sm font-bold text-slate-100">XML Import History</h2>
              <button
                type="button"
                aria-label="Close import history"
                onClick={() => setShowHistoryModal(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-900 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="p-4 max-h-[70vh] overflow-y-auto">
              {isLoadingHistory ? (
                <div className="py-10 text-center text-xs text-slate-400">Loading import history…</div>
              ) : historyItems.length === 0 ? (
                <div className="py-10 text-center text-xs text-slate-400">No XML imports recorded yet.</div>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 text-[11px] text-slate-400">
                    <tr>
                      <th className="py-2 px-2.5">Filename</th>
                      <th className="py-2 px-2.5">Date</th>
                      <th className="py-2 px-2.5">Imported By</th>
                      <th className="py-2 px-2.5">Rules</th>
                      <th className="py-2 px-2.5">Result</th>
                      <th className="py-2 px-2.5 text-right">Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {historyItems.map((batch) => (
                      <React.Fragment key={batch.id}>
                        <tr>
                          <td className="py-2 px-2.5 font-mono text-slate-200">{batch.filename}</td>
                          <td className="py-2 px-2.5 text-slate-400 text-[11px]">{formatDate(batch.committed_at || batch.upload_timestamp)}</td>
                          <td className="py-2 px-2.5 text-slate-300">{batch.imported_by_username}</td>
                          <td className="py-2 px-2.5 font-mono text-slate-300">{batch.total_detected}</td>
                          <td className="py-2 px-2.5 font-mono text-emerald-300">{batch.import_status}</td>
                          <td className="py-2 px-2.5 text-right">
                            <button
                              type="button"
                              onClick={() => setExpandedBatchId(expandedBatchId === batch.id ? null : batch.id)}
                              className="text-cyan-400 hover:underline text-[11px]"
                            >
                              {expandedBatchId === batch.id ? "Hide" : "Inspect"}
                            </button>
                          </td>
                        </tr>
                        {expandedBatchId === batch.id && (
                          <tr>
                            <td colSpan={6} className="bg-slate-900/50 p-3 text-[11px] font-mono text-slate-300">
                              Batch: {batch.batch_code} | SHA-256: {batch.file_sha256.slice(0, 20)}… | New: {batch.new_count}, Upgraded: {batch.metadata_upgrade_count}, Updated: {batch.updated_count}, Unchanged: {batch.unchanged_count}, Invalid: {batch.invalid_count}, Conflicts: {batch.conflict_count}
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

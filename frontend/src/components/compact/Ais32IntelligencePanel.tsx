"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  Building2,
  ChevronDown,
  ChevronUp,
  Database,
  Edit3,
  ExternalLink,
  FileText,
  History,
  Lock,
  Plus,
  RefreshCw,
  Scale,
  Search,
  Shield,
  ShieldCheck,
  X,
} from "lucide-react";
import { api, ais32Api, Ais32ContractSummary, Ais32OrgContextItem } from "@/lib/api";
import { FourAgentTimelinePanel } from "@/components/compact/FourAgentTimelinePanel";
import { RuleContractManagementPanel } from "@/components/compact/RuleContractManagementPanel";

interface Ais32IntelligencePanelProps {
  variant: "overview" | "accuracy" | "org_registry";
  isAdmin: boolean;
  isViewer?: boolean;
  userCustomer?: string | null;
  selectedRuleId?: string | null;
  selectedRuleCustomer?: string | null;
  onOpenOrgRegistry?: () => void;
  onOrgSummaryChange?: (summary: { total: number; approved: number; pending: number }) => void;
}

export function Ais32IntelligencePanel({
  variant,
  isAdmin,
  isViewer = false,
  userCustomer,
  selectedRuleId,
  selectedRuleCustomer,
  onOpenOrgRegistry,
  onOrgSummaryChange,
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
  const [benchCohort, setBenchCohort] = useState("AIS_4_1_DEV20");
  const [benchMode, setBenchMode] = useState<"MODE_A" | "MODE_B" | "MODE_C">("MODE_C");
  const [benchProfile, setBenchProfile] = useState("AIS42E-CANDIDATE");
  const [recoveringEvidence, setRecoveringEvidence] = useState(false);
  const [recoveryResult, setRecoveryResult] = useState<Record<string, any> | null>(null);
  const [runningBenchmark, setRunningBenchmark] = useState(false);
  const [benchRunStatus, setBenchRunStatus] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState<number>(0);
  const [expandedRuleTable, setExpandedRuleTable] = useState(!selectedRuleId);

  // Contract Drawer state
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerDetail, setDrawerDetail] = useState<Record<string, any> | null>(null);
  const [drawerHistory, setDrawerHistory] = useState<Array<Record<string, any>>>([]);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [approvingContract, setApprovingContract] = useState(false);
  const [contractReviewNote, setContractReviewNote] = useState("");

  // Centralized Org Intelligence Registry state
  const isTenantLocked = Boolean(!isAdmin);
  const [availableTenants, setAvailableTenants] = useState<string[]>([]);
  const [orgTenantFilter, setOrgTenantFilter] = useState(isTenantLocked && userCustomer ? userCustomer : "ALL");
  const [orgStatusFilter, setOrgStatusFilter] = useState("ALL");
  const [orgTypeFilter, setOrgTypeFilter] = useState("ALL");
  const [orgSearch, setOrgSearch] = useState("");
  const [orgSubView, setOrgSubView] = useState<"records" | "review_queue" | "audit">(() => {
    if (typeof window !== "undefined") {
      const sv = new URLSearchParams(window.location.search).get("subview");
      if (sv === "review_queue" || sv === "audit") return sv;
    }
    return "records";
  });
  const [reviewQueueItems, setReviewQueueItems] = useState<Array<Record<string, any>>>([]);
  const [reviewQueueSummary, setReviewQueueSummary] = useState<Record<string, any> | null>(null);
  const [queueTypeFilter, setQueueTypeFilter] = useState("ALL");
  const [queueSortBy, setQueueSortBy] = useState<"incident_impact" | "type" | "tenant">("incident_impact");
  const [queueGroupByTenant, setQueueGroupByTenant] = useState(true);
  const [expandedEvidenceQueueId, setExpandedEvidenceQueueId] = useState<string | null>(null);
  const [editingQueueId, setEditingQueueId] = useState<string | null>(null);
  const [editQueuePattern, setEditQueuePattern] = useState("");
  const [editQueueRules, setEditQueueRules] = useState("");
  const [editQueueDesc, setEditQueueDesc] = useState("");
  const [editQueueEvidence, setEditQueueEvidence] = useState("");
  const [editQueueValidUntil, setEditQueueValidUntil] = useState("");
  const [authConfirmDialog, setAuthConfirmDialog] = useState<{
    mode: "SINGLE" | "BATCH";
    action: "APPROVE" | "REJECT" | "REQUEST_EVIDENCE";
    recordIds: string[];
    itemsPreview: Array<Record<string, any>>;
    tenantLabel: string;
  } | null>(null);
  const [authConfirmEvidence, setAuthConfirmEvidence] = useState("");
  const [authConfirmAttested, setAuthConfirmAttested] = useState(false);
  const [gapOnboardingModal, setGapOnboardingModal] = useState<{
    actionId: string;
    tenant: string;
    contextType: string;
    proposedEntities: string[];
    selectedEntities: string[];
    affectedIncidents: string[];
    affectedRules: string[];
    existingEvidence: string;
    missingInfo: string[];
    recommendedResolution: string;
  } | null>(null);
  const [gapEvidenceInput, setGapEvidenceInput] = useState("");
  const [gapRulesInput, setGapRulesInput] = useState("");
  const [gapValidUntilInput, setGapValidUntilInput] = useState("");
  const [gapApproveAfterCreate, setGapApproveAfterCreate] = useState(false);
  const [gapAttestedConfirmed, setGapAttestedConfirmed] = useState(false);
  const [gapSubmitting, setGapSubmitting] = useState(false);
  const [selectedQueueRecordIds, setSelectedQueueRecordIds] = useState<string[]>([]);
  const [batchEvidence, setBatchEvidence] = useState("");
  const [batchSubmitting, setBatchSubmitting] = useState(false);
  const [showAddForm, setShowAddForm] = useState(false);
  const [newCustomer, setNewCustomer] = useState(isTenantLocked && userCustomer ? userCustomer : "DEFAULT");
  const [customCustomer, setCustomCustomer] = useState("");
  const [newType, setNewType] = useState("AUTHORIZED_SCANNER");
  const [newValue, setNewValue] = useState("");
  const [newPattern, setNewPattern] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newEvidence, setNewEvidence] = useState("");
  const [newValidFrom, setNewValidFrom] = useState("");
  const [newValidUntil, setNewValidUntil] = useState("");
  const [newAllowedRules, setNewAllowedRules] = useState("");
  const [savingOrg, setSavingOrg] = useState(false);
  const [discoveringOrg, setDiscoveringOrg] = useState(false);
  const [decisionReasonById, setDecisionReasonById] = useState<Record<string, string>>({});

  // Record editing state (PATCH /api/ais32/org-context/{id})
  const [editingRecordId, setEditingRecordId] = useState<string | null>(null);
  const [editPattern, setEditPattern] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editSource, setEditSource] = useState("");
  const [editEvidence, setEditEvidence] = useState("");
  const [editAllowedRules, setEditAllowedRules] = useState("");
  const [editValidUntil, setEditValidUntil] = useState("");
  const [editClearValidity, setEditClearValidity] = useState(false);
  const [updatingOrg, setUpdatingOrg] = useState(false);

  // Audit history state (GET /api/audit?resource_type=ORGANIZATIONAL_CONTEXT)
  const [auditLogs, setAuditLogs] = useState<Array<Record<string, any>>>([]);
  const [loadingAudit, setLoadingAudit] = useState(false);
  const [auditRecordFilterId, setAuditRecordFilterId] = useState<string | null>(null);

  const syncOrgState = useCallback(
    (oRes: { available_tenants?: string[]; items?: Ais32OrgContextItem[] }) => {
      const items = oRes.items || [];
      setOrgItems(items);
      const derived = new Set<string>(oRes.available_tenants || []);
      items.forEach((it) => {
        if (it.customer) derived.add(it.customer);
      });
      if (userCustomer && userCustomer !== "DEFAULT") derived.add(userCustomer);
      const sortedTenants = isTenantLocked && userCustomer
        ? [userCustomer]
        : Array.from(derived).filter(Boolean).sort();
      setAvailableTenants(sortedTenants);
      if (onOrgSummaryChange) {
        onOrgSummaryChange({
          total: items.length,
          approved: items.filter((i) => i.approval_status === "APPROVED").length,
          pending: items.filter((i) => i.approval_status === "PENDING").length,
        });
      }
    },
    [isTenantLocked, userCustomer, onOrgSummaryChange]
  );

  const loadAuditHistory = useCallback(
    async (recordId?: string | null) => {
      if (!isAdmin) return;
      setLoadingAudit(true);
      try {
        const res = await api.getAuditLogs({
          resource_type: "ORGANIZATIONAL_CONTEXT",
          resource_id: recordId || undefined,
          page: 1,
          page_size: 100,
        });
        setAuditLogs(res.items || []);
      } catch {
        setAuditLogs([]);
      } finally {
        setLoadingAudit(false);
      }
    },
    [isAdmin]
  );

  const loadAll = useCallback(async () => {
    setNowMs(Date.now());
    setLoading(true);
    setErrorMsg(null);
    try {
      if (variant === "org_registry") {
        const [tRes, oRes, qRes] = await Promise.all([
          ais32Api.getOrgContextTypes(),
          ais32Api.listOrgContext(isTenantLocked && userCustomer ? userCustomer : undefined),
          ais32Api.getOrgContextReviewQueue(isTenantLocked && userCustomer ? userCustomer : undefined).catch(() => ({ items: [] })),
        ]);
        setOrgTypes(tRes.supported_types || []);
        syncOrgState(oRes);
        setReviewQueueItems(qRes.items || []);
        setReviewQueueSummary(qRes || null);
        if (isAdmin) {
          await loadAuditHistory(auditRecordFilterId);
        }
        return;
      }

      const ov = await ais32Api.getOverview();
      setOverview(ov);
      setAis33Plan(ov?.ais33_readiness || null);

      if (variant === "overview") {
        const [cRes, tRes, oRes] = await Promise.all([
          ais32Api.listContracts(),
          ais32Api.getOrgContextTypes(),
          ais32Api.listOrgContext(isTenantLocked && userCustomer ? userCustomer : undefined),
        ]);
        setContracts(cRes.items || []);
        setOrgTypes(tRes.supported_types || []);
        syncOrgState(oRes);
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
  }, [variant, isAdmin, isTenantLocked, userCustomer, syncOrgState, loadAuditHistory, auditRecordFilterId]);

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
    action: "APPROVE" | "CERTIFY" | "REJECT" | "REQUEST_CORRECTION"
  ) => {
    setApprovingContract(true);
    try {
      const updated = await ais32Api.saveContract(ruleId, {
        overrides: {},
        approve: action === "APPROVE" || action === "CERTIFY",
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

  const handleVerifyContract = async (ruleId: string) => {
    setApprovingContract(true);
    try {
      const res = await ais32Api.verifyContract(ruleId, true);
      setDrawerDetail((prev) => ({
        ...(prev || {}),
        approval_state: res.approval_state ?? prev?.approval_state,
        technical_verification: {
          technically_verified: res.technically_verified,
          checks: res.checks,
          blockers: res.blockers,
          support_classification: res.support_classification,
        },
      }));
      const h = await ais32Api.getContractHistory(ruleId).catch(() => ({ history: [] }));
      setDrawerHistory(h.history || []);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Contract technical verification failed");
    } finally {
      setApprovingContract(false);
    }
  };

  const refreshOrgList = async () => {
    const [oRes, qRes] = await Promise.all([
      ais32Api.listOrgContext(isTenantLocked && userCustomer ? userCustomer : undefined),
      ais32Api.getOrgContextReviewQueue(isTenantLocked && userCustomer ? userCustomer : undefined).catch(() => ({ items: [] })),
    ]);
    syncOrgState(oRes);
    setReviewQueueItems(qRes.items || []);
    setReviewQueueSummary(qRes || null);
    if (isAdmin) {
      await loadAuditHistory(auditRecordFilterId);
    }
  };

  const handleCreateOrgContext = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newValue.trim()) return;
    setSavingOrg(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const resolvedCustomer = isTenantLocked && userCustomer
        ? userCustomer
        : (newCustomer === "__CUSTOM__" ? customCustomer.trim() : newCustomer.trim()) || "DEFAULT";
      const rulesScope = newAllowedRules
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const metaPayload: Record<string, any> = {};
      if (newEvidence.trim()) metaPayload.supporting_evidence = newEvidence.trim();
      if (rulesScope.length > 0) metaPayload.allowed_rules = rulesScope;
      await ais32Api.createOrgContext({
        customer: resolvedCustomer,
        context_type: newType,
        context_value: newValue.trim(),
        match_pattern: newPattern.trim() || newValue.trim(),
        description: newDesc.trim(),
        valid_from: newValidFrom.trim() ? new Date(newValidFrom).toISOString() : null,
        valid_until: newValidUntil.trim() ? new Date(newValidUntil).toISOString() : null,
        metadata_json: metaPayload,
        auto_approve: false,
      });
      setNewValue("");
      setNewPattern("");
      setNewDesc("");
      setNewEvidence("");
      setNewValidFrom("");
      setNewValidUntil("");
      setNewAllowedRules("");
      setCustomCustomer("");
      setStatusMsg(`Added ${newType} context record for tenant '${resolvedCustomer}'.`);
      await refreshOrgList();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to create organizational context");
    } finally {
      setSavingOrg(false);
    }
  };

  const handleDecideOrg = async (id: string, action: "APPROVE" | "REJECT" | "REVOKE" | "UNKNOWN" | "REQUEST_EVIDENCE") => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const reason = (decisionReasonById[id] || "").trim();
      await ais32Api.decideOrgContext(id, { action, reason });
      setDecisionReasonById((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
      setStatusMsg(`Updated record decision to ${action}.`);
      await refreshOrgList();
    } catch (err: any) {
      setErrorMsg(err?.message || "Decision update failed");
    }
  };

  const handleConfirmAuthDecision = async () => {
    if (!authConfirmDialog) return;
    const evText = authConfirmEvidence.trim();
    const needsExplicitEvidence =
      authConfirmDialog.action === "APPROVE" &&
      authConfirmDialog.itemsPreview.some(
        (it) =>
          it.authorization_classification === "EXPLICIT_AUTHORIZATION" &&
          !String(it.supporting_evidence || "").trim()
      );
    if (needsExplicitEvidence && evText.length < 3) {
      setErrorMsg("Authoritative supporting evidence / ticket reference is required to approve EXPLICIT_AUTHORIZATION records.");
      return;
    }
    if (needsExplicitEvidence && !authConfirmAttested) {
      setErrorMsg("Explicit reviewer attestation confirming evidence inspection is required before approving explicit authorizations.");
      return;
    }
    setBatchSubmitting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      if (authConfirmDialog.mode === "SINGLE" && authConfirmDialog.recordIds.length === 1) {
        const rid = authConfirmDialog.recordIds[0];
        if (evText && authConfirmDialog.action === "APPROVE") {
          await ais32Api.updateOrgContext(rid, {
            metadata_json: { supporting_evidence: evText },
          });
        }
        await ais32Api.decideOrgContext(rid, {
          action: authConfirmDialog.action,
          reason: evText,
          attestation_confirmed: authConfirmDialog.action === "APPROVE" ? authConfirmAttested : false,
          evidence_reference: evText || undefined,
          evidence_type: authConfirmDialog.action === "APPROVE" ? "REVIEWED_AUTHORIZATION_EVIDENCE" : undefined,
          authoritative_source: authConfirmDialog.action === "APPROVE" ? "SOC_ADMIN_ATTESTATION" : undefined,
        });
        setStatusMsg(`Updated record decision to ${authConfirmDialog.action} and reconciled Manual Action Center.`);
      } else {
        const res = await ais32Api.batchDecideOrgContext({
          record_ids: authConfirmDialog.recordIds,
          action: authConfirmDialog.action,
          reason: evText,
          supporting_evidence: evText,
          attestation_confirmed: authConfirmDialog.action === "APPROVE" ? authConfirmAttested : false,
          evidence_reference: evText || undefined,
          evidence_type: authConfirmDialog.action === "APPROVE" ? "REVIEWED_AUTHORIZATION_EVIDENCE" : undefined,
          authoritative_source: authConfirmDialog.action === "APPROVE" ? "SOC_ADMIN_ATTESTATION" : undefined,
        });
        setSelectedQueueRecordIds([]);
        setStatusMsg(`Batch ${authConfirmDialog.action} applied to ${res.processed_count ?? 0} record(s) for tenant '${res.tenant}'.`);
      }
      await ais32Api.reconcileManualActions().catch(() => null);
      setAuthConfirmDialog(null);
      setAuthConfirmEvidence("");
      setAuthConfirmAttested(false);
      setBatchEvidence("");
      await refreshOrgList();
    } catch (err: any) {
      setErrorMsg(err?.message || `Authorization ${authConfirmDialog.action.toLowerCase()} failed`);
    } finally {
      setBatchSubmitting(false);
    }
  };

  const handleSaveQueueScopeEdit = async (e: React.FormEvent, recordId: string) => {
    e.preventDefault();
    setUpdatingOrg(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const rulesScope = editQueueRules.split(",").map((s) => s.trim()).filter(Boolean);
      await ais32Api.updateOrgContext(recordId, {
        match_pattern: editQueuePattern.trim() || undefined,
        description: editQueueDesc.trim(),
        valid_until: editQueueValidUntil.trim() ? new Date(editQueueValidUntil).toISOString() : undefined,
        metadata_json: {
          supporting_evidence: editQueueEvidence.trim(),
          allowed_rules: rulesScope,
        },
      });
      setEditingQueueId(null);
      setStatusMsg("Updated proposed authorization scope and supporting evidence.");
      await refreshOrgList();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to update proposed authorization scope");
    } finally {
      setUpdatingOrg(false);
    }
  };

  const handlePrefillGapOnboarding = (qItem: Record<string, any>) => {
    const ents = Array.isArray(qItem.proposed_scope?.observed_entities)
      ? qItem.proposed_scope.observed_entities.map((x: any) => String(x).trim()).filter(Boolean)
      : [];
    const rules = Array.isArray(qItem.affected_rules) ? qItem.affected_rules.map((r: any) => String(r).trim()).filter(Boolean) : [];
    setGapOnboardingModal({
      actionId: String(qItem.action_id || qItem.queue_item_id || ""),
      tenant: String(qItem.tenant || ""),
      contextType: String(qItem.authorization_type || "AUTHORIZED_SCANNER"),
      proposedEntities: ents,
      selectedEntities: ents,
      affectedIncidents: Array.isArray(qItem.affected_incidents) ? qItem.affected_incidents.map(String) : [],
      affectedRules: rules,
      existingEvidence: String(qItem.supporting_evidence || ""),
      missingInfo: Array.isArray(qItem.missing_information) ? qItem.missing_information.map(String) : [],
      recommendedResolution: String(qItem.recommended_resolution || ""),
    });
    setGapEvidenceInput(String(qItem.supporting_evidence || ""));
    setGapRulesInput(rules.join(", "));
    setGapValidUntilInput("");
    setGapApproveAfterCreate(false);
    setGapAttestedConfirmed(false);
  };

  const handleSubmitGapOnboarding = async () => {
    if (!gapOnboardingModal) return;
    const targets = gapOnboardingModal.selectedEntities;
    if (targets.length === 0) {
      setErrorMsg("Select at least one proposed entity to onboard.");
      return;
    }
    const evClean = gapEvidenceInput.trim();
    if (evClean.length < 3 || ["n/a", "na", "none", "null", "tbd", "test", "ok"].includes(evClean.toLowerCase())) {
      setErrorMsg("Authoritative supporting evidence (minimum 3 characters, non-placeholder) is required.");
      return;
    }
    setGapSubmitting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const rulesScope = gapRulesInput.split(",").map((s) => s.trim()).filter(Boolean);
      const validUntilIso = gapValidUntilInput.trim() ? `${gapValidUntilInput.trim()}T23:59:59Z` : null;
      const createdIds: string[] = [];
      for (const ent of targets) {
        const res = await ais32Api.createOrgContext({
          customer: gapOnboardingModal.tenant,
          context_type: gapOnboardingModal.contextType,
          context_value: `${gapOnboardingModal.contextType}: ${ent}`,
          match_pattern: ent,
          description: `Onboarded from gap ${gapOnboardingModal.actionId}`,
          valid_until: validUntilIso,
          metadata_json: {
            supporting_evidence: evClean,
            allowed_rules: rulesScope,
            source_gap_action_id: gapOnboardingModal.actionId,
            affected_incidents: gapOnboardingModal.affectedIncidents,
          },
          auto_approve: false,
        });
        if (res?.id) createdIds.push(String(res.id));
      }
      if (gapApproveAfterCreate && isAdmin && createdIds.length > 0) {
        if (!gapAttestedConfirmed) {
          throw new Error("Check the reviewer attestation box to confirm you inspected the authoritative supporting evidence.");
        }
        if (createdIds.length === 1) {
          await ais32Api.decideOrgContext(createdIds[0], {
            action: "APPROVE",
            reason: evClean,
            attestation_confirmed: true,
            evidence_reference: evClean,
            evidence_type: "REVIEWED_AUTHORIZATION_EVIDENCE",
            authoritative_source: "SOC_ADMIN_ATTESTATION",
          });
        } else {
          await ais32Api.batchDecideOrgContext({
            record_ids: createdIds,
            action: "APPROVE",
            reason: evClean,
            supporting_evidence: evClean,
            attestation_confirmed: true,
            evidence_reference: evClean,
            evidence_type: "REVIEWED_AUTHORIZATION_EVIDENCE",
            authoritative_source: "SOC_ADMIN_ATTESTATION",
          });
        }
      }
      await ais32Api.reconcileManualActions().catch(() => null);
      const remaining = Math.max(0, gapOnboardingModal.proposedEntities.length - targets.length);
      setStatusMsg(
        `Onboarded ${createdIds.length} entity record(s) for ${gapOnboardingModal.tenant}` +
          (remaining > 0 ? ` (${remaining} unselected entity(ies) remain open for review).` : ".")
      );
      setGapOnboardingModal(null);
      await refreshOrgList();
    } catch (err: any) {
      setErrorMsg(err?.message || "Multi-entity gap onboarding failed");
    } finally {
      setGapSubmitting(false);
    }
  };

  const startEditOrg = (item: Ais32OrgContextItem) => {
    setEditingRecordId(item.id);
    setEditPattern(item.match_pattern || "");
    setEditDesc(item.description || "");
    setEditSource(item.source_system || "MANUAL_ADMIN");
    setEditEvidence(String(item.metadata_json?.supporting_evidence || ""));
    setEditAllowedRules(
      Array.isArray(item.metadata_json?.allowed_rules) ? item.metadata_json.allowed_rules.join(", ") : ""
    );
    setEditValidUntil(item.valid_until ? String(item.valid_until).slice(0, 10) : "");
    setEditClearValidity(false);
  };

  const handleUpdateOrgContext = async (e: React.FormEvent, recordId: string) => {
    e.preventDefault();
    setUpdatingOrg(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const rulesScope = editAllowedRules
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await ais32Api.updateOrgContext(recordId, {
        match_pattern: editPattern.trim() || undefined,
        description: editDesc.trim(),
        source_system: editSource.trim() || undefined,
        valid_until: !editClearValidity && editValidUntil.trim() ? new Date(editValidUntil).toISOString() : undefined,
        clear_validity: editClearValidity,
        metadata_json: {
          supporting_evidence: editEvidence.trim(),
          allowed_rules: rulesScope,
        },
      });
      setEditingRecordId(null);
      setStatusMsg(
        `Updated record v${res.record_version ?? ""} (status: ${res.approval_status || "UPDATED"}).`
      );
      await refreshOrgList();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to update organizational context");
    } finally {
      setUpdatingOrg(false);
    }
  };

  const handleDiscoverOrgProposals = async () => {
    setDiscoveringOrg(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await ais32Api.discoverOrgContextProposals("AIS_4_1_DEV20");
      setStatusMsg(
        `Discovery finished: ${res.persisted_new_count ?? 0} new proposed record(s), ${res.skipped_duplicates ?? 0} already tracked.`
      );
      await refreshOrgList();
    } catch (err: any) {
      setErrorMsg(err?.message || "Auto-discovery of proposed context failed");
    } finally {
      setDiscoveringOrg(false);
    }
  };

  const handleInspectRecordAudit = async (recordId: string) => {
    setAuditRecordFilterId(recordId);
    setOrgSubView("audit");
    await loadAuditHistory(recordId);
  };

  const handleThresholdDecision = async (decision: "APPROVE" | "REVOKE") => {
    try {
      await ais32Api.decideAcceptanceThresholds({
        decision,
        cohort_key: overview?.pilot_certification_readiness?.cohort_key || "AIS_3_3_PILOT_COHORT",
        notes: decision === "APPROVE" ? "Owner sign-off via Agent Intelligence Studio UI" : "Revoked via Agent Intelligence Studio UI",
      });
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || `Threshold ${decision.toLowerCase()} failed`);
    }
  };

  const handleRecoverCohortEvidence = async () => {
    setRecoveringEvidence(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await ais32Api.recoverCohortEvidence(benchCohort, true, 120);
      setRecoveryResult(res);
      setStatusMsg(
        `Evidence recovery (${benchCohort}): evaluated=${res.total_evaluated ?? 0}, recovered=${res.recovered_or_enriched_count ?? 0}.`
      );
    } catch (err: any) {
      setErrorMsg(err?.message || "Cohort evidence recovery failed");
    } finally {
      setRecoveringEvidence(false);
    }
  };

  const handleLaunchBenchmarkRun = async () => {
    setRunningBenchmark(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const stamp = new Date().toISOString().replace(/[-:T.Z]/g, "").slice(0, 14);
      const rk = `AIS42D-${benchCohort}-${benchMode}-${stamp}`;
      const res = await ais32Api.executeRun({
        cohortKey: benchCohort,
        mode: benchMode,
        runKey: rk,
        candidateProfile: benchMode === "MODE_A" ? undefined : benchProfile,
        allowProvisionalGt2: true,
        background: true,
      });
      setRunKeyInput(rk);
      const st = await ais32Api.getRunStatus(rk, benchCohort, benchMode).catch(() => res);
      setBenchRunStatus({ ...res, ...st, run_key: rk, mode: benchMode, cohort_key: benchCohort });
      setStatusMsg(`Sequential GPU benchmark launched: ${rk} (${benchMode}, ${benchCohort}).`);
    } catch (err: any) {
      setErrorMsg(err?.message || "Benchmark run launch failed");
    } finally {
      setRunningBenchmark(false);
    }
  };

  const handleCheckBenchmarkRunStatus = async () => {
    const rk = (benchRunStatus?.run_key || runKeyInput || "").trim();
    if (!rk) return;
    try {
      const st = await ais32Api.getRunStatus(rk, benchCohort, benchMode);
      setBenchRunStatus((prev) => ({ ...(prev || {}), ...st, run_key: rk, mode: benchMode }));
      if (st.status === "COMPLETED" || (st.total_cohort_items > 0 && (st.total_completed_records ?? 0) >= st.total_cohort_items)) {
        const ev = await ais32Api.evaluateRun(rk, benchMode).catch(() => null);
        if (ev) {
          setBenchRunStatus((prev) => ({ ...(prev || {}), evaluation: ev }));
        }
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "Run status refresh failed");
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
      const [resA, resB, resC, res3] = await Promise.allSettled([
        ais32Api.evaluateRun(rk, "MODE_A"),
        ais32Api.evaluateRun(rk, "MODE_B"),
        ais32Api.evaluateRun(rk, "MODE_C"),
        ais32Api.evaluateThreeWay(rk),
      ]);
      if (resA.status === "fulfilled") setEvalModeA(resA.value);
      const primaryRes = resB.status === "fulfilled" ? resB.value : (resC.status === "fulfilled" ? resC.value : null);
      if (primaryRes) {
        setEvalModeB(primaryRes);
        if (isAdmin && primaryRes.cohort_key) {
          ais32Api.getContextDependencyGaps(primaryRes.cohort_key).then(setEvidenceGaps).catch(() => {});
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
      if (resA.status === "rejected" && resB.status === "rejected" && resC.status === "rejected") {
        setErrorMsg(`No evaluation results found for run key '${rk}'`);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "Run evaluation failed");
    }
  };

  if (loading && !overview && variant !== "org_registry") {
    return (
      <div className="p-3 rounded-xl border border-slate-800 bg-slate-900/50 text-xs text-slate-400 flex items-center gap-2">
        <RefreshCw className="w-3.5 h-3.5 animate-spin text-cyan-400" />
        Loading AIS 3.2 Universal Rule Intelligence...
      </div>
    );
  }

  // Compute rule-relevant organizational context when inside an individual rule workspace
  const activeRuleContract = selectedRuleId
    ? contracts.find((c) => c.fortisiem_rule_id === selectedRuleId || c.rule_db_id === selectedRuleId) || null
    : null;
  const ruleRelevantTypes = activeRuleContract?.approved_organizational_context_types || [];
  const normalizedRuleCustomer =
    selectedRuleCustomer && selectedRuleCustomer !== "GLOBAL" && selectedRuleCustomer !== "DEFAULT"
      ? selectedRuleCustomer
      : null;
  const ruleRelevantOrgItems = selectedRuleId
    ? orgItems.filter((item) => {
        if (normalizedRuleCustomer && item.customer !== normalizedRuleCustomer) {
          return false;
        }
        const scopedRules: string[] = Array.isArray(item.metadata_json?.allowed_rules)
          ? item.metadata_json.allowed_rules.map((r: unknown) => String(r).trim().toLowerCase())
          : [];
        const matchesExplicitRule =
          scopedRules.length > 0 &&
          (scopedRules.includes(String(selectedRuleId).toLowerCase()) ||
            (activeRuleContract?.fortisiem_rule_id
              ? scopedRules.includes(activeRuleContract.fortisiem_rule_id.toLowerCase())
              : false));
        if (scopedRules.length > 0 && !matchesExplicitRule) {
          return false;
        }
        if (matchesExplicitRule) return true;
        return ruleRelevantTypes.includes(item.context_type);
      })
    : [];

  const isExpiredOrgItem = (item: Ais32OrgContextItem) => {
    if (item.verification_status === "EXPIRED") return true;
    if (!item.valid_until || !nowMs) return false;
    return new Date(item.valid_until).getTime() < nowMs;
  };

  // Filtered items & metrics for the centralized Organizational Intelligence Registry
  const tenantScopedItems = orgItems.filter((item) =>
    orgTenantFilter === "ALL" ? true : item.customer === orgTenantFilter
  );
  const filteredOrgItems = tenantScopedItems.filter((item) => {
    if (orgStatusFilter !== "ALL" && item.approval_status !== orgStatusFilter) return false;
    if (orgTypeFilter !== "ALL" && item.context_type !== orgTypeFilter) return false;
    if (orgSearch.trim()) {
      const q = orgSearch.trim().toLowerCase();
      const hay = [
        item.customer,
        item.context_type,
        item.context_value,
        item.match_pattern,
        item.description,
        item.source_system,
        String(item.metadata_json?.supporting_evidence || ""),
      ]
        .join(" ")
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const filteredAuditLogs = auditLogs.filter((log) => {
    if (auditRecordFilterId) return true;
    if (orgTenantFilter === "ALL") return true;
    return String(log.details?.customer || "") === orgTenantFilter;
  });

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
      {statusMsg && (
        <div className="p-2.5 rounded-lg border border-emerald-800/70 bg-emerald-950/30 text-xs text-emerald-300 flex items-center justify-between">
          <span>{statusMsg}</span>
          <button type="button" onClick={() => setStatusMsg(null)} className="text-emerald-200 hover:text-white">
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
                <Link
                  href="/agent-intelligence-studio?tab=organizational_intelligence"
                  onClick={(e) => {
                    if (onOpenOrgRegistry) {
                      e.preventDefault();
                      onOpenOrgRegistry();
                    }
                  }}
                  className="px-2.5 py-1 rounded-md border border-indigo-700/70 bg-indigo-950/60 hover:bg-indigo-900/70 text-indigo-200 text-[11px] font-semibold flex items-center gap-1"
                  title="Open centralized tenant-level Organizational Intelligence Registry"
                >
                  <Building2 className="w-3.5 h-3.5" />
                  Centralized Org Registry
                  <ExternalLink className="w-3 h-3" />
                </Link>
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
                  {overview?.approved_contracts ?? 0} Cert • {overview?.technically_verified_contracts ?? 0} Verif • {overview?.provisional_contracts ?? 0} Prov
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
                    <Link
                      href="/agent-intelligence-studio?tab=organizational_intelligence"
                      onClick={(e) => {
                        if (onOpenOrgRegistry) {
                          e.preventDefault();
                          onOpenOrgRegistry();
                        }
                      }}
                      className="inline-flex items-center gap-1 text-indigo-300 hover:text-indigo-200 font-semibold text-left"
                    >
                      Open Centralized Org Registry <ExternalLink className="w-3 h-3" />
                    </Link>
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

            {/* Rule-Relevant Organizational Context (Read-Only Scope + Link to Centralized Registry) */}
            {selectedRuleId && (
              <div
                className="border-t border-slate-800/80 pt-2.5 space-y-2"
                data-testid="rule-relevant-org-context"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <Building2 className="w-3.5 h-3.5 text-indigo-400" />
                    <span className="font-semibold text-slate-200">
                      Rule-Relevant Organizational Context
                    </span>
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-400">
                      {ruleRelevantOrgItems.filter((i) => i.approval_status === "APPROVED" && !isExpiredOrgItem(i)).length} approved / {ruleRelevantOrgItems.length} relevant
                    </span>
                    {ruleRelevantTypes.map((t) => (
                      <span
                        key={t}
                        className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-indigo-950/60 border border-indigo-800/60 text-indigo-300"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                  <Link
                    href="/agent-intelligence-studio?tab=organizational_intelligence"
                    onClick={(e) => {
                      if (onOpenOrgRegistry) {
                        e.preventDefault();
                        onOpenOrgRegistry();
                      }
                    }}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-300 hover:text-indigo-200"
                  >
                    Manage in Centralized Organizational Intelligence Registry
                    <ExternalLink className="w-3 h-3" />
                  </Link>
                </div>

                {ruleRelevantOrgItems.length === 0 ? (
                  <div className="p-2.5 rounded-lg border border-slate-800/80 bg-slate-900/40 text-[11px] text-slate-400">
                    No tenant-isolated organizational context records match this rule&apos;s applicable categories ({ruleRelevantTypes.join(", ") || "none"}) — missing context defaults to <code className="text-amber-300">UNKNOWN</code>.
                  </div>
                ) : (
                  <div className="overflow-x-auto max-h-48 overflow-y-auto rounded-lg border border-slate-800">
                    <table className="w-full text-left text-[11px] border-collapse">
                      <thead className="sticky top-0 bg-slate-900 text-slate-400 border-b border-slate-800">
                        <tr>
                          <th className="p-2">Tenant</th>
                          <th className="p-2">Type</th>
                          <th className="p-2">Value / Pattern</th>
                          <th className="p-2">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/70 text-slate-300">
                        {ruleRelevantOrgItems.map((item) => (
                          <tr key={item.id} className="hover:bg-slate-900/40">
                            <td className="p-2 font-mono whitespace-nowrap">{item.customer}</td>
                            <td className="p-2 font-mono text-cyan-300 whitespace-nowrap">{item.context_type}</td>
                            <td className="p-2">
                              <span className="font-medium text-slate-200">{item.context_value}</span>
                              <span className="block text-[10px] font-mono text-slate-500">{item.match_pattern}</span>
                            </td>
                            <td className="p-2 font-mono whitespace-nowrap">
                              <span
                                className={`px-1.5 py-0.5 rounded text-[10px] ${
                                  isExpiredOrgItem(item)
                                    ? "bg-rose-950 text-rose-300"
                                    : item.approval_status === "APPROVED"
                                    ? "bg-emerald-950 text-emerald-300"
                                    : item.approval_status === "UNKNOWN"
                                    ? "bg-slate-800 text-slate-300"
                                    : item.approval_status === "REJECTED" || item.approval_status === "REVOKED"
                                    ? "bg-rose-950 text-rose-300"
                                    : "bg-amber-950 text-amber-300"
                                }`}
                              >
                                {isExpiredOrgItem(item) ? "EXPIRED" : item.approval_status}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            {/* AIS 4.2c Four-Agent Investigation Timeline */}
            <FourAgentTimelinePanel />

            {/* AIS 4.2d Evidence Recovery & Sequential GPU Benchmark Controls (Admin) */}
            {isAdmin && (
              <div
                className="p-3 rounded-lg border border-slate-800 bg-slate-900/50 space-y-2 text-[11px]"
                data-testid="ais42d-benchmark-recovery-controls"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-cyan-300 flex items-center gap-1.5">
                    <Activity className="w-3.5 h-3.5" />
                    Four-Agent Evidence Recovery &amp; Sequential Live GPU Benchmark
                  </span>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <select
                      value={benchCohort}
                      onChange={(e) => setBenchCohort(e.target.value)}
                      className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200 font-mono"
                    >
                      <option value="AIS_4_1_DEV20">AIS_4_1_DEV20 (N=20)</option>
                      <option value="AIS_3_0_INDEPENDENT_HOLDOUT_100">AIS_3_0_INDEPENDENT_HOLDOUT_100 (N=100)</option>
                      <option value="AIS_3_2_DEVELOPMENT">AIS_3_2_DEVELOPMENT</option>
                      <option value="AIS_2_6E_FROZEN_20">AIS_2_6E_FROZEN_20 (N=20)</option>
                    </select>
                    <select
                      value={benchMode}
                      onChange={(e) => setBenchMode(e.target.value as "MODE_A" | "MODE_B" | "MODE_C")}
                      className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200 font-mono"
                    >
                      <option value="MODE_C">MODE_C (Four-Agent)</option>
                      <option value="MODE_B">MODE_B (Hybrid)</option>
                      <option value="MODE_A">MODE_A (Baseline)</option>
                    </select>
                    <select
                      value={benchProfile}
                      onChange={(e) => setBenchProfile(e.target.value)}
                      className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200 font-mono"
                    >
                      <option value="AIS42E-CANDIDATE">AIS42E-CANDIDATE</option>
                      <option value="AIS42D-CANDIDATE">AIS42D-CANDIDATE</option>
                      <option value="AIS42C-CANDIDATE">AIS42C-CANDIDATE</option>
                      <option value="AIS42B-CANDIDATE">AIS42B-CANDIDATE</option>
                    </select>
                    <button
                      type="button"
                      onClick={handleRecoverCohortEvidence}
                      disabled={recoveringEvidence}
                      className="px-2.5 py-1 rounded bg-indigo-700 hover:bg-indigo-600 disabled:opacity-50 text-white font-semibold"
                    >
                      {recoveringEvidence ? "Recovering..." : "Recover Cohort Evidence"}
                    </button>
                    <button
                      type="button"
                      onClick={handleLaunchBenchmarkRun}
                      disabled={runningBenchmark}
                      className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-50 text-white font-semibold"
                    >
                      {runningBenchmark ? "Launching..." : "Run Sequential GPU Benchmark"}
                    </button>
                    <button
                      type="button"
                      onClick={handleCheckBenchmarkRunStatus}
                      className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200"
                    >
                      Refresh Run Status
                    </button>
                  </div>
                </div>
                {recoveryResult && (
                  <div className="p-2 rounded bg-slate-950/70 border border-indigo-900/60 font-mono text-[10px] text-indigo-200">
                    Cohort: {recoveryResult.cohort_key} | Evaluated: {recoveryResult.total_evaluated} | Enriched: {recoveryResult.recovered_or_enriched_count} | Breakdown: {JSON.stringify(recoveryResult.availability_breakdown || {})}
                  </div>
                )}
                {benchRunStatus && (
                  <div className="p-2 rounded bg-slate-950/70 border border-emerald-900/60 font-mono text-[10px] text-emerald-200 space-y-1">
                    <div>
                      Run: {benchRunStatus.run_key} | Mode: {benchRunStatus.mode} | Status: {benchRunStatus.status || benchRunStatus.queue_status} | Records: {benchRunStatus.total_completed_records ?? benchRunStatus.completed_or_failed ?? 0}/{benchRunStatus.total_cohort_items ?? benchRunStatus.total_records ?? "?"}
                    </div>
                    {benchRunStatus.evaluation?.validated_app_metrics && (
                      <div className="text-cyan-200">
                        Val Sel Acc: {benchRunStatus.evaluation.validated_app_metrics.selective_binary_accuracy_pct ?? "N/A"}% | Cov: {benchRunStatus.evaluation.validated_app_metrics.decision_coverage_pct ?? "N/A"}% | Yield: {benchRunStatus.evaluation.validated_app_metrics.binary_label_correct_decision_yield_pct ?? "N/A"}% | TP Rec: {benchRunStatus.evaluation.validated_app_metrics.tp_recall_all_tps_pct ?? "N/A"}% | FP Rec: {benchRunStatus.evaluation.validated_app_metrics.fp_recall_all_fps_pct ?? "N/A"}%
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* AIS 4.2d Centralized Rule Contract Management & Batch Certification */}
            <div className="border-t border-slate-800/80 pt-2">
              <button
                type="button"
                onClick={() => setExpandedRuleTable((v) => !v)}
                className="w-full flex items-center justify-between text-xs font-semibold text-slate-200 hover:text-cyan-300 py-1"
              >
                <span className="flex items-center gap-1.5">
                  <FileText className="w-3.5 h-3.5 text-cyan-400" />
                  Rule Intelligence &amp; Dynamic Contracts ({overview?.total_rules ?? contracts.length} synchronized FortiSIEM rules)
                </span>
                {expandedRuleTable ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              </button>

              {expandedRuleTable && (
                <div className="mt-2">
                  <RuleContractManagementPanel
                    isAdmin={isAdmin}
                    selectedRuleId={selectedRuleId}
                    onInspectContract={handleOpenContract}
                    onContractsChanged={loadAll}
                  />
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
                        <div className="col-span-2 text-slate-400">
                          Cert Scope: <span className="text-slate-200">{slot.data?.cohort_key ?? "N/A"}</span> • Layer: <span className="text-cyan-200">{slot.label.startsWith("Mode C") ? "Governed Operational" : (slot.label.startsWith("Mode B") ? "Validated App" : "Raw LLM")}</span>
                        </div>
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

          {(evalModeB?.calibration_suite || evalModeB?.validator_effectiveness) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px]">
              {evalModeB?.calibration_suite && (
                <div className="p-2.5 rounded-lg border border-indigo-900/60 bg-indigo-950/20 text-slate-200 space-y-1">
                  <div className="font-semibold text-indigo-300">
                    Confidence Calibration &amp; Reliability ({evalModeB.cohort_key})
                  </div>
                  <div className="font-mono text-[10px]">
                    ECE: {evalModeB.calibration_suite.ece_pct ?? "N/A"}% • Brier: {evalModeB.calibration_suite.brier_score ?? "N/A"} • 90–100 Band Acc: {evalModeB.calibration_suite.confidence_band_accuracy?.["90-100"]?.accuracy_pct ?? "N/A"}% (N={evalModeB.calibration_suite.confidence_band_accuracy?.["90-100"]?.count ?? 0})
                  </div>
                </div>
              )}
              {evalModeB?.validator_effectiveness && (
                <div className="p-2.5 rounded-lg border border-emerald-900/60 bg-emerald-950/20 text-slate-200 space-y-1">
                  <div className="font-semibold text-emerald-300">
                    Validator Precision &amp; Net Contribution
                  </div>
                  <div className="font-mono text-[10px]">
                    Beneficial: {evalModeB.validator_effectiveness.beneficial_corrections ?? 0} • Harmful Rej: {evalModeB.validator_effectiveness.harmful_rejections ?? 0} • Harmful Ovr: {evalModeB.validator_effectiveness.harmful_overrides ?? 0} • Net Delta: {evalModeB.validator_effectiveness.selective_accuracy_delta_pct ?? "N/A"}%
                  </div>
                </div>
              )}
            </div>
          )}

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

          {/* Multi-Entity Gap Onboarding Modal (FND-05 / FND-01) */}
          {gapOnboardingModal && (
            <div
              className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
              data-testid="multi-entity-gap-onboarding-modal"
            >
              <div className="w-full max-w-2xl rounded-xl border border-indigo-700 bg-slate-950 p-4 space-y-3 shadow-2xl text-xs">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                  <div>
                    <span className="font-bold text-slate-100 text-sm">
                      Onboard Authorization — {gapOnboardingModal.contextType} ({gapOnboardingModal.tenant})
                    </span>
                    <p className="text-[11px] text-slate-400">
                      Select specific authorized entities. Unselected entities remain OPEN and unresolved until individually verified.
                    </p>
                  </div>
                  <button type="button" onClick={() => setGapOnboardingModal(null)} className="text-slate-400 hover:text-white">
                    <X className="w-4 h-4" />
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-2 p-2 rounded bg-slate-900/70 border border-slate-800 text-[11px]">
                  <div>
                    <span className="text-slate-400">Affected Incidents ({gapOnboardingModal.affectedIncidents.length}):</span>{" "}
                    <span className="text-slate-200">{gapOnboardingModal.affectedIncidents.slice(0, 10).join(", ") || "None"}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Proposed Entity Counts:</span>{" "}
                    <span className="text-emerald-300 font-semibold">{gapOnboardingModal.selectedEntities.length} selected</span>{" / "}
                    <span className="text-amber-300 font-semibold">
                      {Math.max(0, gapOnboardingModal.proposedEntities.length - gapOnboardingModal.selectedEntities.length)} remaining unresolved
                    </span>
                  </div>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-200">
                      Proposed Entities ({gapOnboardingModal.proposedEntities.length})
                    </span>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => setGapOnboardingModal((prev) => prev ? { ...prev, selectedEntities: [...prev.proposedEntities] } : prev)}
                        className="text-[10px] text-indigo-300 hover:underline"
                      >
                        Select All
                      </button>
                      <button
                        type="button"
                        onClick={() => setGapOnboardingModal((prev) => prev ? { ...prev, selectedEntities: [] } : prev)}
                        className="text-[10px] text-slate-400 hover:underline"
                      >
                        Clear
                      </button>
                    </div>
                  </div>
                  <div className="max-h-40 overflow-y-auto grid grid-cols-1 sm:grid-cols-2 gap-1.5 p-2 rounded border border-slate-800 bg-slate-900/50">
                    {gapOnboardingModal.proposedEntities.length === 0 ? (
                      <span className="text-slate-400 text-[11px]">No individual IP/host candidates listed; rule-level scope applies.</span>
                    ) : (
                      gapOnboardingModal.proposedEntities.map((ent) => {
                        const checked = gapOnboardingModal.selectedEntities.includes(ent);
                        return (
                          <label key={ent} className="flex items-center gap-2 px-2 py-1 rounded bg-slate-950/70 border border-slate-800 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) =>
                                setGapOnboardingModal((prev) => {
                                  if (!prev) return prev;
                                  const next = e.target.checked
                                    ? Array.from(new Set([...prev.selectedEntities, ent]))
                                    : prev.selectedEntities.filter((x) => x !== ent);
                                  return { ...prev, selectedEntities: next };
                                })
                              }
                            />
                            <span className="font-mono text-slate-100">{ent}</span>
                          </label>
                        );
                      })
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  <div>
                    <label className="block font-semibold text-slate-200 mb-1">Proposed Activity / Rule Scope</label>
                    <input
                      type="text"
                      value={gapRulesInput}
                      onChange={(e) => setGapRulesInput(e.target.value)}
                      placeholder="Comma-separated rule IDs"
                      className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-200 mb-1">Valid Until (Optional UTC End-of-Day)</label>
                    <input
                      type="date"
                      value={gapValidUntilInput}
                      onChange={(e) => setGapValidUntilInput(e.target.value)}
                      className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
                    />
                  </div>
                </div>

                <div>
                  <label className="block font-semibold text-slate-200 mb-1">
                    Authoritative Supporting Evidence / Ticket Reference (Required)
                  </label>
                  <textarea
                    rows={2}
                    value={gapEvidenceInput}
                    onChange={(e) => setGapEvidenceInput(e.target.value)}
                    placeholder="e.g., CHG-2026-4418, approved scanner register, or signed policy exception"
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
                  />
                </div>

                {isAdmin && (
                  <div className="space-y-1.5">
                    <label className="flex items-center gap-2 text-[11px] text-slate-300">
                      <input
                        type="checkbox"
                        checked={gapApproveAfterCreate}
                        onChange={(e) => {
                          setGapApproveAfterCreate(e.target.checked);
                          if (!e.target.checked) setGapAttestedConfirmed(false);
                        }}
                      />
                      <span>Approve selected entities immediately with verified supporting evidence (unselected entities stay OPEN)</span>
                    </label>
                    {gapApproveAfterCreate && (
                      <label className="flex items-center gap-2 text-[11px] text-emerald-300 pl-4">
                        <input
                          type="checkbox"
                          checked={gapAttestedConfirmed}
                          onChange={(e) => setGapAttestedConfirmed(e.target.checked)}
                        />
                        <span>Human Attestation: I confirm I inspected the authoritative evidence reference above and attest it supports this scope.</span>
                      </label>
                    )}
                  </div>
                )}

                <div className="flex items-center justify-between pt-2 border-t border-slate-800">
                  <span className="text-[11px] text-slate-400">
                    {gapOnboardingModal.selectedEntities.length === gapOnboardingModal.proposedEntities.length
                      ? "Complete resolution: all proposed entities selected."
                      : `Partial resolution: ${gapOnboardingModal.proposedEntities.length - gapOnboardingModal.selectedEntities.length} entity(ies) will remain unresolved.`}
                  </span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => setGapOnboardingModal(null)}
                      className="px-3 py-1.5 rounded border border-slate-700 bg-slate-900 text-slate-300"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={gapSubmitting}
                      onClick={handleSubmitGapOnboarding}
                      className="px-3 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white font-semibold"
                    >
                      {gapSubmitting ? "Onboarding..." : `Onboard Selected (${gapOnboardingModal.selectedEntities.length})`}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Dedicated Authorization Approval Confirmation Dialog */}
          {authConfirmDialog && (
            <div
              className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
              data-testid="org-auth-confirm-dialog"
            >
              <div className="w-full max-w-xl rounded-xl border border-indigo-800 bg-slate-950 p-4 space-y-3 shadow-2xl text-xs">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                  <span className="font-bold text-slate-100">
                    Confirm Authorization Decision: {authConfirmDialog.action} ({authConfirmDialog.recordIds.length} record(s), Tenant: {authConfirmDialog.tenantLabel})
                  </span>
                  <button type="button" onClick={() => setAuthConfirmDialog(null)} className="text-slate-400 hover:text-white">
                    <X className="w-4 h-4" />
                  </button>
                </div>
                <div className="p-2 rounded bg-cyan-950/30 border border-cyan-800/60 text-[11px] text-cyan-200">
                  Epistemic Policy: Approving a <strong>CONFIGURED_TECHNICAL_PERMISSION</strong> (firewall permit) records policy visibility only and NEVER automatically creates an organizational authorization. Explicit authorizations require authoritative supporting evidence.
                </div>
                <div className="max-h-36 overflow-y-auto space-y-1 font-mono text-[10px] border border-slate-800 rounded p-2 bg-slate-900/60">
                  {authConfirmDialog.itemsPreview.map((it) => (
                    <div key={it.queue_item_id} className="flex justify-between gap-2 text-slate-300">
                      <span className="truncate">{it.authorization_type} • {it.proposed_scope?.match_pattern || it.proposed_scope?.context_value}</span>
                      <span className="shrink-0 text-indigo-300">{it.epistemic_category}</span>
                    </div>
                  ))}
                </div>
                <div className="space-y-1">
                  <label className="block font-semibold text-slate-200">
                    Supporting Evidence / Reason / Ticket Reference
                  </label>
                  <textarea
                    rows={2}
                    value={authConfirmEvidence}
                    onChange={(e) => setAuthConfirmEvidence(e.target.value)}
                    placeholder="e.g., CHG-4412, CMDB ticket, or evidence request reason..."
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
                  />
                  {authConfirmDialog.action === "APPROVE" && (
                    <label className="flex items-center gap-2 pt-1 text-[11px] text-emerald-300">
                      <input
                        type="checkbox"
                        checked={authConfirmAttested}
                        onChange={(e) => setAuthConfirmAttested(e.target.checked)}
                      />
                      <span>Human Attestation: I confirm I inspected the authoritative evidence reference above and attest it supports this authorization scope.</span>
                    </label>
                  )}
                </div>
                <div className="flex justify-end gap-2 pt-1 border-t border-slate-800">
                  <button
                    type="button"
                    onClick={() => setAuthConfirmDialog(null)}
                    className="px-3 py-1.5 rounded border border-slate-700 bg-slate-900 text-slate-300"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={batchSubmitting}
                    onClick={handleConfirmAuthDecision}
                    className="px-3 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white font-semibold"
                  >
                    {batchSubmitting ? "Applying..." : `Confirm ${authConfirmDialog.action}`}
                  </button>
                </div>
              </div>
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

                {drawerDetail.technical_verification && (
                  <details className="p-2.5 rounded-lg bg-slate-900/70 border border-slate-800" open={!drawerDetail.technical_verification.technically_verified}>
                    <summary className="cursor-pointer font-semibold text-slate-300">
                      16-Point Deterministic Verification:{" "}
                      <span className={drawerDetail.technical_verification.technically_verified ? "text-emerald-300" : "text-amber-300"}>
                        {drawerDetail.technical_verification.technically_verified ? "PASSED" : "BLOCKED"}
                      </span>
                    </summary>
                    <div className="mt-2 grid grid-cols-2 gap-1 text-[10px] font-mono">
                      {Object.entries(drawerDetail.technical_verification.checks || {}).map(([k, v]) => (
                        <div key={k} className="flex justify-between gap-1 border-b border-slate-800/60 pb-0.5">
                          <span className="text-slate-400 truncate">{k}</span>
                          <span className={v ? "text-emerald-400" : "text-amber-400"}>{v ? "PASS" : "BLOCKED"}</span>
                        </div>
                      ))}
                    </div>
                    {Array.isArray(drawerDetail.technical_verification.blockers) && drawerDetail.technical_verification.blockers.length > 0 && (
                      <div className="mt-1.5 text-[10px] text-amber-300 font-mono">
                        Blockers: {drawerDetail.technical_verification.blockers.join("; ")}
                      </div>
                    )}
                  </details>
                )}

                {isAdmin && !isViewer && (
                  <div className="space-y-2 pt-1 border-t border-slate-800">
                    <input
                      type="text"
                      value={contractReviewNote}
                      onChange={(e) => setContractReviewNote(e.target.value)}
                      placeholder="Reviewer note (optional for certify, recommended for reject/correction)"
                      className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
                    />
                    <div className="grid grid-cols-4 gap-2">
                      <button
                        type="button"
                        disabled={approvingContract}
                        onClick={() => handleVerifyContract(drawerDetail.fortisiem_rule_id)}
                        className="py-1.5 rounded-lg bg-cyan-700 hover:bg-cyan-600 disabled:opacity-40 text-white font-semibold"
                      >
                        Tech Verify
                      </button>
                      <button
                        type="button"
                        disabled={approvingContract || drawerDetail.approval_state === "APPROVED" || drawerDetail.approval_state === "CERTIFIED"}
                        onClick={() => handleContractAction(drawerDetail.fortisiem_rule_id, "CERTIFY")}
                        className="py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-slate-950 font-bold flex items-center justify-center gap-1"
                      >
                        <ShieldCheck className="w-3.5 h-3.5" />
                        Certify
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

      {/* Centralized Tenant-Level Organizational Intelligence Registry (Landing Page Tab) */}
      {variant === "org_registry" && (
        <div className="p-4 rounded-xl border border-slate-800 bg-slate-950/90 space-y-3" data-testid="org-intelligence-registry">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
            <div className="min-w-0">
              <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
                <Database className="w-4 h-4 text-indigo-400 shrink-0" />
                Verified Organizational Context Registry (Tenant-Isolated)
              </h2>
              <p className="text-[11px] text-slate-400 mt-0.5">
                Tenant-level intelligence independent of specific SIEM rules. Only Administrator-approved, non-expired records enter prompts. Internal IP != authorized; absent context = UNKNOWN.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {!isViewer && (
                <button
                  type="button"
                  onClick={() => setShowAddForm((v) => !v)}
                  className="px-2.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] font-semibold flex items-center gap-1"
                >
                  <Plus className="w-3.5 h-3.5" />
                  {showAddForm ? "Hide Add Form" : "Add Context Record"}
                </button>
              )}
              {isAdmin && !isViewer && (
                <button
                  type="button"
                  disabled={discoveringOrg}
                  onClick={handleDiscoverOrgProposals}
                  className="px-2.5 py-1.5 rounded-lg bg-cyan-800 hover:bg-cyan-700 disabled:opacity-50 text-white text-[11px] font-semibold flex items-center gap-1 whitespace-nowrap"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${discoveringOrg ? "animate-spin" : ""}`} />
                  {discoveringOrg ? "Discovering..." : "Discover Proposed Context"}
                </button>
              )}
              <button
                type="button"
                onClick={loadAll}
                className="p-1.5 rounded-lg border border-slate-800 bg-slate-900 hover:bg-slate-800 text-slate-300"
                title="Refresh registry and audit history"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              </button>
            </div>
          </div>

          {/* Tenant Selection + Verification KPIs + Records/Audit Sub-view Switcher */}
          <div className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-lg border border-slate-800/80 bg-slate-900/50 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <label className="text-[11px] font-semibold text-slate-300 flex items-center gap-1">
                <Building2 className="w-3.5 h-3.5 text-indigo-400" />
                Tenant:
              </label>
              <select
                aria-label="Tenant Selector"
                value={orgTenantFilter}
                disabled={isTenantLocked}
                onChange={(e) => {
                  const val = e.target.value;
                  setOrgTenantFilter(val);
                  if (val !== "ALL") setNewCustomer(val);
                }}
                className="px-2.5 py-1 rounded bg-slate-950 border border-indigo-700/60 text-slate-100 font-mono text-xs disabled:opacity-70"
              >
                {!isTenantLocked && (
                  <option value="ALL">All Tenants ({orgItems.length})</option>
                )}
                {(availableTenants.length > 0 ? availableTenants : ["DEFAULT"]).map((cust) => (
                  <option key={cust} value={cust}>
                    {cust} ({orgItems.filter((i) => i.customer === cust).length})
                  </option>
                ))}
              </select>

              <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono">
                <span className="px-2 py-0.5 rounded bg-emerald-950/70 border border-emerald-800/70 text-emerald-300">
                  Approved: {tenantScopedItems.filter((i) => i.approval_status === "APPROVED" && !isExpiredOrgItem(i)).length}
                </span>
                <span className="px-2 py-0.5 rounded bg-amber-950/70 border border-amber-800/70 text-amber-300">
                  Pending: {tenantScopedItems.filter((i) => i.approval_status === "PENDING").length}
                </span>
                <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300">
                  Unknown: {tenantScopedItems.filter((i) => i.approval_status === "UNKNOWN").length}
                </span>
                <span className="px-2 py-0.5 rounded bg-rose-950/70 border border-rose-800/70 text-rose-300">
                  Rejected/Revoked/Exp: {tenantScopedItems.filter((i) => i.approval_status === "REJECTED" || i.approval_status === "REVOKED" || isExpiredOrgItem(i)).length}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setOrgSubView("records")}
                className={`px-2.5 py-1 rounded text-[11px] font-semibold border transition-colors ${
                  orgSubView === "records"
                    ? "bg-indigo-950/80 text-indigo-200 border-indigo-700"
                    : "bg-slate-950 text-slate-400 border-slate-800 hover:text-slate-200"
                }`}
              >
                Context Records ({filteredOrgItems.length})
              </button>
              <button
                type="button"
                onClick={() => setOrgSubView("review_queue")}
                className={`px-2.5 py-1 rounded text-[11px] font-semibold border transition-colors ${
                  orgSubView === "review_queue"
                    ? "bg-amber-950/80 text-amber-200 border-amber-700"
                    : "bg-slate-950 text-slate-400 border-slate-800 hover:text-slate-200"
                }`}
              >
                Review Queue ({reviewQueueItems.filter((q) => orgTenantFilter === "ALL" || q.tenant === orgTenantFilter).length})
              </button>
              {isAdmin && (
                <button
                  type="button"
                  onClick={() => {
                    setOrgSubView("audit");
                    loadAuditHistory(auditRecordFilterId);
                  }}
                  className={`px-2.5 py-1 rounded text-[11px] font-semibold border transition-colors flex items-center gap-1 ${
                    orgSubView === "audit"
                      ? "bg-cyan-950/80 text-cyan-200 border-cyan-700"
                      : "bg-slate-950 text-slate-400 border-slate-800 hover:text-slate-200"
                  }`}
                >
                  <History className="w-3 h-3" />
                  Audit History ({filteredAuditLogs.length})
                </button>
              )}
            </div>
          </div>

          {!isViewer && showAddForm && (
            <form onSubmit={handleCreateOrgContext} className="grid grid-cols-1 md:grid-cols-12 gap-2 p-3 rounded-lg bg-slate-900/70 border border-indigo-900/60 text-xs">
              <div className="md:col-span-2 flex flex-col gap-1">
                <select
                  aria-label="New Record Tenant"
                  value={isTenantLocked && userCustomer ? userCustomer : newCustomer}
                  disabled={isTenantLocked}
                  onChange={(e) => setNewCustomer(e.target.value)}
                  className="w-full min-w-0 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
                >
                  {(availableTenants.length > 0 ? availableTenants : ["DEFAULT"]).map((cust) => (
                    <option key={cust} value={cust}>{cust}</option>
                  ))}
                  {!isTenantLocked && <option value="__CUSTOM__">+ Custom Tenant...</option>}
                </select>
                {!isTenantLocked && newCustomer === "__CUSTOM__" && (
                  <input
                    type="text"
                    value={customCustomer}
                    onChange={(e) => setCustomCustomer(e.target.value)}
                    placeholder="Tenant name..."
                    className="w-full min-w-0 px-2 py-1 rounded bg-slate-950 border border-indigo-700 text-slate-200"
                  />
                )}
              </div>
              <select
                aria-label="New Record Context Type"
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
                required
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
                className="md:col-span-1 w-full px-3 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white font-semibold flex items-center justify-center gap-1 whitespace-nowrap"
              >
                <Plus className="w-3.5 h-3.5" /> Save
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
                className="md:col-span-3 w-full min-w-0 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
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
                value={newValidFrom}
                onChange={(e) => setNewValidFrom(e.target.value)}
                title="Valid From (optional)"
                className="md:col-span-1 w-full min-w-0 px-1.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-200"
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

          {orgSubView === "records" ? (
            <>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <div className="relative flex-1 min-w-[200px]">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={orgSearch}
                    onChange={(e) => setOrgSearch(e.target.value)}
                    placeholder="Search value, IP/CIDR pattern, description, or evidence..."
                    className="w-full pl-8 pr-3 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200 placeholder-slate-500"
                  />
                </div>
                <select
                  aria-label="Context Type Filter"
                  value={orgTypeFilter}
                  onChange={(e) => setOrgTypeFilter(e.target.value)}
                  className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
                >
                  <option value="ALL">All Types</option>
                  {(orgTypes.length > 0 ? orgTypes : Array.from(new Set(orgItems.map((i) => i.context_type)))).map((t) => (
                    <option key={t} value={t}>{t}</option>
                  ))}
                </select>
                <select
                  aria-label="Verification Status Filter"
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
              </div>

              <div className="overflow-auto max-h-[60vh] rounded-lg border border-slate-800">
                <table className="w-full text-left text-[11px] border-collapse">
                  <thead className="sticky top-0 z-10 bg-slate-900 text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="p-2.5 whitespace-nowrap">Tenant</th>
                      <th className="p-2.5 whitespace-nowrap">Type</th>
                      <th className="p-2.5">Value / Pattern / Provenance</th>
                      <th className="p-2.5 whitespace-nowrap">Verification &amp; Approval</th>
                      <th className="p-2.5 whitespace-nowrap">Controls</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70 text-slate-300">
                    {filteredOrgItems.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="p-6 text-center text-slate-500">
                          No organizational context records match current filters (missing context defaults to UNKNOWN).
                        </td>
                      </tr>
                    ) : (
                      filteredOrgItems.map((item) => {
                        const expired = isExpiredOrgItem(item);
                        const isEditingRow = editingRecordId === item.id;
                        return (
                          <React.Fragment key={item.id}>
                            <tr className="align-top hover:bg-slate-900/40">
                              <td className="p-2.5 font-mono whitespace-nowrap">{item.customer}</td>
                              <td className="p-2.5 font-mono text-cyan-300 whitespace-nowrap">{item.context_type}</td>
                              <td className="p-2.5 min-w-[260px] break-words">
                                <span className="font-semibold text-slate-100">{item.context_value}</span>
                                <span className="block font-mono text-[10px] text-slate-500 break-all">{item.match_pattern}</span>
                                <span className="block text-[10px] text-slate-400">
                                  Source: <code className="text-slate-300">{item.source_system}</code> • v{item.record_version}
                                  {item.valid_from ? ` • From: ${String(item.valid_from).slice(0, 10)}` : ""}
                                  {item.valid_until ? ` • Until: ${String(item.valid_until).slice(0, 10)}` : ""}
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
                                <div className="flex flex-wrap items-center gap-1">
                                  <span className={`inline-block px-1.5 py-0.5 rounded text-[10px] ${
                                    item.approval_status === "APPROVED"
                                      ? "bg-emerald-950 text-emerald-300"
                                      : item.approval_status === "UNKNOWN"
                                      ? "bg-slate-800 text-slate-300"
                                      : (item.approval_status === "REJECTED" || item.approval_status === "REVOKED" ? "bg-rose-950 text-rose-300" : "bg-amber-950 text-amber-300")
                                  }`}>
                                    {item.approval_status}
                                  </span>
                                  <span className="inline-block px-1.5 py-0.5 rounded text-[10px] bg-slate-900 border border-slate-700 text-slate-300">
                                    {expired ? "EXPIRED" : item.verification_status}
                                  </span>
                                  {item.epistemic_category && (
                                    <span className="inline-block px-1.5 py-0.5 rounded text-[10px] border bg-slate-900 border-cyan-900/60 text-cyan-300">
                                      {item.epistemic_category}
                                    </span>
                                  )}
                                  {item.authorization_classification && (
                                    <span className={`inline-block px-1.5 py-0.5 rounded text-[10px] border ${
                                      item.authorization_classification === "EXPLICIT_AUTHORIZATION"
                                        ? "bg-indigo-950/60 border-indigo-800 text-indigo-300"
                                        : item.authorization_classification === "AMBIGUOUS_OWNERSHIP"
                                        ? "bg-rose-950/60 border-rose-800 text-rose-300"
                                        : "bg-slate-900 border-slate-700 text-slate-400"
                                    }`}>
                                      {item.authorization_classification}
                                    </span>
                                  )}
                                </div>
                                {item.approved_by && (
                                  <span className="block text-[9px] text-slate-400 mt-0.5">
                                    By: {item.approved_by}{item.approved_at ? ` (${String(item.approved_at).slice(0, 10)})` : ""}
                                  </span>
                                )}
                                {item.metadata_json?.verification_reason && (
                                  <span className="block text-[9px] text-slate-500 max-w-[180px] truncate" title={String(item.metadata_json.verification_reason)}>
                                    Note: {String(item.metadata_json.verification_reason)}
                                  </span>
                                )}
                              </td>
                              <td className="p-2.5 whitespace-nowrap">
                                <div className="space-y-1">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    {isAdmin && !isViewer && item.approval_status !== "APPROVED" && (
                                      <>
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setAuthConfirmEvidence(String(item.metadata_json?.supporting_evidence || ""));
                                            setAuthConfirmDialog({
                                              mode: "SINGLE",
                                              action: "APPROVE",
                                              recordIds: [item.id],
                                              itemsPreview: [{
                                                queue_item_id: item.id,
                                                authorization_type: item.context_type,
                                                epistemic_category: item.epistemic_category || "EXPLICIT_AUTHORIZATION",
                                                authorization_classification: item.authorization_classification || "EXPLICIT_AUTHORIZATION",
                                                supporting_evidence: item.metadata_json?.supporting_evidence || "",
                                                proposed_scope: { match_pattern: item.match_pattern, context_value: item.context_value },
                                              }],
                                              tenantLabel: String(item.customer),
                                            });
                                          }}
                                          className="px-2 py-0.5 rounded bg-emerald-700 hover:bg-emerald-600 text-white text-[10px] font-semibold"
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
                                            onClick={() => {
                                              setAuthConfirmEvidence("");
                                              setAuthConfirmDialog({
                                                mode: "SINGLE",
                                                action: "REJECT",
                                                recordIds: [item.id],
                                                itemsPreview: [{
                                                  queue_item_id: item.id,
                                                  authorization_type: item.context_type,
                                                  epistemic_category: item.epistemic_category || "EXPLICIT_AUTHORIZATION",
                                                  proposed_scope: { match_pattern: item.match_pattern, context_value: item.context_value },
                                                }],
                                                tenantLabel: String(item.customer),
                                              });
                                            }}
                                            className="px-2 py-0.5 rounded bg-rose-800 hover:bg-rose-700 text-white text-[10px]"
                                          >
                                            Reject
                                          </button>
                                        )}
                                      </>
                                    )}
                                    {isAdmin && !isViewer && item.approval_status === "APPROVED" && (
                                      <button
                                        type="button"
                                        onClick={() => handleDecideOrg(item.id, "REVOKE")}
                                        className="px-2 py-0.5 rounded bg-rose-800 hover:bg-rose-700 text-white text-[10px]"
                                      >
                                        Revoke
                                      </button>
                                    )}
                                    {isAdmin && !isViewer && (
                                      <button
                                        type="button"
                                        onClick={() => (isEditingRow ? setEditingRecordId(null) : startEditOrg(item))}
                                        className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-200 text-[10px] inline-flex items-center gap-1"
                                      >
                                        <Edit3 className="w-2.5 h-2.5" />
                                        {isEditingRow ? "Cancel" : "Edit"}
                                      </button>
                                    )}
                                    {isAdmin && (
                                      <button
                                        type="button"
                                        onClick={() => handleInspectRecordAudit(item.id)}
                                        className="px-2 py-0.5 rounded border border-cyan-800/70 bg-cyan-950/50 hover:bg-cyan-900/70 text-cyan-200 text-[10px] inline-flex items-center gap-1"
                                        title="Inspect audit history for this record"
                                      >
                                        <History className="w-2.5 h-2.5" />
                                        Audit
                                      </button>
                                    )}
                                  </div>
                                  {isAdmin && !isViewer && (
                                    <input
                                      type="text"
                                      value={decisionReasonById[item.id] || ""}
                                      onChange={(e) =>
                                        setDecisionReasonById((prev) => ({ ...prev, [item.id]: e.target.value }))
                                      }
                                      placeholder="Optional decision reason..."
                                      className="w-full px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-300 placeholder-slate-600"
                                    />
                                  )}
                                </div>
                              </td>
                            </tr>
                            {isEditingRow && (
                              <tr className="bg-slate-900/80">
                                <td colSpan={5} className="p-3 border-t border-indigo-900/50">
                                  <form onSubmit={(e) => handleUpdateOrgContext(e, item.id)} className="grid grid-cols-1 md:grid-cols-12 gap-2 text-[11px]">
                                    <div className="md:col-span-12 flex items-center justify-between text-[10px] text-amber-300">
                                      <span>
                                        Editing <strong>{item.context_value}</strong> ({item.customer}). Note: editing an APPROVED record reverts its status to PENDING / PROPOSED for re-verification.
                                      </span>
                                    </div>
                                    <input
                                      type="text"
                                      value={editPattern}
                                      onChange={(e) => setEditPattern(e.target.value)}
                                      placeholder="Match Pattern"
                                      className="md:col-span-3 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200"
                                    />
                                    <input
                                      type="text"
                                      value={editSource}
                                      onChange={(e) => setEditSource(e.target.value)}
                                      placeholder="Source System"
                                      className="md:col-span-3 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200"
                                    />
                                    <input
                                      type="text"
                                      value={editEvidence}
                                      onChange={(e) => setEditEvidence(e.target.value)}
                                      placeholder="Supporting evidence / ticket ref"
                                      className="md:col-span-3 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200"
                                    />
                                    <input
                                      type="text"
                                      value={editAllowedRules}
                                      onChange={(e) => setEditAllowedRules(e.target.value)}
                                      placeholder="Scope rules (comma-sep)"
                                      className="md:col-span-3 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200"
                                    />
                                    <input
                                      type="text"
                                      value={editDesc}
                                      onChange={(e) => setEditDesc(e.target.value)}
                                      placeholder="Description / ownership notes"
                                      className="md:col-span-6 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200"
                                    />
                                    <input
                                      type="date"
                                      value={editValidUntil}
                                      disabled={editClearValidity}
                                      onChange={(e) => setEditValidUntil(e.target.value)}
                                      className="md:col-span-2 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200 disabled:opacity-40"
                                    />
                                    <label className="md:col-span-2 flex items-center gap-1.5 text-[10px] text-slate-300">
                                      <input
                                        type="checkbox"
                                        checked={editClearValidity}
                                        onChange={(e) => setEditClearValidity(e.target.checked)}
                                      />
                                      Clear validity window
                                    </label>
                                    <div className="md:col-span-2 flex items-center justify-end gap-1.5">
                                      <button
                                        type="button"
                                        onClick={() => setEditingRecordId(null)}
                                        className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200"
                                      >
                                        Cancel
                                      </button>
                                      <button
                                        type="submit"
                                        disabled={updatingOrg}
                                        className="px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white font-semibold disabled:opacity-50"
                                      >
                                        {updatingOrg ? "Saving..." : "Save Changes"}
                                      </button>
                                    </div>
                                  </form>
                                </td>
                              </tr>
                            )}
                          </React.Fragment>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </>
          ) : orgSubView === "review_queue" ? (
            <div className="space-y-3" data-testid="org-authorization-review-queue">
              {/* 4-Tier Epistemic Distinction Legend */}
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-1.5 text-[10px]">
                <div className="p-2 rounded border border-slate-800 bg-slate-900/60">
                  <strong className="text-slate-200 block">1. Verified Inventory</strong>
                  <span className="text-slate-400">CMDB/IP assets. Non-authorizing.</span>
                </div>
                <div className="p-2 rounded border border-slate-800 bg-slate-900/60">
                  <strong className="text-amber-300 block">2. Observed Activity</strong>
                  <span className="text-slate-400">SIEM telemetry / gaps. Not authorized.</span>
                </div>
                <div className="p-2 rounded border border-cyan-900/60 bg-cyan-950/20">
                  <strong className="text-cyan-300 block">3. Configured Tech Permission</strong>
                  <span className="text-slate-400">Firewall permit policy != org auth.</span>
                </div>
                <div className="p-2 rounded border border-indigo-900/60 bg-indigo-950/20">
                  <strong className="text-indigo-300 block">4. Explicit Org Authorization</strong>
                  <span className="text-slate-400">Requires evidence + human sign-off.</span>
                </div>
              </div>

              {/* Filter, Sort & Grouping Controls */}
              {(() => {
                const queueTypes = Array.from(new Set(reviewQueueItems.map((q) => String(q.authorization_type || "")).filter(Boolean))).sort();
                const visibleQueue = reviewQueueItems
                  .filter((q) => orgTenantFilter === "ALL" || q.tenant === orgTenantFilter)
                  .filter((q) => queueTypeFilter === "ALL" || q.authorization_type === queueTypeFilter)
                  .slice()
                  .sort((a, b) => {
                    if (queueSortBy === "type") return String(a.authorization_type || "").localeCompare(String(b.authorization_type || ""));
                    if (queueSortBy === "tenant") return String(a.tenant || "").localeCompare(String(b.tenant || ""));
                    return Number(b.incident_impact_count || 0) - Number(a.incident_impact_count || 0);
                  });

                const selectedPreview = visibleQueue.filter((q) => q.record_id && selectedQueueRecordIds.includes(String(q.record_id)));
                const selectedTenants = Array.from(new Set(selectedPreview.map((q) => String(q.tenant))));
                const groupedEntries: Array<[string, Array<Record<string, any>>]> = queueGroupByTenant
                  ? Object.entries(
                      visibleQueue.reduce((acc: Record<string, Array<Record<string, any>>>, q) => {
                        const t = String(q.tenant || "DEFAULT");
                        acc[t] = acc[t] || [];
                        acc[t].push(q);
                        return acc;
                      }, {})
                    )
                  : [["ALL_FILTERED", visibleQueue]];

                return (
                  <>
                    <div className="flex flex-wrap items-center justify-between gap-2 p-2 rounded-lg border border-slate-800 bg-slate-900/50 text-[11px]">
                      <div className="flex flex-wrap items-center gap-2">
                        <select
                          aria-label="Queue Authorization Type Filter"
                          value={queueTypeFilter}
                          onChange={(e) => setQueueTypeFilter(e.target.value)}
                          className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200"
                        >
                          <option value="ALL">All Authorization Types ({reviewQueueItems.length})</option>
                          {queueTypes.map((t) => (
                            <option key={t} value={t}>{t}</option>
                          ))}
                        </select>
                        <select
                          aria-label="Queue Sort Order"
                          value={queueSortBy}
                          onChange={(e) => setQueueSortBy(e.target.value as any)}
                          className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200"
                        >
                          <option value="incident_impact">Sort: Incident Impact (High-Low)</option>
                          <option value="type">Sort: Authorization Type</option>
                          <option value="tenant">Sort: Tenant</option>
                        </select>
                        <label className="inline-flex items-center gap-1 text-slate-300">
                          <input
                            type="checkbox"
                            checked={queueGroupByTenant}
                            onChange={(e) => setQueueGroupByTenant(e.target.checked)}
                          />
                          Group by Tenant
                        </label>
                      </div>
                      <div className="font-mono text-[10px] text-slate-400">
                        {visibleQueue.length} shown • {reviewQueueSummary?.unresolved_gaps ?? 0} gap(s) • {reviewQueueSummary?.overlap_count ?? 0} overlap flag(s)
                      </div>
                    </div>

                    {isAdmin && !isViewer && (
                      <div className="p-2.5 rounded-lg border border-amber-900/50 bg-amber-950/20 flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="text-[11px] text-amber-200">
                          Batch Selection ({selectedQueueRecordIds.length} selected{selectedTenants.length > 0 ? ` • Tenant: ${selectedTenants.join(", ")}` : ""})
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <input
                            type="text"
                            value={batchEvidence}
                            onChange={(e) => setBatchEvidence(e.target.value)}
                            placeholder="Supporting evidence / ticket ref (optional pre-fill)..."
                            className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200 text-[11px] min-w-[230px]"
                          />
                          <button
                            type="button"
                            disabled={batchSubmitting || selectedQueueRecordIds.length === 0 || selectedTenants.length > 1}
                            onClick={() => {
                              setAuthConfirmEvidence(batchEvidence);
                              setAuthConfirmDialog({
                                mode: "BATCH",
                                action: "APPROVE",
                                recordIds: selectedQueueRecordIds,
                                itemsPreview: selectedPreview,
                                tenantLabel: selectedTenants[0] || "DEFAULT",
                              });
                            }}
                            className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-40 text-white text-[11px] font-semibold"
                          >
                            Batch Approve
                          </button>
                          <button
                            type="button"
                            disabled={batchSubmitting || selectedQueueRecordIds.length === 0 || selectedTenants.length > 1}
                            onClick={() => {
                              setAuthConfirmEvidence(batchEvidence);
                              setAuthConfirmDialog({
                                mode: "BATCH",
                                action: "REQUEST_EVIDENCE",
                                recordIds: selectedQueueRecordIds,
                                itemsPreview: selectedPreview,
                                tenantLabel: selectedTenants[0] || "DEFAULT",
                              });
                            }}
                            className="px-2.5 py-1 rounded bg-amber-700 hover:bg-amber-600 disabled:opacity-40 text-white text-[11px]"
                          >
                            Request Evidence
                          </button>
                          <button
                            type="button"
                            disabled={batchSubmitting || selectedQueueRecordIds.length === 0 || selectedTenants.length > 1}
                            onClick={() => {
                              setAuthConfirmEvidence(batchEvidence);
                              setAuthConfirmDialog({
                                mode: "BATCH",
                                action: "REJECT",
                                recordIds: selectedQueueRecordIds,
                                itemsPreview: selectedPreview,
                                tenantLabel: selectedTenants[0] || "DEFAULT",
                              });
                            }}
                            className="px-2.5 py-1 rounded bg-rose-800 hover:bg-rose-700 disabled:opacity-40 text-white text-[11px]"
                          >
                            Batch Reject
                          </button>
                        </div>
                      </div>
                    )}

                    <div className="space-y-3 max-h-[60vh] overflow-auto">
                      {visibleQueue.length === 0 ? (
                        <div className="p-6 text-center text-xs text-slate-400 border border-slate-800 rounded-lg">
                          No pending authorization review queue items match current filters.
                        </div>
                      ) : (
                        groupedEntries.map(([grpTenant, grpItems]) => {
                          const compatIds = grpItems
                            .filter((q) => q.record_id && q.batch_approvable)
                            .map((q) => String(q.record_id));
                          return (
                            <div key={grpTenant} className="space-y-2">
                              {queueGroupByTenant && (
                                <div className="flex items-center justify-between px-2.5 py-1.5 rounded bg-slate-900 border border-slate-800 text-[11px]">
                                  <span className="font-mono font-bold text-indigo-300">
                                    Tenant: {grpTenant} ({grpItems.length} item(s))
                                  </span>
                                  {isAdmin && !isViewer && compatIds.length > 0 && (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        const allIn = compatIds.every((id) => selectedQueueRecordIds.includes(id));
                                        setSelectedQueueRecordIds(allIn ? [] : compatIds);
                                      }}
                                      className="px-2 py-0.5 rounded border border-indigo-700 bg-indigo-950/60 text-indigo-200 text-[10px]"
                                    >
                                      {compatIds.every((id) => selectedQueueRecordIds.includes(id))
                                        ? "Clear Tenant Selection"
                                        : `Select Compatible (${compatIds.length})`}
                                    </button>
                                  )}
                                </div>
                              )}
                              {grpItems.map((q) => {
                                const recId = q.record_id ? String(q.record_id) : null;
                                const isSel = recId ? selectedQueueRecordIds.includes(recId) : false;
                                const evPrevOpen = expandedEvidenceQueueId === q.queue_item_id;
                                const isEditingQ = recId && editingQueueId === recId;
                                return (
                                  <div key={q.queue_item_id} className="p-3 rounded-lg border border-slate-800 bg-slate-900/60 text-xs space-y-1.5">
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        {recId && q.batch_approvable && isAdmin && !isViewer && (
                                          <input
                                            type="checkbox"
                                            checked={isSel}
                                            onChange={(e) =>
                                              setSelectedQueueRecordIds((prev) =>
                                                e.target.checked ? [...prev, recId] : prev.filter((x) => x !== recId)
                                              )
                                            }
                                          />
                                        )}
                                        <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-indigo-950 border border-indigo-800 text-indigo-300">
                                          {q.tenant}
                                        </span>
                                        <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-cyan-300">
                                          {q.authorization_type}
                                        </span>
                                        <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                                          {q.epistemic_category}
                                        </span>
                                        <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-amber-950/70 border border-amber-800 text-amber-300">
                                          Impact: {q.incident_impact_count ?? (q.affected_incidents || []).length} inc
                                        </span>
                                        {(q.overlap_warnings || []).length > 0 && (
                                          <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-rose-950/70 border border-rose-800 text-rose-300">
                                            OVERLAP
                                          </span>
                                        )}
                                      </div>
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        <button
                                          type="button"
                                          onClick={() => setExpandedEvidenceQueueId(evPrevOpen ? null : q.queue_item_id)}
                                          className="px-2 py-0.5 rounded border border-slate-700 bg-slate-950 text-slate-300 text-[10px]"
                                        >
                                          {evPrevOpen ? "Hide Evidence" : "Evidence Preview"}
                                        </button>
                                        {recId && isAdmin && !isViewer ? (
                                          <>
                                            <button
                                              type="button"
                                              onClick={() => {
                                                if (isEditingQ) {
                                                  setEditingQueueId(null);
                                                } else {
                                                  setEditingQueueId(recId);
                                                  setEditQueuePattern(String(q.proposed_scope?.match_pattern || ""));
                                                  setEditQueueRules(Array.isArray(q.proposed_scope?.allowed_rules) ? q.proposed_scope.allowed_rules.join(", ") : "");
                                                  setEditQueueDesc(String(q.proposed_scope?.description || ""));
                                                  setEditQueueEvidence(String(q.supporting_evidence || ""));
                                                  setEditQueueValidUntil(q.proposed_scope?.valid_until ? String(q.proposed_scope.valid_until).slice(0, 10) : "");
                                                }
                                              }}
                                              className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900 text-slate-200 text-[10px]"
                                            >
                                              {isEditingQ ? "Cancel Edit" : "Edit Scope"}
                                            </button>
                                            <button
                                              type="button"
                                              onClick={() => {
                                                setAuthConfirmEvidence(String(q.supporting_evidence || ""));
                                                setAuthConfirmDialog({
                                                  mode: "SINGLE",
                                                  action: "APPROVE",
                                                  recordIds: [recId],
                                                  itemsPreview: [q],
                                                  tenantLabel: String(q.tenant),
                                                });
                                              }}
                                              className="px-2 py-0.5 rounded bg-emerald-700 hover:bg-emerald-600 text-white text-[10px] font-semibold"
                                            >
                                              Approve
                                            </button>
                                            <button
                                              type="button"
                                              onClick={() => {
                                                setAuthConfirmEvidence("");
                                                setAuthConfirmDialog({
                                                  mode: "SINGLE",
                                                  action: "REQUEST_EVIDENCE",
                                                  recordIds: [recId],
                                                  itemsPreview: [q],
                                                  tenantLabel: String(q.tenant),
                                                });
                                              }}
                                              className="px-2 py-0.5 rounded bg-amber-700 hover:bg-amber-600 text-white text-[10px]"
                                            >
                                              Request Evidence
                                            </button>
                                            <button
                                              type="button"
                                              onClick={() => {
                                                setAuthConfirmEvidence("");
                                                setAuthConfirmDialog({
                                                  mode: "SINGLE",
                                                  action: "REJECT",
                                                  recordIds: [recId],
                                                  itemsPreview: [q],
                                                  tenantLabel: String(q.tenant),
                                                });
                                              }}
                                              className="px-2 py-0.5 rounded bg-rose-800 hover:bg-rose-700 text-white text-[10px]"
                                            >
                                              Reject
                                            </button>
                                          </>
                                        ) : !isViewer ? (
                                          <button
                                            type="button"
                                            onClick={() => handlePrefillGapOnboarding(q)}
                                            className="px-2 py-0.5 rounded bg-indigo-700 hover:bg-indigo-600 text-white text-[10px] font-semibold"
                                          >
                                            Onboard Authorization
                                          </button>
                                        ) : null}
                                      </div>
                                    </div>
                                    {(q.overlap_warnings || []).length > 0 && (
                                      <div className="p-1.5 rounded bg-rose-950/30 border border-rose-800/50 text-[10px] text-rose-200">
                                        {q.overlap_warnings.join(" • ")}
                                      </div>
                                    )}
                                    <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5 text-[11px] text-slate-300">
                                      <div className="min-w-0 break-words">
                                        <span className="text-slate-500">Proposed Scope:</span>{" "}
                                        {JSON.stringify(q.proposed_scope || {})}
                                      </div>
                                      <div className="min-w-0 break-words">
                                        <span className="text-slate-500">Missing Info:</span>{" "}
                                        {(q.missing_information || []).join("; ") || "None"}
                                      </div>
                                      <div className="min-w-0 break-words">
                                        <span className="text-slate-500">Affected Incidents ({(q.affected_incidents || []).length}):</span>{" "}
                                        {(q.affected_incidents || []).slice(0, 8).join(", ") || "None"} •{" "}
                                        <span className="text-slate-500">Rules:</span> {(q.affected_rules || []).slice(0, 4).join(", ") || "N/A"}
                                      </div>
                                      <div className="min-w-0 break-words">
                                        <span className="text-slate-500">Recommended Resolution:</span> {q.recommended_resolution}
                                      </div>
                                    </div>
                                    {evPrevOpen && q.evidence_preview && (
                                      <div className="p-2 rounded bg-slate-950/80 border border-slate-800 text-[10px] space-y-1 text-slate-300">
                                        <div className="text-cyan-300 font-semibold">{q.evidence_preview.epistemic_distinction_note}</div>
                                        <div className="font-mono">
                                          Source: {q.evidence_preview.source_system} • Reliability: {q.evidence_preview.source_reliability} • Ports: {(q.evidence_preview.observed_ports || []).join(", ") || "N/A"}
                                        </div>
                                        <div>Supporting Evidence: {q.evidence_preview.supporting_evidence || "None provided yet"}</div>
                                      </div>
                                    )}
                                    {isEditingQ && (
                                      <form onSubmit={(e) => handleSaveQueueScopeEdit(e, recId!)} className="grid grid-cols-1 md:grid-cols-12 gap-1.5 p-2 rounded bg-slate-950 border border-indigo-900/60 text-[10px]">
                                        <input
                                          type="text"
                                          value={editQueuePattern}
                                          onChange={(e) => setEditQueuePattern(e.target.value)}
                                          placeholder="Editable match pattern / CIDR / entity"
                                          className="md:col-span-4 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
                                        />
                                        <input
                                          type="text"
                                          value={editQueueRules}
                                          onChange={(e) => setEditQueueRules(e.target.value)}
                                          placeholder="Allowed rules (comma-sep)"
                                          className="md:col-span-4 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
                                        />
                                        <input
                                          type="date"
                                          value={editQueueValidUntil}
                                          onChange={(e) => setEditQueueValidUntil(e.target.value)}
                                          className="md:col-span-2 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
                                        />
                                        <button
                                          type="submit"
                                          disabled={updatingOrg}
                                          className="md:col-span-2 px-2 py-1 rounded bg-indigo-700 hover:bg-indigo-600 text-white font-semibold"
                                        >
                                          {updatingOrg ? "Saving..." : "Save Scope"}
                                        </button>
                                        <input
                                          type="text"
                                          value={editQueueEvidence}
                                          onChange={(e) => setEditQueueEvidence(e.target.value)}
                                          placeholder="Supporting evidence / ticket ref"
                                          className="md:col-span-6 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
                                        />
                                        <input
                                          type="text"
                                          value={editQueueDesc}
                                          onChange={(e) => setEditQueueDesc(e.target.value)}
                                          placeholder="Scope justification / description"
                                          className="md:col-span-6 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
                                        />
                                      </form>
                                    )}
                                  </div>
                                );
                              })}
                            </div>
                          );
                        })
                      )}
                    </div>
                  </>
                );
              })()}
            </div>
          ) : (
            <div className="space-y-2" data-testid="org-context-audit-history">
              {auditRecordFilterId && (
                <div className="flex items-center justify-between p-2 rounded-lg bg-cyan-950/30 border border-cyan-800/60 text-[11px] text-cyan-200">
                  <span>Showing audit history for record ID: <code className="font-mono">{auditRecordFilterId}</code></span>
                  <button
                    type="button"
                    onClick={() => {
                      setAuditRecordFilterId(null);
                      loadAuditHistory(null);
                    }}
                    className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-200 text-[10px]"
                  >
                    Show All Organizational Audit Events
                  </button>
                </div>
              )}
              <div className="overflow-auto max-h-[60vh] rounded-lg border border-slate-800">
                <table className="w-full text-left text-[11px] border-collapse">
                  <thead className="sticky top-0 z-10 bg-slate-900 text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="p-2.5 whitespace-nowrap">Timestamp</th>
                      <th className="p-2.5 whitespace-nowrap">Actor</th>
                      <th className="p-2.5 whitespace-nowrap">Action</th>
                      <th className="p-2.5 whitespace-nowrap">Tenant</th>
                      <th className="p-2.5">Record / Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70 text-slate-300">
                    {loadingAudit ? (
                      <tr>
                        <td colSpan={5} className="p-6 text-center text-slate-400">
                          <RefreshCw className="w-4 h-4 animate-spin inline mr-1.5 text-cyan-400" />
                          Loading organizational intelligence audit history...
                        </td>
                      </tr>
                    ) : filteredAuditLogs.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="p-6 text-center text-slate-500">
                          No organizational context audit events recorded for current filter.
                        </td>
                      </tr>
                    ) : (
                      filteredAuditLogs.map((log) => (
                        <tr key={log.id} className="hover:bg-slate-900/40 align-top">
                          <td className="p-2.5 font-mono text-[10px] whitespace-nowrap text-slate-400">
                            {String(log.created_at || "").replace("T", " ").slice(0, 19)}
                          </td>
                          <td className="p-2.5 font-mono text-slate-200 whitespace-nowrap">
                            {log.username || "system"}
                          </td>
                          <td className="p-2.5 font-mono whitespace-nowrap">
                            <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-cyan-300 text-[10px]">
                              {log.action}
                            </span>
                          </td>
                          <td className="p-2.5 font-mono whitespace-nowrap">
                            {log.details?.customer || "—"}
                          </td>
                          <td className="p-2.5 text-[10px] text-slate-300">
                            <span className="font-mono text-indigo-300">
                              {log.details?.context_type || "ORG_CONTEXT"}
                            </span>
                            {log.details?.context_value ? ` • ${log.details.context_value}` : ""}
                            {log.details?.approval_status ? ` • Status: ${log.details.approval_status}` : ""}
                            {log.details?.record_version ? ` • v${log.details.record_version}` : ""}
                            {log.details?.reason ? (
                              <span className="block text-slate-400 mt-0.5">Reason: {log.details.reason}</span>
                            ) : null}
                            {log.resource_id && (
                              <span className="block font-mono text-[9px] text-slate-500 mt-0.5">
                                Record ID: {log.resource_id}
                              </span>
                            )}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Multi-Entity Gap Onboarding Modal (FND-05 / FND-01) */}
          {gapOnboardingModal && (
            <div
              className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
              data-testid="multi-entity-gap-onboarding-modal"
            >
              <div className="w-full max-w-2xl rounded-xl border border-indigo-700 bg-slate-950 p-4 space-y-3 shadow-2xl text-xs">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                  <div>
                    <span className="font-bold text-slate-100 text-sm">
                      Onboard Authorization — {gapOnboardingModal.contextType} ({gapOnboardingModal.tenant})
                    </span>
                    <p className="text-[11px] text-slate-400">
                      Select specific authorized entities. Unselected entities remain OPEN and unresolved until individually verified.
                    </p>
                  </div>
                  <button type="button" onClick={() => setGapOnboardingModal(null)} className="text-slate-400 hover:text-white">
                    <X className="w-4 h-4" />
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-2 p-2 rounded bg-slate-900/70 border border-slate-800 text-[11px]">
                  <div>
                    <span className="text-slate-400">Affected Incidents ({gapOnboardingModal.affectedIncidents.length}):</span>{" "}
                    <span className="text-slate-200">{gapOnboardingModal.affectedIncidents.slice(0, 10).join(", ") || "None"}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Proposed Entity Counts:</span>{" "}
                    <span className="text-emerald-300 font-semibold">{gapOnboardingModal.selectedEntities.length} selected</span>{" / "}
                    <span className="text-amber-300 font-semibold">
                      {Math.max(0, gapOnboardingModal.proposedEntities.length - gapOnboardingModal.selectedEntities.length)} remaining unresolved
                    </span>
                  </div>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-200">
                      Proposed Entities ({gapOnboardingModal.proposedEntities.length})
                    </span>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => setGapOnboardingModal((prev) => prev ? { ...prev, selectedEntities: [...prev.proposedEntities] } : prev)}
                        className="text-[10px] text-indigo-300 hover:underline"
                      >
                        Select All
                      </button>
                      <button
                        type="button"
                        onClick={() => setGapOnboardingModal((prev) => prev ? { ...prev, selectedEntities: [] } : prev)}
                        className="text-[10px] text-slate-400 hover:underline"
                      >
                        Clear
                      </button>
                    </div>
                  </div>
                  <div className="max-h-40 overflow-y-auto grid grid-cols-1 sm:grid-cols-2 gap-1.5 p-2 rounded border border-slate-800 bg-slate-900/50">
                    {gapOnboardingModal.proposedEntities.length === 0 ? (
                      <span className="text-slate-400 text-[11px]">No individual IP/host candidates listed; rule-level scope applies.</span>
                    ) : (
                      gapOnboardingModal.proposedEntities.map((ent) => {
                        const checked = gapOnboardingModal.selectedEntities.includes(ent);
                        return (
                          <label key={ent} className="flex items-center gap-2 px-2 py-1 rounded bg-slate-950/70 border border-slate-800 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) =>
                                setGapOnboardingModal((prev) => {
                                  if (!prev) return prev;
                                  const next = e.target.checked
                                    ? Array.from(new Set([...prev.selectedEntities, ent]))
                                    : prev.selectedEntities.filter((x) => x !== ent);
                                  return { ...prev, selectedEntities: next };
                                })
                              }
                            />
                            <span className="font-mono text-slate-100">{ent}</span>
                          </label>
                        );
                      })
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  <div>
                    <label className="block font-semibold text-slate-200 mb-1">Proposed Activity / Rule Scope</label>
                    <input
                      type="text"
                      value={gapRulesInput}
                      onChange={(e) => setGapRulesInput(e.target.value)}
                      placeholder="Comma-separated rule IDs"
                      className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-200 mb-1">Valid Until (Optional UTC End-of-Day)</label>
                    <input
                      type="date"
                      value={gapValidUntilInput}
                      onChange={(e) => setGapValidUntilInput(e.target.value)}
                      className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
                    />
                  </div>
                </div>

                <div>
                  <label className="block font-semibold text-slate-200 mb-1">
                    Authoritative Supporting Evidence / Ticket Reference (Required)
                  </label>
                  <textarea
                    rows={2}
                    value={gapEvidenceInput}
                    onChange={(e) => setGapEvidenceInput(e.target.value)}
                    placeholder="e.g., CHG-2026-4418, approved scanner register, or signed policy exception"
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
                  />
                </div>

                {isAdmin && (
                  <div className="space-y-1.5">
                    <label className="flex items-center gap-2 text-[11px] text-slate-300">
                      <input
                        type="checkbox"
                        checked={gapApproveAfterCreate}
                        onChange={(e) => {
                          setGapApproveAfterCreate(e.target.checked);
                          if (!e.target.checked) setGapAttestedConfirmed(false);
                        }}
                      />
                      <span>Approve selected entities immediately with verified supporting evidence (unselected entities stay OPEN)</span>
                    </label>
                    {gapApproveAfterCreate && (
                      <label className="flex items-center gap-2 text-[11px] text-emerald-300 pl-4">
                        <input
                          type="checkbox"
                          checked={gapAttestedConfirmed}
                          onChange={(e) => setGapAttestedConfirmed(e.target.checked)}
                        />
                        <span>Human Attestation: I confirm I inspected the authoritative evidence reference above and attest it supports this scope.</span>
                      </label>
                    )}
                  </div>
                )}

                <div className="flex items-center justify-between pt-2 border-t border-slate-800">
                  <span className="text-[11px] text-slate-400">
                    {gapOnboardingModal.selectedEntities.length === gapOnboardingModal.proposedEntities.length
                      ? "Complete resolution: all proposed entities selected."
                      : `Partial resolution: ${gapOnboardingModal.proposedEntities.length - gapOnboardingModal.selectedEntities.length} entity(ies) will remain unresolved.`}
                  </span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => setGapOnboardingModal(null)}
                      className="px-3 py-1.5 rounded border border-slate-700 bg-slate-900 text-slate-300"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={gapSubmitting}
                      onClick={handleSubmitGapOnboarding}
                      className="px-3 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white font-semibold"
                    >
                      {gapSubmitting ? "Onboarding..." : `Onboard Selected (${gapOnboardingModal.selectedEntities.length})`}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Dedicated Authorization Approval Confirmation Dialog */}
          {authConfirmDialog && (
            <div
              className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
              data-testid="org-auth-confirm-dialog"
            >
              <div className="w-full max-w-xl rounded-xl border border-indigo-800 bg-slate-950 p-4 space-y-3 shadow-2xl text-xs">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                  <span className="font-bold text-slate-100">
                    Confirm Authorization Decision: {authConfirmDialog.action} ({authConfirmDialog.recordIds.length} record(s), Tenant: {authConfirmDialog.tenantLabel})
                  </span>
                  <button type="button" onClick={() => setAuthConfirmDialog(null)} className="text-slate-400 hover:text-white">
                    <X className="w-4 h-4" />
                  </button>
                </div>
                <div className="p-2 rounded bg-cyan-950/30 border border-cyan-800/60 text-[11px] text-cyan-200">
                  Epistemic Policy: Approving a <strong>CONFIGURED_TECHNICAL_PERMISSION</strong> (firewall permit) records policy visibility only and NEVER automatically creates an organizational authorization. Explicit authorizations require authoritative supporting evidence.
                </div>
                <div className="max-h-36 overflow-y-auto space-y-1 font-mono text-[10px] border border-slate-800 rounded p-2 bg-slate-900/60">
                  {authConfirmDialog.itemsPreview.map((it) => (
                    <div key={it.queue_item_id} className="flex justify-between gap-2 text-slate-300">
                      <span className="truncate">{it.authorization_type} • {it.proposed_scope?.match_pattern || it.proposed_scope?.context_value}</span>
                      <span className="shrink-0 text-indigo-300">{it.epistemic_category}</span>
                    </div>
                  ))}
                </div>
                <div className="space-y-1">
                  <label className="block font-semibold text-slate-200">
                    Supporting Evidence / Reason / Ticket Reference
                  </label>
                  <textarea
                    rows={2}
                    value={authConfirmEvidence}
                    onChange={(e) => setAuthConfirmEvidence(e.target.value)}
                    placeholder="e.g., CHG-4412, CMDB ticket, or evidence request reason..."
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
                  />
                  {authConfirmDialog.action === "APPROVE" && (
                    <label className="flex items-center gap-2 pt-1 text-[11px] text-emerald-300">
                      <input
                        type="checkbox"
                        checked={authConfirmAttested}
                        onChange={(e) => setAuthConfirmAttested(e.target.checked)}
                      />
                      <span>Human Attestation: I confirm I inspected the authoritative evidence reference above and attest it supports this authorization scope.</span>
                    </label>
                  )}
                </div>
                <div className="flex justify-end gap-2 pt-1 border-t border-slate-800">
                  <button
                    type="button"
                    onClick={() => setAuthConfirmDialog(null)}
                    className="px-3 py-1.5 rounded border border-slate-700 bg-slate-900 text-slate-300"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={batchSubmitting}
                    onClick={handleConfirmAuthDecision}
                    className="px-3 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white font-semibold"
                  >
                    {batchSubmitting ? "Applying..." : `Confirm ${authConfirmDialog.action}`}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

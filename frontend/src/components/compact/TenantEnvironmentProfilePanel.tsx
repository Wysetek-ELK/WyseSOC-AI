"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Building2,
  CheckCircle2,
  Network,
  RefreshCw,
  Server,
  Shield,
  ShieldCheck,
  UserCheck,
  AlertTriangle,
  ClipboardList,
  Search,
} from "lucide-react";
import { ais32Api } from "@/lib/api";

interface TenantEnvironmentProfilePanelProps {
  isAdmin: boolean;
  userCustomer?: string | null;
}

type ProfileSection =
  | "overview"
  | "internal_networks"
  | "assets"
  | "security_infrastructure"
  | "identity_business"
  | "approved_activities"
  | "discovery_verification"
  | "required_actions";

interface TenantSummaryItem {
  customer: string;
  completeness_percent?: number;
}

interface ProfileRecordItem {
  id: string;
  context_value: string;
  match_pattern?: string;
  source_system: string;
  epistemic_label?: string;
  epistemic_category: string;
  approval_status: string;
  grants_authorization?: boolean;
  provenance_note?: string | null;
}

interface ProposalItem {
  queue_item_id: string;
  record_id?: string | null;
  action_id?: string | null;
  tenant: string;
  detected_activity: string;
  incident_impact_count?: number;
  affected_rules?: string[];
  authorization_status: string;
  supporting_evidence?: string;
  proposed_entities?: string[];
}

interface TenantProfileData {
  overview?: {
    investigation_ready?: boolean;
    last_discovery_timestamp?: string | null;
    last_verification_timestamp?: string | null;
    refresh_status?: string;
    missing_information?: string[];
    source_provenance?: string[];
    required_administrator_decisions_count?: number;
    profile_completeness?: { overall_percent?: number };
    mandatory_configuration?: { fortisiem_org_name?: string | null; fortisiem_org_mapped?: boolean };
    verified_vs_observed?: {
      verified_records?: number;
      total_records?: number;
      explicit_authorizations_verified?: number;
    };
  };
  internal_networks?: { items?: ProfileRecordItem[]; cidr_overlaps?: Array<Record<string, unknown>> };
  assets?: { items?: ProfileRecordItem[]; critical_count?: number };
  security_infrastructure?: { items?: ProfileRecordItem[] };
  identity_and_business_context?: {
    business_hours?: string;
    timezone?: string;
    operational_environment?: string;
    items?: ProfileRecordItem[];
  };
  approved_activities?: { items?: ProfileRecordItem[]; verified_authorizing_count?: number };
  discovery_and_verification?: {
    sources_used?: string[];
    conflicts_and_staleness?: {
      expired_record_ids?: string[];
      expiring_soon_record_ids?: string[];
      stale_record_ids?: string[];
      cidr_overlaps?: Array<Record<string, unknown>>;
    };
  };
  required_actions?: { assisted_proposals?: ProposalItem[] };
}

interface WorkloadOptimizationData {
  baseline_counts?: { open_actions?: number };
  grouping_and_deduplication?: {
    grouped_equivalent_clusters?: number;
    duplicate_or_equivalent_actions_identified?: number;
  };
  actual_workload_reduction?: { verified_auto_resolved_count?: number };
}

const SECTION_TABS: Array<{ id: ProfileSection; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "internal_networks", label: "Internal Networks" },
  { id: "assets", label: "Assets" },
  { id: "security_infrastructure", label: "Security Infrastructure" },
  { id: "identity_business", label: "Identity & Business Context" },
  { id: "approved_activities", label: "Approved Activities" },
  { id: "discovery_verification", label: "Discovery & Verification" },
  { id: "required_actions", label: "Required Actions" },
];

const SOURCE_LABELS: Record<string, string> = {
  EXISTING_ORG_CONTEXT: "Existing Organizational Records",
  INCIDENT_AND_EVENT_TELEMETRY: "Incident & Event Telemetry",
  EVIDENCE_PRESERVATION_SNAPSHOTS: "Preserved Evidence Snapshots",
  IMPORTED_RULE_XML: "Imported FortiSIEM Rule XML",
  VERIFIED_RULE_DEPENDENCIES: "Verified Rule Dependencies",
  FORTISIEM_CMDB_DEVICES: "FortiSIEM Device Inventory",
  FORTISIEM_DOMAIN_CONFIG: "FortiSIEM Domain Configuration",
  FORTISIEM_REFERENCE_LISTS: "Network & Reference Lists",
  TENANT_ENVIRONMENT_PROFILE: "Administrator Onboarding",
  AUTO_DISCOVERY_PROPOSAL: "Automated Discovery",
};

const APPROVAL_LABELS: Record<string, string> = {
  APPROVED: "Verified",
  PENDING: "Awaiting Review",
  REJECTED: "Not Authorized",
  REVOKED: "Revoked",
  UNONBOARDED: "Needs Onboarding",
};

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function TenantEnvironmentProfilePanel({
  isAdmin,
  userCustomer,
}: TenantEnvironmentProfilePanelProps) {
  const isTenantLocked = !isAdmin && Boolean(userCustomer) && userCustomer !== "DEFAULT";
  const [tenants, setTenants] = useState<TenantSummaryItem[]>([]);
  const [selectedTenant, setSelectedTenant] = useState<string>(
    isTenantLocked && userCustomer ? userCustomer : "Demo-SOC"
  );
  const [profile, setProfile] = useState<TenantProfileData | null>(null);
  const [workloadSummary, setWorkloadSummary] = useState<WorkloadOptimizationData | null>(null);
  const [section, setSection] = useState<ProfileSection>("overview");
  const [loading, setLoading] = useState(false);
  const [discovering, setDiscovering] = useState(false);
  const [savingOnboarding, setSavingOnboarding] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const [showOnboardForm, setShowOnboardForm] = useState(false);
  const [onboardCustomer, setOnboardCustomer] = useState("");
  const [onboardOrgName, setOnboardOrgName] = useState("");
  const [onboardIpRanges, setOnboardIpRanges] = useState("");
  const [onboardTimezone, setOnboardTimezone] = useState("UTC");
  const [onboardHours, setOnboardHours] = useState("08:00-18:00");

  const [selectedEntitiesByItem, setSelectedEntitiesByItem] = useState<Record<string, string[]>>({});
  const [evidenceRefByItem, setEvidenceRefByItem] = useState<Record<string, string>>({});
  const [attestedByItem, setAttestedByItem] = useState<Record<string, boolean>>({});

  const loadTenantsAndProfile = useCallback(
    async (targetCustomer?: string) => {
      setLoading(true);
      try {
        const listRes = await ais32Api.listTenantProfiles();
        const tenantList = (listRes.tenants || []) as unknown as TenantSummaryItem[];
        setTenants(tenantList);
        const effTarget =
          targetCustomer ||
          (isTenantLocked && userCustomer
            ? userCustomer
            : tenantList.find((t) => t.customer === selectedTenant)?.customer ||
              tenantList[0]?.customer ||
              selectedTenant);
        if (effTarget) {
          setSelectedTenant(effTarget);
          const [profRes, workRes] = await Promise.all([
            ais32Api.getTenantProfile(effTarget),
            ais32Api.getManualActionWorkloadOptimization(effTarget).catch(() => null),
          ]);
          setProfile(profRes as unknown as TenantProfileData);
          setWorkloadSummary(workRes as unknown as WorkloadOptimizationData | null);
        }
      } catch (err: unknown) {
        setFeedback({ type: "err", text: getErrorMessage(err, "Unable to load customer environment profile.") });
      } finally {
        setLoading(false);
      }
    },
    [isTenantLocked, selectedTenant, userCustomer]
  );

  useEffect(() => {
    const timer = setTimeout(() => {
      void loadTenantsAndProfile();
    }, 0);
    return () => clearTimeout(timer);
  }, [loadTenantsAndProfile]);

  const handleOnboardSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cust = onboardCustomer.trim() || selectedTenant;
    const orgName = onboardOrgName.trim() || cust;
    if (!cust || !orgName) {
      setFeedback({ type: "err", text: "Customer name and FortiSIEM organization mapping are required." });
      return;
    }
    setSavingOnboarding(true);
    setFeedback(null);
    try {
      const ipList = onboardIpRanges
        .split(/[\n,;]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      await ais32Api.upsertTenantProfile(cust, {
        fortisiem_org_name: orgName,
        fortisiem_domain_verified: true,
        timezone_name: onboardTimezone.trim() || "UTC",
        business_hours: onboardHours.trim() || "08:00-18:00",
        internal_ip_ranges: ipList.length > 0 ? ipList : undefined,
      });
      setShowOnboardForm(false);
      setOnboardCustomer("");
      setOnboardOrgName("");
      setOnboardIpRanges("");
      setFeedback({ type: "ok", text: `Saved environment profile for ${cust}.` });
      await loadTenantsAndProfile(cust);
    } catch (err: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(err, "Failed to save customer environment profile.") });
    } finally {
      setSavingOnboarding(false);
    }
  };

  const handleRunDiscovery = async () => {
    if (!selectedTenant) return;
    setDiscovering(true);
    setFeedback(null);
    try {
      const res = await ais32Api.discoverTenantProfile(selectedTenant, {
        allow_live_siem_poll: false,
        persist: true,
      });
      const created = typeof res.created_new_count === "number" ? res.created_new_count : 0;
      const updated = typeof res.idempotent_updated_count === "number" ? res.idempotent_updated_count : 0;
      setFeedback({
        type: "ok",
        text: `Discovery refreshed for ${selectedTenant}: ${created} new items proposed, ${updated} updated.`,
      });
      await loadTenantsAndProfile(selectedTenant);
    } catch (err: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(err, "Tenant discovery refresh failed.") });
    } finally {
      setDiscovering(false);
    }
  };

  const handleProposalDecision = async (
    item: ProposalItem,
    decision: "YES_AUTHORIZED" | "NO_NOT_AUTHORIZED" | "UNKNOWN_REQUEST_EVIDENCE"
  ) => {
    const qid = String(item.queue_item_id || item.record_id || item.action_id || "");
    const allEntities: string[] = Array.isArray(item.proposed_entities) ? item.proposed_entities : [];
    const chosen = selectedEntitiesByItem[qid];
    const selectedEntities = chosen && chosen.length > 0 ? chosen : allEntities;
    const evRef = (evidenceRefByItem[qid] || item.supporting_evidence || "").trim();
    const attested = Boolean(attestedByItem[qid]);

    if (decision === "YES_AUTHORIZED" && (!attested || evRef.length < 3)) {
      setFeedback({
        type: "err",
        text: "Please check human confirmation and enter a valid supporting ticket or evidence reference before approving.",
      });
      return;
    }

    setFeedback(null);
    try {
      await ais32Api.decideAssistedOnboarding({
        decision,
        record_id: item.record_id || undefined,
        action_id: item.action_id || undefined,
        selected_entities: selectedEntities,
        reason: evRef || "Administrator review",
        attestation_confirmed: attested,
        evidence_type: "CHANGE_TICKET",
        authoritative_source: "ADMIN_PORTAL",
        evidence_reference: evRef || undefined,
      });
      setFeedback({
        type: "ok",
        text:
          decision === "YES_AUTHORIZED"
            ? `Recorded authorization decision for ${selectedEntities.length || 1} entity(ies).`
            : decision === "NO_NOT_AUTHORIZED"
            ? "Marked activity as not authorized."
            : "Marked as unknown and requested supporting evidence.",
      });
      await loadTenantsAndProfile(selectedTenant);
    } catch (err: unknown) {
      setFeedback({ type: "err", text: getErrorMessage(err, "Could not record authorization decision.") });
    }
  };

  const overview = profile?.overview ?? {};
  const completeness = overview.profile_completeness ?? {};
  const verVsObs = overview.verified_vs_observed ?? {};
  const mandatoryCfg = overview.mandatory_configuration ?? {};
  const networks = profile?.internal_networks ?? {};
  const assets = profile?.assets ?? {};
  const secInfra = profile?.security_infrastructure ?? {};
  const idBiz = profile?.identity_and_business_context ?? {};
  const approvedAct = profile?.approved_activities ?? {};
  const discVer = profile?.discovery_and_verification ?? {};
  const reqActions = profile?.required_actions ?? {};

  const renderItemList = (list: ProfileRecordItem[], emptyMsg: string) => {
    if (!list || list.length === 0) {
      return <p className="text-xs text-slate-400 italic py-2">{emptyMsg}</p>;
    }
    return (
      <div className="space-y-2">
        {list.map((it) => (
          <div
            key={it.id}
            className="p-2.5 rounded-lg border border-slate-800 bg-slate-900/60 flex flex-wrap items-center justify-between gap-2"
          >
            <div>
              <div className="text-xs font-semibold text-slate-100">{it.context_value}</div>
              <div className="text-[11px] text-slate-400">
                Scope: {it.match_pattern || "Tenant-wide"} • Source: {SOURCE_LABELS[it.source_system] || it.source_system}
              </div>
              {it.provenance_note && (
                <div className="text-[11px] text-amber-300 mt-0.5">{it.provenance_note}</div>
              )}
            </div>
            <div className="flex items-center gap-2 text-[11px]">
              <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                {it.epistemic_label || it.epistemic_category}
              </span>
              <span
                className={`px-2 py-0.5 rounded font-medium ${
                  it.grants_authorization
                    ? "bg-emerald-950/70 text-emerald-300 border border-emerald-800"
                    : it.approval_status === "APPROVED"
                    ? "bg-sky-950/70 text-sky-300 border border-sky-800"
                    : "bg-amber-950/70 text-amber-300 border border-amber-800"
                }`}
              >
                {it.grants_authorization
                  ? "Authorized"
                  : APPROVAL_LABELS[it.approval_status] || it.approval_status}
              </span>
            </div>
          </div>
        ))}
      </div>
    );
  };

  return (
    <div
      className="p-4 rounded-xl border border-slate-800 bg-slate-950/85 space-y-4"
      data-testid="tenant-environment-profile-panel"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2.5">
          <Building2 className="w-4 h-4 text-sky-400" />
          <div>
            <h2 className="text-sm font-bold text-slate-100">Customer Environment Profile</h2>
            <p className="text-[11px] text-slate-400">
              Configure customer infrastructure once, refresh context incrementally, and verify authorizations with evidence.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!isTenantLocked && (
            <select
              aria-label="Select Customer"
              value={selectedTenant}
              onChange={(e) => loadTenantsAndProfile(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
            >
              {tenants.map((t) => (
                <option key={t.customer} value={t.customer}>
                  {t.customer} ({t.completeness_percent ?? 0}% complete)
                </option>
              ))}
              {!tenants.some((t) => t.customer === selectedTenant) && (
                <option value={selectedTenant}>{selectedTenant}</option>
              )}
            </select>
          )}
          {isAdmin && (
            <>
              <button
                type="button"
                onClick={() => setShowOnboardForm((v) => !v)}
                className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
              >
                {showOnboardForm ? "Close Onboarding" : "Onboard / Edit Customer"}
              </button>
              <button
                type="button"
                onClick={handleRunDiscovery}
                disabled={discovering}
                className="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-xs font-semibold text-white flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${discovering ? "animate-spin" : ""}`} />
                <span>{discovering ? "Refreshing..." : "Refresh Discovery"}</span>
              </button>
            </>
          )}
        </div>
      </div>

      {feedback && (
        <div
          className={`px-3 py-2 rounded-lg text-xs border ${
            feedback.type === "ok"
              ? "bg-emerald-950/60 border-emerald-800 text-emerald-200"
              : "bg-rose-950/60 border-rose-800 text-rose-200"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {showOnboardForm && isAdmin && (
        <form
          onSubmit={handleOnboardSubmit}
          className="p-3 rounded-lg border border-sky-900/60 bg-slate-900/70 grid grid-cols-1 md:grid-cols-2 gap-3"
        >
          <div>
            <label className="block text-[11px] text-slate-300 mb-1">Customer / Tenant Name *</label>
            <input
              type="text"
              value={onboardCustomer}
              onChange={(e) => setOnboardCustomer(e.target.value)}
              placeholder={selectedTenant || "e.g. Acme-Corp"}
              className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs text-slate-100"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-300 mb-1">Verified FortiSIEM Organization Name *</label>
            <input
              type="text"
              value={onboardOrgName}
              onChange={(e) => setOnboardOrgName(e.target.value)}
              placeholder="e.g. Demo-SOC"
              className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs text-slate-100"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-300 mb-1">Internal IP Ranges (Optional, comma-separated CIDRs)</label>
            <input
              type="text"
              value={onboardIpRanges}
              onChange={(e) => setOnboardIpRanges(e.target.value)}
              placeholder="10.10.0.0/16, 192.168.10.0/24"
              className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs text-slate-100"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[11px] text-slate-300 mb-1">Timezone</label>
              <input
                type="text"
                value={onboardTimezone}
                onChange={(e) => setOnboardTimezone(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-300 mb-1">Business Hours</label>
              <input
                type="text"
                value={onboardHours}
                onChange={(e) => setOnboardHours(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs text-slate-100"
              />
            </div>
          </div>
          <div className="md:col-span-2 flex justify-end">
            <button
              type="submit"
              disabled={savingOnboarding}
              className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
            >
              {savingOnboarding ? "Saving..." : "Save Environment Profile"}
            </button>
          </div>
        </form>
      )}

      <div className="flex flex-wrap gap-1.5 border-b border-slate-800 pb-2">
        {SECTION_TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setSection(tab.id)}
            className={`px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              section === tab.id
                ? "bg-sky-600/20 text-sky-200 border border-sky-500/50"
                : "text-slate-400 hover:text-slate-200 bg-slate-900/40 border border-transparent"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {loading && !profile ? (
        <div className="text-xs text-slate-400 py-4">Loading customer environment profile...</div>
      ) : (
        <>
          {section === "overview" && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
                <div className="p-3 rounded-lg border border-slate-800 bg-slate-900/60">
                  <div className="text-[11px] text-slate-400">Profile Completeness</div>
                  <div className="text-lg font-bold text-sky-300">{completeness.overall_percent ?? 0}%</div>
                  <div className="text-[11px] text-slate-400">
                    {overview.investigation_ready ? "Ready for investigation" : "Needs tenant setup"}
                  </div>
                </div>
                <div className="p-3 rounded-lg border border-slate-800 bg-slate-900/60">
                  <div className="text-[11px] text-slate-400">Verified vs Observed</div>
                  <div className="text-lg font-bold text-emerald-300">
                    {verVsObs.verified_records ?? 0} / {verVsObs.total_records ?? 0}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {verVsObs.explicit_authorizations_verified ?? 0} verified authorization(s)
                  </div>
                </div>
                <div className="p-3 rounded-lg border border-slate-800 bg-slate-900/60">
                  <div className="text-[11px] text-slate-400">FortiSIEM Mapping</div>
                  <div className="text-sm font-semibold text-slate-100 mt-1">
                    {mandatoryCfg.fortisiem_org_name || "Pending"}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {mandatoryCfg.fortisiem_org_mapped ? "Organization verified" : "Mapping required"}
                  </div>
                </div>
                <div className="p-3 rounded-lg border border-slate-800 bg-slate-900/60">
                  <div className="text-[11px] text-slate-400">Required Admin Decisions</div>
                  <div className="text-lg font-bold text-amber-300">
                    {overview.required_administrator_decisions_count ?? 0}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    Refresh: {overview.refresh_status || "Ready"}
                  </div>
                </div>
              </div>

              {(overview.missing_information || []).length > 0 && (
                <div className="p-3 rounded-lg border border-amber-900/50 bg-amber-950/20 space-y-1">
                  <div className="text-xs font-semibold text-amber-200 flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5" />
                    <span>Recommended Profile Additions (Optional — never blocks investigation)</span>
                  </div>
                  <ul className="list-disc list-inside text-xs text-amber-100/80 space-y-0.5">
                    {(overview.missing_information || []).map((msg, i) => (
                      <li key={i}>{msg}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs text-slate-300">
                <div className="p-3 rounded-lg border border-slate-800 bg-slate-900/40">
                  <div className="font-semibold text-slate-100 mb-1">Discovery & Verification Timestamps</div>
                  <div>Last Discovery: {overview.last_discovery_timestamp || "Not yet run"}</div>
                  <div>Last Verification: {overview.last_verification_timestamp || "Pending"}</div>
                </div>
                <div className="p-3 rounded-lg border border-slate-800 bg-slate-900/40">
                  <div className="font-semibold text-slate-100 mb-1">Source Provenance</div>
                  <div>
                    {(overview.source_provenance || [])
                      .map((s) => SOURCE_LABELS[s] || s)
                      .join(", ") || "No sources recorded yet"}
                  </div>
                </div>
              </div>
            </div>
          )}

          {section === "internal_networks" && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                <Network className="w-3.5 h-3.5 text-sky-400" />
                <span>Internal IP Ranges & Network Zones</span>
              </div>
              {(networks.cidr_overlaps || []).length > 0 && (
                <div className="p-2.5 rounded-lg border border-amber-800 bg-amber-950/30 text-xs text-amber-200">
                  Detected {networks.cidr_overlaps?.length ?? 0} overlapping network range(s) inside this customer profile.
                </div>
              )}
              {renderItemList(networks.items || [], "No internal IP ranges or network zones recorded yet.")}
            </div>
          )}

          {section === "assets" && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                <Server className="w-3.5 h-3.5 text-sky-400" />
                <span>Assets & Critical Infrastructure ({assets.critical_count ?? 0} critical)</span>
              </div>
              {renderItemList(assets.items || [], "No asset inventory records discovered or onboarded yet.")}
            </div>
          )}

          {section === "security_infrastructure" && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                <Shield className="w-3.5 h-3.5 text-sky-400" />
                <span>Vulnerability Scanners, Firewalls, EDR & Security Policies</span>
              </div>
              {renderItemList(secInfra.items || [], "No security tools or firewall policies recorded yet.")}
            </div>
          )}

          {section === "identity_business" && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                <UserCheck className="w-3.5 h-3.5 text-sky-400" />
                <span>Identity, Business Applications & Operational Hours</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2 text-xs">
                <div className="p-2.5 rounded-lg border border-slate-800 bg-slate-900/50">
                  <div className="text-slate-400">Business Hours</div>
                  <div className="font-semibold text-slate-100">{idBiz.business_hours || "Not configured"}</div>
                </div>
                <div className="p-2.5 rounded-lg border border-slate-800 bg-slate-900/50">
                  <div className="text-slate-400">Timezone</div>
                  <div className="font-semibold text-slate-100">{idBiz.timezone || "UTC"}</div>
                </div>
                <div className="p-2.5 rounded-lg border border-slate-800 bg-slate-900/50">
                  <div className="text-slate-400">Environment</div>
                  <div className="font-semibold text-slate-100">{idBiz.operational_environment || "Production"}</div>
                </div>
              </div>
              {renderItemList(idBiz.items || [], "No identity accounts, service accounts, or business applications onboarded yet.")}
            </div>
          )}

          {section === "approved_activities" && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                <span>Approved Activities & Maintenance Schedules ({approvedAct.verified_authorizing_count ?? 0} active)</span>
              </div>
              {renderItemList(approvedAct.items || [], "No explicit organizational authorizations or maintenance windows approved yet.")}
            </div>
          )}

          {section === "discovery_verification" && (
            <div className="space-y-3 text-xs">
              <div className="flex items-center gap-2 font-semibold text-slate-200">
                <Search className="w-3.5 h-3.5 text-sky-400" />
                <span>Automated Discovery Coverage & Health</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="p-3 rounded-lg border border-slate-800 bg-slate-900/50 space-y-1">
                  <div className="font-semibold text-slate-100">Active Discovery Sources</div>
                  <ul className="list-disc list-inside text-slate-300 space-y-0.5">
                    {(discVer.sources_used || []).map((s) => (
                      <li key={s}>{SOURCE_LABELS[s] || s}</li>
                    ))}
                  </ul>
                </div>
                <div className="p-3 rounded-lg border border-slate-800 bg-slate-900/50 space-y-1">
                  <div className="font-semibold text-slate-100">Expiry & Conflict Checks</div>
                  <div>Expired records: {(discVer.conflicts_and_staleness?.expired_record_ids || []).length}</div>
                  <div>Expiring within 7 days: {(discVer.conflicts_and_staleness?.expiring_soon_record_ids || []).length}</div>
                  <div>Stale discovered records: {(discVer.conflicts_and_staleness?.stale_record_ids || []).length}</div>
                  <div>Network overlaps: {(discVer.conflicts_and_staleness?.cidr_overlaps || []).length}</div>
                </div>
              </div>
            </div>
          )}

          {section === "required_actions" && (
            <div className="space-y-4">
              {workloadSummary && (
                <div className="p-3 rounded-lg border border-slate-800 bg-slate-900/60 grid grid-cols-2 md:grid-cols-4 gap-2 text-xs">
                  <div>
                    <div className="text-slate-400">Open Actions</div>
                    <div className="font-bold text-slate-100">{workloadSummary.baseline_counts?.open_actions ?? 0}</div>
                  </div>
                  <div>
                    <div className="text-slate-400">Grouped Review Clusters</div>
                    <div className="font-bold text-sky-300">
                      {workloadSummary.grouping_and_deduplication?.grouped_equivalent_clusters ?? 0}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Duplicates Identified</div>
                    <div className="font-bold text-amber-300">
                      {workloadSummary.grouping_and_deduplication?.duplicate_or_equivalent_actions_identified ?? 0}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Verified Auto-Resolved</div>
                    <div className="font-bold text-emerald-300">
                      {workloadSummary.actual_workload_reduction?.verified_auto_resolved_count ?? 0}
                    </div>
                  </div>
                </div>
              )}

              <div className="space-y-2.5">
                <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                  <ClipboardList className="w-3.5 h-3.5 text-amber-400" />
                  <span>Consolidated Authorization Proposals ({(reqActions.assisted_proposals || []).length})</span>
                </div>
                {(reqActions.assisted_proposals || []).length === 0 ? (
                  <div className="text-xs text-slate-400 flex items-center gap-1.5 py-2">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                    <span>No pending authorization decisions for this customer.</span>
                  </div>
                ) : (
                  (reqActions.assisted_proposals || []).map((item) => {
                    const qid = String(item.queue_item_id || "");
                    const entities: string[] = Array.isArray(item.proposed_entities) ? item.proposed_entities : [];
                    const checkedList = selectedEntitiesByItem[qid] ?? entities;
                    return (
                      <div
                        key={qid}
                        className="p-3 rounded-lg border border-slate-800 bg-slate-900/70 space-y-2"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <div className="text-xs font-semibold text-slate-100">{item.detected_activity}</div>
                            <div className="text-[11px] text-slate-400">
                              Customer: {item.tenant} • Affected incidents: {item.incident_impact_count ?? 0} • Affected rules:{" "}
                              {(item.affected_rules || []).slice(0, 4).join(", ") || "General"}
                            </div>
                          </div>
                          <span className="px-2 py-0.5 rounded bg-amber-950/70 border border-amber-800 text-[11px] text-amber-200">
                            {APPROVAL_LABELS[item.authorization_status] || item.authorization_status}
                          </span>
                        </div>

                        {entities.length > 0 && (
                          <div className="flex flex-wrap gap-2 text-[11px]">
                            {entities.map((ent) => {
                              const isChecked = checkedList.includes(ent);
                              return (
                                <label
                                  key={ent}
                                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-200 cursor-pointer"
                                >
                                  <input
                                    type="checkbox"
                                    checked={isChecked}
                                    onChange={(e) => {
                                      const next = e.target.checked
                                        ? [...checkedList, ent]
                                        : checkedList.filter((x) => x !== ent);
                                      setSelectedEntitiesByItem((prev) => ({ ...prev, [qid]: next }));
                                    }}
                                  />
                                  <span>{ent}</span>
                                </label>
                              );
                            })}
                          </div>
                        )}

                        {isAdmin && (
                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            <input
                              type="text"
                              value={evidenceRefByItem[qid] ?? ""}
                              onChange={(e) =>
                                setEvidenceRefByItem((prev) => ({ ...prev, [qid]: e.target.value }))
                              }
                              placeholder="Supporting ticket or evidence reference (e.g. CHG-12345)"
                              className="flex-1 min-w-[220px] px-2.5 py-1 rounded bg-slate-950 border border-slate-700 text-xs text-slate-100"
                            />
                            <label className="inline-flex items-center gap-1 text-[11px] text-slate-300">
                              <input
                                type="checkbox"
                                checked={Boolean(attestedByItem[qid])}
                                onChange={(e) =>
                                  setAttestedByItem((prev) => ({ ...prev, [qid]: e.target.checked }))
                                }
                              />
                              <span>Confirm verified</span>
                            </label>
                            <button
                              type="button"
                              onClick={() => handleProposalDecision(item, "YES_AUTHORIZED")}
                              className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
                            >
                              Yes, Authorized
                            </button>
                            <button
                              type="button"
                              onClick={() => handleProposalDecision(item, "NO_NOT_AUTHORIZED")}
                              className="px-2.5 py-1 rounded bg-rose-700 hover:bg-rose-600 text-xs font-semibold text-white"
                            >
                              No, Not Authorized
                            </button>
                            <button
                              type="button"
                              onClick={() => handleProposalDecision(item, "UNKNOWN_REQUEST_EVIDENCE")}
                              className="px-2.5 py-1 rounded bg-slate-700 hover:bg-slate-600 text-xs font-semibold text-slate-100"
                            >
                              Unknown / Request Evidence
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

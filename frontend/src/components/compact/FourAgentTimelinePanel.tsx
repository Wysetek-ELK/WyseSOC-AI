"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  RefreshCw,
  Search,
  ShieldCheck,
} from "lucide-react";
import { ais32Api } from "@/lib/api";

interface StageTraceItem {
  stage: string;
  status: string;
  duration_ms: number;
  tenant_scope: string;
  retry_count: number;
  inputs_summary?: Record<string, unknown>;
  outputs_summary?: Record<string, unknown>;
  evidence_acquired_count?: number;
  evidence_gaps?: string[];
  verification_results?: Record<string, unknown>;
  errors_and_recovery?: string[];
  final_stage_decision?: string;
}

interface FourAgentTraceSummary {
  trace_id: string;
  incident_id: string;
  customer: string;
  final_verdict: string;
}

interface FourAgentTraceDetail {
  trace_id?: string;
  incident_id?: string;
  customer?: string;
  dynamic_prompt_version?: string;
  final_verdict?: string;
  publication_status?: string;
  stage_traces?: StageTraceItem[];
  understand_contract?: {
    certification_status?: string;
  };
  investigate_bundle?: {
    evidence_availability_class?: string;
    raw_event_count?: number;
    preservation_snapshot_sha256?: string;
  };
  verify_context?: {
    authorization_state?: string;
  };
  analyze_output?: {
    dynamic_prompt_version?: string;
    proposed_verdict?: string;
    proposed_confidence?: number;
  };
  governance_output?: {
    validator_summary?: {
      validation_status?: string;
    };
  };
}

const TIMELINE_ORDER = [
  "INCIDENT_RECEIVED",
  "UNDERSTAND",
  "INVESTIGATE",
  "VERIFY",
  "ANALYZE",
  "VERDICT_GOVERNANCE",
];

export function FourAgentTimelinePanel() {
  const [traces, setTraces] = useState<FourAgentTraceSummary[]>([]);
  const [selectedIncidentId, setSelectedIncidentId] = useState("");
  const [lookupInput, setLookupInput] = useState("");
  const [detail, setDetail] = useState<FourAgentTraceDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadTraces = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await ais32Api.listFourAgentTraces(15);
      const items = (res.items || []) as FourAgentTraceSummary[];
      setTraces(items);
      if (items.length > 0 && !selectedIncidentId) {
        const firstId = String(items[0].incident_id || "");
        setSelectedIncidentId(firstId);
        const det = (await ais32Api.getFourAgentTrace(firstId)) as FourAgentTraceDetail;
        setDetail(det);
      }
    } catch {
      setTraces([]);
    } finally {
      setLoading(false);
    }
  }, [selectedIncidentId]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await ais32Api.listFourAgentTraces(15);
        if (!active) return;
        const items = (res.items || []) as FourAgentTraceSummary[];
        setTraces(items);
        if (items.length > 0) {
          const firstId = String(items[0].incident_id || "");
          setSelectedIncidentId((prev) => prev || firstId);
          const det = (await ais32Api.getFourAgentTrace(firstId)) as FourAgentTraceDetail;
          if (active) setDetail((prev) => prev ?? det);
        }
      } catch {
        if (active) setTraces([]);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const handleInspect = async (incId: string) => {
    const clean = incId.trim();
    if (!clean) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const det = (await ais32Api.getFourAgentTrace(clean)) as FourAgentTraceDetail;
      setSelectedIncidentId(clean);
      setDetail(det);
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Trace not found or tenant access denied.");
    } finally {
      setLoading(false);
    }
  };

  const stages: StageTraceItem[] = (detail?.stage_traces || []) as StageTraceItem[];
  const understand = detail?.understand_contract || {};
  const investigate = detail?.investigate_bundle || {};
  const verifyCtx = detail?.verify_context || {};
  const analyzeOut = detail?.analyze_output || {};
  const govOut = detail?.governance_output || {};

  return (
    <div className="border-t border-slate-800/80 pt-3 mt-2 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Activity className="w-3.5 h-3.5 text-cyan-400" />
          <span className="text-xs font-semibold text-slate-200">
            Four-Agent Investigation Timeline (Understand → Investigate → Verify → Analyze → Govern)
          </span>
          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-amber-950/60 text-amber-300 border border-amber-800/40">
            Operational Publication: DISABLED
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <input
            type="text"
            value={lookupInput}
            onChange={(e) => setLookupInput(e.target.value)}
            placeholder="Incident ID..."
            className="bg-slate-900 border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-200 w-32"
          />
          <button
            type="button"
            onClick={() => handleInspect(lookupInput)}
            className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-cyan-300 inline-flex items-center gap-1"
          >
            <Search className="w-3 h-3" /> Inspect
          </button>
          <button
            type="button"
            onClick={loadTraces}
            className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-300 inline-flex items-center gap-1"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="text-[11px] text-rose-300 bg-rose-950/40 border border-rose-800/40 rounded px-2.5 py-1.5">
          {errorMsg}
        </div>
      )}

      {traces.length > 0 && (
        <div className="flex flex-wrap gap-1.5 text-[10px]">
          {traces.slice(0, 8).map((t) => (
            <button
              key={t.trace_id}
              type="button"
              onClick={() => handleInspect(String(t.incident_id))}
              className={`px-2 py-1 rounded border font-mono ${
                selectedIncidentId === String(t.incident_id)
                  ? "bg-cyan-950/60 border-cyan-500/60 text-cyan-200"
                  : "bg-slate-900/60 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              #{t.incident_id} [{t.customer}] → {t.final_verdict}
            </button>
          ))}
        </div>
      )}

      {detail ? (
        <div className="space-y-2">
          {/* Summary Visibility Badges */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[10px]">
            <div className="p-2 rounded bg-slate-900/60 border border-slate-800">
              <span className="text-slate-500 block">Completeness &amp; Provenance</span>
              <strong className="font-mono text-slate-200 block">
                {investigate.evidence_availability_class || "UNKNOWN"}
              </strong>
              <span className="text-slate-400">
                Events: {investigate.raw_event_count ?? 0} • Snap: {String(investigate.preservation_snapshot_sha256 || "").slice(0, 10) || "none"}
              </span>
            </div>
            <div className="p-2 rounded bg-slate-900/60 border border-slate-800">
              <span className="text-slate-500 block">Rule Certification &amp; Auth</span>
              <strong className="font-mono text-slate-200 block">
                {understand.certification_status || "PROVISIONAL"}
              </strong>
              <span className="text-slate-400">
                Auth: {verifyCtx.authorization_state || "UNKNOWN"} • Tenant: {detail.customer}
              </span>
            </div>
            <div className="p-2 rounded bg-slate-900/60 border border-slate-800">
              <span className="text-slate-500 block">Dynamic Prompt &amp; LLM</span>
              <strong className="font-mono text-cyan-300 block">
                {detail.dynamic_prompt_version || analyzeOut.dynamic_prompt_version || "N/A"}
              </strong>
              <span className="text-slate-400">
                Proposed: {analyzeOut.proposed_verdict || "N/A"} ({analyzeOut.proposed_confidence ?? 0}%)
              </span>
            </div>
            <div className="p-2 rounded bg-slate-900/60 border border-slate-800">
              <span className="text-slate-500 block">Governance &amp; Publication</span>
              <strong className="font-mono text-emerald-300 block">
                {detail.final_verdict} ({detail.publication_status})
              </strong>
              <span className="text-slate-400">
                Validator: {govOut?.validator_summary?.validation_status || "N/A"}
              </span>
            </div>
          </div>

          {/* Stage-by-Stage Timeline */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
            {stages
              .slice()
              .sort((a, b) => TIMELINE_ORDER.indexOf(a.stage) - TIMELINE_ORDER.indexOf(b.stage))
              .map((st, idx) => (
                <div
                  key={`${st.stage}-${idx}`}
                  className="p-2.5 rounded-lg bg-slate-900/50 border border-slate-800 text-[10px] space-y-1"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-cyan-300 flex items-center gap-1">
                      {st.status === "FAILED" ? (
                        <AlertTriangle className="w-3 h-3 text-rose-400" />
                      ) : st.status === "RETRYING" ? (
                        <Clock className="w-3 h-3 text-amber-400" />
                      ) : (
                        <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                      )}
                      {st.stage}
                    </span>
                    <span className="font-mono text-slate-400">{st.duration_ms}ms (r={st.retry_count})</span>
                  </div>
                  <div className="text-slate-300 font-mono truncate" title={st.final_stage_decision}>
                    Decision: {st.final_stage_decision}
                  </div>
                  <div className="text-slate-400">
                    Tenant: {st.tenant_scope} • Acquired: {st.evidence_acquired_count ?? 0}
                  </div>
                  {st.evidence_gaps && st.evidence_gaps.length > 0 && (
                    <div className="text-amber-300 truncate" title={st.evidence_gaps.join("; ")}>
                      Gaps: {st.evidence_gaps.slice(0, 2).join(", ")}
                    </div>
                  )}
                  {st.errors_and_recovery && st.errors_and_recovery.length > 0 && (
                    <div className="text-rose-300 truncate" title={st.errors_and_recovery.join("; ")}>
                      Errors: {st.errors_and_recovery.join(", ")}
                    </div>
                  )}
                </div>
              ))}
          </div>
        </div>
      ) : (
        <div className="p-2.5 rounded-lg bg-slate-900/40 border border-slate-800/80 text-[11px] text-slate-400 flex items-center gap-2">
          <ShieldCheck className="w-3.5 h-3.5 text-slate-500" />
          No persisted Four-Agent investigation traces yet for your tenant scope; run an incident evaluation or enter an Incident ID to inspect.
        </div>
      )}
    </div>
  );
}

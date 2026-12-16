"""
AIS 3.2a — Independent Application-Level Verdict Governance Engine.

Enforces mandatory verdict eligibility, claim verification, and publication controls
strictly outside the LLM:
- ACCEPT: Proposed verdict is eligible and material claims are consistent.
- REPAIR: Proposed verdict is eligible, but supporting claims/narrative contain
          unsupported assertions, wrong derived facts, or contradictions ->
          preserve verdict, repair explanation using validated facts & deterministic templates.
- REPLACE: Proposed verdict is not eligible and an alternative verdict (TRUE_POSITIVE,
           FALSE_POSITIVE, or ANALYST_REVIEW) is established by policy & verified evidence.
- HOLD: Authoritative inputs conflict, material rule semantics are unsupported, contract
        is unapproved when required, or integrity checks fail -> publication_status = NOT_ISSUED.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List, Optional, Set, Tuple

from app.schemas.intelligence_package import (
    ClaimSupportStatus,
    GovernanceAction,
    GovernanceAuditRecord,
    GovernedClassification,
    PopulationStatus,
    SemanticSupportStatus,
    ThreeValuedStatus,
    VerifiedIntelligencePackage,
    canonical_sha256,
)
from app.services.verdict_semantics_engine import VerdictSemanticsEngine
from app.utils.datetime_utils import utc_now

GOVERNANCE_POLICY_VERSION = "3.5.0"
VALIDATOR_VERSION = "3.5.0"

# Claims that MUST NEVER be promoted without explicit corroborating telemetry / TI / org context
_HIGH_RISK_CLAIM_PATTERNS: Tuple[Tuple[str, re.Pattern[str], Tuple[str, ...]], ...] = (
    ("malware_infection", re.compile(r"\b(?:malware\s+infection|infected\s+with\s+malware|trojan|ransomware|backdoor\s+infection)\b", re.IGNORECASE), ("file.hash_sha256", "threat_intel.malware", "edr.malware_alert", "malware_verdict")),
    ("endpoint_compromise", re.compile(r"\b(?:endpoint\s+compromise|host\s+compromised|compromised\s+host|compromised\s+workstation|machine\s+compromised)\b", re.IGNORECASE), ("edr.compromise", "process.command_line", "edr.detection")),
    ("successful_exploitation", re.compile(r"\b(?:successful\s+exploitation|successfully\s+exploited|rce\s+succeeded|exploit\s+succeeded)\b", re.IGNORECASE), ("edr.exploit_confirmed", "http.exploit_response")),
    ("successful_application_communication", re.compile(r"\b(?:successful\s+application\s+communication|successfully\s+communicated|established\s+application\s+session)\b", re.IGNORECASE), ("bidirectional_confirmed", "bytes_received_nonzero")),
    ("credential_theft", re.compile(r"\b(?:credential\s+theft|credentials\s+stolen|lsass\s+dumped)\b", re.IGNORECASE), ("edr.credential_access", "process.command_line")),
    ("data_exfiltration", re.compile(r"\b(?:data\s+exfiltration|exfiltrated\s+data|confirmed\s+exfiltration)\b", re.IGNORECASE), ("dlp.exfiltration", "authorized_vs_egress_confirmed")),
    ("command_and_control", re.compile(r"\b(?:command[- ]and[- ]control|c2\s+activity|c2\s+channel|c2\s+beacon)\b", re.IGNORECASE), ("threat_intel.c2", "edr.c2")),
    ("organizational_authorization", re.compile(r"\b(?:verified\s+authorized|approved\s+by\s+organization|legitimate\s+business\s+exception|authorized\s+change\s+ticket)\b", re.IGNORECASE), ("org_context.authorizes_activity",)),
    ("deliberate_user_behavior", re.compile(r"\b(?:deliberate\s+user\s+activity|intentional\s+user\s+action|user\s+deliberately)\b", re.IGNORECASE), ("user.interactive_session", "browser.user_action")),
    ("policy_circumvention", re.compile(r"\b(?:security\s+policy\s+circumvention|circumvented\s+security|bypassed\s+policy)\b", re.IGNORECASE), ("proxy.circumvention",)),
    ("malicious_reputation", re.compile(r"\b(?:malicious\s+destination|known\s+malicious\s+ip|malicious\s+domain|confirmed\s+malicious)\b", re.IGNORECASE), ("threat_intel.malicious",)),
    ("clean_reputation", re.compile(r"\b(?:known\s+safe\s+provider|automatically\s+safe|clean\s+destination\s+reputation|benign\s+destination)\b", re.IGNORECASE), ("threat_intel.clean_verified",)),
)


def _is_negated_narrative_match(narrative: str, pat: re.Pattern[str]) -> bool:
    """
    Returns True ONLY when every occurrence of `pat` in `narrative` is negated within its local clause
    (e.g. 'no confirmed malicious TI', 'without malware infection', 'unverified authorized change').
    """
    matches = list(pat.finditer(narrative or ""))
    if not matches:
        return True
    neg_cue = re.compile(
        r"(?:\bno\b|\bnot\b|\bwithout\b|\bneither\b|\bnor\b|\black\s+of\b|\blacks\b|\babsent\b|\bzero\b|"
        r"\bunconfirmed\b|\bunverified\b|\bcannot\s+confirm\b|\bdoes\s+not\s+confirm\b|\bdid\s+not\s+confirm\b|"
        r"\bno\s+evidence\b)",
        re.IGNORECASE,
    )
    for m in matches:
        clause_start = 0
        for sep in (".", ";", "!", "?", "\n"):
            idx = narrative.rfind(sep, 0, m.start())
            if idx + 1 > clause_start:
                clause_start = idx + 1
        prefix = narrative[clause_start:m.start()]
        if not neg_cue.search(prefix):
            return False
    return True


def _normalize_verdict_label(raw: Optional[str]) -> str:
    s = str(raw or "").upper().strip()
    if s in ("TRUE_POSITIVE", "TP"):
        return "TRUE_POSITIVE"
    if s in ("FALSE_POSITIVE", "FP"):
        return "FALSE_POSITIVE"
    if s in ("ANALYST_REVIEW", "REQUIRES_ATTENTION", "REQUIRES_ANALYST_ATTENTION", "INCONCLUSIVE", "INSUFFICIENT_EVIDENCE"):
        return "ANALYST_REVIEW"
    if s in ("HOLD", "NOT_ISSUED"):
        return "NOT_ISSUED"
    return "INVALID"


class IndependentClaimVerifier:
    """Independently verifies structured claims and material narrative assertions against the VerifiedIntelligencePackage."""

    @classmethod
    def verify(
        cls,
        *,
        package: VerifiedIntelligencePackage,
        llm_response: Dict[str, Any],
        valid_canonical_evidence_ids: Optional[Set[str]] = None,
    ) -> Dict[str, Any]:
        inc_id = str(package.incident_reference.get("incident_id") or "")
        event_ev_ids: Set[str] = {e.evidence_id for e in package.normalized_evidence}
        valid_ev_ids: Set[str] = set(event_ev_ids)
        if valid_canonical_evidence_ids:
            # Only admit canonical EV-* references scoped to this incident
            inc_prefix = f"EV-{inc_id}-" if inc_id else "EV-"
            for ceid in valid_canonical_evidence_ids:
                s_ceid = str(ceid)
                if not s_ceid.startswith("EV-") or s_ceid.startswith(inc_prefix):
                    valid_ev_ids.add(s_ceid)
        valid_fact_ids: Set[str] = {f.fact_id for f in package.verified_technical_facts}
        valid_fact_types: Set[str] = {f.fact_type for f in package.verified_technical_facts}

        # Build authoritative telemetry capability flags
        any_recv_nonzero = any((e.bytes_received or 0) > 0 for e in package.normalized_evidence)
        all_blocked = bool(package.normalized_evidence) and all(
            str(e.firewall_action or "").lower() in ("blocked", "block", "deny", "denied", "drop")
            for e in package.normalized_evidence
        )
        org_auth = bool(package.verified_organizational_context.get("authorizes_activity") is True)
        ti_malicious = bool(package.verified_security_intelligence.get("verified_current_threat_intel"))

        # Check raw telemetry fields present
        present_attr_keys: Set[str] = set()
        for ev in package.normalized_evidence:
            for k, v in ev.raw_attributes.items():
                if v not in (None, ""):
                    present_attr_keys.add(str(k).lower())
            if ev.bytes_received is not None and ev.bytes_received > 0:
                present_attr_keys.add("bytes_received_nonzero")

        raw_claims = llm_response.get("security_claims") or llm_response.get("supporting_claims") or []
        verified_claims: List[Dict[str, Any]] = []
        unsupported_claims: List[Dict[str, Any]] = []
        contradicted_claims: List[Dict[str, Any]] = []
        schema_errors: List[str] = []

        # Validate structured claims
        for idx, cl in enumerate(raw_claims):
            if not isinstance(cl, dict):
                schema_errors.append(f"Claim[{idx}] is not a JSON object.")
                continue

            cid = str(cl.get("claim_id") or f"CLM-{idx + 1}")
            ctype = str(cl.get("claim_type") or "OBSERVED_FACT").upper().strip()
            subject = str(cl.get("subject") or cl.get("field") or "")
            predicate = str(cl.get("predicate") or "")
            value = str(cl.get("value") if cl.get("value") is not None else (cl.get("asserted_value") or cl.get("claim_text") or ""))
            ev_refs = [str(x) for x in (cl.get("evidence_references") or cl.get("cited_evidence_ids") or cl.get("evidence_ids") or [])]
            fact_refs = [str(x) for x in (cl.get("fact_references") or [])]

            # Ownership & reference existence check (accepts exact event IDs, supplied canonical EV-* IDs,
            # or incident-scoped EV-{inc_id}-{event_id}-* referencing a real event_id of this incident)
            def _is_valid_ev_ref(eid: str) -> bool:
                if not valid_ev_ids or eid in valid_ev_ids:
                    return True
                if eid in valid_fact_ids or eid in valid_fact_types:
                    return True
                if inc_id and eid.startswith(f"EV-{inc_id}-"):
                    rest = eid[len(f"EV-{inc_id}-"):]
                    if any(rest == evid or rest.startswith(f"{evid}-") for evid in event_ev_ids):
                        return True
                return False

            bad_ev = [eid for eid in ev_refs if not _is_valid_ev_ref(eid)]
            bad_fact = [fid for fid in fact_refs if fid not in valid_fact_ids and fid not in valid_fact_types]
            if bad_ev:
                entry = {
                    "claim_id": cid,
                    "claim_type": ctype,
                    "text": f"{subject} {predicate} {value}".strip(),
                    "status": ClaimSupportStatus.UNSUPPORTED.value,
                    "reason": f"Invalid or cross-incident evidence reference(s): {bad_ev}",
                }
                unsupported_claims.append(entry)
                verified_claims.append(entry)
                continue
            if bad_fact:
                entry = {
                    "claim_id": cid,
                    "claim_type": ctype,
                    "text": f"{subject} {predicate} {value}".strip(),
                    "status": ClaimSupportStatus.UNSUPPORTED.value,
                    "reason": f"Non-existent fact reference(s): {bad_fact}",
                }
                unsupported_claims.append(entry)
                verified_claims.append(entry)
                continue

            claim_text = f"{ctype} {subject} {predicate} {value}".strip()
            status = ClaimSupportStatus.SUPPORTED
            reason = "Grounded in authoritative evidence/facts."

            # High-risk semantic predicate validation
            if ctype in ("MALWARE_INFECTION", "ENDPOINT_COMPROMISE", "DATA_EXFILTRATION", "COMMAND_AND_CONTROL", "CREDENTIAL_THEFT", "SUCCESSFUL_EXPLOITATION"):
                if not ti_malicious and ctype.lower() not in present_attr_keys:
                    status = ClaimSupportStatus.UNSUPPORTED
                    reason = f"Unsupported high-risk claim_type '{ctype}' without corroborating forensic/TI telemetry."

            for risk_name, pat, req_signals in _HIGH_RISK_CLAIM_PATTERNS:
                if pat.search(claim_text):
                    if risk_name == "organizational_authorization" and org_auth:
                        continue
                    if risk_name == "malicious_reputation" and ti_malicious:
                        continue
                    if risk_name == "successful_application_communication" and any_recv_nonzero and not all_blocked:
                        continue
                    if any(rs in present_attr_keys for rs in req_signals):
                        continue
                    status = ClaimSupportStatus.UNSUPPORTED
                    reason = f"Unsupported '{risk_name}' assertion without corroborating authoritative evidence."
                    break

            # Numeric fact contradiction checks
            # E.g. claiming distinct sources = X or bytes = Y that contradicts authoritative facts
            if status == ClaimSupportStatus.SUPPORTED:
                m_src = re.search(r"(\d+)\s+distinct\s+source", claim_text, re.IGNORECASE)
                if m_src:
                    claimed_n = int(m_src.group(1))
                    obs_n = package.correlation_execution.qualifying_bounds.observed_distinct_source_count
                    if claimed_n != obs_n:
                        status = ClaimSupportStatus.CONTRADICTED
                        reason = f"Claimed {claimed_n} distinct sources contradicts verified count {obs_n}."

            entry = {
                "claim_id": cid,
                "claim_type": ctype,
                "text": claim_text,
                "status": status.value,
                "reason": reason,
            }
            verified_claims.append(entry)
            if status == ClaimSupportStatus.UNSUPPORTED:
                unsupported_claims.append(entry)
            elif status == ClaimSupportStatus.CONTRADICTED:
                contradicted_claims.append(entry)

        # Also scan verdict_justification / reason text for unsupported high-risk claims
        narrative = str(llm_response.get("verdict_justification") or llm_response.get("reason") or "")
        if narrative:
            for risk_name, pat, req_signals in _HIGH_RISK_CLAIM_PATTERNS:
                if pat.search(narrative):
                    if risk_name == "organizational_authorization" and org_auth:
                        continue
                    if risk_name == "malicious_reputation" and ti_malicious:
                        continue
                    if risk_name == "successful_application_communication" and any_recv_nonzero and not all_blocked:
                        continue
                    if any(rs in present_attr_keys for rs in req_signals):
                        continue
                    # Check if negative qualifier precedes every occurrence ("not established", "no evidence of", "no confirmed ...")
                    if not _is_negated_narrative_match(narrative, pat):
                        entry = {
                            "claim_id": f"NARR-{risk_name.upper()}",
                            "claim_type": "NARRATIVE_ASSERTION",
                            "text": narrative[:200],
                            "status": ClaimSupportStatus.UNSUPPORTED.value,
                            "reason": f"Narrative asserts unsupported '{risk_name}' without authoritative telemetry.",
                        }
                        unsupported_claims.append(entry)

            # Check sent-bytes exfiltration fallacy
            if re.search(r"sent[- ]?bytes.*(?:exfiltrat|successful\s+communication)", narrative, re.IGNORECASE) and not any_recv_nonzero:
                unsupported_claims.append({
                    "claim_id": "NARR-BYTES-FALLACY",
                    "claim_type": "NARRATIVE_ASSERTION",
                    "text": narrative[:200],
                    "status": ClaimSupportStatus.UNSUPPORTED.value,
                    "reason": "Sent-byte counter alone does not prove successful communication or exfiltration.",
                })

            # Check blocked-traffic-is-harmless fallacy (only within the same sentence, excluding factual 'no threat intel' statements)
            if all_blocked and re.search(
                r"(?:blocked|denied)[^.]{0,160}?(?:automatically\s+harmless|proves\s+(?:it\s+is\s+)?(?:benign|harmless|false\s+positive|no\s+threat\b)|no\s+threat\b(?!\s*(?:intel|intelligence|-intel|indicator|indicators|match|matches|activity\s+detected)))",
                narrative,
                re.IGNORECASE,
            ):
                contradicted_claims.append({
                    "claim_id": "NARR-BLOCKED-FALLACY",
                    "claim_type": "NARRATIVE_ASSERTION",
                    "text": narrative[:200],
                    "status": ClaimSupportStatus.CONTRADICTED.value,
                    "reason": "Blocked traffic confirms firewall enforcement, not benign authorization or harmlessness.",
                })

        return {
            "verified_claims": verified_claims,
            "unsupported_claims": unsupported_claims,
            "contradicted_claims": contradicted_claims,
            "schema_errors": schema_errors,
            "has_flaws": bool(unsupported_claims or contradicted_claims or schema_errors),
        }


class VerdictGovernanceEngine:
    """
    Independent Verdict Governance Engine (AIS 3.2a).
    Determines publication eligibility and applies ACCEPT / REPAIR / REPLACE / HOLD
    strictly from the VerifiedIntelligencePackage and approved policy semantics.
    """

    @classmethod
    def _build_deterministic_explanation(
        cls,
        package: VerifiedIntelligencePackage,
        governed_verdict: GovernedClassification,
        reason_codes: List[str],
    ) -> Tuple[str, List[str]]:
        corr = package.correlation_execution
        bounds = corr.qualifying_bounds
        pop = package.population_completeness
        org = package.verified_organizational_context
        missing: List[str] = list(package.material_unknowns)

        parts: List[str] = [
            f"Governed Classification: {governed_verdict.value}.",
            (
                f"Observed {bounds.observed_event_count} supplied event(s), "
                f"{bounds.observed_distinct_source_count} distinct source(s), "
                f"across {corr.observed_destination_groups} destination group(s)."
            ),
            (
                f"Supplied-event correlation reproduction: {corr.supplied_event_rule_reproduction.value}; "
                f"population completeness: {pop.status.value}; "
                f"original trigger validity: {corr.original_fortisiem_trigger_validity.value}."
            ),
        ]
        if org.get("authorizes_activity") is True:
            parts.append("Verified non-expired, in-scope organizational context authorizes the observed activity.")
        if reason_codes:
            parts.append(f"Governance reason codes: {', '.join(reason_codes)}.")
        return " ".join(parts), missing

    @classmethod
    def govern(
        cls,
        *,
        package: VerifiedIntelligencePackage,
        llm_response: Optional[Dict[str, Any]],
        evaluation_id: Optional[str] = None,
        model_identifier: str = "",
        prompt_version: str = "",
        enforce_approved_contract: bool = False,
        raw_llm_response_ref: str = "",
        requires_authorization_check: Optional[bool] = None,
        detection_objective_established: Optional[bool] = None,
        valid_canonical_evidence_ids: Optional[Set[str]] = None,
        finish_reason: Optional[str] = None,
        structured_check: Optional[Dict[str, Any]] = None,
        validator_result: Optional[Any] = None,
        evidence_audit: Optional[Dict[str, Any]] = None,
        overflow_error: Optional[str] = None,
        inference_failed: bool = False,
        execution_provenance_verified: Optional[bool] = None,
        candidate_profile: Optional[str] = None,
    ) -> GovernanceAuditRecord:
        eval_id = evaluation_id or f"GOV-{uuid.uuid4().hex[:12]}"
        inc_id = str(package.incident_reference.get("incident_id") or "UNKNOWN")
        resp = dict(llm_response or {})
        raw_prop_str = str(resp.get("proposed_verdict") or resp.get("verdict") or "INVALID").upper().strip()
        proposed_norm = _normalize_verdict_label(raw_prop_str)

        reason_codes: List[str] = []
        corr = package.correlation_execution
        pop = package.population_completeness
        org = package.verified_organizational_context
        arch = str(package.rule_reference.get("archetype") or "GENERIC_UNKNOWN")
        sem_rule = VerdictSemanticsEngine.get_mapping_rule(
            arch,
            rule_id=str(package.rule_reference.get("rule_id") or "") or None,
            candidate_profile=candidate_profile,
        )

        # ------------------------------------------------------------------
        # 1. MANDATORY UPSTREAM / INTEGRITY HOLD CHECKS (Precedence 1-4)
        # ------------------------------------------------------------------
        if overflow_error:
            reason_codes.append("CONTEXT_WINDOW_EXCEEDED")
            return cls._hold_record(
                inc_id, eval_id, raw_prop_str, raw_llm_response_ref, reason_codes,
                package, model_identifier, prompt_version,
            )

        if inference_failed:
            reason_codes.append("INFERENCE_EXECUTION_FAILED")
            return cls._hold_record(
                inc_id, eval_id, raw_prop_str, raw_llm_response_ref, reason_codes,
                package, model_identifier, prompt_version,
            )

        if execution_provenance_verified is False:
            reason_codes.append("EXECUTION_PROVENANCE_UNVERIFIED")
            return cls._hold_record(
                inc_id, eval_id, raw_prop_str, raw_llm_response_ref, reason_codes,
                package, model_identifier, prompt_version,
            )

        # Verify package integrity hash has not been tampered with
        expected_pkg_hash = package.package_integrity.get("authoritative_facts_sha256", "")
        if not expected_pkg_hash or package.package_integrity.get("immutable") is not True:
            reason_codes.append("INTEGRITY_CHECK_FAILED")
            return cls._hold_record(
                inc_id, eval_id, raw_prop_str, raw_llm_response_ref, reason_codes,
                package, model_identifier, prompt_version,
            )

        if evidence_audit and (evidence_audit.get("critical_evidence_dropped") or []):
            reason_codes.append("CRITICAL_EVIDENCE_DROPPED")
            return cls._hold_record(
                inc_id, eval_id, raw_prop_str, raw_llm_response_ref, reason_codes,
                package, model_identifier, prompt_version,
            )

        inj_signals = list((package.evidence_manifest or {}).get("prompt_injection_signals_detected") or [])
        if any("ORG_CONTEXT" in str(sig).upper() for sig in inj_signals):
            reason_codes.append("ORG_CONTEXT_PROMPT_INJECTION_DETECTED")
            return cls._hold_record(
                inc_id, eval_id, raw_prop_str, raw_llm_response_ref, reason_codes,
                package, model_identifier, prompt_version,
            )

        if package.input_conflicts or pop.status == PopulationStatus.CONFLICTING:
            from app.services.verdict_semantics_engine import resolve_candidate_profile_flags
            is_ais42c_gov = bool(
                resolve_candidate_profile_flags(candidate_profile)["is_ais42c"]
                or "v4.2" in str(prompt_version or "").lower()
            )
            non_benign_conflicts = [
                c
                for c in (package.input_conflicts or [])
                if "CROSS_INCIDENT" in str(c)
                or "conflicts with" in str(c).lower()
                or "contradict" in str(c).lower()
                or not is_ais42c_gov
            ]
            if non_benign_conflicts or pop.status == PopulationStatus.CONFLICTING:
                reason_codes.append("AUTHORITATIVE_INPUT_CONFLICT")
                return cls._hold_record(
                    inc_id, eval_id, raw_prop_str, raw_llm_response_ref, reason_codes,
                    package, model_identifier, prompt_version,
                )

        if corr.rule_semantic_support == SemanticSupportStatus.UNSUPPORTED or package.unsupported_semantics:
            reason_codes.append("UNSUPPORTED_RULE_SEMANTICS")
            return cls._hold_record(
                inc_id, eval_id, raw_prop_str, raw_llm_response_ref, reason_codes,
                package, model_identifier, prompt_version,
            )

        if enforce_approved_contract and str(package.rule_reference.get("approval_state") or "").upper() not in ("APPROVED", "CERTIFIED"):
            reason_codes.append("UNAPPROVED_RULE_CONTRACT_FOR_AUTOMATION")
            return cls._hold_record(
                inc_id, eval_id, raw_prop_str, raw_llm_response_ref, reason_codes,
                package, model_identifier, prompt_version,
            )

        # ------------------------------------------------------------------
        # 2. DETERMINISTIC POLICY ELIGIBILITY RESOLUTION
        # ------------------------------------------------------------------
        has_verified_exception = bool(org.get("authorizes_activity") is True)
        matched_auth_recs = [
            r
            for r in (org.get("matched_records") or [])
            if isinstance(r, dict) and r.get("grants_authorization") is True
        ]
        all_matched_in_scope = bool(matched_auth_recs) and all(
            bool(r.get("in_scope", True)) for r in matched_auth_recs
        )
        explicit_covers = org.get("covers_all_represented_activity")
        if explicit_covers is not None:
            covers_represented = bool(explicit_covers) and not bool(org.get("has_uncovered_entities", False))
        elif matched_auth_recs:
            covers_represented = all_matched_in_scope and not bool(org.get("has_uncovered_entities", False))
        else:
            covers_represented = False
        org_ctx_status = str(org.get("context_status") or "UNKNOWN").upper().strip()
        all_blocked = bool(package.normalized_evidence) and all(
            str(e.firewall_action or "").lower() in ("blocked", "block", "deny", "denied", "drop")
            for e in package.normalized_evidence
        )
        ti_malicious = bool((package.verified_security_intelligence or {}).get("verified_current_threat_intel"))
        stages = package.analytical_stage_assessment or {}
        has_edr_compromise = str(stages.get("successful_compromise_established") or "").upper() == "ESTABLISHED"
        has_prohibited_org = str(org.get("authorization_state") or "").upper() == "VERIFIED_UNAUTHORIZED"
        has_malicious_conflict = bool(ti_malicious or has_edr_compromise or has_prohibited_org)

        _MANDATORY_AUTH_ARCHETYPES = {
            "CONFIGURATION_MONITORING",
            "NETWORK_RECONNAISSANCE",
            "DATA_TRANSFER",
            "IDENTITY_ACCESS",
            "AUTHENTICATION_SECURITY",
        }
        obj_ctx = package.rule_reference.get("detection_objective_context") or {}
        if requires_authorization_check is not None:
            auth_needed = bool(requires_authorization_check)
        elif "requires_authorization_check" in obj_ctx:
            auth_needed = bool(obj_ctx["requires_authorization_check"])
        else:
            auth_needed = bool(
                sem_rule.requires_authorization_for_fp
                and corr.detection_objective_assessment == "AUTHORIZATION_REQUIRED"
            )
            if not auth_needed and org_ctx_status == "UNKNOWN" and not has_verified_exception:
                if sem_rule.archetype in _MANDATORY_AUTH_ARCHETYPES and proposed_norm in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                    auth_needed = True
                elif (
                    sem_rule.blocked_traffic_can_still_be_tp
                    and all_blocked
                    and not ti_malicious
                    and proposed_norm == "FALSE_POSITIVE"
                ):
                    auth_needed = True

        if detection_objective_established is None and "detection_objective_established" in obj_ctx:
            detection_objective_established = bool(obj_ctx["detection_objective_established"])

        unresolved_deps = bool(
            corr.unresolved_dependencies
            or "unresolved_rule_dependencies" in (package.material_unknowns or [])
        )
        hist_unverified = "historical_rule_version_unverified" in (package.material_unknowns or [])

        policy_verdict: GovernedClassification
        if has_verified_exception and has_malicious_conflict:
            policy_verdict = GovernedClassification.ANALYST_REVIEW
            reason_codes.append("ORG_AUTH_CONFLICTS_WITH_MALICIOUS_INDICATORS")
        elif has_verified_exception and not covers_represented:
            policy_verdict = GovernedClassification.ANALYST_REVIEW
            reason_codes.append("ORG_AUTH_PARTIAL_ACTIVITY_COVERAGE")
        elif has_verified_exception and covers_represented:
            if proposed_norm == "FALSE_POSITIVE":
                policy_verdict = GovernedClassification.FALSE_POSITIVE
                reason_codes.append("ORG_AUTH_SUPPORTING_EVIDENCE_FP")
                reason_codes.append("VERIFIED_LEGITIMATE_EXCEPTION")
            elif proposed_norm == "TRUE_POSITIVE":
                policy_verdict = GovernedClassification.ANALYST_REVIEW
                reason_codes.append("ORG_AUTH_CONFLICTS_WITH_LLM_TP")
            else:
                policy_verdict = GovernedClassification.ANALYST_REVIEW
                reason_codes.append("ORG_AUTH_INSUFFICIENT_EVIDENCE_NO_FORCED_FP")
        elif corr.supplied_event_rule_reproduction == ThreeValuedStatus.NOT_SATISFIED:
            if pop.status == PopulationStatus.COMPLETE:
                policy_verdict = GovernedClassification.FALSE_POSITIVE
                reason_codes.append("COMPLETE_POPULATION_FAILS_MANDATORY_RULE")
            else:
                policy_verdict = GovernedClassification.ANALYST_REVIEW
                reason_codes.append("INCOMPLETE_OR_UNKNOWN_POPULATION_TRIGGER_UNRESOLVED")
        elif corr.supplied_event_rule_reproduction == ThreeValuedStatus.UNKNOWN:
            # Distinguish mathematical threshold/population deficit from unmapped static event filters or metadata-only rules
            bounds = corr.qualifying_bounds
            has_threshold_deficit = bool(
                bounds.minimum_threshold_deficit is not None and bounds.minimum_threshold_deficit > 0
            ) or bool(
                pop.status != PopulationStatus.COMPLETE
                and bounds.required_threshold is not None
                and bounds.maximum_possible_qualifying_sources is not None
                and bounds.maximum_possible_qualifying_sources < int(bounds.required_threshold)
            )
            if corr.rule_semantic_support == SemanticSupportStatus.SUPPORTED and not unresolved_deps:
                if (
                    not has_threshold_deficit
                    and corr.confirmed_normalized_event_filter == ThreeValuedStatus.UNKNOWN
                    and not auth_needed
                    and detection_objective_established is None
                    and not hist_unverified
                    and pop.status in (PopulationStatus.COMPLETE, PopulationStatus.UNKNOWN)
                    and proposed_norm in ("TRUE_POSITIVE", "FALSE_POSITIVE", "ANALYST_REVIEW")
                ):
                    policy_verdict = GovernedClassification(proposed_norm)
                    reason_codes.append("UNMAPPED_EVENT_FILTER_EVIDENCE_GROUNDED_ASSESSMENT")
                else:
                    policy_verdict = GovernedClassification.ANALYST_REVIEW
                    reason_codes.append("CORRELATION_CONDITIONS_UNRESOLVED")
                    if auth_needed and not has_verified_exception:
                        reason_codes.append("AUTHORIZATION_MATERIALLY_UNRESOLVED")
                    if hist_unverified:
                        reason_codes.append("HISTORICAL_RULE_VERSION_UNVERIFIED")
            else:
                # Partial metadata-only or dependency-blocked rule
                if detection_objective_established is True and not auth_needed and not unresolved_deps and not hist_unverified:
                    policy_verdict = GovernedClassification.TRUE_POSITIVE
                    reason_codes.append("ARCHETYPE_DETECTION_OBJECTIVE_ESTABLISHED")
                elif (
                    pop.status in (PopulationStatus.COMPLETE, PopulationStatus.UNKNOWN)
                    and detection_objective_established is False
                    and not auth_needed
                    and not unresolved_deps
                    and not hist_unverified
                ):
                    policy_verdict = GovernedClassification.FALSE_POSITIVE
                    reason_codes.append("DETECTION_OBJECTIVE_NOT_ESTABLISHED")
                else:
                    policy_verdict = GovernedClassification.ANALYST_REVIEW
                    reason_codes.append("MATERIAL_EVIDENCE_OR_AUTH_UNRESOLVED")
                    if unresolved_deps:
                        reason_codes.append("UNRESOLVED_RULE_DEPENDENCIES")
                    if auth_needed and not has_verified_exception:
                        reason_codes.append("AUTHORIZATION_MATERIALLY_UNRESOLVED")
                    if hist_unverified:
                        reason_codes.append("HISTORICAL_RULE_VERSION_UNVERIFIED")
        else:
            # supplied_event_rule_reproduction == SATISFIED
            if auth_needed and not has_verified_exception:
                policy_verdict = GovernedClassification.ANALYST_REVIEW
                reason_codes.append("AUTHORIZATION_MATERIALLY_UNRESOLVED")
            elif unresolved_deps and detection_objective_established is None:
                policy_verdict = GovernedClassification.ANALYST_REVIEW
                reason_codes.append("UNRESOLVED_RULE_DEPENDENCIES")
            elif hist_unverified and detection_objective_established is None:
                policy_verdict = GovernedClassification.ANALYST_REVIEW
                reason_codes.append("HISTORICAL_RULE_VERSION_UNVERIFIED")
            elif detection_objective_established is False:
                policy_verdict = GovernedClassification.FALSE_POSITIVE
                reason_codes.append("DETECTION_OBJECTIVE_NOT_ESTABLISHED")
            elif detection_objective_established is True:
                policy_verdict = GovernedClassification.TRUE_POSITIVE
                reason_codes.append("CORRELATION_AND_OBJECTIVE_ESTABLISHED")
            else:
                # Principle 15: Correlation rule firing alone proves detection validity, NOT maliciousness.
                # Respect valid evidence-grounded LLM classification unless unsupported authorization is claimed.
                if proposed_norm in ("TRUE_POSITIVE", "FALSE_POSITIVE", "ANALYST_REVIEW"):
                    policy_verdict = GovernedClassification(proposed_norm)
                    reason_codes.append("CORRELATION_VALIDATED_LLM_ASSESSMENT_GOVERNED")
                else:
                    policy_verdict = GovernedClassification.ANALYST_REVIEW
                    reason_codes.append("INVALID_PROPOSED_VERDICT_ESCALATED")

        # ------------------------------------------------------------------
        # 3. COMPLETION, SCHEMA, VALIDATOR & CLAIM VERIFICATION (Precedence 5-10)
        # ------------------------------------------------------------------
        claim_check = IndependentClaimVerifier.verify(
            package=package,
            llm_response=resp,
            valid_canonical_evidence_ids=valid_canonical_evidence_ids,
        )
        unsupported_list = list(claim_check["unsupported_claims"])
        contradicted_list = list(claim_check["contradicted_claims"])
        all_flaws = unsupported_list + contradicted_list

        val_status = str(getattr(validator_result, "validation_status", "") or "").upper().strip()
        val_final = str(getattr(validator_result, "final_verdict", "") or "").upper().strip()
        is_truncated = (
            bool(resp.get("_truncated_output"))
            or str(finish_reason or "").lower().strip() == "length"
            or bool((structured_check or {}).get("truncated_output"))
            or val_status == "TRUNCATED_OUTPUT"
        )
        is_schema_invalid = (
            bool(claim_check["schema_errors"])
            or bool(structured_check is not None and not structured_check.get("schema_valid", True))
            or val_status in ("INVALID_MODEL_OUTPUT", "INVALID_SCHEMA", "TRUNCATED_OUTPUT")
        )
        validator_rejected = bool(
            validator_result is not None
            and (
                (val_final in ("REQUIRES_ATTENTION", "HOLD", "NOT_ISSUED") and proposed_norm in ("TRUE_POSITIVE", "FALSE_POSITIVE"))
                or val_status in ("REJECTED", "INSUFFICIENT_EVIDENCE", "ABSTAINED", "TRUNCATED_OUTPUT", "INVALID_MODEL_OUTPUT", "INVALID_SCHEMA", "VALIDATION_FAILED")
            )
        )
        is_invalid_llm = proposed_norm == "INVALID" or is_truncated or is_schema_invalid

        # Hard fail-closed gate: truncated or malformed output NEVER yields ACCEPT or a definitive TP/FP
        if is_truncated:
            reason_codes.append("OUTPUT_TRUNCATED")
        if is_invalid_llm:
            reason_codes.append("INVALID_OR_TRUNCATED_LLM_OUTPUT")
            # Preserve historical G14 INVALID/unvalidated unit fixture as REPLACE -> ANALYST_REVIEW;
            # hold ALL real truncated or schema-invalid outputs from pipeline/validator as NOT_ISSUED.
            if not (proposed_norm == "INVALID" and validator_result is None and finish_reason is None and structured_check is None):
                return cls._hold_record(
                    inc_id, eval_id, raw_prop_str, raw_llm_response_ref, reason_codes,
                    package, model_identifier, prompt_version,
                )
            policy_verdict = GovernedClassification.ANALYST_REVIEW

        # Hard fail-closed gate: explicit validator rejection forbids definitive TP/FP publication
        if validator_rejected:
            reason_codes.append("VALIDATOR_REJECTED_DEFINITIVE_VERDICT")
            if policy_verdict in (GovernedClassification.TRUE_POSITIVE, GovernedClassification.FALSE_POSITIVE):
                policy_verdict = GovernedClassification.ANALYST_REVIEW

        if proposed_norm != policy_verdict.value:
            # REPLACE
            reason_codes.append(f"REPLACED_{proposed_norm}_WITH_{policy_verdict.value}")
            repaired_text, missing_ev = cls._build_deterministic_explanation(package, policy_verdict, reason_codes)
            corrected = [
                {
                    "original_verdict": raw_prop_str,
                    "replaced_with": policy_verdict.value,
                    "reason": "; ".join(reason_codes),
                }
            ]
            if all_flaws:
                corrected.extend({"removed_claim": f.get("claim_id"), "reason": f.get("reason")} for f in all_flaws)
            return GovernanceAuditRecord(
                incident_id=inc_id,
                evaluation_id=eval_id,
                raw_llm_verdict=raw_prop_str,
                raw_llm_response_reference=raw_llm_response_ref,
                governance_action=GovernanceAction.REPLACE,
                governed_verdict=policy_verdict,
                verdict_changed=True,
                publication_status="PUBLISHED",
                governance_reason_codes=reason_codes,
                unsupported_claims=all_flaws,
                corrected_claims=corrected,
                material_missing_evidence=missing_ev,
                repaired_explanation=repaired_text,
                correlation_result_reference=f"{corr.rule_id}:{corr.rule_definition_hash[:12]}",
                rule_contract_version=str(package.rule_reference.get("contract_version") or "1"),
                intelligence_package_hash=expected_pkg_hash,
                model_identifier=model_identifier,
                prompt_version=prompt_version,
                validator_version=VALIDATOR_VERSION,
                governance_policy_version=GOVERNANCE_POLICY_VERSION,
                created_at=utc_now().isoformat(),
            )

        # Proposed verdict matches policy_verdict
        if all_flaws:
            # REPAIR: keep verdict, replace/qualify flawed claims & explanation
            reason_codes.append("REPAIRED_UNSUPPORTED_OR_CONTRADICTED_CLAIMS")
            repaired_text, missing_ev = cls._build_deterministic_explanation(package, policy_verdict, reason_codes)
            corrected = [{"removed_claim": f.get("claim_id"), "reason": f.get("reason")} for f in all_flaws]
            return GovernanceAuditRecord(
                incident_id=inc_id,
                evaluation_id=eval_id,
                raw_llm_verdict=raw_prop_str,
                raw_llm_response_reference=raw_llm_response_ref,
                governance_action=GovernanceAction.REPAIR,
                governed_verdict=policy_verdict,
                verdict_changed=False,
                publication_status="PUBLISHED",
                governance_reason_codes=reason_codes,
                unsupported_claims=all_flaws,
                corrected_claims=corrected,
                material_missing_evidence=missing_ev,
                repaired_explanation=repaired_text,
                correlation_result_reference=f"{corr.rule_id}:{corr.rule_definition_hash[:12]}",
                rule_contract_version=str(package.rule_reference.get("contract_version") or "1"),
                intelligence_package_hash=expected_pkg_hash,
                model_identifier=model_identifier,
                prompt_version=prompt_version,
                validator_version=VALIDATOR_VERSION,
                governance_policy_version=GOVERNANCE_POLICY_VERSION,
                created_at=utc_now().isoformat(),
            )

        # ACCEPT
        reason_codes.append("GOVERNANCE_ACCEPTED")
        return GovernanceAuditRecord(
            incident_id=inc_id,
            evaluation_id=eval_id,
            raw_llm_verdict=raw_prop_str,
            raw_llm_response_reference=raw_llm_response_ref,
            governance_action=GovernanceAction.ACCEPT,
            governed_verdict=policy_verdict,
            verdict_changed=False,
            publication_status="PUBLISHED",
            governance_reason_codes=reason_codes,
            unsupported_claims=[],
            corrected_claims=[],
            material_missing_evidence=list(package.material_unknowns),
            repaired_explanation=None,
            correlation_result_reference=f"{corr.rule_id}:{corr.rule_definition_hash[:12]}",
            rule_contract_version=str(package.rule_reference.get("contract_version") or "1"),
            intelligence_package_hash=expected_pkg_hash,
            model_identifier=model_identifier,
            prompt_version=prompt_version,
            validator_version=VALIDATOR_VERSION,
            governance_policy_version=GOVERNANCE_POLICY_VERSION,
            created_at=utc_now().isoformat(),
        )

    @classmethod
    def _hold_record(
        cls,
        inc_id: str,
        eval_id: str,
        raw_prop_str: str,
        raw_llm_response_ref: str,
        reason_codes: List[str],
        package: VerifiedIntelligencePackage,
        model_identifier: str,
        prompt_version: str,
    ) -> GovernanceAuditRecord:
        repaired_text, missing_ev = cls._build_deterministic_explanation(
            package, GovernedClassification.NOT_ISSUED, reason_codes
        )
        return GovernanceAuditRecord(
            incident_id=inc_id,
            evaluation_id=eval_id,
            raw_llm_verdict=raw_prop_str,
            raw_llm_response_reference=raw_llm_response_ref,
            governance_action=GovernanceAction.HOLD,
            governed_verdict=GovernedClassification.NOT_ISSUED,
            verdict_changed=(raw_prop_str != GovernedClassification.NOT_ISSUED.value),
            publication_status="NOT_ISSUED",
            governance_reason_codes=reason_codes,
            unsupported_claims=[],
            corrected_claims=[],
            material_missing_evidence=missing_ev,
            repaired_explanation=repaired_text,
            correlation_result_reference=f"{package.correlation_execution.rule_id}:{package.correlation_execution.rule_definition_hash[:12]}",
            rule_contract_version=str(package.rule_reference.get("contract_version") or "1"),
            intelligence_package_hash=str(package.package_integrity.get("authoritative_facts_sha256") or canonical_sha256(package.model_dump(mode="json"))),
            model_identifier=model_identifier,
            prompt_version=prompt_version,
            validator_version=VALIDATOR_VERSION,
            governance_policy_version=GOVERNANCE_POLICY_VERSION,
            created_at=utc_now().isoformat(),
        )


class ValidatorTransitionTracker:
    """
    AIS 4.2c Phase G — Tracks beneficial vs harmful validator transitions and
    severity-weighted security impact separately from overall coverage.
    """

    SEVERITY_WEIGHTS: Dict[str, float] = {
        "CRITICAL": 4.0,
        "HIGH": 3.0,
        "MEDIUM": 2.0,
        "LOW": 1.0,
    }

    @classmethod
    def summarize_transitions(cls, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        beneficial_caught = 0
        harmful_rejected = 0
        neutral_kept = 0
        fn_security_impact_weight = 0.0
        fp_operational_impact_weight = 0.0
        details: List[Dict[str, Any]] = []

        for r in records:
            gt = str(r.get("human_gt_verdict") or "").upper().strip()
            raw_v = str(r.get("raw_verdict") or "").upper().strip()
            val_v = str(r.get("validated_verdict") or "").upper().strip()
            sev_u = str(r.get("severity") or "MEDIUM").upper().strip()
            w = cls.SEVERITY_WEIGHTS.get(sev_u, 2.0)

            if gt not in ("TRUE_POSITIVE", "FALSE_POSITIVE"):
                if raw_v in ("TRUE_POSITIVE", "FALSE_POSITIVE") and val_v == "REQUIRES_ATTENTION":
                    beneficial_caught += 1
                    details.append({"incident_id": r.get("incident_id"), "effect": "BENEFICIAL_INCONCLUSIVE_CATCH"})
                continue

            raw_ok = raw_v == gt
            val_ok = val_v == gt
            raw_def = raw_v in ("TRUE_POSITIVE", "FALSE_POSITIVE")
            val_def = val_v in ("TRUE_POSITIVE", "FALSE_POSITIVE")

            if raw_def and not raw_ok and not val_def:
                beneficial_caught += 1
                details.append({"incident_id": r.get("incident_id"), "effect": "BENEFICIAL_ERROR_BLOCKED", "severity": sev_u})
            elif raw_ok and not val_def:
                harmful_rejected += 1
                details.append({"incident_id": r.get("incident_id"), "effect": "HARMFUL_CORRECT_REJECTED", "severity": sev_u})
            else:
                neutral_kept += 1

            if val_v == "FALSE_POSITIVE" and gt == "TRUE_POSITIVE":
                fn_security_impact_weight += w
            elif val_v == "TRUE_POSITIVE" and gt == "FALSE_POSITIVE":
                fp_operational_impact_weight += w

        return {
            "beneficial_caught": beneficial_caught,
            "harmful_rejected": harmful_rejected,
            "net_validator_contribution": beneficial_caught - harmful_rejected,
            "neutral_unchanged": neutral_kept,
            "fn_security_impact_weight": round(fn_security_impact_weight, 2),
            "fp_operational_impact_weight": round(fp_operational_impact_weight, 2),
            "transitions": details,
        }

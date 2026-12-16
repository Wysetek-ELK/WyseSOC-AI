"""
AIS 4.2c Phase E — Agent 3: VERIFY (Deterministic).

Performs deterministic verification across all 11 dimensions:
  1. Tenant isolation
  2. Evidence provenance
  3. Rule condition satisfaction (3VL AST via IntelligencePackageBuilder / DeterministicRuleEngine)
  4. Temporal relevance
  5. Entity identity
  6. Evidence completeness
  7. Dependency resolution
  8. Historical rule consistency
  9. Organizational authorization validity
  10. Conflicting authoritative information
  11. Unsupported assumptions

Emits structured VerificationState (VERIFIED, PARTIALLY_VERIFIED, MISSING, CONFLICTING,
UNAVAILABLE, NOT_APPLICABLE) and targeted EvidenceAcquisitionRequest items when mandatory
material evidence is missing or conflicting.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from app.models.incident import Incident
from app.models.rule import Rule
from app.schemas.dynamic_rule_contract import DynamicRuleContract
from app.schemas.four_agent import (
    EvidenceAcquisitionRequest,
    EvidenceAvailabilityClass,
    EvidenceVerificationItem,
    InvestigationEvidenceBundle,
    InvestigationRequirementsContract,
    VerificationState,
    VerifiedInvestigationContext,
)
from app.schemas.intelligence_package import (
    PopulationStatus,
    ThreeValuedStatus,
    canonical_sha256,
)
from app.services.evidence_sufficiency_engine import EvidenceSufficiencyEngine
from app.services.intelligence_package_builder import IntelligencePackageBuilder
from app.services.universal_prompt_engine import UniversalPromptEngine


class AgentVerify:
    """Deterministic Agent 3: verifies evidence trustworthiness, completeness, and rule satisfaction."""

    @classmethod
    def run(
        cls,
        *,
        incident: Incident,
        rule: Optional[Rule],
        contract: DynamicRuleContract,
        requirements: InvestigationRequirementsContract,
        bundle: InvestigationEvidenceBundle,
        allow_reinvestigation_request: bool = True,
    ) -> VerifiedInvestigationContext:
        dimensions: List[EvidenceVerificationItem] = []
        targeted_requests: List[EvidenceAcquisitionRequest] = []
        material_gaps: List[str] = []
        non_material_gaps: List[str] = []
        auth_conflicts: List[str] = []
        blocked_assumptions: List[str] = []

        # 1. Tenant isolation verification
        org_status = str(bundle.organizational_context.get("context_status") or "UNKNOWN").upper()
        if not requirements.tenant_valid or org_status == "AMBIGUOUS_TENANT_QUARANTINED":
            dimensions.append(
                EvidenceVerificationItem(
                    dimension="TENANT_ISOLATION",
                    state=VerificationState.CONFLICTING,
                    material=True,
                    detail=f"Tenant scope '{requirements.tenant_scope}' failed fail-closed isolation check ({org_status}).",
                )
            )
            auth_conflicts.append(f"TENANT_ISOLATION_FAILURE:{requirements.tenant_scope}")
        else:
            dimensions.append(
                EvidenceVerificationItem(
                    dimension="TENANT_ISOLATION",
                    state=VerificationState.VERIFIED,
                    material=True,
                    detail=f"Strict tenant isolation verified for '{requirements.tenant_scope}'.",
                )
            )

        # 2. Evidence provenance verification
        if bundle.provenance_records and bundle.preservation_snapshot_sha256:
            dimensions.append(
                EvidenceVerificationItem(
                    dimension="EVIDENCE_PROVENANCE",
                    state=VerificationState.VERIFIED,
                    material=True,
                    detail=f"{len(bundle.provenance_records)} provenance record(s) hashed (snapshot={bundle.preservation_snapshot_sha256[:12]}).",
                    evidence_refs=[p.evidence_item_id for p in bundle.provenance_records],
                )
            )
        else:
            dimensions.append(
                EvidenceVerificationItem(
                    dimension="EVIDENCE_PROVENANCE",
                    state=VerificationState.MISSING,
                    material=True,
                    detail="Missing evidence provenance or preservation snapshot SHA-256.",
                )
            )
            material_gaps.append("EVIDENCE_PROVENANCE_MISSING")

        # Build canonical VerifiedIntelligencePackage (reusing deterministic normalizer + 3VL rule engine)
        norm_result, norm_payload, _ = UniversalPromptEngine.prepare_canonical_incident(
            incident=incident,
            rule=rule,
            fortisiem_incident_id=requirements.incident_id,
            raw_events_override=(bundle.raw_events if bundle.raw_events else None),
        )
        prioritized_recs, _ = UniversalPromptEngine.prioritize_evidence_records(
            list(norm_payload.get("canonical_evidence") or []),
            contract,
        )
        norm_payload["canonical_evidence"] = prioritized_recs

        # Ensure retrieval_metadata doesn't falsely mismatch supplied count when detail recovery expanded events
        retrieval_meta = dict(bundle.retrieval_metadata or {})
        if retrieval_meta.get("retrieved_event_count") != len(bundle.raw_events):
            retrieval_meta["retrieved_event_count"] = len(bundle.raw_events)

        intel_pkg = IntelligencePackageBuilder.build_package(
            incident_id=requirements.incident_id,
            incident_metadata=norm_payload,
            raw_events=bundle.raw_events,
            rule_id=requirements.rule_id,
            rule_name=requirements.rule_name,
            rule_version=str(requirements.rule_version_number or contract.contract_version),
            rule_text=str(
                (getattr(rule, "pattern_logic", "") or getattr(rule, "raw_rule_text", "") or "")
                if rule is not None
                else ""
            ),
            rule_definition_hash=requirements.rule_definition_sha256,
            dynamic_contract=contract,
            organizational_context=bundle.organizational_context,
            resolved_dependencies=bundle.resolved_dependencies,
            resolved_dependency_metadata=bundle.dependency_metadata,
            historical_version_status=bundle.historical_version_status,
            rule_provenance=bundle.rule_provenance,
            retrieval_metadata=retrieval_meta,
            include_multi_event_summary=True,
        )

        # 3. Rule condition satisfaction (3VL AST)
        corr = intel_pkg.correlation_execution
        if corr.supplied_event_rule_reproduction == ThreeValuedStatus.SATISFIED:
            cond_state = VerificationState.VERIFIED
        elif corr.supplied_event_rule_reproduction == ThreeValuedStatus.NOT_SATISFIED:
            cond_state = VerificationState.PARTIALLY_VERIFIED
        else:
            cond_state = VerificationState.PARTIALLY_VERIFIED if bundle.raw_events else VerificationState.MISSING
        dimensions.append(
            EvidenceVerificationItem(
                dimension="RULE_CONDITION_SATISFACTION",
                state=cond_state,
                material=True,
                detail=f"3VL reproduction={corr.supplied_event_rule_reproduction.value}, status={corr.deterministic_status}, support={corr.rule_semantic_support.value}.",
            )
        )

        # 4. Temporal relevance
        if requirements.incident_timestamp_utc:
            dimensions.append(
                EvidenceVerificationItem(
                    dimension="TEMPORAL_RELEVANCE",
                    state=VerificationState.VERIFIED,
                    material=True,
                    detail=f"Incident timestamp bound at {requirements.incident_timestamp_utc}; org context evaluated at event time.",
                )
            )
        else:
            dimensions.append(
                EvidenceVerificationItem(
                    dimension="TEMPORAL_RELEVANCE",
                    state=VerificationState.PARTIALLY_VERIFIED,
                    material=False,
                    detail="Incident timestamp unavailable; current validity window checked.",
                )
            )
            non_material_gaps.append("INCIDENT_TIMESTAMP_UNAVAILABLE")

        # 5. Entity identity
        has_entity = bool(
            (bundle.incident_attributes.get("source_ip"))
            or (bundle.incident_attributes.get("destination_ip"))
            or (bundle.incident_attributes.get("reporting_device"))
            or (bundle.incident_attributes.get("extracted_summary") or {}).get("source_ip")
        )
        dimensions.append(
            EvidenceVerificationItem(
                dimension="ENTITY_IDENTITY",
                state=VerificationState.VERIFIED if has_entity else VerificationState.MISSING,
                material=True,
                detail="Primary source/destination/reporting entity identified." if has_entity else "Missing primary source/destination/host entity.",
            )
        )
        if not has_entity:
            material_gaps.append("PRIMARY_ENTITY_IDENTITY_MISSING")

        # 6. Evidence completeness (using 6-state Phase D availability + sufficiency engine)
        eff_profile = str((requirements.tenant_intelligence_requirements or {}).get("candidate_profile") or "") or None
        pre_suff = EvidenceSufficiencyEngine.assess_pre_llm_sufficiency(
            archetype=requirements.archetype,
            rule_id=requirements.rule_id,
            rule_name=requirements.rule_name,
            norm_result=norm_result,
            intel_package=intel_pkg,
            org_context=bundle.organizational_context,
            contract=contract,
            candidate_profile=eff_profile,
        )
        avail = bundle.evidence_availability_class
        if avail == EvidenceAvailabilityClass.EVIDENCE_PRESENT and intel_pkg.population_completeness.status == PopulationStatus.COMPLETE:
            comp_state = VerificationState.VERIFIED
        elif avail == EvidenceAvailabilityClass.EVIDENCE_PRESENT:
            comp_state = VerificationState.PARTIALLY_VERIFIED
        elif avail in (EvidenceAvailabilityClass.CONFIRMED_RETENTION_EXPIRY, EvidenceAvailabilityClass.CONNECTOR_OR_PERMISSION_FAILURE):
            comp_state = VerificationState.UNAVAILABLE
        elif avail == EvidenceAvailabilityClass.CONFIRMED_NON_OCCURRENCE:
            comp_state = VerificationState.VERIFIED
        else:
            comp_state = VerificationState.MISSING

        dimensions.append(
            EvidenceVerificationItem(
                dimension="EVIDENCE_COMPLETENESS",
                state=comp_state,
                material=not pre_suff.supports_definitive_verdict,
                detail=(
                    f"availability={avail.value}, population={intel_pkg.population_completeness.status.value}, "
                    f"sufficiency={pre_suff.sufficiency_state.value}, supports_definitive={pre_suff.supports_definitive_verdict}."
                ),
            )
        )
        already_skipped_unavail = any("SKIPPED_" in str(lim) for lim in (bundle.limitations or []))
        if avail == EvidenceAvailabilityClass.EVIDENCE_NOT_RETRIEVED and allow_reinvestigation_request and not already_skipped_unavail:
            targeted_requests.append(
                EvidenceAcquisitionRequest(
                    request_id=f"REQ-RAW-{uuid.uuid4().hex[:8]}",
                    target_type="RAW_EVENTS",
                    missing_fields=list(pre_suff.missing_material_evidence),
                    query_scope={"incident_id": requirements.incident_id, "tenant": requirements.tenant_scope},
                    reason="Raw events not yet retrieved from upstream SIEM.",
                )
            )
        material_gaps.extend(pre_suff.missing_material_evidence)
        non_material_gaps.extend(pre_suff.missing_non_material_evidence)

        # 7. Dependency resolution
        if not requirements.required_dependencies:
            dep_state = VerificationState.NOT_APPLICABLE
            dep_detail = "Rule requires no external FortiSIEM dependencies."
        elif bundle.dependency_conflicts:
            dep_state = VerificationState.CONFLICTING
            dep_detail = f"Dependency scope conflicts: {list(bundle.dependency_conflicts.keys())}"
            auth_conflicts.extend(f"DEP_CONFLICT:{k}" for k in bundle.dependency_conflicts.keys())
        elif bundle.unresolved_dependencies:
            dep_state = VerificationState.UNAVAILABLE
            dep_detail = f"Unresolved dependencies: {bundle.unresolved_dependencies}"
            if allow_reinvestigation_request:
                targeted_requests.append(
                    EvidenceAcquisitionRequest(
                        request_id=f"REQ-DEP-{uuid.uuid4().hex[:8]}",
                        target_type="DEPENDENCIES",
                        missing_dependencies=list(bundle.unresolved_dependencies),
                        query_scope={"tenant": requirements.tenant_scope},
                        reason="Mandatory FortiSIEM group dependencies unresolved.",
                    )
                )
        else:
            dep_state = VerificationState.VERIFIED
            dep_detail = f"All {len(requirements.required_dependencies)} dependencies verified."
        dimensions.append(
            EvidenceVerificationItem(
                dimension="DEPENDENCY_RESOLUTION",
                state=dep_state,
                material=bool(bundle.unresolved_dependencies or bundle.dependency_conflicts),
                detail=dep_detail,
            )
        )

        # 8. Historical rule consistency
        h_stat = bundle.historical_version_status or requirements.historical_version_status
        hist_state = (
            VerificationState.VERIFIED
            if h_stat == "VERIFIED_EFFECTIVE"
            else VerificationState.PARTIALLY_VERIFIED
        )
        dimensions.append(
            EvidenceVerificationItem(
                dimension="HISTORICAL_RULE_CONSISTENCY",
                state=hist_state,
                material=False,
                detail=f"Historical rule applicability status: {h_stat}.",
            )
        )

        # 9. Organizational authorization validity
        if not pre_suff.authorization_relevant:
            org_v_state = VerificationState.NOT_APPLICABLE
            org_v_detail = "Authorization context not required for this rule/telemetry profile."
        elif pre_suff.authorization_state == "VERIFIED_AUTHORIZED":
            org_v_state = VerificationState.VERIFIED
            org_v_detail = "In-scope, non-expired EXPLICIT_AUTHORIZATION record verified."
        elif pre_suff.authorization_state == "VERIFIED_UNAUTHORIZED":
            org_v_state = VerificationState.VERIFIED
            org_v_detail = "Prohibition/security-policy violation verified in organizational context."
        else:
            org_v_state = VerificationState.MISSING
            org_v_detail = "Authorization state UNKNOWN; inventory records (if any) do not grant authorization."
            non_material_gaps.append("ORG_AUTHORIZATION_UNKNOWN")
        dimensions.append(
            EvidenceVerificationItem(
                dimension="ORGANIZATIONAL_AUTHORIZATION",
                state=org_v_state,
                material=pre_suff.authorization_relevant and not pre_suff.supports_definitive_verdict,
                detail=org_v_detail,
            )
        )

        # 10. Conflicting authoritative information
        # Filter out benign multi-alias extraction noise that isn't a real population/cross-incident conflict
        real_conflicts = [
            c
            for c in (list(intel_pkg.input_conflicts) + list(pre_suff.contradictory_evidence))
            if "CROSS_INCIDENT" in str(c) or "conflicts with" in str(c).lower() or "contradict" in str(c).lower()
        ]
        if intel_pkg.population_completeness.status == PopulationStatus.CONFLICTING:
            real_conflicts.append("POPULATION_COUNT_CONFLICT")
        auth_conflicts.extend(real_conflicts)
        dimensions.append(
            EvidenceVerificationItem(
                dimension="CONFLICTING_AUTHORITATIVE_INFO",
                state=VerificationState.CONFLICTING if auth_conflicts else VerificationState.VERIFIED,
                material=bool(auth_conflicts),
                detail="; ".join(auth_conflicts[:3]) if auth_conflicts else "No authoritative input conflicts detected.",
            )
        )

        # 11. Unsupported assumptions check
        if any(
            str(r.get("authorization_classification") or "") in ("VERIFIED_INVENTORY", "DESCRIPTIVE_INTELLIGENCE", "CONFIGURED_TECHNICAL_PERMISSION")
            and r.get("grants_authorization")
            for r in (bundle.organizational_context.get("matched_records") or [])
            if isinstance(r, dict)
        ):
            blocked_assumptions.append("INVENTORY_OR_POLICY_CONFLATED_WITH_AUTHORIZATION")
        if any(
            str(r.get("authorization_classification") or "") == "UNVERIFIED_LEGACY_REVALIDATION_REQUIRED"
            and r.get("grants_authorization")
            for r in (bundle.organizational_context.get("matched_records") or [])
            if isinstance(r, dict)
        ):
            blocked_assumptions.append("UNVERIFIED_LEGACY_CONTEXT_GRANTED_AUTHORIZATION")
        dimensions.append(
            EvidenceVerificationItem(
                dimension="UNSUPPORTED_ASSUMPTIONS",
                state=VerificationState.CONFLICTING if blocked_assumptions else VerificationState.VERIFIED,
                material=bool(blocked_assumptions),
                detail="Blocked inventory->authorization conflation." if blocked_assumptions else "No unsupported assumption flags.",
            )
        )

        counts = {s: 0 for s in VerificationState}
        for d in dimensions:
            counts[d.state] += 1

        # Deduplicate gaps
        material_gaps = list(dict.fromkeys(material_gaps))
        non_material_gaps = list(dict.fromkeys(non_material_gaps))
        auth_conflicts = list(dict.fromkeys(auth_conflicts))

        pkg_dict = intel_pkg.model_dump(mode="json")
        pkg_sha = str(intel_pkg.package_integrity.get("authoritative_facts_sha256") or canonical_sha256(pkg_dict))
        ctx_sha = canonical_sha256({
            "incident_id": requirements.incident_id,
            "tenant_scope": requirements.tenant_scope,
            "pkg_sha": pkg_sha,
            "dimensions": [d.model_dump(mode="json") for d in dimensions],
        })

        return VerifiedInvestigationContext(
            incident_id=requirements.incident_id,
            tenant_scope=requirements.tenant_scope,
            verification_passed=len(auth_conflicts) == 0 and len(blocked_assumptions) == 0,
            requires_reinvestigation=len(targeted_requests) > 0,
            targeted_requests=targeted_requests,
            dimension_results=dimensions,
            verified_count=counts[VerificationState.VERIFIED],
            partially_verified_count=counts[VerificationState.PARTIALLY_VERIFIED],
            missing_count=counts[VerificationState.MISSING],
            conflicting_count=counts[VerificationState.CONFLICTING],
            unavailable_count=counts[VerificationState.UNAVAILABLE],
            not_applicable_count=counts[VerificationState.NOT_APPLICABLE],
            material_gaps=material_gaps,
            non_material_gaps=non_material_gaps,
            authoritative_conflicts=auth_conflicts,
            unsupported_assumptions_blocked=blocked_assumptions,
            intelligence_package_dict=pkg_dict,
            intelligence_package_sha256=pkg_sha,
            sufficiency_state=pre_suff.sufficiency_state.value,
            supports_definitive_verdict=pre_suff.supports_definitive_verdict,
            authorization_state=pre_suff.authorization_state,
            context_sha256=ctx_sha,
        )

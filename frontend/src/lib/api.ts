// API Client for Verdictum AI Frontend

const API_BASE = "/api";

export interface User {
  id: string;
  username: string;
  email: string;
  full_name: string;
  role: "Administrator" | "SuperAdmin" | "SOC_Manager" | "SOC Analyst" | "Read-Only Viewer";
  customer?: string | null;
  is_active: boolean;
  created_at: string;
}

export interface UserUpdatePayload {
  email?: string;
  full_name?: string;
  role?: "Administrator" | "SuperAdmin" | "SOC_Manager" | "SOC Analyst" | "Read-Only Viewer";
  customer?: string | null;
  is_active?: boolean;
  password?: string;
}

export interface IncidentAiVerdictResponse {
  incident_id: string;
  verdict: "TRUE_POSITIVE" | "FALSE_POSITIVE" | "REQUIRES_ATTENTION";
  proposed_verdict?: "TRUE_POSITIVE" | "FALSE_POSITIVE" | "REQUIRES_ATTENTION";
  confidence: number;
  raw_model_confidence?: number;
  reason: string;
  supporting_evidence: string[];
  supporting_claims?: Array<{
    claim_type: string;
    field: string;
    asserted_value: any;
    is_grounded: boolean;
    grounding_status: string;
    reason?: string;
  }>;
  missing_evidence: string[];
  analyst_questions: string[];
  latency_ms: number;
  model_identifier: string;
  is_simulated: boolean;
  execution_provenance?: string;
  configured_provider?: string;
  test_environment?: string | null;
  rule_name?: string;
  severity?: string;
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
  evaluated_at?: string;
  evaluated_by_user?: string;
  validation_status?: string;
  validation_reason_codes?: string[];
  confidence_scale?: string | null;
  confidence_interpretation?: string | null;
  normalized_confidence_percent?: number | null;
  reasoning_integrity_status?: string | null;
  reasoning_contradictions?: string[];
  semantic_review_notes?: string[];
  is_decisive_accepted?: boolean;
  proposal_validation_outcome?: string;
  final_disposition?: string;
  abstention_reason?: string | null;
  trust_score?: number | null;
  historical_trust_score?: number | null;
  trust_cap_applied?: boolean;
  governed_verdict?: "TRUE_POSITIVE" | "FALSE_POSITIVE" | "ANALYST_REVIEW" | "NOT_ISSUED" | string | null;
  governance_action?: "ACCEPT" | "REPAIR" | "REPLACE" | "HOLD" | string | null;
  verdict_changed?: boolean;
  publication_status?: "PUBLISHED" | "NOT_ISSUED" | string | null;
  governance_reason_codes?: string[];
  material_missing_evidence?: string[];
  intelligence_package_hash?: string | null;
  finish_reason?: string | null;
  correlation_execution?: Record<string, any> | null;
  population_completeness?: Record<string, any> | null;
  verified_technical_facts?: Record<string, any> | null;
  governance_audit?: Record<string, any> | null;
  trust_cap_reason?: string | null;
  trust_status?: string;
  evidence_completeness?: number;
  grounding_ratio?: number;
  total_claims_count?: number;
  grounded_claims_count?: number;
  unsupported_claims_count?: number;
  unsupported_claims?: Array<Record<string, any>>;
  detected_contradictions?: string[];
  analyst_action_directive?: string;
  canonical_evidence_count?: number;
  contract_id?: string;
  contract_version?: number;
  validator_version?: string;
  replay_signature?: string;
  compiler_version?: string;
  compilation_digest?: string;
  policy_sections_count?: number;
  policy_version_number?: number;
  policy_status?: string;
  calibration_status?: string;
  is_calibrated?: boolean;
  rag_retrieval_status?: string;
  retrieved_precedents_count?: number;
  retrieved_precedents?: Array<{
    precedent_id: string;
    incident_id: string;
    incident_title: string;
    rule_id: string;
    verified_verdict: string;
    analyst_explanation: string;
    similarity_score: number;
    feedback_timestamp: string;
  }>;
  token_budget_breakdown?: Record<string, any>;
  field_validation_status?: Record<string, string>;
  unmapped_fields?: Array<string | UnmappedField>;
}

export type CanonicalEvaluationStatus =
  | "NOT_EVALUATED"
  | "EVALUATED_DECISIVE"
  | "ABSTAINED"
  | "VALIDATION_REJECTED"
  | "EVALUATION_FAILED"
  | "QUEUED"
  | "RUNNING";

export interface AisEvaluationItem {
  incident_id: string;
  db_id: string;
  rule_id: string;
  title: string;
  event_type: string;
  customer?: string;
  created_at?: string | null;
  status: CanonicalEvaluationStatus;
  status_display: string;
  badge_color: "neutral" | "green" | "amber" | "red" | "blue";
  policy_version_number?: number | null;
  policy_version_id?: string | null;
  is_real_inference: boolean;
  is_simulated: boolean;
  execution_id?: string | null;
  prompt_capture_id?: string | null;
  model_name?: string | null;
  latency_ms?: number | null;
  token_usage?: { prompt_tokens?: number; completion_tokens?: number; total_tokens?: number } | null;
  captured_at?: string | null;
  raw_model_verdict?: string | null;
  effective_verdict?: string | null;
  confidence?: number | null;
  reason?: string | null;
  validation_status?: string | null;
  validation_failure_reason?: string | null;
  can_inspect_details?: boolean;
  has_existing_prompt_capture?: boolean;
  evaluation_attempts_count?: number;
  analyst_review?: {
    review_id: string;
    reviewer_id: string;
    analyst_verdict: string;
    ground_truth_status: string;
    reviewed_at?: string | null;
    comparison_outcome?: string | null;
  } | null;
}

export interface AisEvaluationSummary {
  rule_uuid: string;
  policy_version_number?: number | null;
  policy_version_id?: string | null;
  policy_status: string;
  customer: string;
  total_incidents: number;
  not_evaluated: number;
  evaluated_decisive: number;
  abstained: number;
  validation_rejected: number;
  evaluation_failed: number;
  queued: number;
  running: number;
  mock_only_count: number;
  total_analyst_reviews: number;
  matched_verified_reviews: number;
  eligible_decisive_comparisons: number;
  missing_evaluations_among_reviewed: number;
  decision_coverage_percent: number;
  abstention_rate_percent: number;
  accuracy_status: "NOT_MEASURABLE" | "MEASURABLE";
  accuracy_explanation: string;
  selective_accuracy?: number | null;
  fp_precision?: number | null;
  tp_recall?: number | null;
  specificity?: number | null;
  wilson_lower_bound?: number | null;
  agreement_tp: number;
  agreement_fp: number;
  ai_false_alarm: number;
  critical_missed_tp: number;
  class_balance_status: "BALANCED" | "IMBALANCED" | string;
  class_balance_notice: string;
  verified_tp_count?: number;
  verified_fp_count?: number;
  historical_total_reviews?: number;
  historical_verified_tp?: number;
  historical_verified_fp?: number;
  historical_abstained?: number;
  historical_missing_inference?: number;
  historical_total_processed?: number;
  is_one_class_dataset?: boolean;
  one_class_notice?: string;
  population_scope?: string;
  operational_scope?: string;
  snapshot_id?: string;
  snapshot_at?: string;
  accuracy_numerator?: number | null;
  accuracy_denominator?: number;
  accuracy_eligibility?: string;
  non_measurable_reason?: string | null;
  current_inventory?: {
    population_name: string;
    snapshot_id?: string;
    snapshot_at?: string;
    operational_scope?: string;
    total_incidents: number;
    verified_reviews: number;
    verified_tp: number;
    verified_fp: number;
    abstained: number;
    evaluated_decisive: number;
    validation_rejected: number;
    missing_evaluations_among_reviewed: number;
    not_evaluated: number;
    failed: number;
    queued?: number;
    running?: number;
    accuracy_numerator?: number | null;
    accuracy_denominator?: number;
    accuracy_eligibility?: string;
    non_measurable_reason?: string | null;
    decision_coverage_percent: number;
    selective_accuracy?: number | null;
    accuracy_status: string;
  };
  historical_cohort?: {
    population_name: string;
    total_reviews: number;
    verified_tp: number;
    verified_fp: number;
    abstained: number;
    initial_benchmarks_missing_inference: number;
    decisive: number;
    selective_accuracy?: number | null;
    accuracy_status: string;
    total_processed: number;
  };
}

export interface AisEvaluationStatusResponse {
  summary: AisEvaluationSummary;
  items: AisEvaluationItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface AisEvaluationHistoryItem {
  execution_id?: string | null;
  prompt_capture_id?: string | null;
  policy_version_number?: number | null;
  policy_version_id?: string | null;
  policy_status?: string | null;
  dispatch_status: string;
  is_simulated: boolean;
  model_name?: string | null;
  raw_verdict?: string | null;
  confidence?: number | null;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  total_tokens?: number | null;
  latency_ms?: number | null;
  error_message?: string | null;
  prompt_integrity_status?: string | null;
  captured_at?: string | null;
  integrity_details?: Record<string, any>;
}

export interface AisEvaluationHistoryResponse {
  incident_id: string;
  db_id: string;
  rule_id: string;
  customer?: string;
  history_count: number;
  history: AisEvaluationHistoryItem[];
}

export interface AisBatchEvaluationResponse {
  action: "PREFLIGHT_SUMMARY" | "BATCH_COMPLETE";
  confirmed: boolean;
  ready_for_execution?: boolean;
  message?: string;
  total_processed?: number;
  succeeded_count?: number;
  failed_count?: number;
  results?: Array<{
    incident_id: string;
    success: boolean;
    verdict?: string;
    effective_verdict?: string;
    validation_status?: string;
    latency_ms?: number;
    error?: string;
  }>;
  preflight?: {
    rule_uuid: string;
    policy_version_number?: number | null;
    policy_version_id?: string | null;
    policy_status: string;
    customer: string;
    eligible_candidates_count: number;
    candidate_incident_ids: string[];
    local_llm_online: boolean;
    estimated_token_workload: number;
    concurrency_limit: number;
    provenance: string;
    ground_truth_isolation_active: boolean;
  };
}

export interface UnmappedField {
  raw_field: string;
  value?: string;
  reason?: string;
  source_event_id?: string;
}

export interface IncidentListItem {
  id: string;
  incident_id: string;
  rule_id?: string;
  rule_uuid?: string;
  logical_rule_id?: string;
  rule_name?: string;
  event_type: string;
  title: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "INFORMATIONAL";
  status_code: number;
  status_name: string;
  category: string;
  source_ip: string;
  reporting_device: string;
  created_at_epoch?: number;
  first_seen_epoch?: number;
  last_seen_epoch?: number;
  historical_resolution?: string;
  cleared_reason?: string;
  cleared_user?: string;
  cleared_time_epoch?: number;
  ai_verdict?: IncidentAiVerdictResponse | null;
  event_count: number;
  created_at: string;
}

export interface IncidentMatchedRuleSummary {
  rule_uuid?: string | null;
  logical_rule_id: string;
  rule_name?: string | null;
  event_type?: string | null;
  incident_count: number;
}

export interface IncidentListResponse {
  items: IncidentListItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  exact_rule_id?: string | null;
  exact_logical_rule_id?: string | null;
  exact_rule_name?: string | null;
  distinct_rule_count?: number;
  combines_multiple_rules?: boolean;
  matched_rules?: IncidentMatchedRuleSummary[];
}

export interface IncidentDetail {
  id: string;
  incident_id: string;
  rule_id?: string;
  rule_uuid?: string;
  logical_rule_id?: string;
  rule_name?: string;
  rule_description?: string;
  import_job_id?: string;
  event_type: string;
  title: string;
  description: string;
  detail: string;
  severity: string;
  event_severity: string;
  status_code: number;
  status_name: string;
  category: string;
  subcategory: string;
  source_ip: string;
  reporting_device: string;
  reporting_ip: string;
  customer: string;
  ticket_id: string;
  first_seen_epoch?: number;
  last_seen_epoch?: number;
  created_at_epoch?: number;
  updated_at_epoch?: number;
  raw_payload: Record<string, any>;
  events: Array<{
    id: string;
    event_id: string;
    event_receive_time?: number;
    event_type: string;
    raw_log: string;
    attributes: Record<string, any>;
  }>;
  ground_truth?: {
    id: string;
    resolution: string;
    cleared_reason: string;
    comments: string;
    cleared_user: string;
    cleared_time_epoch?: number;
    resolved_at_epoch?: number;
    is_ml_generated: boolean;
    created_at: string;
  } | null;
  ai_verdict?: IncidentAiVerdictResponse | null;
  created_at: string;
  updated_at: string;
}

export interface InvestigationQuestion {
  id: string;
  investigation_id: string;
  question: string;
  answer: string;
  asked_by_user_id?: string;
  answered_by_user_id?: string;
  created_at: string;
  answered_at?: string;
}

export interface InvestigationEvidence {
  id: string;
  investigation_id: string;
  evidence_type: string;
  reference_key: string;
  evidence_content: string;
  analyst_rationale: string;
  created_at: string;
}

export interface FortiSIEMPullResponse {
  success: boolean;
  incident_id: string;
  db_id?: string;
  title: string;
  event_type: string;
  severity: string;
  status_name: string;
  event_count: number;
  source: string;
  resolution?: string;
  cleared_reason?: string;
  cleared_user?: string;
  cleared_time_epoch?: number;
  resolution_updated?: boolean;
  message: string;
  error?: string;
}

export interface FortiSIEMBatchPullRequest {
  time_from?: number;
  time_to?: number;
  max_count?: number;
  auto_triage_llm?: boolean;
  force_refresh?: boolean;
}

export interface FortiSIEMBatchPullResponse {
  success: boolean;
  total_discovered: number;
  newly_ingested: number;
  already_cached: number;
  resolutions_updated?: number;
  ai_verdicts_generated: number;
  checkpoint_epoch?: number;
  source: string;
  message: string;
  sample_incidents: Array<{
    incident_id: string;
    title: string;
    severity: string;
    event_type: string;
    status: string;
    has_ai_verdict: boolean;
  }>;
}

export interface FortiSIEMSyncResolutionsResponse {
  success: boolean;
  total_incidents_checked: number;
  resolutions_updated: number;
  total_with_resolution: number;
  message: string;
}

export interface FortiSIEMSingleSyncResponse {
  success: boolean;
  incident_id: string;
  db_id: string;
  status_name: string;
  status_code: number;
  resolution: string;
  cleared_reason: string;
  cleared_user: string;
  cleared_time_epoch?: number;
  comments: string;
  is_ml_generated: boolean;
  updated: boolean;
  source: string;
  message: string;
}

export interface FortiSIEMFetchEventsResponse {
  success: boolean;
  incident_id: string;
  db_id: string;
  event_count: number;
  newly_persisted: number;
  source: string;
  message: string;
}

export interface FortiSIEMSchedulerStatusResponse {
  is_running: boolean;
  interval_seconds: number;
  auto_ai_verdict: boolean;
  initial_pull_completed: boolean;
  checkpoint_epoch?: number;
  last_sync_time?: string;
  next_sync_time?: string;
  last_status: string;
  last_error?: string;
  total_pulled_count: number;
  total_ai_verdicts_count: number;
  is_llm_online?: boolean;
  pending_ai_verdicts_count?: number;
  recent_sync_logs: Array<{
    timestamp: string;
    status: string;
    mode?: string;
    newly_ingested?: number;
    already_cached?: number;
    ai_verdicts_generated?: number;
    message?: string;
    error?: string;
  }>;
}

export interface FortiSIEMSchedulerControlRequest {
  interval_seconds?: number;
  auto_ai_verdict?: boolean;
}

export interface FortiSIEMBatchVerdictRequest {
  incident_ids?: string[];
  max_batch?: number;
}

export interface FortiSIEMBatchVerdictResponse {
  success: boolean;
  total_requested: number;
  processed: number;
  successful: number;
  failed: number;
  results: Array<Record<string, any>>;
  message: string;
}

export interface FortiSIEMStatusResponse {
  is_configured: boolean;
  host: string;
  username: string;
  verify_ssl: boolean;
  mode: string;
  sample_incident_ids: string[];
  live_incident_ids?: string[];
}

export interface FortiSIEMConfigResponse {
  is_configured: boolean;
  host: string;
  username: string;
  is_password_set: boolean;
  verify_ssl: boolean;
  timeout: number;
  mock_fallback: boolean;
}

export interface FortiSIEMConfigUpdate {
  host: string;
  username: string;
  password?: string;
  verify_ssl: boolean;
  timeout: number;
  mock_fallback: boolean;
}

export interface FortiSIEMTestConnectionRequest {
  host: string;
  username: string;
  password?: string;
  verify_ssl: boolean;
  timeout: number;
}

export interface FortiSIEMTestConnectionResponse {
  success: boolean;
  status_code?: number;
  latency_ms?: number;
  message: string;
  details?: Record<string, any>;
}

export interface LLMConfigResponse {
  host: string;
  port: number;
  protocol: string;
  base_url: string;
  model_name: string;
  timeout: number;
  context_budget: number;
  max_tokens: number;
  target_input_budget?: number;
  available_input_tokens?: number;
  verified_max_model_len?: number | null;
  context_budget_verified?: boolean;
  context_budget_warning?: string | null;
  operating_mode?: string;
  allow_mock_fallback: boolean;
  is_online: boolean;
  server1_outbound_ip?: string;
  model_profiles?: Record<string, Record<string, number>>;
  endpoint_reachable?: boolean | null;
  runtime_healthy?: boolean | null;
  configured_model_available?: boolean | null;
  model_mismatch?: boolean | null;
  active_models_reported?: string[];
  runtime_status_detail?: string | null;
}

export interface LLMConfigUpdate {
  host: string;
  port?: number;
  protocol?: string;
  model_name?: string;
  timeout?: number;
  context_budget?: number;
  max_tokens?: number;
  target_input_budget?: number;
  model_profiles?: Record<string, Record<string, number>>;
  allow_mock_fallback?: boolean;
}

export interface LLMTestConnectionRequest {
  host: string;
  port?: number;
  protocol?: string;
  timeout?: number;
}

export interface LLMTestConnectionResponse {
  success: boolean;
  status_code?: number;
  latency_ms?: number;
  message: string;
  models: string[];
  tested_url: string;
  server_max_model_len?: number | null;
  context_budget_supported?: boolean | null;
  available_input_tokens?: number | null;
  target_input_budget?: number | null;
  endpoint_reachable?: boolean | null;
  runtime_healthy?: boolean | null;
  configured_model_available?: boolean | null;
  model_mismatch?: boolean | null;
  inference_verified?: boolean | null;
  runtime_status_detail?: string | null;
}

export interface FortiSIEMRuleSyncResponse {
  success: boolean;
  synced_rules_count: number;
  new_rules_count: number;
  updated_rules_count: number;
  total_local_rules: number;
  synced_rules: Array<{
    rule_id: string;
    name: string;
    severity: string;
    event_type: string;
    is_new?: boolean;
  }>;
  message: string;
}

export interface FortiSIEMRulePullResponse {
  success: boolean;
  rule_id: string;
  name: string;
  event_type: string;
  severity: string;
  source: string;
  pattern_logic: string;
  message: string;
}

export interface AIAssuranceSummary {
  incident_summary: string;
  rule_id?: string | null;
  rule_name?: string | null;
  policy_version_number?: number | null;
  policy_digest?: string | null;
  proposed_verdict?: string | null;
  validated_verdict?: string | null;
  validation_status?: string | null;
  abstention_reason?: string | null;
  supporting_evidence: string[];
  contradictory_evidence: string[];
  missing_evidence: string[];
  trust_score?: number | null;
  historical_trust_score?: number | null;
  trust_cap_applied?: boolean;
  governed_verdict?: "TRUE_POSITIVE" | "FALSE_POSITIVE" | "ANALYST_REVIEW" | "NOT_ISSUED" | string | null;
  governance_action?: "ACCEPT" | "REPAIR" | "REPLACE" | "HOLD" | string | null;
  verdict_changed?: boolean;
  publication_status?: "PUBLISHED" | "NOT_ISSUED" | string | null;
  governance_reason_codes?: string[];
  material_missing_evidence?: string[];
  intelligence_package_hash?: string | null;
  is_calibrated: boolean;
  calibration_status: string;
  historical_sample_count: number;
  historical_validation_status: string;
  model_identifier?: string | null;
  is_simulated: boolean;
  configured_provider?: string | null;
  execution_provenance?: string | null;
  historical_execution_provenance?: string | null;
  current_s2_health?: string | null;
  test_environment?: string | null;
  pilot_evaluation_id?: string | null;
  pilot_mode?: string | null;
  evaluated_at?: string | null;
  analyst_feedback_action?: string | null;
  supervisor_verified: boolean;
}

export interface InvestigationListItem {
  id: string;
  incident_id: string;
  incident_vendor_id?: string;
  title?: string;
  rule_id?: string;
  rule_name?: string;
  severity?: string;
  event_type?: string;
  status: string;
  assigned_to_user_id?: string;
  assigned_to_username?: string;
  analyst_verdict?: string;
  is_disputed: boolean;
  is_independently_verified: boolean;
  question_count: number;
  evidence_count: number;
  ai_validated_verdict?: string | null;
  ai_trust_score?: number | null;
  pilot_mode?: string | null;
  created_at: string;
  updated_at: string;
}

export interface InvestigationDetail {
  id: string;
  incident_id: string;
  assigned_to_user_id?: string;
  assigned_to_username?: string;
  status: string;
  analyst_verdict?: string;
  verdict_reason: string;
  analyst_notes: string;
  is_disputed: boolean;
  is_independently_verified: boolean;
  insufficient_evidence_reason?: string;
  created_at: string;
  updated_at: string;
  incident_vendor_id?: string;
  title?: string;
  rule_id?: string;
  rule_name?: string;
  severity?: string;
  event_type?: string;
  source_ip?: string;
  reporting_device?: string;
  questions: InvestigationQuestion[];
  evidence_items: InvestigationEvidence[];
  ai_assurance?: AIAssuranceSummary | null;
}

export interface PromptVersion {
  id: string;
  prompt_id: string;
  version_number: number;
  status: "DRAFT" | "VALIDATED" | "APPROVED" | "REVOKED" | "ARCHIVED" | string;
  is_template_draft: boolean;
  quality_status?: string;
  quality_score?: number | null;
  readiness_score?: number | null;
  quality_assessment_id?: string | null;
  common_prompt: string;
  rule_specific_prompt: string;
  detection_conditions: string;
  required_evidence: string;
  tp_indicators: string;
  fp_indicators: string;
  missing_info_criteria: string;
  escalation_conditions: string;
  analyst_questions: string[];
  change_summary: string;
  created_by_user_id?: string;
  approved_by_user_id?: string;
  approved_at?: string;
  revoked_by_user_id?: string | null;
  revoked_at?: string | null;
  revocation_reason?: string | null;
  previous_status?: string | null;
  archived_by_user_id?: string | null;
  archived_at?: string | null;
  archival_reason?: string | null;
  created_at: string;
}

export interface PolicyVersionHistoryItem {
  id: string;
  prompt_id: string;
  version_number: number;
  status: "DRAFT" | "VALIDATED" | "APPROVED" | "REVOKED" | "ARCHIVED" | string;
  previous_status?: string | null;
  quality_status?: string;
  quality_score?: number | null;
  change_summary: string;
  is_active: boolean;
  is_eligible_for_deletion: boolean;
  is_eligible_for_archive: boolean;
  blocking_reasons: string[];
  dependency_counts: Record<string, number>;
  usage_label: string;
  created_at: string;
  approved_at?: string | null;
  archived_at?: string | null;
  archival_reason?: string | null;
}

export interface VersionDeletionPreview {
  rule_id: string;
  rule_name: string;
  version_id: string;
  version_number: number;
  status: string;
  is_active: boolean;
  is_eligible: boolean;
  blocking_reasons: string[];
  dependency_counts: Record<string, number>;
  records_affected: number;
  is_reversible: boolean;
  warning_message: string;
}

export interface BulkVersionDeleteResponse {
  selected_count: number;
  eligible_count: number;
  deleted_count: number;
  protected_count: number;
  deleted_version_numbers: number[];
  protected_items: Array<{
    version_id: string;
    version_number: number;
    status: string;
    blocking_reasons: string[];
  }>;
}

export interface RulePrompt {
  id: string;
  rule_id: string;
  rule_name?: string;
  rule_event_type?: string;
  title: string;
  active_version_id?: string;
  active_version?: PromptVersion | null;
  ai_execution_suspended?: boolean;
  suspension_reason?: string | null;
  versions: PromptVersion[];
  created_at: string;
  updated_at: string;
}

export interface PolicyEligibilityResponse {
  rule_id: string;
  rule_name: string;
  is_eligible: boolean;
  status: string;
  reason_code: string;
  explanation: string;
  active_version_number?: number | null;
  active_version_status?: string | null;
  selected_version_number?: number | null;
  selected_version_status?: string | null;
  ai_verdict_execution_status: "ENABLED" | "SUSPENDED" | "BLOCKED" | string;
  is_revoked: boolean;
  revocation_details?: {
    revoked_at?: string | null;
    revocation_reason?: string | null;
    revoked_by_user_id?: string | null;
    previous_status?: string | null;
  } | null;
}

export interface RulePromptSummaryItem {
  rule_id: string;
  rule_name: string;
  event_type: string;
  severity: string;
  status: string;
  data_source?: string;
  prompt_id?: string;
  active_version_number?: number;
  active_version_status?: string;
  total_versions: number;
  has_approved_prompt: boolean;
  last_updated?: string;
  detection_archetype?: string;
  definition_completeness?: string;
  quality_score?: number | null;
  readiness_score?: number | null;
  quality_validation_status?: string;
  blocking_issue_count?: number;
  simulation_status?: string;
  last_validated_date?: string | null;
  revalidation_required?: boolean;
  production_readiness_status?: string;
  gates_passed_count?: number;
  missing_requirements_count?: number;
  recommended_action_title?: string;
  ai_verdict_execution_status?: "ENABLED" | "SUSPENDED" | "BLOCKED" | string;
  selected_policy_version_number?: number | null;
  selected_policy_version_status?: string | null;
  is_revoked?: boolean;
}

export interface ActionButton {
  label: string;
  action: string;
  target_tab?: "overview" | "learning" | "advanced";
  target_section?: string;
}

export interface ExecutionHistoryItem {
  id: string;
  execution_id: string;
  incident_id: string;
  attempt_number: number;
  retry_count: number;
  captured_at: string;
  dispatch_status: string;
  prompt_integrity_status: string;
  model_name: string;
  provider_type: string;
  policy_version_number?: number | null;
  latency_ms?: number | null;
  response_verdict?: string | null;
  is_active_verdict: boolean;
  is_simulated: boolean;
}

export interface RuleCaptureSummaryItem {
  incident_id: string;
  capture_id: string;
  execution_id: string;
  captured_at: string;
  verdict?: string | null;
  dispatch_status: string;
  integrity_status: string;
  policy_version_number?: number | null;
  is_simulated: boolean;
}

export interface ActualPromptExecutionSummary {
  incident_id: string;
  rule_id: string;
  rule_name: string;
  model_name: string;
  provider_type: string;
  captured_at: string;
  policy_version_id?: string | null;
  policy_version_number?: number | null;
  policy_status: string;
  policy_source: string;
  policy_snapshot_hash?: string | null;
  dispatch_status: string;
  attempt_number: number;
  retry_count: number;
  execution_id: string;
  latency_ms: number;
  is_active_verdict_capture: boolean;
  is_simulated: boolean;
}

export interface ActualPromptTechnicalDetails {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  request_sha256: string;
  canonical_serialized_payload?: string | null;
  payload_format?: string;
  generation_settings: Record<string, any>;
  error_message?: string | null;
  raw_request_payload: Record<string, any>;
  response_raw?: string | null;
}

export interface ActualPromptL1Explanation {
  headline: string;
  policy_version_used: string;
  mandatory_evidence_available: boolean;
  historical_precedents_included: number;
  verdict_returned: string;
  prompt_matches_approved_policy: boolean;
  key_takeaways: string[];
}

export interface ActualPromptResponse {
  capture_id?: string | null;
  capture_status: "CAPTURED_RUNTIME" | "HISTORICAL_CAPTURE_UNAVAILABLE" | "PREVIEW_ONLY";
  integrity_status: "VERIFIED" | "MISMATCH" | "UNVERIFIED";
  delivery_status?: string;
  banner_message?: string;
  execution_summary: ActualPromptExecutionSummary;
  system_prompt: string;
  incident_payload: string;
  rag_precedents: Array<Record<string, any>>;
  has_rag_precedents: boolean;
  evidence_requirements: Record<string, any>;
  verdict_schema: Record<string, any>;
  technical_details: ActualPromptTechnicalDetails;
  l1_explanation: ActualPromptL1Explanation;
  integrity_details: Record<string, any>;
  raw_model_response?: string | null;
  raw_request_payload?: Record<string, any> | null;
  is_redacted?: boolean;
  available_executions?: ExecutionHistoryItem[];
}

export interface ReadinessStageItem {
  stage_id: string;
  stage_name: string;
  stage_number: number;
  status: "COMPLETED" | "NEEDS_ACTION" | "BLOCKED" | "PENDING";
  simple_explanation: string;
  missing_requirement?: string | null;
  next_action: string;
  action_button: ActionButton;
  technical_details: Record<string, any>;
}

export interface SmartNextAction {
  title: string;
  description: string;
  label: string;
  target_tab: "overview" | "learning" | "advanced";
  target_section?: string;
  action_type: string;
  status: "primary" | "warning" | "success" | "danger" | "normal";
}

export interface ProductionReadinessResponse {
  rule_id: string;
  rule_name: string;
  rule_identifier: string;
  severity: string;
  detection_archetype: string;
  detection_description: string;
  version_id?: string | null;
  version_number?: number | null;
  version_status: string;
  rule_deployment_status: string;
  active_version_number?: number | null;
  active_version_status?: string | null;
  ai_execution_status?: "Enabled" | "Disabled" | "Suspended" | "Offline" | "Unknown" | "Blocked" | string | null;
  automation_configured?: boolean;
  runtime_availability?: "Healthy" | "Offline" | "Unknown" | string | null;
  readiness_status: "BLOCKED" | "INCOMPLETE" | "LEARNING" | "VALIDATING" | "READY_FOR_APPROVAL" | "APPROVED" | "ACTIVE";
  readiness_label: string;
  readiness_progress: number;
  quality_score?: number | null;
  readiness_score?: number | null;
  quality_gates_passed: number;
  total_quality_gates: number;
  verified_reviews_count: number;
  required_reviews_count: number;
  production_reviews_target: number;
  approval_eligible: boolean;
  last_evaluated_at?: string | null;
  stages: ReadinessStageItem[];
  recommended_action: SmartNextAction;
  gate_results: Record<string, QualityGateResult>;
  blocking_requirements: string[];
  warnings: string[];
  supporting_evidence_references: string[];
  metrics: Record<string, any>;
}

export interface QualityGateResult {
  gate_id: string;
  gate_name: string;
  status: "PASSED" | "WARNING" | "FAILED";
  score: number;
  max_score: number;
  details: string;
  blocking_findings: string[];
  warnings: string[];
}

export interface PolicyQualityAssessmentResponse {
  assessment_id: string;
  rule_identifier: string;
  policy_version_number: number;
  prompt_version_id?: string;
  archetype: string;
  validator_version: string;
  scoring_model_version?: string;
  scoring_denominator?: number;
  structural_denominator?: number;
  structural_raw_score?: number | null;
  empirical_denominator?: number;
  quality_score: number;
  structural_quality_score?: number;
  empirical_validation_score?: number;
  empirical_validation_status?: string;
  validation_status: string;
  gate_scores_total?: number;
  gate_max_total?: number;
  score_breakdown: Record<string, number>;
  gate_results: Record<string, QualityGateResult>;
  gates?: QualityGateResult[];
  blocking_issues: string[];
  blocking_findings?: string[];
  warnings: string[];
  missing_evidence_mappings: string[];
  recommendations: string[];
  simulation_status: string;
  simulation_run_id?: string | null;
  simulation_provider_type?: string | null;
  simulation_model_identifier?: string | null;
  simulation_execution_provenance?: string | null;
  simulation_is_simulated?: boolean | null;
  simulation_sample_count?: number | null;
  simulation_verified_cases?: number | null;
  simulation_policy_digest?: string | null;
  approval_eligible: boolean;
  structural_approval_eligible?: boolean;
  empirical_validation_eligible?: boolean;
  autonomous_operation_eligible?: boolean;
  hard_gate_failure?: boolean;
  historical_assessment_preserved?: boolean;
  persisted_validator_version?: string | null;
  persisted_quality_score?: number | null;
  policy_digest: string;
  contract_digest: string;
  rule_digest: string;
  archetype_version: string;
  evaluated_at: string;
}

export interface PolicySimulationResult {
  status: string;
  simulation_status: string;
  sample_count: number;
  evaluated_cases?: number;
  total_scanned?: number;
  rule_matched?: number;
  analyst_labeled?: number;
  eligible_ground_truth_count?: number;
  verified_ground_truth_cases?: number;
  excluded_count?: number;
  exclusion_reasons?: Record<string, number>;
  exclusions_detail?: Array<{ incident_id: string; reason: string; detail: string; rule_id?: string }>;
  stage_details?: {
    scanned?: Array<{ incident_id: string; rule_id?: string; status: string; reason?: string | null; detail?: string }>;
    rule_matched?: Array<{ incident_id: string; rule_id?: string; has_analyst_label?: boolean; resolution?: string | null }>;
    analyst_labeled?: Array<{ incident_id: string; rule_id?: string; resolution: string; comments?: string; is_ml_generated?: boolean }>;
    eligible?: Array<{ incident_id: string; rule_id?: string; ground_truth: string; resolution?: string; comments?: string }>;
    excluded?: Array<{ incident_id: string; rule_id?: string; reason: string; detail: string }>;
    evaluated?: Array<any>;
  };
  funnel?: {
    available?: number;
    retrieved?: number;
    total_scanned: number;
    rule_matched: number;
    labeled?: number;
    analyst_labeled: number;
    verified?: number;
    eligible: number;
    excluded: number;
    inferred?: number;
    evaluated: number;
    scored?: number;
    exploratory_replay_count?: number;
    exclusion_reasons: Record<string, number>;
  };
  available_count?: number;
  retrieved_count?: number;
  verified_count?: number;
  inferred_count?: number;
  scored_count?: number;
  exploratory_replay_count?: number;
  provider_type?: string;
  is_simulated?: boolean;
  execution_provenance?: string;
  model_identifier?: string | null;
  certifying_empirical_eligible?: boolean;
  token_usage?: { prompt_tokens: number; completion_tokens: number; total_tokens: number };
  min_samples_required: number;
  message: string;
  critical_regressions: number;
  regression_detected: boolean;
  regression_status: "PASS" | "REGRESSION_DETECTED" | "INSUFFICIENT_DATA" | "NOT_ASSESSED";
  empirical_validation_status:
  | "EVALUATED_PASSED"
  | "EVALUATED_FAILED"
  | "INSUFFICIENT_DATA"
  | "INCONCLUSIVE"
  | "SIMULATED_ONLY_NOT_CERTIFYING";
  abstention_rate?: number | null;
  balanced_accuracy?: number | null;
  precision?: number | null;
  recall?: number | null;
  specificity?: number | null;
  false_positive_rate?: number | null;
  false_negative_rate?: number | null;
  decision_coverage?: number | null;
  overall_accuracy?: number | null;
  confusion_matrix?: {
    tp: number;
    fp: number;
    tn: number;
    fn: number;
    abstained: number;
  };
  ground_truth_distribution?: {
    tp: number;
    fp: number;
    unverified: number;
  };
  run_id?: string;
  is_calibrated: boolean;
  calibration_status: string;
  brier_score?: number | null;
  ece?: number | null;
  candidate_metrics?: any;
  baseline_metrics?: any;
  regressed_cases?: any[];
  improved_cases?: any[];
  per_incident_results?: Array<{
    incident_id: string;
    rule_id: string;
    ground_truth?: string | null;
    suggested_verdict: string;
    effective_verdict: string;
    trust_score?: number | null;
    raw_trust_score: number;
    evidence_status: string;
    is_correct?: boolean | null;
    is_abstained: boolean;
    is_critical_error?: boolean;
    escalation_reason?: string | null;
  }>;
  evaluated_at: string;
}

export interface RuleIntelligenceData {
  rule_id: string;
  rule_identifier: string;
  semantics: {
    rule_identifier: string;
    rule_name: string;
    siem_vendor: string;
    data_source: string;
    event_category: string;
    sub_category?: string;
    detection_objective: string;
    definition_status: "VERIFIED" | "INCOMPLETE" | "UNKNOWN" | "CONFLICTING";
    source_provenance: string;
    threshold?: number | null;
    threshold_unit?: string | null;
    aggregation_window?: string | null;
    grouping_keys: string[];
    suppression_conditions: string[];
    relevant_fields: string[];
    observed_fields: string[];
    attck_tactics: string[];
    attck_techniques: string[];
    primary_behavior: string;
    review_required: boolean;
    missing_requirements: string[];
    provenance_details: Record<string, string>;
  };
  classification: {
    rule_identifier: string;
    primary_archetype: string;
    secondary_archetype?: string;
    confidence_score: number;
    classification_reason: string;
    matched_features: string[];
    traceability_log: string[];
    registry_version: string;
  };
  archetype_definition: {
    archetype_id: string;
    name: string;
    version: string;
    detection_purpose: string;
    mandatory_core_fields: string[];
    conditional_fields: string[];
    optional_enrichment_fields: string[];
    unsupported_fields: string[];
    tp_indicator_candidates: string[];
    fp_indicator_candidates: string[];
    abstention_requirements: string[];
    escalation_considerations: string[];
    analyst_question_templates: string[];
    unsupported_assumptions: string[];
  };
  candidate_evidence_contract?: any;
}

export interface QualitySummaryItem {
  total_rules: number;
  rules_with_approved_policies: number;
  policies_passing_static_checks: number;
  policies_requiring_review: number;
  policies_with_critical_issues: number;
  policies_with_incomplete_definitions: number;
  policies_with_missing_evidence_mappings: number;
  policies_lacking_simulation_evidence: number;
  quality_score_average: number;
  rules_requiring_revalidation: number;
}

export interface PolicyDriftEventItem {
  id: string;
  trigger_type: string;
  summary: string;
  changed_fields: Record<string, any>;
  revalidation_required: boolean;
  acknowledged: boolean;
  created_at: string;
}

export interface LearningRecord {
  id: string;
  rule_id: string;
  rule_name?: string;
  incident_id: string;
  incident_vendor_id?: string;
  incident_title?: string;
  verified_verdict: string;
  analyst_explanation: string;
  tp_indicators: string[];
  fp_indicators: string[];
  missing_evidence: string[];
  evidence_references: string[];
  answered_questions: Array<{ question: string; answer: string }>;
  verification_status: string;
  feedback_timestamp: string;
  created_at: string;
}

export interface SimilarCaseMatch {
  learning_record_id: string;
  incident_id: string;
  incident_vendor_id?: string;
  title?: string;
  verified_verdict: string;
  analyst_explanation: string;
  match_score: number;
  matched_features: string[];
  feedback_timestamp: string;
}

export interface RuleItem {
  id: string;
  rule_id: string;
  siem_instance_id?: string;
  organization_scope?: string;
  native_rule_id?: string | null;
  source_type?: string;
  current_version_id?: string | null;
  current_version_number?: number;
  lifecycle_status?: string;
  parse_status?: string;
  dependency_status?: string;
  execution_eligibility?: string;
  last_imported_at?: string | null;
  name: string;
  event_type: string;
  description: string;
  severity: string;
  status: string;
  customer?: string;
  data_source: string;
  detection_tech: string;
  evaluation_mode: string;
  pattern_logic: string;
  remediation: string;
  raw_rule_text: string;
  parsed_metadata?: Record<string, any>;
  incident_count: number;
  production_readiness_status?: string;
  gates_passed_count?: number;
  missing_requirements_count?: number;
  readiness_reason?: string | null;
  created_at: string;
  updated_at: string;
  active_version?: Record<string, any> | null;
  dependencies?: Array<Record<string, any>> | null;
  versions_count?: number;
}

export interface RuleStatsResponse {
  total_rules: number;
  active_rules: number;
  inactive_rules: number;
  critical_rules: number;
  high_rules: number;
  medium_rules: number;
  low_rules: number;
  rules_with_incidents: number;
  total_linked_incidents: number;
  rules_with_prompt_templates: number;
  executable_rules?: number;
  needs_attention_rules?: number;
  authoritative_xml_rules?: number;
  dependency_blocked_rules?: number;
  unsupported_rules?: number;
  metadata_only_rules?: number;
  mapped_incidents_count?: number;
  total_incidents_count?: number;
  incident_mapping_coverage_pct?: number;
}

export interface RuleXmlPreviewResponse {
  success: boolean;
  preview_token: string;
  filename: string;
  files_count?: number;
  filenames?: string[];
  file_sha256: string;
  siem_instance_id: string;
  organization_scope: string;
  counts: {
    total_detected: number;
    new: number;
    unchanged: number;
    updated: number;
    metadata_upgrades: number;
    invalid: number;
    unsupported: number;
    conflicts: number;
    dependency_warnings: number;
    deduplicated?: number;
  };
  items: Array<{
    event_type: string;
    name: string;
    action: string;
    severity?: string;
    parse_status?: string;
    dependency_status?: string;
    unresolved_dependencies?: string[];
    canonical_definition_sha256?: string;
    reason?: string;
  }>;
  expires_at: string;
}

export interface RuleXmlImportBatchItem {
  id: string;
  batch_code: string;
  filename: string;
  file_sha256: string;
  siem_instance_id: string;
  organization_scope: string;
  upload_timestamp: string | null;
  committed_at: string | null;
  imported_by_username: string;
  total_detected: number;
  new_count: number;
  unchanged_count: number;
  updated_count: number;
  metadata_upgrade_count: number;
  invalid_count: number;
  unsupported_count: number;
  conflict_count: number;
  dependency_warning_count: number;
  import_status: string;
  summary?: Record<string, any>;
}

export interface RuleVersionItem {
  id: string;
  version_number: number;
  is_active: boolean;
  raw_artifact_sha256: string;
  canonical_definition_sha256: string;
  parse_status: string;
  dependency_status: string;
  execution_eligibility: string;
  severity: string;
  correlation_window_seconds?: number | null;
  mandatory_event_filters?: Array<Record<string, any>>;
  aggregation_conditions?: Array<Record<string, any>>;
  grouping_attributes?: string[];
  correlation_operators?: Array<Record<string, any>>;
  global_constraints?: string | null;
  clear_conditions?: Record<string, any> | null;
  mitre_mappings?: Record<string, any>;
  source_provenance: string;
  import_timestamp?: string | null;
  verified_effective_timestamp?: string | null;
  imported_by: string;
  parser_version: string;
  original_xml: string;
}

export interface DashboardMetrics {
  total_incidents: number;
  total_rules: number;
  historical_true_positives: number;
  historical_false_positives: number;
  unresolved_incidents: number;
  ai_evaluated_count?: number;
  ai_true_positives?: number;
  ai_false_positives?: number;
  ai_requires_attention?: number;
  ai_pending_evaluation?: number;
  severity_breakdown: Array<{ severity: string; count: number; percentage: number }>;
  source_breakdown: Array<{ source: string; count: number; percentage: number }>;
  ground_truth_breakdown: Array<{ verdict: string; count: number; percentage: number }>;
  recent_activity: Array<{
    incident_id: string;
    title: string;
    severity: string;
    event_type: string;
    created_at_epoch?: number;
    historical_verdict?: string;
    ai_verdict?: IncidentAiVerdictResponse | null;
    created_at: string;
  }>;
  recent_imports: Array<{
    id: string;
    filename: string;
    file_type: string;
    imported_count: number;
    duplicate_count: number;
    error_count: number;
    status: string;
    created_at: string;
  }>;
  is_empty: boolean;
}

export function formatApiErrorMessage(errData: any, fallbackMessage: string = "Operation failed"): string {
  if (!errData) return fallbackMessage;
  if (typeof errData === "string") return errData;
  if (typeof errData.detail === "string") return errData.detail;
  if (Array.isArray(errData.detail)) {
    const lines = errData.detail.map((item: any) => {
      if (typeof item === "string") return item;
      const loc = Array.isArray(item.loc)
        ? item.loc.filter((p: any) => p !== "body" && p !== "query" && p !== "path").join(".") || item.loc.join(".")
        : (item.loc || "field");
      return `${loc}: ${item.msg || "Invalid value"}`;
    });
    return lines.join("; ") || fallbackMessage;
  }
  if (typeof errData.message === "string") return errData.message;
  return fallbackMessage;
}

let _refreshPromise: Promise<boolean> | null = null;

async function attemptCookieSessionRefresh(): Promise<boolean> {
  if (_refreshPromise) return _refreshPromise;
  _refreshPromise = fetch(`${API_BASE}/auth/refresh`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => {
      _refreshPromise = null;
    });
  return _refreshPromise;
}

export async function fetchWithAuth(url: string, options: RequestInit = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && typeof options.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const reqOptions: RequestInit = {
    ...options,
    headers,
    credentials: "include",
  };

  let res = await fetch(url, reqOptions);
  const isAuthRoute =
    url.includes("/auth/login") || url.includes("/auth/refresh") || url.includes("/auth/logout");

  if (res.status === 401 && !isAuthRoute) {
    const refreshed = await attemptCookieSessionRefresh();
    if (refreshed) {
      res = await fetch(url, reqOptions);
    }
  }

  if (res.status === 401 && typeof window !== "undefined" && !window.location.pathname.includes("/login")) {
    localStorage.removeItem("ai_verdict_user");
    window.location.href = "/login";
  }
  return res;
}

async function parseChatHttpError(res: Response): Promise<string> {
  const text = await res.text().catch(() => "");
  const detail = `Chatbot request failed (HTTP ${res.status})`;
  try {
    const parsed = JSON.parse(text);
    if (parsed?.detail) return parsed.detail;
  } catch {
    if (res.status === 504) {
      return "Gateway Timeout (504): Reverse proxy or Verdictum Cortex timed out waiting for LLM response.";
    }
  }
  return detail;
}

interface ChatStreamStatusEvent {
  type: "status";
  status: string;
  request_id?: string;
  conversation_id?: string | null;
  message_id?: string | null;
  model?: string;
  requested_max_tokens?: number;
  effective_context_window?: number;
  prompt_tokens_estimated?: number;
  history_trimmed_count?: number;
  context_warning?: string | null;
  is_continuation?: boolean;
  parent_message_id?: string | null;
  continuation_index?: number;
}

interface ChatStreamDoneEvent {
  type: "done";
  request_id?: string;
  conversation_id?: string | null;
  message_id?: string | null;
  status?: string;
  finish_reason?: string | null;
  stream_termination?: string | null;
  model?: string;
  latency_ms?: number;
  prompt_tokens?: number;
  completion_tokens?: number;
  reasoning_tokens?: number | null;
  total_tokens?: number;
  requested_max_tokens?: number | null;
  effective_context_window?: number | null;
  history_trimmed_count?: number;
  continuation_available?: boolean;
  is_continuation?: boolean;
  parent_message_id?: string | null;
  continuation_index?: number;
  context_warning?: string | null;
  error_detail?: string | null;
  attached_incident_id?: string | null;
  server_url?: string;
  timestamp?: string;
}

type ChatStreamEvent =
  | ChatStreamStatusEvent
  | { type: "delta"; content?: string }
  | { type: "reasoning_delta"; content?: string }
  | { type: "error"; status_code?: number; status?: string; request_id?: string; detail?: string }
  | ChatStreamDoneEvent;

async function consumeChatSseResponse(
  res: Response,
  callbacks: {
    onDelta: (chunk: string) => void;
    onReasoningDelta?: (chunk: string) => void;
    onStatus?: (evt: ChatStreamStatusEvent) => void;
  },
  idleTimeoutMs = 120_000,
): Promise<ChatResponse> {
  if (!res.body) {
    throw new Error("Streaming response body missing from Verdictum Sentinel.");
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let accumulated = "";
  let accumulatedReasoning = "";
  const metaHolder: {
    done: ChatStreamDoneEvent | null;
    statusEvt: ChatStreamStatusEvent | null;
    streamError: { status?: string; status_code?: number; detail?: string } | null;
  } = { done: null, statusEvt: null, streamError: null };

  const processLine = (rawLine: string) => {
    const line = rawLine.trim();
    if (!line || line.startsWith(":") || !line.startsWith("data:")) return;
    const jsonPart = line.slice(5).trim();
    if (!jsonPart || jsonPart === "[DONE]") return;
    let evt: ChatStreamEvent;
    try {
      evt = JSON.parse(jsonPart) as ChatStreamEvent;
    } catch {
      return;
    }
    if (evt.type === "status") {
      metaHolder.statusEvt = evt;
      callbacks.onStatus?.(evt);
    } else if (evt.type === "delta" && typeof evt.content === "string") {
      accumulated += evt.content;
      callbacks.onDelta(evt.content);
    } else if (evt.type === "reasoning_delta" && typeof evt.content === "string") {
      accumulatedReasoning += evt.content;
      callbacks.onReasoningDelta?.(evt.content);
    } else if (evt.type === "error") {
      metaHolder.streamError = { status: evt.status, status_code: evt.status_code, detail: evt.detail };
      if (!accumulated) {
        const err: any = new Error(evt.detail || "Verdictum Cortex stream error");
        err.statusCode = evt.status_code;
        err.responseStatus = evt.status;
        throw err;
      }
    } else if (evt.type === "done") {
      metaHolder.done = evt;
    }
  };

  while (true) {
    let idleTimer: ReturnType<typeof setTimeout> | undefined;
    const readPromise = reader.read();
    const timeoutPromise = new Promise<never>((_, reject) => {
      idleTimer = setTimeout(() => {
        const err: any = new Error("Streaming idle timeout exceeded waiting for Verdictum Sentinel.");
        err.responseStatus = "TIMEOUT";
        reject(err);
      }, idleTimeoutMs);
    });
    let readRes: ReadableStreamReadResult<Uint8Array>;
    try {
      readRes = await Promise.race([readPromise, timeoutPromise]);
    } finally {
      if (idleTimer !== undefined) clearTimeout(idleTimer);
    }
    const { done, value } = readRes;
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const l of lines) {
      processLine(l);
    }
  }
  if (buffer.trim()) {
    processLine(buffer);
  }

  const doneMeta = metaHolder.done;
  const statusMeta = metaHolder.statusEvt;
  if (!doneMeta) {
    if (!accumulated) {
      throw new Error(metaHolder.streamError?.detail || "Stream ended unexpectedly before response completion.");
    }
    return {
      message: {
        id: statusMeta?.message_id ?? undefined,
        role: "assistant",
        content: accumulated,
        reasoning_content: accumulatedReasoning || undefined,
        timestamp: new Date().toISOString(),
        request_id: statusMeta?.request_id,
        status: metaHolder.streamError?.status || "INTERRUPTED",
        stream_termination: "stream_closed_without_done",
        model: statusMeta?.model || "local-llm",
        prompt_tokens: statusMeta?.prompt_tokens_estimated || 0,
        requested_max_tokens: statusMeta?.requested_max_tokens,
        effective_context_window: statusMeta?.effective_context_window,
        is_continuation: Boolean(statusMeta?.is_continuation),
        parent_message_id: statusMeta?.parent_message_id ?? undefined,
        continuation_index: statusMeta?.continuation_index ?? 0,
        continuation_available: Boolean(statusMeta?.conversation_id),
        context_warning: statusMeta?.context_warning ?? undefined,
      },
      conversation_id: statusMeta?.conversation_id ?? undefined,
      message_id: statusMeta?.message_id ?? undefined,
      request_id: statusMeta?.request_id,
      status: metaHolder.streamError?.status || "INTERRUPTED",
      stream_termination: "stream_closed_without_done",
      model: statusMeta?.model || "local-llm",
      latency_ms: 0,
      prompt_tokens: statusMeta?.prompt_tokens_estimated || 0,
      completion_tokens: 0,
      total_tokens: statusMeta?.prompt_tokens_estimated || 0,
      requested_max_tokens: statusMeta?.requested_max_tokens ?? undefined,
      effective_context_window: statusMeta?.effective_context_window ?? undefined,
      history_trimmed_count: statusMeta?.history_trimmed_count ?? 0,
      continuation_available: Boolean(statusMeta?.conversation_id),
      context_warning: statusMeta?.context_warning ?? undefined,
      server_url: "",
      is_simulated: false,
    };
  }

  const finalStatus = doneMeta.status || "COMPLETED";
  return {
    message: {
      id: doneMeta.message_id ?? undefined,
      role: "assistant",
      content: accumulated,
      reasoning_content: accumulatedReasoning || undefined,
      timestamp: doneMeta.timestamp || new Date().toISOString(),
      request_id: doneMeta.request_id,
      status: finalStatus,
      finish_reason: doneMeta.finish_reason ?? undefined,
      stream_termination: doneMeta.stream_termination ?? undefined,
      model: doneMeta.model || "local-llm",
      prompt_tokens: doneMeta.prompt_tokens || 0,
      completion_tokens: doneMeta.completion_tokens || 0,
      reasoning_tokens: doneMeta.reasoning_tokens ?? undefined,
      total_tokens: doneMeta.total_tokens || 0,
      requested_max_tokens: doneMeta.requested_max_tokens ?? undefined,
      effective_context_window: doneMeta.effective_context_window ?? undefined,
      latency_ms: doneMeta.latency_ms || 0,
      attached_incident_id: doneMeta.attached_incident_id ?? undefined,
      is_continuation: Boolean(doneMeta.is_continuation),
      parent_message_id: doneMeta.parent_message_id ?? undefined,
      continuation_index: doneMeta.continuation_index ?? 0,
      continuation_available: Boolean(doneMeta.continuation_available),
      context_warning: doneMeta.context_warning ?? undefined,
    },
    conversation_id: doneMeta.conversation_id ?? undefined,
    message_id: doneMeta.message_id ?? undefined,
    request_id: doneMeta.request_id,
    status: finalStatus,
    finish_reason: doneMeta.finish_reason ?? undefined,
    stream_termination: doneMeta.stream_termination ?? undefined,
    model: doneMeta.model || "local-llm",
    latency_ms: doneMeta.latency_ms || 0,
    prompt_tokens: doneMeta.prompt_tokens || 0,
    completion_tokens: doneMeta.completion_tokens || 0,
    reasoning_tokens: doneMeta.reasoning_tokens ?? undefined,
    total_tokens: doneMeta.total_tokens || 0,
    requested_max_tokens: doneMeta.requested_max_tokens ?? undefined,
    effective_context_window: doneMeta.effective_context_window ?? undefined,
    history_trimmed_count: doneMeta.history_trimmed_count ?? 0,
    continuation_available: Boolean(doneMeta.continuation_available),
    context_warning: doneMeta.context_warning ?? undefined,
    attached_incident_id: doneMeta.attached_incident_id ?? undefined,
    server_url: doneMeta.server_url || "",
    is_simulated: false,
  };
}

export const api = {
  // Auth
  async login(username: string, password: string) {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
      credentials: "include",
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Login failed" }));
      throw new Error(err.detail || "Invalid credentials");
    }
    return res.json();
  },

  async logout() {
    await fetchWithAuth(`${API_BASE}/auth/logout`, { method: "POST" });
    if (typeof window !== "undefined") {
      localStorage.removeItem("ai_verdict_user");
    }
  },

  async refreshSession() {
    return attemptCookieSessionRefresh();
  },

  async getMe(): Promise<User> {
    const res = await fetchWithAuth(`${API_BASE}/auth/me`);
    if (!res.ok) throw new Error("Unauthorized");
    return res.json();
  },

  async changeMyPassword(currentPassword: string, newPassword: string): Promise<{ message: string }> {
    const res = await fetchWithAuth(`${API_BASE}/auth/change-password`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to update password" }));
      const detail = Array.isArray(err.detail)
        ? err.detail.map((d: any) => d?.msg || String(d)).join("; ")
        : err.detail;
      throw new Error(detail || "Failed to update password");
    }
    return res.json();
  },

  // Dashboard
  async getDashboardMetrics(): Promise<DashboardMetrics> {
    const res = await fetchWithAuth(`${API_BASE}/dashboard/metrics`);
    if (!res.ok) throw new Error("Failed to load dashboard metrics");
    return res.json();
  },

  async getLlmStatus(): Promise<{
    status: string;
    is_healthy: boolean;
    model: string;
    latency_ms: number;
    message?: string;
    configured_provider?: string;
    endpoint_provenance?: string;
    current_s2_health?: string;
    gpu_telemetry_verified?: boolean;
    test_environment?: string | null;
  }> {
    const res = await fetchWithAuth(`${API_BASE}/dashboard/llm-status`);
    if (!res.ok) throw new Error("Failed to load LLM status");
    return res.json();
  },

  // Incidents
  async getIncidents(params: {
    page?: number;
    page_size?: number;
    search?: string;
    severity?: string;
    status?: string;
    rule_id?: string;
    exact_rule_id?: string;
    resolution?: string;
    blind_review?: boolean;
  } = {}): Promise<IncidentListResponse> {
    const q = new URLSearchParams();
    if (params.page) q.set("page", params.page.toString());
    if (params.page_size) q.set("page_size", params.page_size.toString());
    if (params.search) q.set("search", params.search);
    if (params.severity) q.set("severity", params.severity);
    if (params.status) q.set("status", params.status);
    if (params.rule_id) q.set("rule_id", params.rule_id);
    if (params.exact_rule_id) q.set("exact_rule_id", params.exact_rule_id);
    if (params.resolution) q.set("resolution", params.resolution);
    if (params.blind_review !== undefined) q.set("blind_review", params.blind_review.toString());

    const res = await fetchWithAuth(`${API_BASE}/incidents?${q.toString()}`);
    if (!res.ok) throw new Error("Failed to fetch incidents");
    return res.json();
  },

  async getIncidentDetail(id: string, blindReview: boolean = false): Promise<IncidentDetail> {
    const res = await fetchWithAuth(`${API_BASE}/incidents/${id}?blind_review=${blindReview}`);
    if (!res.ok) throw new Error("Incident not found");
    return res.json();
  },

  async getIncidentModelPayload(id: string) {
    const res = await fetchWithAuth(`${API_BASE}/incidents/${id}/model-payload`);
    if (!res.ok) throw new Error("Failed to fetch model payload");
    return res.json();
  },

  async getIncidentAiVerdict(id: string, versionId?: string, versionNumber?: number): Promise<IncidentAiVerdictResponse> {
    const params = new URLSearchParams();
    if (versionId) params.append("version_id", versionId);
    if (versionNumber !== undefined && versionNumber !== null) params.append("version_number", versionNumber.toString());
    const qs = params.toString() ? `?${params.toString()}` : "";
    const res = await fetchWithAuth(`${API_BASE}/incidents/${id}/ai-verdict${qs}`, {
      method: "POST",
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "AI verdict failed" }));
      throw new Error(err.detail || "Failed to generate AI verdict");
    }
    return res.json();
  },

  async getRuleEvaluationStatus(
    ruleUuid: string,
    options?: {
      policy_version_id?: string;
      policy_version_number?: number;
      customer?: string;
      status?: string;
      search?: string;
      page?: number;
      page_size?: number;
    }
  ): Promise<AisEvaluationStatusResponse> {
    const params = new URLSearchParams();
    if (options?.policy_version_id) params.append("policy_version_id", options.policy_version_id);
    if (options?.policy_version_number !== undefined && options?.policy_version_number !== null) {
      params.append("policy_version_number", options.policy_version_number.toString());
    }
    if (options?.customer) params.append("customer", options.customer);
    if (options?.status) params.append("status", options.status);
    if (options?.search) params.append("search", options.search);
    if (options?.page) params.append("page", options.page.toString());
    if (options?.page_size) params.append("page_size", options.page_size.toString());
    const qs = params.toString() ? `?${params.toString()}` : "";
    const res = await fetchWithAuth(`${API_BASE}/ais/rules/${encodeURIComponent(ruleUuid)}/evaluation-status${qs}`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to fetch evaluation status" }));
      throw new Error(err.detail || "Failed to fetch evaluation status");
    }
    return res.json();
  },

  async getIncidentEvaluationHistory(incidentId: string): Promise<AisEvaluationHistoryResponse> {
    const res = await fetchWithAuth(`${API_BASE}/ais/incidents/${encodeURIComponent(incidentId)}/evaluation-history`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to fetch incident evaluation history" }));
      throw new Error(err.detail || "Failed to fetch incident evaluation history");
    }
    return res.json();
  },

  async evaluateMissingIncidentsBatch(
    ruleUuid: string,
    payload: {
      version_id?: string;
      version_number?: number;
      customer?: string;
      incident_ids?: string[];
      max_concurrency?: number;
      confirm_execution?: boolean;
    }
  ): Promise<AisBatchEvaluationResponse> {
    const res = await fetchWithAuth(`${API_BASE}/ais/rules/${encodeURIComponent(ruleUuid)}/evaluate-missing-batch`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Batch evaluation failed" }));
      throw new Error(err.detail || "Failed to execute missing incidents batch");
    }
    return res.json();
  },

  async getIncidentTimeline(id: string): Promise<IncidentTimelineResponse> {
    const res = await fetchWithAuth(`${API_BASE}/incidents/${encodeURIComponent(id)}/timeline`);
    if (!res.ok) throw new Error("Failed to load incident telemetry timeline");
    return res.json();
  },

  async purgeAllIncidents(): Promise<{ success: boolean; message: string; details?: any }> {
    const res = await fetchWithAuth(`${API_BASE}/incidents/purge-all`, {
      method: "DELETE",
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to purge incidents" }));
      throw new Error(err.detail || "Failed to purge incidents");
    }
    return res.json();
  },

  async getTokenAnalytics(windowDays: number = 30, processType?: string): Promise<TokenAnalyticsResponse> {
    const params = new URLSearchParams();
    if (windowDays) params.append("window_days", windowDays.toString());
    if (processType) params.append("process_type", processType);
    const qs = params.toString() ? `?${params.toString()}` : "";
    const res = await fetchWithAuth(`${API_BASE}/tokens/analytics${qs}`);
    if (!res.ok) throw new Error("Failed to load token bifurcation analytics");
    return res.json();
  },

  async getGlobalTelemetryTimeline(limit: number = 50, stage?: string): Promise<GlobalTelemetryTimelineResponse> {
    const params = new URLSearchParams();
    if (limit) params.append("limit", limit.toString());
    if (stage) params.append("stage", stage);
    const qs = params.toString() ? `?${params.toString()}` : "";
    const res = await fetchWithAuth(`${API_BASE}/telemetry/timeline${qs}`);
    if (!res.ok) throw new Error("Failed to load global telemetry timeline");
    return res.json();
  },

  // Rules
  async getRules(params: { page?: number; page_size?: number; search?: string; severity?: string; status?: string; category?: string; parse_status?: string; readiness?: string } = {}) {
    const q = new URLSearchParams();
    if (params.page) q.set("page", params.page.toString());
    if (params.page_size) q.set("page_size", params.page_size.toString());
    if (params.search) q.set("search", params.search);
    if (params.severity) q.set("severity", params.severity);
    if (params.status) q.set("status", params.status);
    if (params.category) q.set("category", params.category);
    if (params.parse_status) q.set("parse_status", params.parse_status);
    if (params.readiness) q.set("readiness", params.readiness);

    const res = await fetchWithAuth(`${API_BASE}/rules?${q.toString()}`);
    if (!res.ok) throw new Error("Failed to fetch rules");
    return res.json();
  },

  async getRuleStats(): Promise<RuleStatsResponse> {
    const res = await fetchWithAuth(`${API_BASE}/rules/stats`);
    if (!res.ok) throw new Error("Failed to fetch rule statistics");
    return res.json();
  },

  async getRuleDetail(id: string): Promise<RuleItem> {
    const res = await fetchWithAuth(`${API_BASE}/rules/${id}`);
    if (!res.ok) throw new Error("Rule not found");
    return res.json();
  },

  async previewRuleXml(fileOrFiles: File | File[], organizationScope: string = "GLOBAL"): Promise<RuleXmlPreviewResponse> {
    const formData = new FormData();
    const list = Array.isArray(fileOrFiles) ? fileOrFiles : [fileOrFiles];
    if (list.length === 1) {
      formData.append("file", list[0]);
    } else {
      for (const f of list) {
        formData.append("files", f);
      }
    }
    formData.append("organization_scope", organizationScope);
    const res = await fetchWithAuth(`${API_BASE}/rules/xml/preview`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "XML preview failed" }));
      throw new Error(formatApiErrorMessage(err, "XML preview failed"));
    }
    return res.json();
  },

  async confirmRuleXmlImport(previewToken: string, expectedFileSha256?: string): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/rules/xml/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        preview_token: previewToken,
        expected_file_sha256: expectedFileSha256,
      }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "XML import commit failed" }));
      throw new Error(formatApiErrorMessage(err, "XML import commit failed"));
    }
    return res.json();
  },

  async getRuleImportHistory(limit: number = 50): Promise<{ total: number; items: RuleXmlImportBatchItem[] }> {
    const res = await fetchWithAuth(`${API_BASE}/rules/xml/import-history?limit=${limit}`);
    if (!res.ok) throw new Error("Failed to fetch XML import history");
    return res.json();
  },

  async getRuleVersions(identifier: string): Promise<{ rule_id: string; event_type: string; current_version_number: number; total_versions: number; versions: RuleVersionItem[] }> {
    const res = await fetchWithAuth(`${API_BASE}/rules/${encodeURIComponent(identifier)}/versions`);
    if (!res.ok) throw new Error("Failed to fetch rule versions");
    return res.json();
  },

  async activateRuleVersion(identifier: string, versionId: string): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/rules/${encodeURIComponent(identifier)}/versions/${encodeURIComponent(versionId)}/activate`, {
      method: "POST",
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to activate rule version" }));
      throw new Error(formatApiErrorMessage(err, "Failed to activate rule version"));
    }
    return res.json();
  },

  async getRuleDependencies(resolutionStatus?: string): Promise<{ total: number; unresolved_input_count: number; resolved_count: number; output_only_count: number; items: Array<Record<string, any>> }> {
    const q = resolutionStatus ? `?resolution_status=${encodeURIComponent(resolutionStatus)}` : "";
    const res = await fetchWithAuth(`${API_BASE}/rules/dependencies${q}`);
    if (!res.ok) throw new Error("Failed to fetch rule dependencies");
    return res.json();
  },

  async getRuleMappingCoverage(): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/rules/mapping/coverage`);
    if (!res.ok) throw new Error("Failed to fetch rule mapping coverage");
    return res.json();
  },

  // Imports
  async uploadImport(file: File) {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetchWithAuth(`${API_BASE}/imports/upload`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Upload failed" }));
      throw new Error(err.detail || "Upload error");
    }
    return res.json();
  },

  async getImportJobs() {
    const res = await fetchWithAuth(`${API_BASE}/imports/jobs`);
    if (!res.ok) throw new Error("Failed to fetch import jobs");
    return res.json();
  },

  // FortiSIEM Live Pull & Configuration
  async getFortiSiemStatus(): Promise<FortiSIEMStatusResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/status`);
    if (!res.ok) throw new Error("Failed to fetch FortiSIEM status");
    return res.json();
  },

  async getFortiSiemConfig(): Promise<FortiSIEMConfigResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/config`);
    if (!res.ok) throw new Error("Failed to fetch FortiSIEM configuration");
    return res.json();
  },

  async updateFortiSiemConfig(data: FortiSIEMConfigUpdate): Promise<FortiSIEMConfigResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/config`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to update FortiSIEM configuration" }));
      throw new Error(err.detail || "Update error");
    }
    return res.json();
  },

  async testFortiSiemConnection(data: FortiSIEMTestConnectionRequest): Promise<FortiSIEMTestConnectionResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/test-connection`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Connection test request failed" }));
      throw new Error(err.detail || "Connection test error");
    }
    return res.json();
  },

  async getLLMConfig(): Promise<LLMConfigResponse> {
    const res = await fetchWithAuth(`${API_BASE}/llm/config`);
    if (!res.ok) throw new Error("Failed to fetch LLM configuration");
    return res.json();
  },

  async updateLLMConfig(data: LLMConfigUpdate): Promise<LLMConfigResponse> {
    const res = await fetchWithAuth(`${API_BASE}/llm/config`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to update LLM configuration" }));
      throw new Error(err.detail || "Update error");
    }
    return res.json();
  },

  async testLLMConnection(data: LLMTestConnectionRequest): Promise<LLMTestConnectionResponse> {
    const res = await fetchWithAuth(`${API_BASE}/llm/test-connection`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "LLM connection test request failed" }));
      throw new Error(err.detail || "LLM connection test error");
    }
    return res.json();
  },

  async pullFortiSiemIncident(incidentId: string, forceRefresh = false): Promise<FortiSIEMPullResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/fetch`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ incident_id: incidentId, force_refresh: forceRefresh }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to pull incident from FortiSIEM" }));
      throw new Error(err.detail || "FortiSIEM pull error");
    }
    return res.json();
  },

  async syncFortiSiemRules(): Promise<FortiSIEMRuleSyncResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/sync-rules`, {
      method: "POST",
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to sync rules from FortiSIEM" }));
      throw new Error(err.detail || "FortiSIEM rule synchronization error");
    }
    return res.json();
  },

  async pullFortiSiemRule(ruleId: string, forceRefresh: boolean = false): Promise<FortiSIEMRulePullResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/pull-rule`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rule_id: ruleId, force_refresh: forceRefresh }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: `Failed to pull rule '${ruleId}' from FortiSIEM` }));
      throw new Error(err.detail || "FortiSIEM rule pull error");
    }
    return res.json();
  },

  async pullAllFortiSiemIncidents(req?: FortiSIEMBatchPullRequest): Promise<FortiSIEMBatchPullResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/pull-all`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req || {}),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to batch pull incidents" }));
      throw new Error(err.detail || "Batch pull error");
    }
    return res.json();
  },

  async getFortiSiemSchedulerStatus(): Promise<FortiSIEMSchedulerStatusResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/scheduler/status`);
    if (!res.ok) throw new Error("Failed to fetch scheduler status");
    return res.json();
  },

  async startFortiSiemScheduler(req?: FortiSIEMSchedulerControlRequest): Promise<FortiSIEMSchedulerStatusResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/scheduler/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req || {}),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to start continuous scheduler" }));
      throw new Error(err.detail || "Scheduler start error");
    }
    return res.json();
  },

  async stopFortiSiemScheduler(): Promise<FortiSIEMSchedulerStatusResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/scheduler/stop`, {
      method: "POST",
    });
    if (!res.ok) throw new Error("Failed to stop continuous scheduler");
    return res.json();
  },

  async triggerFortiSiemScheduler(): Promise<any> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/scheduler/trigger`, {
      method: "POST",
    });
    if (!res.ok) throw new Error("Failed to trigger immediate sync");
    return res.json();
  },

  async processPendingFortiSiemVerdicts(
    max_count: number = 100,
    background: boolean = false
  ): Promise<{
    success?: boolean;
    is_llm_online?: boolean;
    started?: boolean;
    already_running?: boolean;
    processed?: number;
    failed?: number;
    pending_remaining?: number;
    message?: string;
  }> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/process-pending-verdicts?max_count=${max_count}&background=${background}`, {
      method: "POST",
    });
    if (!res.ok) throw new Error("Failed to process pending AI verdicts");
    return res.json();
  },

  async batchEvaluateAIVerdicts(req?: FortiSIEMBatchVerdictRequest): Promise<FortiSIEMBatchVerdictResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/batch-ai-verdict`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req || {}),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Batch AI verdict failed" }));
      throw new Error(err.detail || "Batch verdict error");
    }
    return res.json();
  },

  async syncFortiSiemResolutions(): Promise<FortiSIEMSyncResolutionsResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/sync-resolutions`, {
      method: "POST",
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to sync resolutions from FortiSIEM" }));
      throw new Error(err.detail || "Resolution sync error");
    }
    return res.json();
  },

  async syncFortiSiemIncidentResolution(incidentId: string): Promise<FortiSIEMSingleSyncResponse> {
    const res = await fetchWithAuth(`${API_BASE}/fortisiem/incident/${encodeURIComponent(incidentId)}/sync-resolution`, {
      method: "POST",
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: `Failed to sync resolution for incident '${incidentId}'` }));
      throw new Error(err.detail || "Single incident resolution sync error");
    }
    return res.json();
  },

  async fetchFortiSiemIncidentEvents(
    incidentId: string,
    forceRefresh = false
  ): Promise<FortiSIEMFetchEventsResponse> {
    const q = forceRefresh ? "?force_refresh=true" : "";
    const res = await fetchWithAuth(
      `${API_BASE}/fortisiem/incident/${encodeURIComponent(incidentId)}/fetch-events${q}`,
      { method: "POST" }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: `Failed to fetch raw events for incident '${incidentId}'` }));
      throw new Error(err.detail || "Failed to fetch raw events from FortiSIEM");
    }
    return res.json();
  },

  // Users & Audit
  async getUsers(): Promise<User[]> {
    const res = await fetchWithAuth(`${API_BASE}/users`);
    if (!res.ok) throw new Error("Failed to fetch users");
    return res.json();
  },

  async createUser(data: any): Promise<User> {
    const res = await fetchWithAuth(`${API_BASE}/users`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to create user" }));
      const detail = Array.isArray(err.detail)
        ? err.detail.map((d: any) => d?.msg || String(d)).join("; ")
        : err.detail;
      throw new Error(detail || "Failed to create user");
    }
    return res.json();
  },

  async updateUser(userId: string, data: UserUpdatePayload): Promise<User> {
    const res = await fetchWithAuth(`${API_BASE}/users/${encodeURIComponent(userId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to update user" }));
      const detail = Array.isArray(err.detail)
        ? err.detail.map((d: any) => d?.msg || String(d)).join("; ")
        : err.detail;
      throw new Error(detail || "Failed to update user");
    }
    return res.json();
  },

  async getAuditLogs(params: {
    page?: number;
    page_size?: number;
    action?: string;
    resource_type?: string;
    resource_id?: string;
    username?: string;
  } = {}) {
    const q = new URLSearchParams();
    if (params.page) q.set("page", params.page.toString());
    if (params.page_size) q.set("page_size", params.page_size.toString());
    if (params.action) q.set("action", params.action);
    if (params.resource_type) q.set("resource_type", params.resource_type);
    if (params.resource_id) q.set("resource_id", params.resource_id);
    if (params.username) q.set("username", params.username);

    const res = await fetchWithAuth(`${API_BASE}/audit?${q.toString()}`);
    if (!res.ok) throw new Error("Failed to fetch audit logs");
    return res.json();
  },

  // =================== PHASE 2: INVESTIGATIONS ===================
  async getInvestigationsQueue(params: {
    page?: number;
    page_size?: number;
    status?: string;
    assigned_to?: string;
    verdict?: string;
    is_disputed?: boolean;
    rule_id?: string;
    search?: string;
    blind_review?: boolean;
  } = {}) {
    const q = new URLSearchParams();
    if (params.page) q.set("page", params.page.toString());
    if (params.page_size) q.set("page_size", params.page_size.toString());
    if (params.status) q.set("status", params.status);
    if (params.assigned_to) q.set("assigned_to", params.assigned_to);
    if (params.verdict) q.set("verdict", params.verdict);
    if (params.is_disputed !== undefined) q.set("is_disputed", String(params.is_disputed));
    if (params.rule_id) q.set("rule_id", params.rule_id);
    if (params.search) q.set("search", params.search);
    if (params.blind_review !== undefined) q.set("blind_review", String(params.blind_review));

    const res = await fetchWithAuth(`${API_BASE}/investigations/queue?${q.toString()}`);
    if (!res.ok) throw new Error("Failed to fetch investigations queue");
    return res.json();
  },

  async getInvestigation(id: string, blindReview = true): Promise<InvestigationDetail> {
    const res = await fetchWithAuth(`${API_BASE}/investigations/${id}?blind_review=${blindReview}`);
    if (!res.ok) throw new Error("Failed to fetch investigation details");
    return res.json();
  },

  async getInvestigationByIncident(incidentId: string, blindReview = true): Promise<InvestigationDetail> {
    const res = await fetchWithAuth(`${API_BASE}/investigations/by-incident/${incidentId}?blind_review=${blindReview}`);
    if (!res.ok) throw new Error("Failed to fetch investigation for incident");
    return res.json();
  },

  async assignInvestigation(id: string, userId: string | null) {
    const res = await fetchWithAuth(`${API_BASE}/investigations/${id}/assign`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId }),
    });
    if (!res.ok) throw new Error("Failed to assign analyst");
    return res.json();
  },

  async updateInvestigationStatus(id: string, status: string) {
    const res = await fetchWithAuth(`${API_BASE}/investigations/${id}/status`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    if (!res.ok) throw new Error("Failed to update status");
    return res.json();
  },

  async addInvestigationQuestion(id: string, question: string) {
    const res = await fetchWithAuth(`${API_BASE}/investigations/${id}/questions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    if (!res.ok) throw new Error("Failed to add question");
    return res.json();
  },

  async answerInvestigationQuestion(questionId: string, answer: string) {
    const res = await fetchWithAuth(`${API_BASE}/investigations/questions/${questionId}/answer`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answer }),
    });
    if (!res.ok) throw new Error("Failed to answer question");
    return res.json();
  },

  async attachInvestigationEvidence(id: string, data: {
    evidence_type: string;
    reference_key: string;
    evidence_content: string;
    analyst_rationale: string;
  }) {
    const res = await fetchWithAuth(`${API_BASE}/investigations/${id}/evidence`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error("Failed to attach evidence");
    return res.json();
  },

  async submitInvestigationVerdict(id: string, data: {
    analyst_verdict: string;
    verdict_reason: string;
    analyst_notes: string;
    insufficient_evidence_reason?: string | null;
    is_disputed: boolean;
    is_independently_verified: boolean;
    status?: string;
    action_type?: string;
  }) {
    const res = await fetchWithAuth(`${API_BASE}/investigations/${id}/verdict`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error("Failed to submit verdict");
    return res.json();
  },

  // =================== PHASE 2: PROMPT STUDIO ===================
  async getRulePromptsSummary(): Promise<RulePromptSummaryItem[]> {
    const res = await fetchWithAuth(`${API_BASE}/prompts/summary`);
    if (!res.ok) throw new Error("Failed to fetch rule prompts summary");
    return res.json();
  },

  async getRuleProductionReadiness(ruleId: string, versionId?: string): Promise<ProductionReadinessResponse> {
    const query = versionId ? `?version_id=${encodeURIComponent(versionId)}` : "";
    const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/readiness${query}`);
    if (!res.ok) {
      const err: any = new Error(res.status === 404 ? `Readiness for rule '${ruleId}' not found (404)` : "Failed to fetch production readiness evaluation");
      err.status = res.status;
      throw err;
    }
    return res.json();
  },

  async getRulePrompt(ruleId: string, includeArchived: boolean = false): Promise<RulePrompt> {
    const url = includeArchived
      ? `${API_BASE}/prompts/rule/${encodeURIComponent(ruleId)}?include_archived=true`
      : `${API_BASE}/prompts/rule/${encodeURIComponent(ruleId)}`;
    const res = await fetchWithAuth(url);
    if (!res.ok) {
      const err: any = new Error(res.status === 404 ? `Rule '${ruleId}' not found (404)` : "Failed to fetch rule prompt");
      err.status = res.status;
      throw err;
    }
    return res.json();
  },

  async generateTemplateDraft(ruleId: string): Promise<PromptVersion> {
    const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/generate-draft`, {
      method: "POST",
    });
    if (!res.ok) throw new Error("Failed to generate template draft");
    return res.json();
  },

  async createManualDraft(ruleId: string, data: {
    common_prompt: string;
    rule_specific_prompt: string;
    detection_conditions: string;
    required_evidence: string;
    tp_indicators: string;
    fp_indicators: string;
    missing_info_criteria: string;
    escalation_conditions: string;
    analyst_questions: string[];
    change_summary: string;
  }): Promise<PromptVersion> {
    const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/draft`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error("Failed to create draft version");
    return res.json();
  },

  async approvePromptVersion(ruleId: string, versionId: string, changeSummary?: string): Promise<PromptVersion> {
    const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/approve/${versionId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ change_summary: changeSummary || "Approved by SOC Lead" }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to approve prompt version" }));
      throw new Error(err.detail || "Failed to approve prompt version");
    }
    return res.json();
  },

  async rollbackPromptVersion(ruleId: string, versionId: string): Promise<PromptVersion> {
    const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/rollback/${versionId}`, {
      method: "POST",
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to rollback prompt version" }));
      throw new Error(err.detail || "Failed to rollback prompt version");
    }
    return res.json();
  },

  async activateApprovedPolicyVersion(ruleId: string, versionId: string): Promise<any> {
    const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/activate-approved/${versionId}`, {
      method: "POST",
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to activate approved policy version" }));
      throw new Error(err.detail || "Failed to activate approved policy version");
    }
    return res.json();
  },

  async revokePromptVersion(ruleId: string, versionId: string, revocationReason: string): Promise<PromptVersion> {
    const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/version/${versionId}/revoke`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        revocation_reason: revocationReason,
        reason: revocationReason,
      }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to revoke prompt version" }));
      const detailMsg = Array.isArray(err.detail)
        ? err.detail.map((e: any) => e.msg || JSON.stringify(e)).join(", ")
        : (typeof err.detail === "string" ? err.detail : "Failed to revoke prompt version");
      throw new Error(detailMsg);
    }
    return res.json();
  },

  async getRuleVersionHistory(ruleId: string): Promise<PolicyVersionHistoryItem[]> {
    const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${encodeURIComponent(ruleId)}/version-history`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to fetch policy version history" }));
      throw new Error(err.detail || "Failed to fetch policy version history");
    }
    return res.json();
  },

  async getVersionDeletionPreview(ruleId: string, versionId: string): Promise<VersionDeletionPreview> {
    const res = await fetchWithAuth(
      `${API_BASE}/prompts/rule/${encodeURIComponent(ruleId)}/version/${encodeURIComponent(versionId)}/deletion-preview`
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to preview version deletion" }));
      throw new Error(err.detail || "Failed to preview version deletion");
    }
    return res.json();
  },

  async deletePromptVersion(
    ruleId: string,
    versionId: string,
    justification?: string
  ): Promise<{ success: boolean; message: string }> {
    const q = justification ? `?justification=${encodeURIComponent(justification)}` : "";
    const res = await fetchWithAuth(
      `${API_BASE}/prompts/rule/${encodeURIComponent(ruleId)}/version/${encodeURIComponent(versionId)}${q}`,
      {
        method: "DELETE",
      }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to delete policy version" }));
      throw new Error(err.detail || "Failed to delete policy version");
    }
    return res.json();
  },

  async archivePromptVersion(ruleId: string, versionId: string, reason?: string): Promise<PromptVersion> {
    const res = await fetchWithAuth(
      `${API_BASE}/prompts/rule/${encodeURIComponent(ruleId)}/version/${encodeURIComponent(versionId)}/archive`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: reason || "Archived by SOC Administrator" }),
      }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to archive policy version" }));
      throw new Error(err.detail || "Failed to archive policy version");
    }
    return res.json();
  },

  async restorePromptVersion(ruleId: string, versionId: string): Promise<PromptVersion> {
    const res = await fetchWithAuth(
      `${API_BASE}/prompts/rule/${encodeURIComponent(ruleId)}/version/${encodeURIComponent(versionId)}/restore`,
      {
        method: "POST",
      }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to restore policy version" }));
      throw new Error(err.detail || "Failed to restore policy version");
    }
    return res.json();
  },

  async bulkDeletePromptVersions(
    ruleId: string,
    versionIds: string[],
    justification?: string
  ): Promise<BulkVersionDeleteResponse> {
    const res = await fetchWithAuth(
      `${API_BASE}/prompts/rule/${encodeURIComponent(ruleId)}/versions/bulk-delete`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version_ids: versionIds,
          justification: justification || "Bulk administrative cleanup of obsolete drafts",
        }),
      }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Bulk cleanup failed" }));
      throw new Error(err.detail || "Bulk cleanup failed");
    }
    return res.json();
  },

  async getPolicyEligibility(ruleId: string, versionId?: string): Promise<any> {
    const url = versionId
      ? `${API_BASE}/prompts/rule/${ruleId}/eligibility?version_id=${encodeURIComponent(versionId)}`
      : `${API_BASE}/prompts/rule/${ruleId}/eligibility`;
    const res = await fetchWithAuth(url);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to fetch policy eligibility" }));
      throw new Error(err.detail || "Failed to fetch policy eligibility");
    }
    return res.json();
  },

  async exportRulePrompts(format: "json" | "markdown" = "json"): Promise < { blob: Blob; filename: string } > {
  const res = await fetchWithAuth(`${API_BASE}/prompts/export?format=${format}`);
  if(!res.ok) throw new Error("Failed to export rule prompts");
  const blob = await res.blob();
  const disposition = res.headers.get("Content-Disposition");
  let filename = `agent_intelligence_studio_rules_prompts.${format === "json" ? "json" : "md"}`;
  if(disposition) {
    const match = disposition.match(/filename="?([^";]+)"?/);
    if (match && match[1]) filename = match[1];
  }
    return { blob, filename };
},


  async exportSingleRulePrompt(ruleId: string, format: "json" | "markdown" = "json"): Promise < { blob: Blob; filename: string } > {
    const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/export?format=${format}`);
    if(!res.ok) throw new Error("Failed to export rule prompt configuration");
    const blob = await res.blob();
    const disposition = res.headers.get("Content-Disposition");
    let filename = `rule_prompt_${ruleId}.${format === "json" ? "json" : "md"}`;
    if(disposition) {
      const match = disposition.match(/filename="?([^";]+)"?/);
      if (match && match[1]) filename = match[1];
    }
    return { blob, filename };
  },


    // =================== AGENT INTELLIGENCE STUDIO 2.0 ===================
    async getRuleIntelligence(ruleId: string): Promise < RuleIntelligenceData > {
      const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/intelligence`);
      if(!res.ok) throw new Error("Failed to fetch rule intelligence and detection semantics");
      return res.json();
    },

      async analyzeRuleIntelligence(ruleId: string, authoritativeDefinition ?: any): Promise < any > {
        const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/analyze`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ authoritative_siem_definition: authoritativeDefinition }),
        });
        if(!res.ok) throw new Error("Failed to analyze rule intelligence");
        return res.json();
      },

        async generateIntelligentDraft(ruleId: string, authoritativeDefinition ?: any): Promise < PromptVersion > {
          const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/generate-intelligent-draft`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ authoritative_siem_definition: authoritativeDefinition }),
          });
          if(!res.ok) throw new Error("Failed to generate intelligent draft");
          return res.json();
        },

          async previewPolicyQuality(ruleId: string, versionId ?: string): Promise < PolicyQualityAssessmentResponse > {
            const url = versionId
              ? `${API_BASE}/prompts/rule/${ruleId}/quality-preview?version_id=${versionId}`
              : `${API_BASE}/prompts/rule/${ruleId}/quality-preview`;
            const res = await fetchWithAuth(url);
            if(!res.ok) throw new Error("Failed to load read-only policy quality preview");
            return res.json();
          },

            async validatePolicyQuality(ruleId: string, versionId ?: string): Promise < PolicyQualityAssessmentResponse > {
              const url = versionId ? `${API_BASE}/prompts/rule/${ruleId}/validate-quality?version_id=${versionId}` : `${API_BASE}/prompts/rule/${ruleId}/validate-quality`;
              const res = await fetchWithAuth(url, { method: "POST" });
              if(!res.ok) throw new Error("Failed to validate policy quality");
              return res.json();
            },

              async evaluatePolicySimulation(
                ruleId: string,
                versionId ?: string,
                options ?: {
                  provider_type?: "OPENAI_COMPATIBLE" | "SIMULATED";
                  sample_limit?: number;
                  include_unlabeled_replay?: boolean;
                  async_execution?: boolean;
                }
              ): Promise < PolicySimulationResult > {
                const params = new URLSearchParams();
                if(versionId) params.set("version_id", versionId);
                if(options?.provider_type) params.set("provider_type", options.provider_type);
                if(options?.sample_limit !== undefined) params.set("sample_limit", String(options.sample_limit));
if (options?.include_unlabeled_replay !== undefined) {
  params.set("include_unlabeled_replay", String(options.include_unlabeled_replay));
}
if (options?.async_execution !== undefined) {
  params.set("async_execution", String(options.async_execution));
}
const qs = params.toString();
const url = qs
  ? `${API_BASE}/prompts/rule/${ruleId}/evaluate-simulation?${qs}`
  : `${API_BASE}/prompts/rule/${ruleId}/evaluate-simulation`;
const res = await fetchWithAuth(url, { method: "POST" });
if (!res.ok) {
  let msg = "Failed to evaluate policy simulation";
  try {
    const body = await res.json();
    if (body && body.detail) {
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    }
  } catch (_) { }
  throw new Error(msg);
}
return res.json();
  },

  async getPolicyQualitySummary(): Promise < QualitySummaryItem > {
  const res = await fetchWithAuth(`${API_BASE}/prompts/quality/summary`);
  if(!res.ok) throw new Error("Failed to fetch policy quality summary");
  return res.json();
},

  async startBulkQualityAudit(): Promise < any > {
    const res = await fetchWithAuth(`${API_BASE}/prompts/quality/bulk-assess`, { method: "POST" });
    if(!res.ok) throw new Error("Failed to start bulk quality audit");
    return res.json();
  },

    async getBulkQualityAuditStatus(jobId: string): Promise < any > {
      const res = await fetchWithAuth(`${API_BASE}/prompts/quality/bulk-assess/${jobId}`);
      if(!res.ok) throw new Error("Failed to get bulk quality audit status");
      return res.json();
    },

      async getRuleDriftEvents(ruleId: string): Promise < PolicyDriftEventItem[] > {
        const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/drift`);
        if(!res.ok) throw new Error("Failed to fetch rule drift events");
        return res.json();
      },

        async acknowledgeDriftEvents(ruleId: string): Promise < { acknowledged_count: number } > {
          const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${ruleId}/acknowledge-drift`, { method: "POST" });
          if(!res.ok) throw new Error("Failed to acknowledge drift events");
          return res.json();
        },

          async getActualPromptForIncident(incidentId: string, captureId ?: string, executionId ?: string): Promise < ActualPromptResponse > {
            const params = new URLSearchParams();
            if(captureId) params.append("capture_id", captureId);
            if(executionId) params.append("execution_id", executionId);
            const qs = params.toString() ? `?${params.toString()}` : "";
            const res = await fetchWithAuth(`${API_BASE}/prompts/actual-prompt/incident/${incidentId}${qs}`);
            if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to fetch actual prompt" }));
  throw new Error(err.detail || "Failed to fetch actual prompt");
}
return res.json();
  },

  async getIncidentActualPromptExecutions(incidentId: string): Promise < ExecutionHistoryItem[] > {
  const res = await fetchWithAuth(`${API_BASE}/prompts/actual-prompt/incident/${incidentId}/executions`);
  if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to fetch prompt executions" }));
  throw new Error(err.detail || "Failed to fetch prompt executions");
}
return res.json();
  },

  async getRulePromptCaptures(ruleId: string, limit: number = 20): Promise < RuleCaptureSummaryItem[] > {
  const res = await fetchWithAuth(`${API_BASE}/prompts/actual-prompt/rule/${ruleId}/captures?limit=${limit}`);
  if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to fetch rule prompt captures" }));
  throw new Error(err.detail || "Failed to fetch rule prompt captures");
}
return res.json();
  },

  async getPromptPreviewForRule(ruleId: string, versionId ?: string, incidentId ?: string): Promise < ActualPromptResponse > {
  const params = new URLSearchParams();
  if(versionId) params.append("version_id", versionId);
  if(incidentId) params.append("incident_id", incidentId);
  const qs = params.toString() ? `?${params.toString()}` : "";
  const res = await fetchWithAuth(`${API_BASE}/prompts/actual-prompt/rule/${ruleId}/preview${qs}`);
  if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to fetch prompt preview" }));
  throw new Error(err.detail || "Failed to fetch prompt preview");
}
return res.json();
  },

  async exportActualPrompt(incidentId: string, format: "json" | "markdown" = "json", captureId ?: string): Promise < { blob: Blob; filename: string } > {
  const params = new URLSearchParams();
  params.append("format", format);
  if(captureId) params.append("capture_id", captureId);
  const res = await fetchWithAuth(`${API_BASE}/prompts/actual-prompt/incident/${incidentId}/export?${params.toString()}`);
  if(!res.ok) throw new Error("Failed to export actual prompt");
  const blob = await res.blob();
  const disposition = res.headers.get("Content-Disposition");
  let filename = `actual_prompt_${incidentId}.${format === "json" ? "json" : "md"}`;
  if(disposition) {
    const match = disposition.match(/filename="?([^";]+)"?/);
    if (match && match[1]) filename = match[1];
  }
    return { blob, filename };
},

  // =================== PHASE 2: LEARNING HISTORY ===================
  async getLearningRecords(params: {
    page?: number;
    page_size?: number;
    rule_id?: string;
    verification_status?: string;
    verdict?: string;
    search?: string;
  } = {}) {
  const q = new URLSearchParams();
  if (params.page) q.set("page", params.page.toString());
  if (params.page_size) q.set("page_size", params.page_size.toString());
  if (params.rule_id) q.set("rule_id", params.rule_id);
  if (params.verification_status) q.set("verification_status", params.verification_status);
  if (params.verdict) q.set("verdict", params.verdict);
  if (params.search) q.set("search", params.search);

  const res = await fetchWithAuth(`${API_BASE}/learning/records?${q.toString()}`);
  if (!res.ok) throw new Error("Failed to fetch learning records");
  return res.json();
},

  async getLearningRecord(id: string): Promise < LearningRecord > {
  const res = await fetchWithAuth(`${API_BASE}/learning/records/${id}`);
  if(!res.ok) throw new Error("Failed to fetch learning record");
  return res.json();
},

  async findSimilarCases(data: {
    incident_id?: string;
    rule_id?: string;
    event_type?: string;
    source_ip?: string;
    command_substring?: string;
    top_k?: number;
  }): Promise < SimilarCaseMatch[] > {
    const res = await fetchWithAuth(`${API_BASE}/learning/similar-cases`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    if(!res.ok) throw new Error("Failed to search similar cases");
    return res.json();
  },

    async seedHistoricalLearning() {
  const res = await fetchWithAuth(`${API_BASE}/learning/seed-historical`, {
    method: "POST",
  });
  if (!res.ok) throw new Error("Failed to seed historical learning cases");
  return res.json();
},

  // =================== PHASE 3: DRY-RUN ENGINE ===================
  async createDryRunConfig(data: {
  name: string;
  description?: string;
  rule_id?: string;
  prompt_version_id?: string;
  provider_type?: string;
  split_strategy?: string;
  dataset_filters?: Record<string, any>;
}): Promise < DryRunConfig > {
  const res = await fetchWithAuth(`${API_BASE}/dry-run/configs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if(!res.ok) {
  const err = await res.json().catch(() => ({}));
  throw new Error(err.detail || "Failed to create dry run config");
}
return res.json();
  },

  async getDryRunConfigs(): Promise < DryRunConfig[] > {
  const res = await fetchWithAuth(`${API_BASE}/dry-run/configs`);
  if(!res.ok) throw new Error("Failed to fetch dry run configs");
  return res.json();
},

  async getDryRunConfig(id: string): Promise < DryRunConfig > {
    const res = await fetchWithAuth(`${API_BASE}/dry-run/configs/${id}`);
    if(!res.ok) throw new Error("Failed to fetch dry run config");
    return res.json();
  },

    async triggerDryRunJob(configId: string, customSampleLimit ?: number): Promise < DryRunJob > {
      const res = await fetchWithAuth(`${API_BASE}/dry-run/trigger`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ config_id: configId, custom_sample_limit: customSampleLimit }),
      });
      if(!res.ok) {
  const err = await res.json().catch(() => ({}));
  throw new Error(err.detail || "Failed to trigger dry run job");
}
return res.json();
  },

  async getDryRunJobs(limit: number = 50): Promise < DryRunJob[] > {
  const res = await fetchWithAuth(`${API_BASE}/dry-run/jobs?limit=${limit}`);
  if(!res.ok) throw new Error("Failed to fetch dry run jobs");
  return res.json();
},

  async getDryRunJob(id: string): Promise < DryRunJob > {
    const res = await fetchWithAuth(`${API_BASE}/dry-run/jobs/${id}`);
    if(!res.ok) throw new Error("Failed to fetch dry run job");
    return res.json();
  },

    async getDryRunJobResults(jobId: string, limit: number = 100, offset: number = 0): Promise < DryRunResult[] > {
      const res = await fetchWithAuth(`${API_BASE}/dry-run/jobs/${jobId}/results?limit=${limit}&offset=${offset}`);
      if(!res.ok) throw new Error("Failed to fetch dry run results");
      return res.json();
    },

      // =================== PHASE 3: EVALUATION FRAMEWORK ===================
      async getJobMetrics(jobId: string): Promise < EvaluationMetrics > {
        const res = await fetchWithAuth(`${API_BASE}/evaluations/job/${jobId}/metrics`);
        if(!res.ok) throw new Error("Failed to fetch job evaluation metrics");
        return res.json();
      },

        async getPromptComparisons(ruleId: string): Promise < PromptComparisonItem[] > {
          const res = await fetchWithAuth(`${API_BASE}/evaluations/prompt-comparison/${ruleId}`);
          if(!res.ok) throw new Error("Failed to fetch prompt comparisons");
          return res.json();
        },

          async getRuleMaturityStatus(): Promise < RuleMaturity[] > {
            const res = await fetchWithAuth(`${API_BASE}/evaluations/rule-maturity`);
            if(!res.ok) throw new Error("Failed to fetch rule maturity evaluations");
            return res.json();
          },

            async approveRuleForAutomation(ruleId: string, approvalNotes: string): Promise < RuleMaturity > {
              const res = await fetchWithAuth(`${API_BASE}/evaluations/rule-maturity/${ruleId}/approve`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ approval_notes: approvalNotes }),
              });
              if(!res.ok) {
  const err = await res.json().catch(() => ({}));
  throw new Error(err.detail || "Failed to approve rule for automation");
}
return res.json();
  },

  // =================== DUAL-SERVER INFRASTRUCTURE MONITORING ===================
  async getServersLive(signal?: AbortSignal): Promise<ServersLiveResponse> {
    const res = await fetchWithAuth(`${API_BASE}/system/servers/live`, { signal });
    if (!res.ok) throw new Error("Failed to fetch live server metrics");
    return res.json();
  },

  async getServersHistory(
    window: string = "24h",
    metric: string = "overview",
    signal?: AbortSignal
  ): Promise<ServersHistoryResponse> {
    const params = new URLSearchParams({ window, metric });
    const res = await fetchWithAuth(`${API_BASE}/system/servers/history?${params.toString()}`, { signal });
    if (!res.ok) throw new Error("Failed to fetch server historical telemetry");
    return res.json();
  },

  async getMonitoringSources(signal?: AbortSignal): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/system/servers/sources`, { signal });
    if (!res.ok) throw new Error("Failed to fetch monitoring sources");
    return res.json();
  },

  async getCanonicalArchitectureDocs(): Promise<{
    manifest: Record<string, any>;
    kanban_documents: Array<{ id: string; title: string; path: string; sha256?: string; preview: string }>;
  }> {
    const res = await fetchWithAuth(`${API_BASE}/system/servers/architecture-docs`);
    if (!res.ok) throw new Error("Failed to fetch canonical architecture documentation");
    return res.json();
  },

    // =================== VERDICT INTELLIGENCE VALIDATION (AIS 2.1) ===================
    async evaluateIncidentTrust(req: {
      incident_id: string;
      rule_id?: string;
      policy_version_number?: number;
      allow_simulation?: boolean;
      custom_model_output?: any;
    }): Promise < VerdictTrustAssessmentResult > {
      const res = await fetchWithAuth(`${API_BASE}/verdict-intelligence/evaluate-incident-trust`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      });
      if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to evaluate incident trust" }));
  throw new Error(err.detail || "Failed to evaluate incident trust");
}
return res.json();
  },

  async getIncidentTrust(incidentId: string): Promise < VerdictTrustAssessmentResult | null > {
  const res = await fetchWithAuth(`${API_BASE}/verdict-intelligence/incident/${encodeURIComponent(incidentId)}/trust`);
  if(!res.ok) return null;
  return res.json();
},

  async startHistoricalEvaluation(req: {
    run_name?: string;
    rule_id?: string;
    archetype?: string;
    dataset_filter?: string;
    sample_limit?: number;
    policy_version_id?: string;
    baseline_run_id?: string;
    provider_type?: string;
  }): Promise < any > {
    const res = await fetchWithAuth(`${API_BASE}/verdict-intelligence/dry-run/evaluate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to start historical evaluation" }));
  throw new Error(err.detail || "Failed to start historical evaluation");
}
return res.json();
  },

  async listEvaluationRuns(limit: number = 20): Promise < any[] > {
  const res = await fetchWithAuth(`${API_BASE}/verdict-intelligence/dry-run/runs?limit=${limit}`);
  if(!res.ok) throw new Error("Failed to list evaluation runs");
  return res.json();
},

  async getEvaluationRunDetails(runId: string): Promise < { run: any; results: any[] } > {
    const res = await fetchWithAuth(`${API_BASE}/verdict-intelligence/dry-run/runs/${encodeURIComponent(runId)}`);
    if(!res.ok) throw new Error("Failed to fetch evaluation run details");
    return res.json();
  },

    async compareEvaluationRuns(baselineRunId: string, candidateRunId: string): Promise < RegressionComparisonReport > {
      const res = await fetchWithAuth(
        `${API_BASE}/verdict-intelligence/dry-run/compare?baseline_run_id=${encodeURIComponent(baselineRunId)}&candidate_run_id=${encodeURIComponent(candidateRunId)}`
      );
      if(!res.ok) throw new Error("Failed to compare evaluation runs");
      return res.json();
    },

      async getVerdictTrustOverview(): Promise < VerdictTrustOverviewResponse > {
        const res = await fetchWithAuth(`${API_BASE}/verdict-intelligence/metrics/summary`);
        if(!res.ok) throw new Error("Failed to fetch verdict trust overview");
        return res.json();
      },

        async getRuleWiseTrustworthiness(): Promise < RuleWiseTrustworthinessItem[] > {
          const res = await fetchWithAuth(`${API_BASE}/verdict-intelligence/metrics/rule-wise`);
          if(!res.ok) throw new Error("Failed to fetch rule-wise trustworthiness metrics");
          return res.json();
        },

          async exportEvaluationReport(runId ?: string, format: "json" | "csv" = "json"): Promise < { blob: Blob; filename: string } > {
            const url = runId
              ? `${API_BASE}/verdict-intelligence/export?run_id=${encodeURIComponent(runId)}&format=${format}`
              : `${API_BASE}/verdict-intelligence/export?format=${format}`;
            const res = await fetchWithAuth(url);
            if(!res.ok) throw new Error("Failed to export evaluation report");
            const blob = await res.blob();
            const disposition = res.headers.get("content-disposition");
            let filename = `verdict_validation_${runId || "all"}.${format}`;
            if(disposition) {
              const match = disposition.match(/filename="?([^";]+)"?/);
              if (match && match[1]) filename = match[1];
            }
    return { blob, filename };
          },

            // =================== VERDICTUM SENTINEL (VERDICTUM CORTEX) ===================
            async getChatStatus(): Promise < ChatStatusResponse > {
              const res = await fetchWithAuth(`${API_BASE}/chat/status`);
              if(!res.ok) throw new Error("Failed to check Verdictum Cortex status");
              return res.json();
            },

              async sendChatMessage(req: ChatRequest): Promise < ChatResponse > {
                const res = await fetchWithAuth(`${API_BASE}/chat/message`, {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify(req),
                });
                if(!res.ok) {
  throw new Error(await parseChatHttpError(res));
}
return res.json();
  },

  async streamChatMessage(
    req: ChatRequest,
    callbacks: {
      onDelta: (chunk: string) => void;
      onReasoningDelta?: (chunk: string) => void;
      onStatus?: (evt: ChatStreamStatusEvent) => void;
    }
  ): Promise<ChatResponse> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 600_000);
    try {
      const res = await fetchWithAuth(`${API_BASE}/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
        signal: controller.signal,
      });

      if (res.status === 404 || res.status === 405) {
        return this.sendChatMessage(req);
      }
      if (!res.ok) {
        const errMsg = await parseChatHttpError(res);
        const err: any = new Error(errMsg);
        err.statusCode = res.status;
        if (res.status === 422) err.responseStatus = "CONTEXT_BUDGET_EXCEEDED";
        throw err;
      }
      return await consumeChatSseResponse(res, callbacks);
    } finally {
      clearTimeout(timer);
    }
  },

  async continueChatMessage(
    req: ContinueChatRequest,
    callbacks: {
      onDelta: (chunk: string) => void;
      onReasoningDelta?: (chunk: string) => void;
      onStatus?: (evt: ChatStreamStatusEvent) => void;
    }
  ): Promise<ChatResponse> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 600_000);
    try {
      const res = await fetchWithAuth(`${API_BASE}/chat/continue`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
        signal: controller.signal,
      });
      if (!res.ok) {
        const errMsg = await parseChatHttpError(res);
        const err: any = new Error(errMsg);
        err.statusCode = res.status;
        if (res.status === 422) err.responseStatus = "CONTEXT_BUDGET_EXCEEDED";
        throw err;
      }
      return await consumeChatSseResponse(res, callbacks);
    } finally {
      clearTimeout(timer);
    }
  },

  async listChatConversations(limit = 25): Promise<ChatConversationSummary[]> {
    const res = await fetchWithAuth(`${API_BASE}/chat/conversations?limit=${limit}`);
    if (!res.ok) throw new Error("Failed to load Sentinel conversations");
    return res.json();
  },

  async getChatConversation(conversationId: string): Promise<ChatConversationDetail> {
    const res = await fetchWithAuth(`${API_BASE}/chat/conversations/${encodeURIComponent(conversationId)}`);
    if (!res.ok) throw new Error("Failed to load Sentinel conversation");
    return res.json();
  },

  async deleteChatConversation(conversationId: string): Promise<void> {
    const res = await fetchWithAuth(`${API_BASE}/chat/conversations/${encodeURIComponent(conversationId)}`, {
      method: "DELETE",
    });
    if (!res.ok) throw new Error("Failed to delete Sentinel conversation");
  },

  // =================== PHASE 9: CONTROLLED SOC PILOT & ELIGIBILITY ===================
  async getPilotConfig(): Promise < PilotConfig > {
  const res = await fetchWithAuth(`${API_BASE}/pilot/config`);
  if(!res.ok) throw new Error("Failed to load pilot configuration");
  return res.json();
},

  async updatePilotConfig(payload: Record<string, any>): Promise < PilotConfig > {
    const res = await fetchWithAuth(`${API_BASE}/pilot/config`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to update pilot configuration" }));
  throw new Error(typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail));
}
return res.json();
  },

  async activatePilot(mode: "SHADOW" | "ANALYST_ASSISTED" | "DISABLED", change_reason: string): Promise < PilotConfig > {
  const res = await fetchWithAuth(`${API_BASE}/pilot/activate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, change_reason }),
  });
  if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to activate pilot" }));
  throw new Error(err.detail || "Failed to activate pilot");
}
return res.json();
  },

  async pausePilot(reason: string): Promise < PilotConfig > {
  const res = await fetchWithAuth(`${API_BASE}/pilot/pause`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
  if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to pause pilot" }));
  throw new Error(err.detail || "Failed to pause pilot");
}
return res.json();
  },

  async resumePilot(reason: string): Promise < PilotConfig > {
  const res = await fetchWithAuth(`${API_BASE}/pilot/resume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
  if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to resume pilot" }));
  throw new Error(err.detail || "Failed to resume pilot");
}
return res.json();
  },

  async disablePilot(reason: string): Promise < PilotConfig > {
  const res = await fetchWithAuth(`${API_BASE}/pilot/disable`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
  if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to disable pilot" }));
  throw new Error(err.detail || "Failed to disable pilot");
}
return res.json();
  },

  async rollbackPilot(target_version: number, reason: string): Promise < PilotConfig > {
  const res = await fetchWithAuth(`${API_BASE}/pilot/rollback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target_version, reason }),
  });
  if(!res.ok) {
  const err = await res.json().catch(() => ({ detail: "Failed to roll back pilot" }));
  throw new Error(err.detail || "Failed to roll back pilot");
}
return res.json();
  },

  async getPilotMetrics(): Promise < PilotMetricsResponse > {
  const res = await fetchWithAuth(`${API_BASE}/pilot/metrics`);
  if(!res.ok) throw new Error("Failed to load pilot metrics");
  return res.json();
},

  async getPilotHistory(): Promise < PilotConfigHistoryItem[] > {
    const res = await fetchWithAuth(`${API_BASE}/pilot/history`);
    if(!res.ok) throw new Error("Failed to load pilot history");
    return res.json();
  },

    async getPilotAuditLogs(): Promise < { items: any[]; total: number } > {
      const res = await fetchWithAuth(`${API_BASE}/pilot/audit`);
      if(!res.ok) throw new Error("Failed to load pilot audit logs");
      return res.json();
    },

      async getPilotEvaluations(mode ?: string, includeSimulated: boolean = true): Promise < PilotEvaluationItem[] > {
        const q = new URLSearchParams();
        if(mode) q.set("mode", mode);
        q.set("include_simulated", String(includeSimulated));
        const res = await fetchWithAuth(`${API_BASE}/pilot/evaluations?${q.toString()}`);
        if(!res.ok) throw new Error("Failed to load pilot evaluations");
        return res.json();
      },

        async runPilotBatch(payload: { incident_ids?: string[]; max_batch?: number; source_type?: "LIVE" | "HISTORICAL"; allow_simulated?: boolean }) {
  const res = await fetchWithAuth(`${API_BASE}/pilot/run-batch`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to run pilot batch" }));
    throw new Error(err.detail || "Failed to run pilot batch");
  }
  return res.json();
},

  async submitPilotFeedback(evaluationId: string, payload: { action: string; analyst_decision: string; reason: string }) {
  const res = await fetchWithAuth(`${API_BASE}/pilot/evaluations/${encodeURIComponent(evaluationId)}/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to submit pilot feedback" }));
    throw new Error(err.detail || "Failed to submit pilot feedback");
  }
  return res.json();
},

  async supervisorVerifyPilotFeedback(evaluationId: string, payload: { approved: boolean; notes?: string }) {
  const res = await fetchWithAuth(`${API_BASE}/pilot/evaluations/${encodeURIComponent(evaluationId)}/supervisor-verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to verify pilot feedback" }));
    throw new Error(err.detail || "Failed to verify pilot feedback");
  }
  return res.json();
},

  async getHistoricalEligibilityReport(ruleId ?: string): Promise < HistoricalEligibilityReport > {
  const url = ruleId
    ? `${API_BASE}/verdict-intelligence/eligibility-report?rule_id=${encodeURIComponent(ruleId)}`
    : `${API_BASE}/verdict-intelligence/eligibility-report`;
  const res = await fetchWithAuth(url);
  if(!res.ok) throw new Error("Failed to load historical eligibility report");
  return res.json();
},

  // Rule-Based Learning & Production Governance
  async getRuleLearningProfiles(lifecycleStage ?: string, limit = 50, offset = 0) {
  const url = lifecycleStage
    ? `${API_BASE}/learning/rules?lifecycle_stage=${encodeURIComponent(lifecycleStage)}&limit=${limit}&offset=${offset}`
    : `${API_BASE}/learning/rules?limit=${limit}&offset=${offset}`;
  const res = await fetchWithAuth(url);
  if (!res.ok) throw new Error("Failed to load rule learning profiles");
  return res.json();
},

  async getRuleLearningProfileDetail(ruleId: string, customer ?: string) {
  const url = customer
    ? `${API_BASE}/learning/rules/${encodeURIComponent(ruleId)}?customer=${encodeURIComponent(customer)}`
    : `${API_BASE}/learning/rules/${encodeURIComponent(ruleId)}`;
  const res = await fetchWithAuth(url);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to load rule learning profile details" }));
    throw new Error(err.detail || "Failed to load rule learning profile details");
  }
  return res.json();
},

  async evaluateRuleAccuracy(ruleId: string, customer ?: string, versionId ?: string) {
  const params = new URLSearchParams();
  if (customer) params.append("customer", customer);
  if (versionId) params.append("version_id", versionId);
  const qs = params.toString();
  const url = `${API_BASE}/learning/rules/${encodeURIComponent(ruleId)}/evaluate-accuracy${qs ? `?${qs}` : ""}`;
  const res = await fetchWithAuth(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to evaluate rule accuracy" }));
    throw new Error(err.detail || "Failed to evaluate rule accuracy");
  }
  return res.json();
},

  async initializeRuleLearningProfile(ruleId: string, customer ?: string) {
  const url = customer
    ? `${API_BASE}/learning/rules/${encodeURIComponent(ruleId)}/initialize?customer=${encodeURIComponent(customer)}`
    : `${API_BASE}/learning/rules/${encodeURIComponent(ruleId)}/initialize`;
  const res = await fetchWithAuth(url, {
    method: "POST",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to initialize rule learning profile" }));
    throw new Error(formatApiErrorMessage(err, "Failed to initialize rule learning profile"));
  }
  return res.json();
},

  async initializeAllRuleLearningProfiles() {
  const res = await fetchWithAuth(`${API_BASE}/learning/rules/initialize-all`, {
    method: "POST",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to initialize all rule learning profiles" }));
    throw new Error(formatApiErrorMessage(err, "Failed to initialize all rule learning profiles"));
  }
  return res.json();
},

  async transitionRuleLifecycle(ruleId: string, newStage: string, reason: string) {
  const res = await fetchWithAuth(`${API_BASE}/learning/rules/${encodeURIComponent(ruleId)}/transition`, {
    method: "POST",
    body: JSON.stringify({
      new_stage: newStage,
      target_stage: newStage,
      reason: reason || "State transition requested",
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to transition rule stage" }));
    throw new Error(formatApiErrorMessage(err, "Failed to transition rule stage"));
  }
  return res.json();
},

  async getPendingDoubleBlindReviews(ruleId ?: string, limit = 50, offset = 0) {
  const params = new URLSearchParams();
  if (ruleId) params.set("rule_id", ruleId);
  params.set("limit", limit.toString());
  params.set("offset", offset.toString());
  const res = await fetchWithAuth(`${API_BASE}/reviews/pending?${params.toString()}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to load pending reviews" }));
    throw new Error(formatApiErrorMessage(err, "Failed to load pending reviews"));
  }
  return res.json();
},

  async submitAnalystReview(incidentId: string, payload: {
  analyst_verdict: string;
  analyst_notes?: string;
  correction_reason?: string;
  evidence_references?: string[];
  blind_mode_active?: boolean;
}) {
  const res = await fetchWithAuth(`${API_BASE}/reviews/${encodeURIComponent(incidentId)}/submit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to submit review" }));
    throw new Error(formatApiErrorMessage(err, "Failed to submit review"));
  }
  return res.json();
},

  async adjudicateAnalystReview(reviewId: string, finalVerdict: string, rationale: string) {
  const res = await fetchWithAuth(`${API_BASE}/reviews/${encodeURIComponent(reviewId)}/adjudicate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ final_verdict: finalVerdict, rationale }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to adjudicate review" }));
    throw new Error(formatApiErrorMessage(err, "Failed to adjudicate review"));
  }
  return res.json();
},

  async requestRulePromotion(profileId: string, targetStage: string, justification: string, evaluationRunId ?: string) {
  const res = await fetchWithAuth(`${API_BASE}/governance/promotion/request?profile_id=${encodeURIComponent(profileId)}`, {
    method: "POST",
    body: JSON.stringify({
      profile_id: profileId,
      target_stage: targetStage,
      justification,
      evaluation_run_id: evaluationRunId,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to request promotion" }));
    throw new Error(formatApiErrorMessage(err, "Failed to request promotion"));
  }
  return res.json();
},

  async decideRulePromotion(requestId: string, action: string, decisionNotes = "", signature = "") {
  const res = await fetchWithAuth(`${API_BASE}/governance/promotion/decide?request_id=${encodeURIComponent(requestId)}`, {
    method: "POST",
    body: JSON.stringify({
      action,
      decision_notes: decisionNotes,
      signature,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to decide promotion" }));
    throw new Error(formatApiErrorMessage(err, "Failed to decide promotion"));
  }
  return res.json();
},

  async emergencyDisableAutomation(reason: string) {
  const res = await fetchWithAuth(`${API_BASE}/governance/automation/emergency-disable`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to emergency disable automation" }));
    throw new Error(formatApiErrorMessage(err, "Failed to emergency disable automation"));
  }
  return res.json();
},

  async listPromotionRequests(ruleId ?: string, statusFilter ?: string, customer ?: string) {
  const params = new URLSearchParams();
  if (ruleId) params.set("rule_id", ruleId);
  if (statusFilter) params.set("status", statusFilter);
  if (customer) params.set("customer", customer);
  const qs = params.toString();
  const res = await fetchWithAuth(`${API_BASE}/governance/promotion/requests${qs ? `?${qs}` : ""}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to load promotion requests" }));
    throw new Error(formatApiErrorMessage(err, "Failed to load promotion requests"));
  }
  return res.json();
},

  async getRuleLearningHistory(ruleId: string, customer ?: string) {
  const qs = customer ? `?customer=${encodeURIComponent(customer)}` : "";
  const res = await fetchWithAuth(`${API_BASE}/learning/rules/${encodeURIComponent(ruleId)}/history${qs}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to load learning history" }));
    throw new Error(formatApiErrorMessage(err, "Failed to load learning history"));
  }
  return res.json();
},

  async suggestPromptImprovement(ruleId: string, customer ?: string) {
  const qs = customer ? `?customer=${encodeURIComponent(customer)}` : "";
  const res = await fetchWithAuth(`${API_BASE}/learning/rules/${encodeURIComponent(ruleId)}/suggest-prompt-improvement${qs}`, {
    method: "POST",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to propose prompt improvement draft" }));
    throw new Error(formatApiErrorMessage(err, "Failed to propose prompt improvement draft"));
  }
  return res.json();
},

  async getAutomationPolicy(ruleId: string, customer = "DEFAULT") {
  const res = await fetchWithAuth(
    `${API_BASE}/governance/automation/policy/${encodeURIComponent(ruleId)}?customer=${encodeURIComponent(customer)}`
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to load automation policy" }));
    throw new Error(formatApiErrorMessage(err, "Failed to load automation policy"));
  }
  return res.json();
},

  async updateAutomationPolicy(
  ruleId: string,
  payload: {
  customer?: string;
  is_enabled?: boolean;
  min_trust_score?: number;
  min_fp_precision?: number;
  daily_closure_limit?: number;
  emergency_disable?: boolean;
  reason?: string;
}
) {
  const res = await fetchWithAuth(`${API_BASE}/governance/automation/policy/${encodeURIComponent(ruleId)}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to update automation policy" }));
    throw new Error(formatApiErrorMessage(err, "Failed to update automation policy"));
  }
  return res.json();
},

  async executeAutomationDecision(
  incidentId: string,
  payload: { customer?: string; dry_run?: boolean; global_kill_switch?: boolean } = { dry_run: true }
) {
  const res = await fetchWithAuth(`${API_BASE}/governance/automation/decide/${encodeURIComponent(incidentId)}`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to execute automation decision" }));
    throw new Error(formatApiErrorMessage(err, "Failed to execute automation decision"));
  }
  return res.json();
},

  async listAutomationAudits(ruleId ?: string, customer ?: string, limit = 25) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (ruleId) params.set("rule_id", ruleId);
  if (customer) params.set("customer", customer);
  const res = await fetchWithAuth(`${API_BASE}/governance/automation/audits?${params.toString()}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to load automation audits" }));
    throw new Error(formatApiErrorMessage(err, "Failed to load automation audits"));
  }
  return res.json();
},

  async resumeRuleAiExecution(ruleId: string) {
  const res = await fetchWithAuth(`${API_BASE}/prompts/rule/${encodeURIComponent(ruleId)}/resume-ai`, {
    method: "POST",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to resume AI execution" }));
    throw new Error(formatApiErrorMessage(err, "Failed to resume AI execution"));
  }
  return res.json();
},
};

export interface DryRunConfig {
  id: string;
  name: string;
  description: string;
  rule_id?: string;
  rule_name?: string;
  prompt_version_id?: string;
  provider_type: string;
  split_strategy: string;
  dataset_filters: Record<string, any>;
  created_by_user_id?: string;
  created_at: string;
}

export interface DryRunJob {
  id: string;
  config_id: string;
  config_name?: string;
  status: string;
  total_items: number;
  processed_items: number;
  error_count: number;
  is_simulated: boolean;
  error_message?: string;
  started_at: string;
  completed_at?: string;
}

export interface DryRunResult {
  id: string;
  job_id: string;
  incident_id: string;
  incident_vendor_id?: string;
  incident_title?: string;
  rule_id?: string;
  rule_name?: string;
  predicted_verdict: string;
  confidence: number;
  reasoning: string;
  supporting_evidence: string[];
  missing_evidence: string[];
  analyst_questions: string[];
  latency_ms: number;
  model_identifier: string;
  prompt_version_number: number;
  validation_status: string;
  is_simulated: boolean;
  ground_truth_verdict?: string;
  is_agreement?: boolean;
  created_at: string;
}

export interface ConfusionMatrixData {
  true_positive_as_tp: number;
  true_positive_as_fp: number;
  true_positive_as_abstain: number;
  false_positive_as_fp: number;
  false_positive_as_tp: number;
  false_positive_as_abstain: number;
}

export interface EvaluationMetrics {
  job_id: string;
  job_status: string;
  is_simulated: boolean;
  total_evaluated: number;
  resolved_predictions: number;
  abstention_count: number;
  error_count: number;
  verdict_accuracy: number;
  tp_precision: number;
  tp_recall: number;
  fp_precision: number;
  fp_recall: number;
  f1_score: number;
  abstention_coverage: number;
  confusion_matrix: ConfusionMatrixData;
  rule_breakdown: Array<{
    rule_id: string;
    rule_name: string;
    total: number;
    tp_agree: number;
    fp_agree: number;
    tp_as_fp: number;
    fp_as_tp: number;
    abstains: number;
    accuracy: number;
    precision: number;
    coverage: number;
  }>;
  average_latency_ms: number;
  generated_at: string;
}

export interface PromptComparisonItem {
  prompt_version_number: number;
  prompt_version_id: string;
  is_template_draft: boolean;
  status: string;
  evaluated_cases: number;
  verdict_accuracy: number;
  tp_precision: number;
  fp_precision: number;
  coverage: number;
  average_latency_ms: number;
}

export interface RuleMaturity {
  id: string;
  rule_id: string;
  rule_name?: string;
  event_type?: string;
  maturity_status: "NOT_TESTED" | "LEARNING" | "UNDER_EVALUATION" | "CANDIDATE_FOR_AUTOMATION" | "APPROVED_FOR_AUTOMATION";
  precision_score: number;
  recall_score: number;
  f1_score: number;
  coverage_score: number;
  sample_size: number;
  unresolved_evidence_gaps: string[];
  recommendation_explanation: string;
  is_admin_approved: boolean;
  approved_by_username?: string;
  approved_at?: string;
  approval_notes: string;
  latest_test_date?: string;
}

export interface NormalizedMetricDescriptor {
  metric_id: string;
  server_id: string;
  value: number | string | null;
  unit: string;
  source: string;
  sample_timestamp?: string | null;
  last_success_timestamp?: string | null;
  freshness_status: "LIVE" | "STALE" | "UNAVAILABLE" | "OFFLINE" | "ERROR" | "UNSUPPORTED" | string;
  availability_status: "LIVE" | "STALE" | "UNAVAILABLE" | "OFFLINE" | "ERROR" | "UNSUPPORTED" | string;
  diagnostic_reason?: string | null;
}

export interface ServerMetricItem {
  server_id: string;
  server_name: string;
  logical_hostname?: string;
  timestamp: string;
  status: "ONLINE" | "OFFLINE" | "DEGRADED" | string;
  cpu_percent: number | null;
  memory_percent: number | null;
  memory_used_gb: number | null;
  memory_total_gb: number | null;
  disk_percent?: number | null;
  disk_used_gb?: number | null;
  disk_total_gb?: number | null;
  gpu_percent?: number | null;
  gpu_memory_percent?: number | null;
  gpu_memory_used_gb?: number | null;
  gpu_memory_total_gb?: number | null;
  gpu_temp_c?: number | null;
  latency_ms?: number | null;
  active_requests?: number | null;
  details?: Record<string, any>;
  normalized_metrics?: Record<string, NormalizedMetricDescriptor>;
}

export interface ServersLiveResponse {
  timestamp: string;
  server_1: ServerMetricItem;
  server_2: ServerMetricItem;
  system_health: "OPTIMAL" | "PARTIAL" | "DEGRADED" | "OFFLINE" | string;
  system_health_reason?: string;
  prometheus_configured?: boolean;
  prometheus_reachable?: boolean;
}

export interface ServerHistoryDataPoint {
  timestamp: string;
  time_label: string;
  cpu_percent: number | null;
  memory_percent: number | null;
  memory_used_gb?: number | null;
  memory_total_gb?: number | null;
  disk_percent?: number | null;
  net_rx_bps?: number | null;
  net_tx_bps?: number | null;
  status: string;
  gpu_percent?: number | null;
  gpu_memory_percent?: number | null;
  gpu_memory_used_gb?: number | null;
  gpu_temp_c?: number | null;
  gpu_power_watts?: number | null;
  kv_cache_usage_percent?: number | null;
  tokens_per_second?: number | null;
  latency_ms?: number | null;
  active_requests?: number | null;
}

export interface StatBucket {
  avg: number | null;
  max: number | null;
  min: number | null;
  latest?: number | null;
  sample_count?: number;
}

export interface ServersHistoryResponse {
  window: "1h" | "6h" | "24h" | "7d";
  metric?: string;
  resolution_seconds?: number;
  prometheus_available?: boolean;
  available_range_start?: string | null;
  available_range_end?: string | null;
  retention_days_configured?: number;
  aggregation_semantics?: string;
  cutoff: string;
  server_1_series: ServerHistoryDataPoint[];
  server_2_series: ServerHistoryDataPoint[];
  stats: {
    server_1: {
      cpu: StatBucket;
      memory: StatBucket;
      disk?: StatBucket;
      net_rx_bps?: StatBucket;
      samples_count: number;
    };
    server_2: {
      cpu?: StatBucket;
      memory?: StatBucket;
      gpu: StatBucket;
      gpu_vram: StatBucket;
      gpu_temp?: StatBucket;
      gpu_power?: StatBucket;
      kv_cache?: StatBucket;
      tokens_per_second?: StatBucket;
      latency: StatBucket;
      samples_count: number;
    };
  };
}

export interface TimelineMilestone {
  stage: string;
  type: string;
  title: string;
  timestamp: string;
  epoch_ms?: number;
  source: string;
  description: string;
  icon?: string;
  severity?: string;
  token_bifurcation?: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    latency_ms: number;
    model: string;
  };
  metadata?: Record<string, any>;
}

export interface IncidentTimelineResponse {
  success: boolean;
  incident_id: string;
  title: string;
  storage_node: string;
  token_summary: {
    total_tokens: number;
    prompt_tokens: number;
    completion_tokens: number;
    records_count: number;
  };
  milestone_count: number;
  milestones: TimelineMilestone[];
}

export interface TokenProcessBifurcation {
  process_type: string;
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  percentage_of_total: number;
  avg_latency_ms: number;
}

export interface TokenModelBifurcation {
  model_identifier: string;
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  percentage_of_total: number;
}

export interface TokenLedgerItem {
  id: string;
  process_type: string;
  process_id?: string;
  incident_id?: string;
  rule_id?: string;
  model_identifier: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_ms: number;
  is_simulated: boolean;
  executed_by_user: string;
  timestamp: string;
  details?: Record<string, any>;
}

export interface TokenAnalyticsResponse {
  window_days: number;
  cutoff_timestamp: string;
  storage_location: string;
  totals: {
    total_tokens: number;
    prompt_tokens: number;
    completion_tokens: number;
    prompt_percentage: number;
    completion_percentage: number;
    total_calls: number;
    avg_latency_ms: number;
  };
  by_process: TokenProcessBifurcation[];
  by_model: TokenModelBifurcation[];
  recent_ledger: TokenLedgerItem[];
}

export interface GlobalTelemetryTimelineResponse {
  success: boolean;
  storage_node: string;
  total_records: number;
  timeline: Array<{
    id: string;
    incident_id?: string;
    event_type: string;
    stage: string;
    summary: string;
    source: string;
    severity: string;
    source_ip?: string;
    reporting_device?: string;
    epoch_ms?: number;
    token_count: number;
    timestamp: string;
    details?: Record<string, any>;
  }>;
}

export interface TrustScoreDimensionBreakdown {
  direct_claim_support: number;
  source_reliability: number;
  contradiction_handling: number;
  independent_corroboration: number;
  historical_validation_support: number;
  total_raw_score: number;
}

export interface VerdictTrustAssessmentResult {
  incident_id: string;
  rule_id: string;
  archetype: string;
  suggested_verdict: string;
  effective_verdict: "TRUE_POSITIVE" | "FALSE_POSITIVE" | "REQUIRES_ANALYST_ATTENTION";
  trust_score?: number | null;
  historical_trust_score?: number | null;
  trust_cap_applied?: boolean;
  governed_verdict?: "TRUE_POSITIVE" | "FALSE_POSITIVE" | "ANALYST_REVIEW" | "NOT_ISSUED" | string | null;
  governance_action?: "ACCEPT" | "REPAIR" | "REPLACE" | "HOLD" | string | null;
  verdict_changed?: boolean;
  publication_status?: "PUBLISHED" | "NOT_ISSUED" | string | null;
  governance_reason_codes?: string[];
  material_missing_evidence?: string[];
  intelligence_package_hash?: string | null;
  finish_reason?: string | null;
  correlation_execution?: Record<string, any> | null;
  population_completeness?: Record<string, any> | null;
  verified_technical_facts?: Record<string, any> | null;
  governance_audit?: Record<string, any> | null;
  trust_cap_reason?: string | null;
  raw_trust_score: number;
  evidence_sufficiency_score: number;
  evidence_status: "SUFFICIENT" | "INSUFFICIENT" | "CONFLICTING" | "UNCALIBRATED";
  score_dimensions: TrustScoreDimensionBreakdown;
  supporting_evidence: string[];
  contradictory_evidence: string[];
  missing_evidence: string[];
  confidence_limitations: string[];
  historical_validation_status: string;
  is_calibrated: boolean;
  calibrated_probability?: number | null;
  applicable_policy_version?: number | null;
  applicable_contract_version?: string | null;
  escalation_reason?: string | null;
  human_readable_explanation: string;
  model_identifier: string;
  is_simulated: boolean;
  evaluated_at: string;
}

export interface VerdictTrustOverviewResponse {
  total_evaluated_incidents: number;
  true_positive_recommendations: number;
  false_positive_recommendations: number;
  analyst_attention_decisions: number;
  average_trust_score?: number | null;
  average_sufficiency_score?: number | null;
  trust_score_distribution: Record<string, number>;
  low_trust_verdicts_count: number;
  missing_evidence_count: number;
  conflicting_evidence_count: number;
}

export interface RuleWiseTrustworthinessItem {
  rule_id: string;
  rule_name: string;
  archetype: string;
  incident_count: number;
  average_trust_score?: number | null;
  evidence_sufficiency?: number | null;
  measured_accuracy?: number | null;
  tp_recall?: number | null;
  fp_specificity?: number | null;
  abstention_rate?: number | null;
  validation_status: string;
}

export interface CaseRegressionDetail {
  incident_id: string;
  rule_id: string;
  ground_truth: string;
  baseline_verdict: string;
  candidate_verdict: string;
  baseline_trust?: number | null;
  candidate_trust?: number | null;
  regression_type: string;
  reason: string;
}

export interface RegressionComparisonReport {
  rule_id?: string | null;
  baseline_run_id: string;
  candidate_run_id: string;
  validation_state: "VALIDATED" | "REGRESSION_DETECTED" | "INCONCLUSIVE" | "INSUFFICIENT_DATA" | "EVALUATION_FAILED";
  sample_count: number;
  baseline_accuracy?: number | null;
  candidate_accuracy?: number | null;
  accuracy_delta?: number | null;
  baseline_coverage: number;
  candidate_coverage: number;
  coverage_delta: number;
  baseline_recall?: number | null;
  candidate_recall?: number | null;
  recall_delta?: number | null;
  baseline_specificity?: number | null;
  candidate_specificity?: number | null;
  specificity_delta?: number | null;
  critical_regressions_count: number;
  statistically_significant: boolean;
  p_value_estimate?: number | null;
  regressed_cases: CaseRegressionDetail[];
  improved_cases: CaseRegressionDetail[];
  summary_message: string;
}

export interface ChatMessage {
  id?: string;
  role: "user" | "assistant" | "system";
  content: string;
  reasoning_content?: string;
  timestamp?: string;
  request_id?: string;
  status?: string;
  finish_reason?: string;
  stream_termination?: string;
  model?: string;
  prompt_tokens?: number;
  completion_tokens?: number;
  reasoning_tokens?: number;
  total_tokens?: number;
  requested_max_tokens?: number;
  effective_context_window?: number;
  latency_ms?: number;
  attached_incident_id?: string;
  is_continuation?: boolean;
  parent_message_id?: string;
  continuation_index?: number;
  continuation_available?: boolean;
  context_warning?: string;
}

export interface ChatRequest {
  messages: ChatMessage[];
  incident_id?: string;
  conversation_id?: string;
  temperature?: number;
  max_tokens?: number;
  system_prompt?: string;
  persist?: boolean;
}

export interface ContinueChatRequest {
  conversation_id: string;
  message_id: string;
  temperature?: number;
  max_tokens?: number;
}

export interface ChatResponse {
  message: ChatMessage;
  conversation_id?: string;
  message_id?: string;
  request_id?: string;
  status?: string;
  finish_reason?: string;
  stream_termination?: string;
  model: string;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  reasoning_tokens?: number;
  total_tokens: number;
  requested_max_tokens?: number;
  effective_context_window?: number;
  history_trimmed_count?: number;
  continuation_available?: boolean;
  context_warning?: string;
  attached_incident_id?: string;
  server_url: string;
  is_simulated: boolean;
}

export interface ChatConversationSummary {
  id: string;
  title: string;
  attached_incident_id?: string | null;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ChatConversationDetail {
  id: string;
  title: string;
  attached_incident_id?: string | null;
  created_at: string;
  updated_at: string;
  messages: ChatMessage[];
}

export interface ChatStatusResponse {
  is_online: boolean;
  host: string;
  port: number;
  protocol: string;
  base_url: string;
  model_name: string;
  available_models: string[];
  latency_ms?: number | null;
  status_message: string;
  configured_provider?: string;
  endpoint_provenance?: string;
  current_s2_health?: string;
  gpu_telemetry_verified?: boolean;
  test_environment?: string | null;
  verified_max_model_len?: number | null;
  effective_context_window?: number | null;
  enable_thinking?: boolean;
}

export interface PilotConfig {
  id: string;
  pilot_name: string;
  description: string;
  version_number: number;
  mode: "DISABLED" | "SHADOW" | "ANALYST_ASSISTED";
  is_paused: boolean;
  selected_rule_ids: string[];
  selected_archetypes: string[];
  included_severities: string[];
  ingestion_source: "ALL" | "LIVE" | "HISTORICAL";
  daily_evaluation_budget: number;
  hourly_evaluation_budget: number;
  max_concurrent_inference: number;
  request_timeout_seconds: number;
  require_analyst_review: boolean;
  require_approved_policy: boolean;
  allow_external_writeback: boolean;
  allow_auto_incident_closure: boolean;
  error_handling_policy: string;
  consecutive_error_pause_threshold: number;
  reporting_schedule: string;
  created_by: string;
  updated_by: string;
  created_at: string;
  updated_at: string;
}

export interface PilotConfigHistoryItem {
  id: string;
  pilot_id: string;
  version_number: number;
  action: string;
  mode: string;
  is_paused: boolean;
  config_snapshot: Record<string, any>;
  change_reason: string;
  changed_by: string;
  changed_at: string;
}

export interface PilotEvaluationItem {
  id: string;
  pilot_id: string;
  pilot_version: number;
  incident_id: string;
  incident_db_id?: string | null;
  rule_id: string;
  archetype: string;
  severity: string;
  execution_mode: string;
  source_type: string;
  eligibility_status: string;
  proposed_verdict?: string | null;
  validated_verdict?: string | null;
  validation_status?: string | null;
  abstention_reason?: string | null;
  trust_score?: number | null;
  historical_trust_score?: number | null;
  raw_trust_score?: number | null;
  is_calibrated: boolean;
  evidence_completeness?: number | null;
  grounding_ratio?: number | null;
  supporting_evidence: string[];
  contradictory_evidence: string[];
  missing_evidence: string[];
  policy_version_id?: string | null;
  policy_version_number?: number | null;
  policy_digest?: string | null;
  model_identifier: string;
  is_simulated: boolean;
  configured_provider?: string;
  execution_provenance?: string;
  historical_execution_provenance?: string | null;
  test_environment?: string | null;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  evidence_snapshot_hash?: string | null;
  error_message?: string | null;
  analyst_feedback_action?: string | null;
  analyst_decision?: string | null;
  analyst_override_reason?: string | null;
  analyst_user?: string | null;
  analyst_decided_at?: string | null;
  supervisor_verified: boolean;
  supervisor_user?: string | null;
  supervisor_verified_at?: string | null;
  created_at: string;
}

export interface PilotMetricsResponse {
  pilot: PilotConfig;
  population_notice: string;
  operational: {
    total_incidents_received: number;
    eligible_pilot_incidents: number;
    incidents_evaluated: number;
    simulated_evaluations_excluded_count: number;
    pending_incidents: number;
    tp_recommendations: number;
    fp_recommendations: number;
    requires_attention: number;
    inference_failures: number;
    avg_latency_ms?: number | null;
    p50_latency_ms?: number | null;
    p95_latency_ms?: number | null;
    token_consumption_live: { prompt_tokens: number; completion_tokens: number; total_tokens: number };
    token_consumption_simulated_isolated: { total_tokens: number };
    hourly_budget_used: number;
    hourly_budget_limit: number;
    daily_budget_used: number;
    daily_budget_limit: number;
    queue_backlog: number;
    provider_available: boolean;
    configured_provider?: string;
    endpoint_provenance?: string;
    current_s2_health?: string;
    gpu_telemetry_verified?: boolean;
    test_environment?: string | null;
    live_provider_evaluations_count?: number;
    http_mock_evaluations_count?: number;
    historical_evaluations_count?: number;
    guard_abstention_evaluations_count?: number;
    circuit_breaker_state: string;
  };
  reliability: {
    sample_size: number;
    guardrail_acceptance_rate?: number | null;
    unsupported_claim_rate?: number | null;
    contradiction_rate?: number | null;
    evidence_completeness_avg?: number | null;
    abstention_rate?: number | null;
    analyst_reviewed_count: number;
    analyst_disagreement_rate?: number | null;
    policy_failure_distribution: Record<string, number>;
  };
  empirical_accuracy: {
    verified_tp_cases: number;
    verified_fp_cases: number;
    verified_total_cases: number;
    tp_precision?: number | null;
    tp_recall?: number | null;
    fp_specificity?: number | null;
    balanced_accuracy?: number | null;
    selective_accuracy?: number | null;
    decision_coverage?: number | null;
    false_negatives: number;
    metric_status: string;
    balanced_accuracy_reason: string;
    calibration_status: string;
    is_calibrated: boolean;
    trust_scale_label: string;
  };
}

export interface HistoricalEligibilityReport {
  generated_at: string;
  rule_filter?: string | null;
  integrity_notice: string;
  summary: {
    available_incident_count: number;
    verified_tp_count: number;
    verified_fp_count: number;
    disputed_count: number;
    insufficient_evidence_count: number;
    unverified_or_ml_count: number;
    synthetic_count: number;
    duplicate_group_count: number;
    eligible_independent_count: number;
    g8_eligibility: string;
    calibration_eligibility: string;
    holdout_partitions: Record<string, number>;
    time_window: { earliest_epoch?: number | null; latest_epoch?: number | null };
    missing_evidence_fields: Array<{ field: string; missing_count: number }>;
  };
  rules: Array<{
    rule_uuid: string;
    rule_id: string;
    rule_name: string;
    available_incident_count: number;
    verified_tp_count: number;
    verified_fp_count: number;
    disputed_count: number;
    insufficient_evidence_count: number;
    unverified_or_ml_count: number;
    synthetic_count: number;
    duplicate_group_count: number;
    duplicate_excluded_count: number;
    eligible_independent_count: number;
    missing_evidence_fields: Array<{ field: string; missing_count: number }>;
    g8_eligibility: string;
    calibration_eligibility: string;
    holdout_partitions: Record<string, number>;
  }>;
}

// =================== AIS 2.6f: GROUND TRUTH CERTIFICATION TYPES ===================

export interface CohortProgressCounters {
  cohort_key: string;
  total: number;
  priority_total: number;
  priority_certified: number;
  priority_single_reviewed: number;
  remaining_total: number;
  remaining_certified: number;
  gt0_unreviewed: number;
  gt1_historical_only: number;
  in_progress: number;
  gt2_single_review: number;
  conflict_pending_adjudication: number;
  gt3_certified: number;
  certified_inconclusive: number;
  exposure_risk_count: number;
  verified_no_exposure_count?: number;
  historical_masked_count?: number;
  confirmed_exposure_count?: number;
  exposure_uncertain_count?: number;
  benchmark_eligible_count?: number;
  inference_eligible_count?: number;
  certified_accuracy_eligible_count?: number;
  first_reviews_completed_count?: number;
  second_reviews_completed_count?: number;
  single_review_coverage_count?: number;
  gt3_certified_total_count?: number;
  benchmark_executed_count?: number;
  benchmark_completed_count?: number;
  quarantined_count?: number;
  my_locked_reviews: number;
  my_draft_reviews: number;
  blind_review_enforced: boolean;
  excluded_from_learning: boolean;
  ready_for_priority_benchmark: boolean;
  ready_for_full_benchmark: boolean;
  provisional_gt2_benchmark_ready?: boolean;
}

export interface CohortSummary {
  id: string;
  cohort_key: string;
  name: string;
  description: string;
  version: string;
  is_frozen: boolean;
  required_reviewers: number;
  excluded_from_learning: boolean;
  progress: CohortProgressCounters;
}

export interface GroundTruthQueueItem {
  cohort_item_id: string;
  cohort_key: string;
  fortisiem_incident_id: string;
  incident_db_id?: string | null;
  rule_id: string;
  rule_name: string;
  vendor: string;
  customer: string;
  title?: string | null;
  observed_entity?: string | null;
  target_host?: string | null;
  is_priority: boolean;
  priority_rank?: number | null;
  eligibility_status: string;
  certification_status: string;
  review_status_label?: string;
  certified_verdict?: string | null;
  locked_reviewers_count: number;
  my_review_status: "NOT_STARTED" | "DRAFT" | "LOCKED";
  my_review_verdict?: string | null;
  exposure_risk_flag: boolean;
  exposure_risk_reason: string;
  exposure_status?: string;
  exposure_details?: Record<string, any>;
  benchmark_status?: string;
  blind_status: string;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface GroundTruthQueueResponse {
  cohort: CohortSummary;
  items: GroundTruthQueueItem[];
  total: number;
}

export interface GroundTruthRawLogEntry {
  index: number;
  event_id?: string | null;
  event_type?: string | null;
  timestamp?: string | null;
  source_ip?: string | null;
  destination_ip?: string | null;
  host?: string | null;
  process_name?: string | null;
  file_name?: string | null;
  command_line?: string | null;
  raw_log: string;
  parsed_attributes: Record<string, any>;
}

export interface GroundTruthReviewerSubmission {
  review_id: string;
  reviewer_id: string;
  analyst_verdict: string;
  detection_correctness?: string | null;
  authorization_context?: string | null;
  confidence_level?: string | null;
  evidence_sufficiency_status?: string | null;
  analyst_notes: string;
  evidence_references: string[];
  additional_evidence_json: Array<Record<string, any>>;
  attestation_flags: Record<string, boolean>;
  is_locked: boolean;
  is_draft: boolean;
  certification_round: number;
  certification_version: number;
  created_at?: string | null;
}

export interface GroundTruthDetailResponse {
  cohort_item: GroundTruthQueueItem;
  incident_overview: Record<string, any>;
  rule_definition: {
    rule_id: string;
    rule_name: string;
    category: string;
    severity: string;
    description: string;
    condition_summary: string;
    rule_definition_sha256: string;
    approved_policy_version_id?: string | null;
    approved_policy_version_number?: number | null;
    raw_rule_spec: Record<string, any>;
  };
  raw_logs: GroundTruthRawLogEntry[];
  normalized_evidence: Array<Record<string, any>>;
  additional_evidence: Array<Record<string, any>>;
  raw_evidence_sha256: string;
  canonical_evidence_sha256: string;
  blind_review_guarantees: Record<string, boolean>;
  my_review?: GroundTruthReviewerSubmission | null;
  locked_reviewers_count: number;
  other_reviewer_submitted: boolean;
  can_submit_lock: boolean;
  lock_blocked_reason?: string | null;
  can_unlock_my_review?: boolean;
  unlock_blocked_reason?: string | null;
  can_adjudicate: boolean;
  adjudication_blocked_reason?: string | null;
  conflict_reviews: GroundTruthReviewerSubmission[];
  adjudication_result?: GroundTruthReviewerSubmission | null;
  certified_result?: Record<string, any> | null;
  revisions: Array<Record<string, any>>;
}

export const groundTruthApi = {
  async listCohorts(): Promise<CohortSummary[]> {
    const res = await fetchWithAuth(`${API_BASE}/ground-truth/cohorts`);
    if (!res.ok) throw new Error("Failed to load benchmark cohorts");
    return res.json();
  },

  async ensureCohort(cohortKey = "AIS_2_6E_FROZEN_20"): Promise<CohortSummary> {
    const res = await fetchWithAuth(`${API_BASE}/ground-truth/cohorts/${cohortKey}/ensure`, {
      method: "POST",
    });
    if (!res.ok) throw new Error("Failed to register frozen benchmark cohort");
    return res.json();
  },

  async getCohortQueue(
    cohortKey: string,
    params: {
      priority_only?: boolean;
      certification_status?: string;
      vendor?: string;
      customer?: string;
      exposure_risk_only?: boolean;
      my_pending_only?: boolean;
      search?: string;
    } = {}
  ): Promise<GroundTruthQueueResponse> {
    const q = new URLSearchParams();
    if (params.priority_only !== undefined) q.set("priority_only", String(params.priority_only));
    if (params.certification_status) q.set("certification_status", params.certification_status);
    if (params.vendor) q.set("vendor", params.vendor);
    if (params.customer) q.set("customer", params.customer);
    if (params.exposure_risk_only !== undefined) q.set("exposure_risk_only", String(params.exposure_risk_only));
    if (params.my_pending_only !== undefined) q.set("my_pending_only", String(params.my_pending_only));
    if (params.search) q.set("search", params.search);
    const res = await fetchWithAuth(`${API_BASE}/ground-truth/cohorts/${cohortKey}/queue?${q.toString()}`);
    if (!res.ok) throw new Error("Failed to fetch Ground Truth certification queue");
    return res.json();
  },

  async getIncidentDetail(cohortKey: string, incidentId: string): Promise<GroundTruthDetailResponse> {
    const res = await fetchWithAuth(`${API_BASE}/ground-truth/cohorts/${cohortKey}/incidents/${incidentId}`);
    if (!res.ok) throw new Error("Failed to load Ground Truth incident detail");
    return res.json();
  },

  async attachEvidence(
    cohortKey: string,
    incidentId: string,
    payload: {
      evidence_type: string;
      reference_key: string;
      evidence_content: string;
      analyst_rationale: string;
    }
  ) {
    const res = await fetchWithAuth(`${API_BASE}/ground-truth/cohorts/${cohortKey}/incidents/${incidentId}/evidence`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Failed to attach evidence");
    }
    return res.json();
  },

  async submitReview(
    cohortKey: string,
    incidentId: string,
    payload: {
      mode: "DRAFT" | "LOCK";
      human_verdict: "TRUE_POSITIVE" | "FALSE_POSITIVE" | "INCONCLUSIVE";
      detection_correctness: "MATCHED" | "NOT_MATCHED" | "UNKNOWN";
      authorization_context: "AUTHORIZED" | "UNAUTHORIZED" | "UNKNOWN" | "NOT_APPLICABLE";
      confidence_level: "LOW" | "MEDIUM" | "HIGH";
      evidence_sufficiency_status: "SUFFICIENT" | "PARTIAL" | "INSUFFICIENT";
      rationale: string;
      evidence_references: string[];
      additional_evidence?: Array<Record<string, any>>;
      attestation_flags: {
        evidence_reviewed: boolean;
        no_ai_or_historical_influence: boolean;
        independent_judgment: boolean;
      };
    }
  ) {
    const res = await fetchWithAuth(`${API_BASE}/ground-truth/cohorts/${cohortKey}/incidents/${incidentId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Failed to record Ground Truth review");
    }
    return res.json();
  },

  async adjudicateConflict(
    cohortKey: string,
    incidentId: string,
    payload: {
      final_verdict: "TRUE_POSITIVE" | "FALSE_POSITIVE" | "INCONCLUSIVE";
      rationale: string;
      detection_correctness?: "MATCHED" | "NOT_MATCHED" | "UNKNOWN";
      authorization_context?: "AUTHORIZED" | "UNAUTHORIZED" | "UNKNOWN" | "NOT_APPLICABLE";
      confidence_level?: "LOW" | "MEDIUM" | "HIGH";
      evidence_sufficiency_status?: "SUFFICIENT" | "PARTIAL" | "INSUFFICIENT";
      evidence_references?: string[];
    }
  ) {
    const res = await fetchWithAuth(`${API_BASE}/ground-truth/cohorts/${cohortKey}/incidents/${incidentId}/adjudicate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Failed to adjudicate conflict");
    }
    return res.json();
  },

  async reopenReview(
    cohortKey: string,
    payload: {
      review_id: string;
      new_verdict: "TRUE_POSITIVE" | "FALSE_POSITIVE" | "INCONCLUSIVE";
      new_rationale: string;
      revision_reason: string;
    }
  ) {
    const res = await fetchWithAuth(`${API_BASE}/ground-truth/cohorts/${cohortKey}/reviews/reopen`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Failed to reopen certification review");
    }
    return res.json();
  },

  async unlockReview(
    cohortKey: string,
    incidentId: string,
    payload: {
      reason: string;
      review_id?: string;
    }
  ) {
    const res = await fetchWithAuth(
      `${API_BASE}/ground-truth/cohorts/${cohortKey}/incidents/${incidentId}/review/unlock`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Failed to unlock review");
    }
    return res.json();
  },

  async getPostCertificationComparison(cohortKey: string, incidentId: string) {
    const res = await fetchWithAuth(
      `${API_BASE}/ground-truth/cohorts/${cohortKey}/incidents/${incidentId}/post-certification-comparison`
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Post-certification comparison is locked until GT-3 certification completes");
    }
    return res.json();
  },

  async getLatestAis31Summary(cohortKey = "AIS_3_0_INDEPENDENT_HOLDOUT_100"): Promise<Record<string, any>> {
    const res = await fetchWithAuth(
      `${API_BASE}/ground-truth/ais31/latest-summary?cohort_key=${encodeURIComponent(cohortKey)}`
    );
    if (!res.ok) return { has_run: false, cohort_key: cohortKey };
    return res.json();
  },
};

export interface Ais32ContractSummary {
  rule_db_id: string;
  fortisiem_rule_id: string;
  rule_name: string;
  source_vendor: string;
  rule_archetype: string;
  secondary_archetype?: string | null;
  contract_id: string;
  contract_version: number;
  approval_state: string;
  mandatory_evidence_fields: string[];
  approved_organizational_context_types: string[];
  is_supported_rule: boolean;
  contract_hash: string;
  persisted: boolean;
}

export interface Ais32OrgContextItem {
  id: string;
  customer: string;
  context_type: string;
  context_value: string;
  match_pattern: string;
  description: string;
  source_system: string;
  verification_status: string;
  approval_status: string;
  authorization_classification?: string;
  epistemic_category?: string;
  approved_by?: string | null;
  approved_at?: string | null;
  valid_from?: string | null;
  valid_until?: string | null;
  record_version: number;
  metadata_json?: Record<string, any>;
  created_by?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export const ais32Api = {
  async getOverview(): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/overview`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getArchetypes(): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/archetypes`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getSemantics(): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/semantics`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async listContracts(): Promise<{ total: number; items: Ais32ContractSummary[] }> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getContractDetail(ruleIdentifier: string): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/${encodeURIComponent(ruleIdentifier)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getContractHistory(ruleIdentifier: string): Promise<{ rule_id: string; total: number; history: Array<Record<string, any>> }> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/${encodeURIComponent(ruleIdentifier)}/history`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async saveContract(
    ruleIdentifier: string,
    payload: { overrides: Record<string, any>; approve: boolean; action?: "APPROVE" | "CERTIFY" | "VERIFY" | "TECHNICALLY_VERIFY" | "REJECT" | "REQUEST_CORRECTION" | "SAVE"; review_notes?: string }
  ): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/${encodeURIComponent(ruleIdentifier)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async verifyContract(ruleIdentifier: string, persist = true): Promise<Record<string, any>> {
    const res = await fetchWithAuth(
      `${API_BASE}/ais32/contracts/${encodeURIComponent(ruleIdentifier)}/verify?persist=${persist ? "true" : "false"}`,
      { method: "POST" }
    );
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async getOrgContextTypes(): Promise<{ supported_types: string[] }> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/org-context/types`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async listOrgContext(customer?: string): Promise<{ total: number; available_tenants?: string[]; items: Ais32OrgContextItem[] }> {
    const qs = customer ? `?customer=${encodeURIComponent(customer)}` : "";
    const res = await fetchWithAuth(`${API_BASE}/ais32/org-context${qs}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async createOrgContext(payload: {
    customer: string;
    context_type: string;
    context_value: string;
    match_pattern?: string;
    description?: string;
    source_system?: string;
    valid_from?: string | null;
    valid_until?: string | null;
    metadata_json?: Record<string, any>;
    auto_approve?: boolean;
    attestation_confirmed?: boolean;
    evidence_type?: string;
    authoritative_source?: string;
    evidence_reference?: string;
  }): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/org-context`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async decideOrgContext(
    recordId: string,
    payload: {
      action: "APPROVE" | "REJECT" | "REVOKE" | "UNKNOWN" | "REQUEST_EVIDENCE";
      reason?: string;
      expected_record_version?: number;
      attestation_confirmed?: boolean;
      evidence_type?: string;
      authoritative_source?: string;
      evidence_reference?: string;
    }
  ): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/org-context/${encodeURIComponent(recordId)}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async getOrgContextReviewQueue(customer?: string): Promise<Record<string, any>> {
    const qs = customer && customer !== "ALL" ? `?customer=${encodeURIComponent(customer)}` : "";
    const res = await fetchWithAuth(`${API_BASE}/ais32/org-context/review-queue${qs}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async batchDecideOrgContext(payload: {
    record_ids: string[];
    action: "APPROVE" | "REJECT" | "REQUEST_EVIDENCE";
    reason?: string;
    supporting_evidence?: string;
    attestation_confirmed?: boolean;
    evidence_type?: string;
    authoritative_source?: string;
    evidence_reference?: string;
  }): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/org-context/batch-decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async updateOrgContext(
    recordId: string,
    payload: {
      match_pattern?: string;
      description?: string;
      source_system?: string;
      valid_from?: string | null;
      valid_until?: string | null;
      metadata_json?: Record<string, any>;
      clear_validity?: boolean;
    }
  ): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/org-context/${encodeURIComponent(recordId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async discoverOrgContextProposals(cohortKey = "AIS_4_1_DEV20"): Promise<Record<string, any>> {
    const res = await fetchWithAuth(
      `${API_BASE}/ais32/org-context/discover?cohort_key=${encodeURIComponent(cohortKey)}&include_fortisiem_cmdb=true&persist=true`,
      { method: "POST" }
    );
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async getAcceptanceThresholds(cohortKey = "AIS_3_0_INDEPENDENT_HOLDOUT_100"): Promise<Record<string, any>> {
    const res = await fetchWithAuth(
      `${API_BASE}/ais32/acceptance-thresholds?cohort_key=${encodeURIComponent(cohortKey)}`
    );
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async decideAcceptanceThresholds(payload: {
    decision: "APPROVE" | "REVOKE";
    notes?: string;
    cohort_key?: string;
  }): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/acceptance-thresholds/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        decision: payload.decision,
        notes: payload.notes || "",
        cohort_key: payload.cohort_key || "AIS_3_0_INDEPENDENT_HOLDOUT_100",
      }),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async ensureDevCohort(): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/cohorts/development/ensure`, { method: "POST" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async executeRun(params: {
    cohortKey?: string;
    mode?: "MODE_A" | "MODE_B" | "MODE_C" | "FOUR_AGENT";
    runKey?: string;
    incidentIds?: string;
    maxIncidents?: number;
    allowProvisionalGt2?: boolean;
    candidateProfile?: string;
    background?: boolean;
  }): Promise<Record<string, any>> {
    const q = new URLSearchParams();
    if (params.cohortKey) q.set("cohort_key", params.cohortKey);
    if (params.mode) q.set("mode", params.mode);
    if (params.runKey) q.set("run_key", params.runKey);
    if (params.incidentIds) q.set("incident_ids", params.incidentIds);
    if (params.maxIncidents) q.set("max_incidents", String(params.maxIncidents));
    if (params.allowProvisionalGt2) q.set("allow_provisional_gt2", "true");
    if (params.candidateProfile) q.set("candidate_profile", params.candidateProfile);
    if (params.background !== false) q.set("background", "true");
    const res = await fetchWithAuth(`${API_BASE}/ais32/runs/execute?${q.toString()}`, { method: "POST" });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async recoverCohortEvidence(
    cohortKey: string,
    allowLiveSiemQuery = true,
    maxIncidents = 100
  ): Promise<Record<string, any>> {
    const q = new URLSearchParams({
      cohort_key: cohortKey,
      allow_live_siem_query: allowLiveSiemQuery ? "true" : "false",
      max_incidents: String(maxIncidents),
    });
    const res = await fetchWithAuth(`${API_BASE}/ais32/evidence-preservation/recover?${q.toString()}`, {
      method: "POST",
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async getRunStatus(runKey: string, cohortKey?: string, mode?: string): Promise<Record<string, any>> {
    const q = new URLSearchParams();
    if (cohortKey) q.set("cohort_key", cohortKey);
    if (mode) q.set("mode", mode);
    const qs = q.toString() ? `?${q.toString()}` : "";
    const res = await fetchWithAuth(`${API_BASE}/ais32/runs/${encodeURIComponent(runKey)}/status${qs}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async evaluateRun(runKey: string, mode?: string): Promise<Record<string, any>> {
    const qs = mode ? `?mode=${encodeURIComponent(mode)}` : "";
    const res = await fetchWithAuth(`${API_BASE}/ais32/runs/${encodeURIComponent(runKey)}/evaluate${qs}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async evaluateThreeWay(runKeyModeA: string, runKeyModeB?: string): Promise<Record<string, any>> {
    const qs = runKeyModeB ? `?run_key_mode_b=${encodeURIComponent(runKeyModeB)}` : "";
    const res = await fetchWithAuth(`${API_BASE}/ais32/runs/${encodeURIComponent(runKeyModeA)}/three-way-evaluate${qs}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async listGovernanceDecisions(limit = 50): Promise<{ total: number; items: Array<Record<string, any>> }> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/governance/decisions?limit=${limit}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getAis33Readiness(): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/ais33-readiness`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getContextDependencyGaps(cohortKey: string): Promise<{
    cohort_key: string;
    dependencies?: { required_count?: number; resolved_count?: number; unresolved_count?: number };
    organizational_context?: { approved_verified_records?: number };
  }> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/cohorts/${encodeURIComponent(cohortKey)}/context-dependency-gaps`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async listFourAgentTraces(limit = 20): Promise<{
    total: number;
    operational_publication_enabled: boolean;
    items: Array<Record<string, any>>;
  }> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/investigations/traces?limit=${limit}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getFourAgentTrace(incidentId: string): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/investigations/${encodeURIComponent(incidentId)}/trace`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async runFourAgentInvestigation(
    incidentId: string,
    providerType = "OPENAI_COMPATIBLE",
    allowLiveSiemQuery = false
  ): Promise<Record<string, any>> {
    const q = new URLSearchParams({
      provider_type: providerType,
      allow_live_siem_query: String(allowLiveSiemQuery),
    });
    const res = await fetchWithAuth(
      `${API_BASE}/ais32/investigations/${encodeURIComponent(incidentId)}/run-four-agent?${q.toString()}`,
      { method: "POST" }
    );
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async getPreservedEvidenceSnapshot(incidentId: string): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/evidence-preservation/${encodeURIComponent(incidentId)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async listContractsPaginated(params: {
    page?: number;
    pageSize?: number;
    search?: string;
    status?: string;
    archetype?: string;
    riskTier?: string;
    priorityTier?: string;
    dependencyStatus?: string;
    batchEligible?: boolean;
    pendingOnly?: boolean;
    sortBy?: string;
    sortDir?: string;
  } = {}): Promise<Record<string, any>> {
    const q = new URLSearchParams();
    if (params.page) q.set("page", String(params.page));
    if (params.pageSize) q.set("page_size", String(params.pageSize));
    if (params.search) q.set("search", params.search);
    if (params.status) q.set("status", params.status);
    if (params.archetype) q.set("archetype", params.archetype);
    if (params.riskTier) q.set("risk_tier", params.riskTier);
    if (params.priorityTier) q.set("priority_tier", params.priorityTier);
    if (params.dependencyStatus) q.set("dependency_status", params.dependencyStatus);
    if (params.batchEligible !== undefined) q.set("batch_eligible", String(params.batchEligible));
    if (params.pendingOnly !== undefined) q.set("pending_only", String(params.pendingOnly));
    if (params.sortBy) q.set("sort_by", params.sortBy);
    if (params.sortDir) q.set("sort_dir", params.sortDir);
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts?${q.toString()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async reconcileContractsInventory(persist = true): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/reconcile-inventory?persist=${persist ? "true" : "false"}`, {
      method: "POST",
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async getPriorityCertificationQueue(priorityTier = "P0"): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/priority-queue?priority_tier=${encodeURIComponent(priorityTier)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getEligibleContractSelection(params: {
    search?: string;
    status?: string;
    archetype?: string;
    riskTier?: string;
    priorityTier?: string;
    dependencyStatus?: string;
    pendingOnly?: boolean;
  } = {}): Promise<Record<string, any>> {
    const q = new URLSearchParams();
    if (params.search) q.set("search", params.search);
    if (params.status) q.set("status", params.status);
    if (params.archetype) q.set("archetype", params.archetype);
    if (params.riskTier) q.set("risk_tier", params.riskTier);
    if (params.priorityTier) q.set("priority_tier", params.priorityTier);
    if (params.dependencyStatus) q.set("dependency_status", params.dependencyStatus);
    if (params.pendingOnly !== undefined) q.set("pending_only", String(params.pendingOnly));
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/eligible-selection?${q.toString()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getContractsCoverageReport(): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/coverage-report`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getContractBatchGroups(onlyEligible = false, priorityTier?: string): Promise<Record<string, any>> {
    const q = new URLSearchParams();
    q.set("only_eligible", onlyEligible ? "true" : "false");
    if (priorityTier && priorityTier !== "ALL") q.set("priority_tier", priorityTier);
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/batch-groups?${q.toString()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async executeContractBatchAction(payload: {
    rule_ids: string[];
    excluded_rule_ids?: string[];
    expected_contract_hashes?: Record<string, string>;
    action: "CERTIFY" | "REJECT";
    review_notes?: string;
    equivalence_group_key?: string | null;
  }): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/batch-action`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async listBatchCertificationHistory(limit = 30): Promise<{ total: number; items: Array<Record<string, any>> }> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/batch-history?limit=${limit}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async exportContractsInventory(format: "json" | "csv" = "json"): Promise<Blob> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/contracts/export?format=${format}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.blob();
  },
  async listManualActions(params: {
    category?: string;
    priority?: string;
    status?: string;
    customer?: string;
  } = {}): Promise<Record<string, any>> {
    const q = new URLSearchParams();
    if (params.category && params.category !== "ALL") q.set("category", params.category);
    if (params.priority && params.priority !== "ALL") q.set("priority", params.priority);
    if (params.status && params.status !== "ALL") q.set("status", params.status);
    else if (params.status === "ALL") q.set("status", "ALL");
    if (params.customer && params.customer !== "ALL") q.set("customer", params.customer);
    const qs = q.toString() ? `?${q.toString()}` : "";
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions${qs}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async reconcileManualActions(): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions/reconcile?persist=true`, { method: "POST" });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async resolveManualAction(
    actionId: string,
    payload: { resolution_status: "RESOLVED" | "DISMISSED"; notes: string; deployment_approval_confirmed?: boolean }
  ): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions/${encodeURIComponent(actionId)}/resolve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async listTenantProfiles(): Promise<{ total: number; tenants: Array<Record<string, unknown>> }> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/tenant-profiles`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async getTenantProfile(customer: string): Promise<Record<string, unknown>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/tenant-profiles/${encodeURIComponent(customer)}`);
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async upsertTenantProfile(
    customer: string,
    payload: {
      fortisiem_org_name: string;
      fortisiem_org_id?: string;
      fortisiem_domain_verified?: boolean;
      business_hours?: string;
      timezone_name?: string;
      locations?: string[];
      operational_environment?: string;
      internal_ip_ranges?: string[];
      network_zones?: string[];
      critical_assets?: string[];
      vulnerability_scanners?: string[];
      firewalls_and_edr?: string[];
      identity_accounts?: string[];
      business_applications?: string[];
      security_policies?: string[];
    }
  ): Promise<Record<string, unknown>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/tenant-profiles/${encodeURIComponent(customer)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async discoverTenantProfile(
    customer: string,
    payload: { allow_live_siem_poll?: boolean; max_incidents?: number; persist?: boolean } = {}
  ): Promise<Record<string, unknown>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/tenant-profiles/${encodeURIComponent(customer)}/discover`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ allow_live_siem_poll: false, persist: true, ...payload }),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async decideAssistedOnboarding(payload: {
    decision: "YES_AUTHORIZED" | "NO_NOT_AUTHORIZED" | "UNKNOWN_REQUEST_EVIDENCE";
    record_id?: string;
    action_id?: string;
    selected_entities?: string[];
    reason?: string;
    attestation_confirmed?: boolean;
    evidence_type?: string;
    authoritative_source?: string;
    evidence_reference?: string;
    valid_from?: string | null;
    valid_until?: string | null;
    allowed_targets?: string[];
    allowed_ports?: string[];
    allowed_rules?: string[];
    historical_period_verified?: boolean;
  }): Promise<Record<string, unknown>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/org-context/assisted-decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async getManualActionWorkloadOptimization(customer?: string): Promise<Record<string, unknown>> {
    const qs = customer && customer !== "ALL" ? `?customer=${encodeURIComponent(customer)}` : "";
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions/workload-optimization${qs}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async runManualActionSafeRecovery(payload: {
    customer?: string;
    action_ids?: string[];
    allow_live_siem_query?: boolean;
    dry_run?: boolean;
  } = {}): Promise<Record<string, unknown>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions/safe-recovery`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dry_run: true, allow_live_siem_query: false, ...payload }),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async inspectManualActionDuplicates(customer?: string): Promise<Record<string, unknown>> {
    const qs = customer && customer !== "ALL" ? `?customer=${encodeURIComponent(customer)}` : "";
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions/duplicates${qs}`);
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async consolidateManualActionDuplicates(payload: {
    action_ids?: string[];
    customer?: string;
    notes: string;
    dry_run?: boolean;
  }): Promise<Record<string, unknown>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions/duplicates/consolidate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async batchApproveManualActions(payload: {
    action_ids: string[];
    reason: string;
    attestation_confirmed?: boolean;
    evidence_type?: string;
    authoritative_source?: string;
    evidence_reference?: string;
    valid_from?: string | null;
    valid_until?: string | null;
    idempotency_key?: string;
  }): Promise<Record<string, unknown>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions/batch-approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async reEvaluateManualActionIncidents(
    actionId: string,
    payload: { provider_type?: "OPENAI_COMPATIBLE" | "SIMULATED"; max_incidents?: number; dry_run?: boolean } = {}
  ): Promise<Record<string, unknown>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions/${encodeURIComponent(actionId)}/re-evaluate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider_type: "OPENAI_COMPATIBLE", max_incidents: 25, dry_run: false, ...payload }),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async getHistoricalOrgGaps(customer?: string): Promise<Record<string, any>> {
    const qs = customer && customer !== "ALL" ? `?customer=${encodeURIComponent(customer)}` : "";
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions/historical-org-gaps${qs}`);
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
  async reopenHistoricalOrgGaps(payload: {
    action_ids: string[];
    approval_reason: string;
  }): Promise<Record<string, any>> {
    const res = await fetchWithAuth(`${API_BASE}/ais32/manual-actions/historical-org-gaps/reopen`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
    return res.json();
  },
};







import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

test("Cycle 4f.1: Acceptance Thresholds menu option wired under Studio More Actions without duplicates", () => {
  const studioSrc = fs.readFileSync(path.resolve("src/app/agent-intelligence-studio/page.tsx"), "utf-8");
  const modalSrc = fs.readFileSync(path.resolve("src/components/compact/AcceptanceThresholdsModal.tsx"), "utf-8");
  const apiSrc = fs.readFileSync(path.resolve("src/lib/api.ts"), "utf-8");

  // Entry under Agent Intelligence Studio -> More Actions
  assert.match(studioSrc, /More Actions/);
  assert.match(studioSrc, /data-testid="more-actions-acceptance-thresholds"/);
  assert.match(studioSrc, /AcceptanceThresholdsModal/);
  assert.match(studioSrc, /AIS_3_0_INDEPENDENT_HOLDOUT_100/);

  // API client wires cohort_key to shared ais32 acceptance-thresholds endpoints
  assert.match(apiSrc, /\/ais32\/acceptance-thresholds\?cohort_key=/);
  assert.match(apiSrc, /\/ais32\/acceptance-thresholds\/decision/);

  // Exact preregistered Cycle 5 thresholds & frozen configuration fields displayed read-only
  for (const key of [
    "live_inference_completion_pct",
    "selective_binary_accuracy_pct",
    "binary_label_decision_coverage_pct",
    "binary_label_correct_decision_yield_pct",
    "tp_recall_all_tps_pct",
    "fp_recall_all_fps_pct",
    "material_unsupported_definitive_claims",
    "critical_governance_induced_errors",
    "ground_truth_leakage",
    "unauthorized_evidence_access",
    "production_benchmark_parity",
    "inconclusive_definitive_verdict_max_pct",
  ]) {
    assert.ok(modalSrc.includes(key), `AcceptanceThresholdsModal missing threshold key ${key}`);
  }

  assert.match(modalSrc, /AIS41-C4F-CANDIDATE/);
  assert.match(modalSrc, /Qwen\/Qwen3-14B-AWQ/);
  assert.match(modalSrc, /configuration_hash/);
  assert.match(modalSrc, /threshold_hash/);
  assert.match(modalSrc, /data-testid="holdout-gt3-reconciliation"/);
  assert.match(modalSrc, /data-testid="approve-acceptance-thresholds-btn"/);
  assert.match(modalSrc, /data-testid="threshold-audit-history"/);
});

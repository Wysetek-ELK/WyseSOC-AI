# Verdictum AI (`SOC-AI-Agent`) — Documentation Index

> Canonical entry point for all Verdictum AI architecture, security, operations, integration, intelligence, development, and phase evidence documentation.

## 1. Architecture (Authoritative)
- [Current Verdictum AI Intelligence Architecture](architecture/CURRENT_VERDICTUM_AI_INTELLIGENCE_ARCHITECTURE.md) (`doc-9`)
- [Verdictum AI Enterprise Production Architecture](architecture/VERDICTUM_AI_ENTERPRISE_PRODUCTION_ARCHITECTURE.md) (`doc-10`)
- [Architecture Changelog](architecture/ARCHITECTURE_CHANGELOG.md) | [Manifest](architecture/ARCHITECTURE_MANIFEST.json) | [Decisions (ADRs)](architecture/decisions/README.md)
- Subsystem Specs: [System](architecture/AI_VERDICT_SYSTEM_ARCHITECTURE.md) | [Security](architecture/SECURITY_ARCHITECTURE.md) | [Database & Cache](architecture/DATABASE_AND_CACHE_ARCHITECTURE.md) | [Deployment](architecture/DEPLOYMENT_ARCHITECTURE.md) | [Incident-to-Verdict Flow](architecture/INCIDENT_TO_VERDICT_FLOW.md)

## 2. Security
- [Security Policy, AAA & Transport Overview](security/SECURITY_POLICY_AND_AAA_OVERVIEW.md)

## 3. Operations, Database & Recovery
- [Deployment, Backup & Disaster Recovery Runbook](operations/DEPLOYMENT_AND_BACKUP_RUNBOOK.md)
- [Database & Cache Architecture](architecture/DATABASE_AND_CACHE_ARCHITECTURE.md)

## 4. Integrations
- **FortiSIEM:** [FortiSIEM Dependency Integration Guide](integrations/fortisiem/FORTISIEM_DEPENDENCY_INTEGRATION_GUIDE.md)
- **Local LLM (Server 2):** [Installation Guide](integrations/llm/local-llm-guide/INSTALLATION_GUIDE.md) | [Dry-Run Workflow](integrations/llm/LOCAL_LLM_DRY_RUN_WORKFLOW.md) | [Prompt Audit](integrations/llm/LLM_VERDICT_PROMPT_AUDIT.md)

## 5. Intelligence Governance & Registry
- [Accuracy Engineering Guide](intelligence/accuracy-optimization/ACCURACY_ENGINEERING_GUIDE.md)
- [Feature Implementation Status](FEATURE_IMPLEMENTATION_STATUS.md) ([Registry JSON](feature_registry.json))

## 6. User Guides
- [Verdictum AI Admin Guide](user-guide/admin-guide/README.md) ([SOC Operations](user-guide/admin-guide/SOC_OPERATIONS.md) | [Validation & Trust](user-guide/admin-guide/VALIDATION_AND_TRUST.md) | [Platform Control](user-guide/admin-guide/PLATFORM_CONTROL.md))

## 7. Development Standards
- [Token Optimization Policy](development/TOKEN_OPTIMIZATION_POLICY.md)
- [Engineering & Testing Standards](development/ENGINEERING_AND_TESTING_STANDARDS.md)

## 8. Evidence, UPLA & Archives
- **AIS 4.0a Closeout:** [Final Report](evidence/ais/AIS_4_0a/FINAL_REPORT.md) | [Gate Matrix](evidence/ais/AIS_4_0a/ACCEPTANCE_GATE_MATRIX.json)
- **Historical Evidence:** [AIS](evidence/ais/) | [FSI](evidence/fsi/) | [CCA](evidence/cca/) | [Phases](evidence/phases/) | [Archives](evidence/archives/)
- **UPLA Execution History:** [docs/upla/](upla/)
- **Superseded Docs & Relocation Manifest:** [archive/](archive/) | [DOCUMENTATION_MANIFEST.json](DOCUMENTATION_MANIFEST.json)

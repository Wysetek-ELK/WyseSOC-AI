# AIS 4.2c — Error Analysis & Generalized Intelligence Improvements

## Generalized Failure Class Corrections (No Incident-ID Hardcoding)

| Error Pattern Class | Responsible Stage | Verification Status |
|---|---|---|
| POP3/IMAP internal auth distinction (5558, 5595 pattern) | `ModularVerdictValidator / DynamicPromptEngine` | `VERIFIED_OFFLINE_PYTEST` |
| UDP/137 NetBIOS multi-destination noise (11068 pattern) | `ModularVerdictValidator` | `VERIFIED_OFFLINE_PYTEST` |
| Restricted domestic inbound port 3389/22/445/1433 guard (6700 pattern) | `ModularVerdictValidator` | `VERIFIED_OFFLINE_PYTEST` |
| MISP IP derived canonical EV-* claim support (13002 pattern) | `AgentAnalyze + ModularVerdictValidator` | `VERIFIED_OFFLINE_PYTEST` |
| Collector delay vs NO_LOGS operational stoppage (11002 pattern) | `ModularVerdictValidator` | `VERIFIED_OFFLINE_PYTEST` |
| Single non-restricted zero-byte outbound deny FP (10425 pattern) + non-material secondary field tolerance (2990/11055) | `ModularVerdictValidator` | `VERIFIED_OFFLINE_PYTEST` |
| Ground-truth adjudication clarification (16135, 12450) | `GT3 Human Adjudicator (frozen labels untouched)` | `PENDING_OPTIONAL_HUMAN_ADJUDICATION` |

- Live paired Mode A → Mode B → Mode C McNemar transition analysis will be populated once Gate 1/2 deployment completes on Server 1 and live sequential GPU runs execute against Server 2 (`Qwen/Qwen3-14B-AWQ`).

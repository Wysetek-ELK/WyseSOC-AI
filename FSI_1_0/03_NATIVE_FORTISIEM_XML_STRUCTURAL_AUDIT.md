# 03 — Native FortiSIEM XML Structural Audit (`FSI 1.0`)

- **Phase:** `FSI 1.0` (Phase B)
- **Source Artifact:** `C:\Users\amits\Downloads\Rule (1).xml`
- **File Size:** `334,924` bytes
- **SHA-256:** `e1b5e108cdd4a7348d1fa7cc8f1c65c2744b107849dac5fca0d19ec695d18b18`
- **Export Coverage Status:** **`EXPORT_COVERAGE_UNVERIFIED`** (200 definitions in `<rules><DataRequest>` export; additional `Rule*.xml` batch files exist in Downloads and full FortiSIEM Supervisor rule inventory cannot be verified remotely).

---

## 1. Complete Structural Inventory

| Metric | Observed Count | Notes |
|---|---:|---|
| Root Element | `<rules>` (1) | Contains `200` direct `<DataRequest>` children (NOT `<Rules><Rule>`) |
| Total Rule Definitions | `200` | Independently verified via ElementTree traversal |
| Unique `IncidentDef@eventType` | `200` | `0` missing, `0` duplicates |
| Unique `<Name>` | `200` | `0` missing, `0` duplicates |
| `DataRequest@id` | `0` | Native export has NO `DataRequest@id`; `SubPattern@id` is subpattern-level, NOT rule ID |
| Streaming Rules (`mode="Streaming"`) | `199` | Real-time correlation |
| Scheduled Rules (`mode="Scheduled"`) | `1` | `PH_RULE_SCH_ATTACK_CHAIN` (`DetectionTechnology`: `Scheduled Query`) |
| Function Categories | `4` | `Security`: `118`, `Availability`: `39`, `Performance`: `36`, `Change`: `7` |
| Severity Distribution (`1–10`) | `200` | `1`: 1, `3`: 16, `4`: 2, `5`: 10, `6`: 5, `7`: 46, `8`: 35, `9`: 75, `10`: 10 |
| MITRE ATT&CK Mapped Rules | `97` | Via `DataRequest@tactic` (16 unique strings) & `@technique` / `@techniqueName` (37 unique techniques) |
| Single-SubPattern Rules | `197` | `1` `<SubPattern>` inside direct `<PatternClause>` |
| Multi-SubPattern Rules | `3` | `PH_RULE_SCH_ATTACK_CHAIN` (2), `PH_RULE_BRUTEFORCE_APP_LOGON_SUCCESS` (3), `PH_RULE_BRUTEFORCE_LOGON_SUCCESS` (3) |
| Correlation `<Operator>` | `5` across 3 rules | `FOLLOWED_BY` (`3` occurrences), `OR` (`2` occurrences) |
| `<GlobalConstr>` | `3` rules | Cross-subpattern join predicates on the 3 multi-subpattern rules |
| Time Windows (`PatternClause@window`) | `200` | `300s` (171), `600s` (17), `900s` (6), `120s` (5), `7200s` (1) |
| `<ClearCondition>` | `17` rules | `Auto|patternbased`: `6` (containing nested `<PatternClause>` + `<ClearIncidentDef>`), `Auto|timebased`: `11` (`<QuietPeriod>`) |
| `<DynWatchLists>` (non-empty) | `19` rules | `DynWatchListDef@attr` + `<WatchList>` (output write actions) |
| Customer / Organization Scopes | `0` | No `<CustomerScope>`, `<OrgInclude>`, `<OrgExclude>`, or `custId` attributes present |
| `<Exception>` / Rule Exclusions | `0` | None present in `Rule (1).xml` |
| Missing Required Fields | `0` | Every `<DataRequest>` has `<Name>`, `<IncidentDef@eventType>`, `<PatternClause>` |

---

## 2. Critical Structural Discoveries vs Existing Codebase

1. **Root & Rule Tag Mismatch:** Existing `import_authoritative_rule_bundle()` searched `.//Rule` and `.//rule`, yielding `0` matches on native `<rules><DataRequest>`.
2. **Nested `<PatternClause>` Trap in `<ClearCondition>`:** `6` rules with `ClearCondition method="Auto" type="patternbased"` contain a *second* `<PatternClause>` inside `<ClearCondition>` (producing 206 total `<PatternClause>` elements across 200 rules). Any parser using `.findall(".//PatternClause")` would corrupt trigger logic with clear conditions. Trigger parsing MUST inspect only direct child `DataRequest/PatternClause`.
3. **MITRE Metadata Location:** MITRE ATT&CK fields live on `<DataRequest tactic="..." technique="..." techniqueName="..."/>`, not in child `<attackTactic>` tags.
4. **Numeric Severity Mapping:** `IncidentDef@severity` uses `1..10` (`1–3` -> `LOW`, `4–6` -> `MEDIUM`, `7–8` -> `HIGH`, `9–10` -> `CRITICAL`).
5. **Partial Export Policy:** Presence of 200 rules (and additional batch exports in Downloads) means `Rule (1).xml` is treated as a partial export (`EXPORT_COVERAGE_UNVERIFIED`); missing rules in subsequent uploads MUST NOT be deleted or disabled.

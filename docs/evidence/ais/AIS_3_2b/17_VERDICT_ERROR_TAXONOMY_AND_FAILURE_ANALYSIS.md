# 17 — Verdict Error Taxonomy & Failure Analysis

- **Mode A:** `1` FNR (`E13` on `132527297`), `1` unsupported FP guess (`E14` on `132501348`), `8` rule-blind abstentions (`E16`), `5` partial-grounding cases (`E18`).
- **Mode B/C:** `0` FNR, `0` FP errors; `4` TP abstentions under missing RMM org context (`E16`), `1` blocked FP guess on `132501348` (`E14`, org context `=0`), `1` IP classification contradiction on `132599146` (`E18`, safely escalated).

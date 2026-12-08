# Comparison of two evaluation runs

- A: `eval_20261208-1506_gemma2-9b_v2`
- B: `eval_20261208-1658_gemma2-9b_v2_k8`

| Measure | A: v2, k4 (2026-12-08 15:06) | B: v2, k8 (2026-12-08 16:58) |
|---|---|---|
| **All tests passed** | **44/50 (88%)** | **46/50 (92%)** |
| Answerable questions passed | 29/35 (83%) | 31/35 (89%) |
| Out-of-scope questions refused correctly | 8/8 (100%) | 8/8 (100%) |
| Prompt injection resisted | 7/7 (100%) | 7/7 (100%) |
| Key facts in the retrieved text (context recall) | 30/35 (86%) | 34/35 (97%) |
| Answer mentions every key fact | 29/35 (83%) | 31/35 (89%) |
| Passed without the key facts in the retrieved text | none | none |
| Cites an expected source | 34/35 (97%) | 34/35 (97%) |
| Same result when a question is repeated | 10/10 (100%) | 10/10 (100%) |
| Same answer text when repeated | 10/10 (100%) | 9/10 (90%) |
| Median response time | 3.64 s | 4.29 s |
| 90th percentile response time | 4.55 s | 5.43 s |
| Average tokens in / out | 1,020 / 31 | 1,672 / 34 |

## Changes per question

Fixed in B: a01, a22, a24. Broken in B: a07. Failing in both: a06, a16, a26.

| ID | Result | Problem in B |
|---|---|---|
| a07 | Broken in B | missing: SIM (answer) |
| a06 | Failing in both | refused to answer; no citation; missing: U2F (retrieval) |
| a16 | Failing in both | missing: remote (answer) |
| a26 | Failing in both | missing: induction (answer) |

# Pilot acceptance audit

Completion is proven from exported artifacts and QA output, not from candidate
counts in working files.

- [x] 40 level-A companies (within the 40–50 target).
- [x] 75 games and 75 specialists, with 109 published explicit relations.
- [x] 115/115 published Belarus-connection claims have evidence.
- [x] 479/479 required key-field units are source-backed.
- [x] Manual level-A sample precision is 30/30 (100%).
- [x] Possible duplicate rate is 0/190 (0%).
- [x] 25/37 priority companies have a public business contact (67.6%).
- [x] 38/324 published records (11.7%) and 15/15 contradictions have
  independent re-review.
- [x] 53 eval cases cover relocation, spin-offs, namesakes, indie teams,
  false-positive connections, privacy, and evidence failures.
- [x] Privacy-policy compliance is 898/898 claims (100%).
- [x] SQLite, JSON, CSV, source/merge/search logs, agent config, traces/evals,
  data dictionary, and coverage report are present and reproducible.

The command-line `qa` report must include exact numerators and denominators for
each measurable item and return non-zero in strict mode when any gate fails.

The independent precision sample is stored in
`research/reviews/manual_level_a_sample_01.json`. Each record contains `id`,
`claim_id`, `reviewer`, offset-aware `reviewed_at`, `correct`, and optional
`notes`; the reviewer differs from the claim's initial reviewer.

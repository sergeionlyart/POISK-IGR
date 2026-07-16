# Claim review and promotion

Raw researcher confidence never becomes registry confidence automatically.
Promotion is bound to the exact candidate-file bytes and an identified reviewer.

1. Calculate the source digest:

   ```bash
   shasum -a 256 research/batch_02_candidates.json
   ```

2. Open every evidence URL and write a strict review file:

   ```json
   {
     "id": "review-batch-02",
     "source_sha256": "<64 lowercase hex characters>",
     "reviewer": "independent-reviewer-id",
     "reviewed_at": "2026-07-15T20:00:00Z",
     "claims": [
       {
         "claim_id": "claim_example",
         "decision": "approved",
         "checked_source_urls": [
           "https://official.example/about",
           "https://industry.example/profile"
         ],
         "notes": "Both pages directly support this exact atomic claim."
       }
     ]
   }
   ```

3. Apply the review and import the result:

   ```bash
   uv run by-gamedev-registry review-candidates \
     research/batch_02_candidates.json \
     research/reviews/batch_02_review.json \
     --database data/registry.sqlite \
     --bundle-output data/batch_02_reviewed_bundle.json \
     --report reports/batch_02_review.json \
     --trace traces/workflow.jsonl
   ```

An approved claim is still rejected by the deterministic promotion gate unless:

- raw confidence was A;
- every evidence URL appears in `checked_source_urls`;
- evidence includes a primary source and a reliable independent secondary
  source on a different domain;
- review time is not earlier than claim creation.

A company reaches A only after verified `belarus_connection`,
`game_development_relevance`, and `current_status` claims. Games, people,
relations, contacts, and legal entities have their own publication gates and do
not inherit company confidence.

People employment and game-credit relations require a separate review file and
are never promoted merely because the associated person claims were approved:

```bash
uv run by-gamedev-registry review-people-relations \
  research/batch_people_01_candidates.json \
  research/reviews/batch_people_01_relations_review.json \
  --database data/registry.sqlite
```

## Independent second review

At least ten percent of published subjects must have one claim checked by a
second reviewer. Each decision contains the SHA-256 of the exact claim before
second-review metadata, and the reviewer must reopen every evidence URL.

```bash
uv run by-gamedev-registry rereview \
  research/reviews/independent_rereview_01.json \
  --database data/registry.sqlite \
  --report reports/independent_rereview_01.json \
  --trace traces/workflow.jsonl
```

The second reviewer must differ from the initial reviewer. Approval records the
independent reviewer on the claim; rejection marks it conflicted and removes
the dependent record from the verified publication view.

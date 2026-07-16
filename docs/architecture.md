# Architecture

## Goal

The registry separates discovery from publication. Models or researchers may
propose candidates, but only deterministic validation and a single database
writer can change the research database. A claim is the atomic unit of review.

## Components

1. The root/orchestrator creates bounded batches, keeps the final decision, and
   records run metadata.
2. Discovery specialists find candidates by geography, language, and source
   family.
3. Company, games/credits, and people/contact specialists verify narrow claim
   types.
4. Entity resolution produces merge suggestions. Ambiguous merges always need
   a human decision.
5. QA evaluates source mix, contradictions, freshness, publication eligibility,
   and privacy.
6. One deterministic writer validates the shared schema and commits a complete
   batch in a SQLite transaction.

No more than three specialists may run concurrently. Specialists return strict
structured output and never write directly to SQLite.

## Runtime modes

The configuration describes two compatible OpenAI runtime modes, neither of
which is invoked by local import, QA, export, or tests:

- `responses_multi_agent`: GPT-5.6-sol Responses multi-agent beta with
  `max_concurrent_subagents=3`.
- `agents_sdk`: manager-style root with bounded specialists exposed as tools.

The Agents SDK path is the stable fallback and gives the root ownership of the
final bundle. Live model execution requires explicit user setup outside the
offline workflow. The repository never creates, reads, logs, or commits API
secrets.

Official references checked on 2026-07-15:

- <https://developers.openai.com/api/docs/guides/agents>
- <https://developers.openai.com/api/docs/guides/agents/orchestration>
- <https://developers.openai.com/api/docs/guides/responses-multi-agent>
- <https://developers.openai.com/api/docs/guides/structured-outputs>
- <https://developers.openai.com/api/docs/guides/agent-evals>
- <https://developers.openai.com/api/docs/guides/trace-grading>

## Data flow

```text
search -> candidate batch -> schema validation -> independent verification
       -> entity resolution -> QA decision -> single SQLite writer -> exports
```

Local ingestion, export, and QA decisions are represented as trace events.
Optional network-runtime callers must also append source-fetch and tool events;
raw evidence independently retains `accessed_at` and the exact URL. Local traces
use a SHA-256 hash chain so accidental or silent mutation is detectable.

## Idempotency and retries

- IDs are stable and records are upserted by ID.
- A batch import is one transaction; validation failure rolls it back.
- Source URLs are normalized before uniqueness checks.
- Network discovery retries belong to the caller and must use bounded
  exponential backoff plus domain-specific rate limits.
- Replaying a valid batch must not duplicate entities, evidence links, search
  log entries, or merge log entries.

## Approval boundaries

External messages, publication, edits to third-party systems, ambiguous merges,
and any collection outside the public professional-source policy require human
approval. The default runtime has no sending or publishing tools.

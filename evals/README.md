# Offline agent evaluations

The local harness validates the registry's agent boundary without an API key and
without network access. It does not run a model. JSONL controls cover:

- strict `AgentBatch` schema and reference integrity;
- evidence presence, source independence, confidence A source mix, and ToS/robots
  gates;
- forbidden data brokers, leak material, inferred contacts, personal-provider
  email, secrets, and sensitive fields;
- manager-root topology, specialists-as-tools, disabled handoffs, strict output,
  beta flag, and the three-specialist limit;
- deterministic replay/idempotency keys;
- relocation, spin-off, namesake, indie-team, and false-positive resolution.

Run all cases:

```bash
uv run python -m evals.run_local
```

Optionally retain a machine-readable artifact (the directory ignores generated
results):

```bash
uv run python -m evals.run_local \
  --output evals/results/latest.json
```

The process exits with status `1` when an observed result differs from its checked-in
expectation. Cases contain synthetic `.example` records only and are safe to run in
CI. Add every newly fixed failure mode as both a negative case and, when applicable,
a nearby positive control.

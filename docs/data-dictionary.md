# Data dictionary

## Common conventions

- IDs are stable opaque strings with an entity prefix.
- Dates use ISO 8601; timestamps are UTC.
- Aliases are explicit source-backed labels, not model-generated guesses.
- Unknown values are `null`, never invented placeholders.
- Extra fields are rejected at the structured-output boundary.

## Datasets

| Dataset | Core fields |
|---|---|
| `companies` | ID, canonical name, aliases, type, status, dates, current and historical geography, website, Belarus-connection category |
| `legal_entities` | ID, company ID, legal name, country, registration number, active period, status |
| `games` | ID, title, aliases, platforms, release date/status, store IDs, official URL |
| `people` | ID, name variants, specialization, public role, Belarus-connection status, professional profiles |
| `relations` | ID, subject/object entity type and ID, role, start/end dates |
| `contacts` | ID, owner, allowed channel type, value/URL, business purpose, verification time, source ID, `do_not_contact` |
| `claims` | ID, subject, predicate, statement, confidence, publication status, review state, evidence links |
| `sources` | ID, exact URL, title, publisher, type, language, publication and access dates, archived URL |
| `merge_log` | ID, entity type, source/target IDs, decision, rationale, reviewer, timestamp |
| `search_log` | ID, query, language, source family/domain, execution time, result count, batch ID |

SQLite additionally normalizes claim-to-source evidence links. JSON and CSV
exports preserve the ten public dataset names; junction data is embedded in
claims for JSON and exported as an additional CSV only when needed for lossless
round trips.

## Claim predicates

Predicates are controlled strings. Required publication gates include:

- `belarus_connection` for company and person inclusion;
- `game_development_relevance` for company inclusion;
- `company_game_role` for developer, co-development, support, publisher, or
  other explicitly labelled roles;
- `identity_match` where two public profiles could refer to different people;
- `current_status` for active/inactive/acquired/unknown status;
- `contact_is_public_business_channel` for exported contacts.

Confidence applies to a claim, not to an entire person or company. A record may
therefore contain verified historical facts and an unresolved current status.
`Source.reliability` is the source-level default; each embedded evidence item
stores its claim-context classification. An independent interview can therefore
be primary for a direct quotation and secondary for an editorial identity fact.

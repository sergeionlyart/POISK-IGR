# Research methodology

## Inclusion

Companies are classified as `BY-based`, `BY-origin`, `BY-founded-abroad`, or
`BY-connected`. One Belarusian employee is not enough. Brand, operating team,
and legal entity remain separate records.

People are classified as:

- `confirmed`: Belarusian origin is stated by the person or a reliable
  biography;
- `strong_connection`: education, work, or sustained professional activity in
  Belarus is proven, but origin is not;
- `candidate`: indirect signal only and not publishable as confirmed.

Names, language, appearance, employer, and `.by` domains are never evidence of
origin.

## Evidence levels

- **A / verified**: at least one primary source and one independent reliable
  source support the same material claim.
- **B / probable**: at least two agreeing reliable secondary sources.
- **C / lead**: one source, an indirect source, or stale evidence.

Only level A is eligible for the confirmed publication export. B and C remain
in the verification queue. A source count alone never upgrades confidence: the
sources must be independent and directly support the exact statement.

Every evidence item stores the exact URL, title, source type, publication date
when known, access timestamp, a short supporting excerpt, and an optional
locator. Excerpts are evidence pointers, not substitutes for reading the source.

## Workflow

1. Fix scope, taxonomy, schemas, privacy rules, and eval cases.
2. Discover candidates in Belarusian, Russian, English, Polish, and Lithuanian,
   including historical spellings and user-confirmed aliases.
3. Expand company -> games -> credits -> people and the reverse paths.
4. Extract candidates and atomic claims separately.
5. Verify Belarus connection, game-development relevance, current status,
   credits, and identity independently.
6. Collect only published professional contact channels.
7. Resolve aliases and changes of name, ownership, jurisdiction, and location.
8. Run QA and export verified, probable, and lead records separately.

## Source priority

1. Official sites, press kits, founder interviews, team pages, government
   registries, official store pages, and official credits.
2. Reputable trade press, conference biographies, and independent reporting.
3. Industry databases for discovery and corroboration.
4. Public professional profiles and archived pages as supplemental evidence.

User-generated lists and search snippets are discovery aids only. A search
result is not evidence until the exact target page is opened and recorded.

## Contradictions and freshness

Conflicting claims are stored separately and flagged; they are never averaged
or silently overwritten. Current company status and contacts are rechecked at
export time. Historical facts retain their original publication date and a new
access date.

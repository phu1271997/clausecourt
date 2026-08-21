# ClauseCourt — a common-law adjudication primitive on GenLayer

> A reusable Intelligent Contract that lets any dApp turn a natural-language
> clause + a live-web evidence URL into an on-chain ruling, with a decentralized
> LLM jury, an appeal loop, and precedent citations that grow into a common-law
> record. Built for GenLayer studionet; submitted to the **Intelligent
> Contracts** contribution track on the GenLayer Foundation Builder Portal.

---

## What it is

Anyone can:

1. **Register a clause** — a natural-language rule (contract term, DAO
   constitution article, ToS provision, insurance clause, DeFi refund
   condition, employment clause).
2. **Adjudicate a situation against a clause** — pass a short description of
   what happened plus an evidence URL. A decentralized LLM jury fetches the
   page live (via `gl.nondet.web.render`, no oracle), rules
   `APPLIES` / `DOES_NOT_APPLY` / `AMBIGUOUS`, assigns a `0-100` severity,
   and cites up to three prior cases on the same clause as precedents.
3. **Appeal a resolved case** — attach a counter-argument and a
   counter-evidence URL. A second jury re-adjudicates with both artifacts in
   scope and may overturn the original ruling.

Every resolved (and later overturned) case becomes a candidate precedent for
future cases on the same clause. The result is an on-chain common-law record:
each new ruling both consumes and extends the pool of precedents.

## Why this is not a thin LLM wrapper

The Intelligent Contracts contribution type explicitly **rejects** thin LLM
wrappers, format-only validators, hello-world storage, and demos of the
"AI decides X" shape. ClauseCourt is engineered to sit on the other side of
that line:

- **State lifecycle has backward transitions.** A case moves
  `RESOLVED -> APPEALED -> RESOLVED (upheld)` or
  `RESOLVED -> APPEALED -> OVERTURNED`. Two consensus rounds run per case;
  the appeal jury sees primary + counter evidence together.
- **Validators reach consensus on MEANING, not JSON shape.** The custom
  validator:
    - matches verdict category exactly,
    - matches severity by **band** (LOW `0-33` / MED `34-66` / HIGH `67-100`)
      so two juries writing different integers within the same band still
      consense,
    - requires precedent overlap of
      `min(2, len(leader_cites), len(validator_cites))`, so two juries that
      both cite the **same single analogous case** from a one-case pool
      consense at overlap `1`, two juries that both cite the top-3 must
      agree on at least `2` of them, and one jury citing nothing while the
      other cites something is still treated as disagreement — an
      analogical-reasoning check that a format-only validator cannot
      perform,
    - **derives** the appeal `overturned` flag from the verdict delta rather
      than trusting a free-form LLM field, so an attacker who crafts evidence
      to flip that flag while keeping the verdict stable cannot fool the
      contract.
- **The precedent pool is on-chain state, not a wrapper input.** Before every
  ruling, the contract deterministically builds the pool from prior cases on
  the same clause and passes it to the jury as the ONLY valid citation
  source. Solidity cannot model this loop because it cannot ask an LLM which
  prior case is analogous.
- **All non-deterministic work is quarantined.** Every `gl.nondet.web.render`
  and `gl.nondet.exec_prompt` call lives inside inner leader/validator
  functions run via `gl.vm.run_nondet_unsafe`, per SDK Rule 7.
- **Prompt is hardened against injection.** The situation, primary evidence,
  counter argument and counter evidence are declared UNTRUSTED DATA to the
  jury, with explicit instruction to ignore embedded SYSTEM blocks, verdict-
  change requests, and demands to cite precedents outside the pool.

## Who plugs this in

- **DAO constitutions** — "Members must not vote after unsubscribing"; the
  clause is registered once; every disputed vote becomes a case.
- **DeFi refund clauses** — "A refund is owed when a bug loses > X USD due to
  protocol error"; each incident is adjudicated on the same clause.
- **ToS enforcement** — marketplaces adjudicating buyer / seller disputes
  against a written policy.
- **Insurance clauses** — parametric or narrative insurance payouts.
- **Employment agreements** — arbitration of "reasonable notice" or "material
  breach" language.

A calling contract can `list_precedent_pool(clause_id)` first (to preview
what the jury will see), then submit an `adjudicate(...)` transaction, then
read the resulting case with `get_case(case_id)`.

## Consensus semantics — the exact rules validators enforce

Given the leader's JSON payload, a validator RE-RUNS the same jury on the
same inputs and requires ALL of:

| Field | Comparison |
|---|---|
| `verdict` (adjudication) or `new_verdict` (appeal) | exact match after normalization |
| `severity` / `new_severity` | same band: `LOW 0-33 / MED 34-66 / HIGH 67-100` |
| `precedents` | `\|leader ∩ mine\| >= min(2, \|leader\|, \|mine\|)` after sort/dedupe/cap-to-3; both empty is OK; one empty + one non-empty is NOT; a one-analog pool cited once by both juries consenses at overlap `1` |
| `overturned` (appeal only) | boolean derived from `new_verdict != original_verdict`, must match |

Two validators writing different `reason` strings, different confidence
words, or precedents in different order still reach consensus. Two
validators arriving at different verdicts, different severity bands, or
non-overlapping analogies do NOT.

## Public API

### Writes

- `register_clause(text: str, jurisdiction: str)` — add a clause. Returns
  nothing; the new id is `next_clause_id - 1`.
- `adjudicate(clause_id: str, situation: str, evidence_url: str)` — kick
  off the jury. Blocks until consensus, appends a `RESOLVED` case.
- `appeal(case_id: str, counter_argument: str, counter_evidence_url: str)`
  — move a `RESOLVED` case to `APPEALED`. Rate-limited by
  `MAX_APPEALS_PER_CASE = 2`.
- `resolve_appeal(case_id: str)` — run the appellate jury; the case ends
  `RESOLVED` (upheld) or `OVERTURNED`.

### Views

- `get_clause(clause_id) -> JSON`
- `get_case(case_id) -> JSON`
- `list_clauses() -> JSON`
- `list_cases_for_clause(clause_id) -> JSON`
- `list_all_cases() -> JSON`
- `list_precedent_pool(clause_id) -> JSON` — audit what a NEW case on this
  clause would see as its precedent pool.
- `get_counts() -> JSON`

## Repo layout

```
contracts/
  clause_court.py            # the primitive
tests/
  test_clause_court.py       # gltest suite, mocks LLM + web
DEPLOY.md                    # step-by-step Studio deploy checklist
```

This repo ships a STANDALONE Intelligent Contract only. There is intentionally
no frontend here; the Portal's "Intelligent Contracts" contribution type is
for reusable contract primitives, not full apps (full apps belong in the
Projects contribution type).

## Deploy

See [DEPLOY.md](DEPLOY.md) for a step-by-step Studio checklist that starts
with the R25 ASCII pre-flight scan (the single most common cause of
`Could not load contract schema`).

## Deployment

- **NETWORK**: `studionet` (`https://studio.genlayer.com`)
- **CONTRACT_ADDRESS**: `0x14047D0f57C68a1122aA9a7bB708e95a68522deD` (redeployed from current `main`; matches submitted source)
- **CONTRACT_FILE**: [`contracts/clause_court.py`](contracts/clause_court.py)
- **Tests**: `gltest tests/` — **11 passed** in direct mode
  (mocked LLM + web); log preserved as evidence in the commit history.

### Illustrative example — DAO "no voting after unsubscribe"

Worked example produced against the direct-mode test suite (real result,
not hand-waved). Same call sequence works against the deployed address on
studionet; the numeric verdict comes from the mocked jury in tests, so on a
live studionet run expect the same shape but a jury-dependent severity.

```python
# 1. Register the clause once
contract.register_clause(
    "Members must not vote after unsubscribing.",  # text
    "DAO",                                          # jurisdiction tag
)
# -> clause_id = "0"

# 2. Adjudicate a concrete situation against the clause. The jury fetches
#    the URL live and rules.
contract.adjudicate(
    "0",                                            # clause_id
    "Voter cast a ballot 5 minutes after unsubscribing.",  # situation
    "https://example.com/log",                      # evidence_url
)

# 3. Read the ruling
contract.get_case("0")
```

**Expected shape of `get_case("0")` (real test output, verdict/severity are
jury-dependent on studionet):**

```json
{
  "id": "0",
  "clause_id": "0",
  "situation": "Voter cast a ballot 5 minutes after unsubscribing.",
  "evidence_url": "https://example.com/log",
  "status": "RESOLVED",
  "verdict": "APPLIES",
  "severity": 82,
  "severity_band": 2,
  "reason": "The member cast a vote after unsubscribing.",
  "precedents": [],
  "appeal_count": 0,
  "counter_argument": "",
  "counter_evidence_url": "",
  "appellant": "",
  "original_verdict": ""
}
```

If any party disputes the ruling, they call
`appeal(case_id, counter_argument, counter_evidence_url)` then
`resolve_appeal(case_id)`. The appellate jury re-adjudicates with primary +
counter evidence in scope; the `overturned` flag is DERIVED from the verdict
delta (never trusted from the LLM), so an OVERTURNED case has verifiable
grounds on-chain.

## License

MIT.

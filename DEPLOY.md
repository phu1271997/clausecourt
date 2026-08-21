# DEPLOY — ClauseCourt on GenLayer studionet

Target: `https://studio.genlayer.com` (studionet chain id `61999`, RPC
`https://studio.genlayer.com/api`).

## 0. R25 ASCII pre-flight (do this FIRST every time)

Non-ASCII characters in the contract file — most often an em-dash `—` slipped
into a comment — cause Studio schema-generation to crash as
`Could not load contract schema`. Scan before every deploy:

```bash
python3 -c 'import sys
for i,l in enumerate(open(sys.argv[1],encoding="utf-8"),1):
    bad=[c for c in l if ord(c)>127]
    if bad: print(f"Line {i}: {bad!r}  {l.strip()}")' contracts/clause_court.py
```

No output = safe. Any output = replace those characters with plain ASCII
(`-` for `—`, `->` for `→`, straight quotes) then re-scan.

Also confirm header layout (R26): line 1 `# v0.2.16`, line 2 the `Depends`
comment, line 3 `from genlayer import *`. Long comment blocks belong AFTER
the import.

## 1. Open Studio, reset storage

1. Go to `https://studio.genlayer.com/run-debug`.
2. Settings -> Reset Storage -> Confirm.
3. Hard refresh (`Cmd/Ctrl + Shift + R`).

## 2. Fund your wallet on studionet

Studio's Accounts panel funds test wallets on studionet directly. Do NOT
use the testnet faucet — studionet and testnet Bradbury are separate networks
that do not share balances (D1 in project rules).

## 3. Sanity contract first (optional but recommended)

Deploy a trivial storage contract, run one write, confirm the tx card shows
`Result: SUCCESS` (not just `Status: FINALIZED`). If this fails the
environment is broken, not the contract.

## 4. Deploy ClauseCourt

1. Paste the full `contracts/clause_court.py` into the Studio editor.
2. Constructor takes no args.
3. Click Deploy.
4. In the transactions sidebar, click the deploy tx and verify
   `Result: SUCCESS`.

If `Result: ERROR`:

- `Could not load contract schema` -> re-run step 0; also check that every
  `TreeMap` key is `str` (R19) and every stored number is `bigint` (R14).
- `Contract Queues not found` -> missing `# v0.2.16` on line 1.
- `AssertionError: TreeMap <- TreeMap` -> a `TreeMap()` or `DynArray()` was
  reassigned in `__init__`. Remove the reassignment (Rule 2).

## 5. Smoke run

Call `register_clause` with:

- `text`: `Members must not vote after unsubscribing.`
- `jurisdiction`: `DAO`

Then call `adjudicate` with:

- `clause_id`: `0`
- `situation`: `Voter cast a ballot 5 minutes after unsubscribing.`
- `evidence_url`: any real URL that renders text on studionet (a short
  Wikipedia paragraph works fine).

Wait for the tx to finalize (LLM + web fetch takes tens of seconds on
studionet), then call `get_case("0")` to read the ruling. Verify the tx card
shows `Result: SUCCESS`.

## 6. Grab the contract address

Copy the deployed contract address from the Studio contract panel and paste
it into `frontend/.env` as `VITE_CONTRACT_ADDRESS=0x...`.

## 7. Submit to the Portal (Intelligent Contracts track)

On `https://portal.genlayer.foundation/`:

- Submit Contribution -> track **Builder** -> Contribution Type
  **Intelligent Contracts**.
- Title: `ClauseCourt - common-law adjudication registry primitive`.
- Notes: pull the "Why this is not a thin LLM wrapper" section of the README
  (emphasize custom validator on MEANING, precedent-pool consensus, and
  derived overturn flag). Keep under 1000 chars.
- Evidence: this repo URL + the studionet contract address.

## Common runtime issues

- Adjudicate tx times out -> the evidence URL likely blocks scripted fetches.
  Try a plain HTML page (e.g. Wikipedia, a raw GitHub gist).
- Validator disagrees -> two juries returned different verdicts OR
  non-overlapping precedent citations. That is the CORRECT behavior; the
  contract is refusing to finalize a subjective ruling with no consensus. Try
  a more clear-cut situation to demo the happy path.

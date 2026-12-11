# ReturnWindow

A refund policy is a document written in English. Deciding who gets their money back
is a decision. ReturnWindow keeps those two things apart:

* **Reading the document** is open-ended, so it runs under GenLayer consensus.
* **Deciding the claim** is arithmetic over stored rules, so it runs as plain
  deterministic Python with no model in the loop.

A model that never returns a verdict cannot invent one.

---

## The split, in detail

**1. Freeze (`register_policy`)** — the policy text is stored together with its
SHA-256. The hash is recomputed from the supplied bytes, so a caller cannot register
text under a fingerprint that belongs to a different document. From that point the
bytes live in contract storage: no later edit, no swapped URL, no silent drift.

**2. Interpret (`interpret_policy`)** — the leader reads the frozen bytes and proposes
a *restricted rule profile*: mode, channels, categories, window in days, condition and
packaging requirements, refund percentage, and one quote per rule. Every validator
re-derives that profile from the same frozen bytes and rejects the leader unless the
substantive fields match, the mode is re-derived identically, and each quote actually
appears in the document. No agreement means no state change — the reading stays
unset and claims come back `UNCLEAR`.

**3. Attest (`confirm_source`)** — optional provenance upgrade. Re-fetches the
registered `source_url` under consensus and only accepts an exact hash match against
the registered fingerprint. This widens nothing; it records that the public copy of
the document still hashes to the same bytes as the frozen copy.

**4. Adjudicate (`check_claim`)** — pure Python. Compares declared order facts against
the stored profile and returns an outcome, a refund percentage, and the name of the
rule that decided it. The model never sees a claim.

The useful property is auditability: for any claim you can point at the sentence that
produced the rule and at the line of code that applied it.

---

## Contract surface

9 methods, 5 view and 4 write.

### Writes

| Method | Purpose |
| --- | --- |
| `register_policy(policy_id, merchant_name, jurisdiction, policy_text, policy_sha256, source_url="")` | Freeze the text under its verified hash. |
| `interpret_policy(policy_id)` | Consensus reading of the frozen text into a rule profile. |
| `confirm_source(policy_id)` | Attest the live URL still matches the registered hash. |
| `check_claim(claim_id, policy_id, channel, category, days_since_delivery, condition, has_receipt, has_original_packaging, is_final_sale)` | Deterministic adjudication, stored under `claim_id`. |

### Views

| Method | Returns |
| --- | --- |
| `get_policy(policy_id)` | Registration record, provenance, reading, stored profile. |
| `get_policy_text(policy_id)` | The exact frozen bytes. |
| `get_claim(claim_id)` | The stored claim record. |
| `get_policy_stats(policy_id)` | Provenance, reading, claim count, interpretation attempts. |
| `explain_claim(...)` | Dry run of the deterministic layer with the same fact arguments. Writes nothing. |

### Two independent state axes

```
policy_provenance : FROZEN | LIVE_VERIFIED
policy_reading    : ""     | ACTIVE | UNSUPPORTED
```

Provenance says *where the bytes came from*. Reading says *whether the rules could be
extracted*. They are deliberately separate: a document can be perfectly attested and
still unreadable, and a readable document can be attested later.

### Enumerations accepted by `check_claim`

```
channel   : ONLINE | STORE | MARKETPLACE
category  : GENERAL | ELECTRONICS | APPAREL | FURNITURE | CONSUMABLE | CUSTOM
condition : UNOPENED | OPENED | USED | DAMAGED
```

`days_since_delivery` is an integer from 0 to 3650. Any string outside these lists is
rejected with `UserError` before anything is stored.

### Outcomes

`REFUND_APPROVED` (with `refund_percent`), `REFUND_DENIED` (with the deciding rule in
`decided_by`), or `UNCLEAR` when the policy grants no checkable rule, was never
interpreted, or only grants returns through a merchant exception.

`decided_by` is one of `CHANNEL`, `CATEGORY`, `PROOF_OF_PURCHASE`, `PACKAGING`,
`FINAL_SALE`, `CONDITION`, `RETURN_WINDOW`, `SPECIAL_ORDER`, `POLICY_UNSUPPORTED`,
`POLICY_NOT_INTERPRETED`.

---

## Files

```
contracts/return_window.py            the contract (948 lines)
fixtures/northline_return_policy.txt  sample policy, 438 bytes, single line
tests/direct/test_return_window.py    59 direct tests
requirements.txt                      pinned toolchain
```

The sample fixture matters: its SHA-256 is
`39ca0c8d2e37660feb315cb9d6eb425903b04fdcaff20bb42e79fc4b1fd4b824`. The contract
tolerates a trailing newline when the same text arrives from an editor that appends
one, so the fingerprint stays stable across copy-paste.

Try it yourself:

```bash
python3 -c "import hashlib; print(hashlib.sha256(open('fixtures/northline_return_policy.txt','rb').read()).hexdigest())"
```

---

## Running the tests

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
pytest tests/direct/ -q
```

Expected: `59 passed`. The suite installs cleanly in a fresh virtualenv with the
pinned versions and needs no API key and no network access — the model and the web
are mocked by `genlayer-test`.

Lint and schema check:

```bash
genvm-lint check contracts/return_window.py
```

Expected: `Lint passed (3 checks)`, `Validation passed`, `Methods: 9 (5 view, 4 write)`.

### What the 59 tests cover

*Registration (no model):* hash verification, rejection of a hash that does not match
the text, short text, malformed hash, non-HTTPS source, duplicate ids, unknown ids,
and the frozen-text guarantee including trailing-newline tolerance.

*Interpretation (mocked model):* an ACTIVE reading with the expected profile, the
retry cap, rejection of a second interpretation, an UNSUPPORTED reading for a policy
with no checkable rule, and the rule that the nondeterministic block only ever sees
plain strings — never contract storage objects.

*Adjudication (no model at all):* every denial rule in isolation (`CHANNEL`,
`CATEGORY`, `PROOF_OF_PURCHASE`, `PACKAGING`, `FINAL_SALE`, `CONDITION`,
`RETURN_WINDOW`), the approval path with its percentage, `UNCLEAR` before
interpretation, `SPECIAL_ORDER` handling, `explain_claim` parity with `check_claim`,
and fact validation for ids, enums, ranges, and boolean typing.

*Validators and provenance (mocked web):* agreement and disagreement between leader
and validator profiles, a leader that quotes evidence absent from the document,
quotes that are paraphrases rather than quotations, and the
`FROZEN` -> `LIVE_VERIFIED` upgrade only when the live bytes hash to the registered
fingerprint.

---

## How this reads a document without trusting a node

The nondeterministic block receives only plain strings: the frozen policy text, plus
the pre-built prompt. Nothing else from storage is reachable inside it, so a leader
cannot be influenced by state it can mutate, and validators compare against the same
bytes the leader saw.

The profile the model returns is coerced and bounded: integers are parsed from
strings, booleans from common spellings, enum lists filtered against the contract's
own vocabulary with synonyms mapped, and every quote checked against the document
text or replaced by a literal line from it. A model answer that cannot be coerced
becomes `UNSUPPORTED` rather than a guess.

---

## Live deployment (Studionet)

Contract: `0xA56508de88671982c89edE3ed4a5EA593Fd9CB9F`

| Step | Transaction | Result |
| --- | --- | --- |
| deploy | `0x2223f2f9…d7cc` | contract created, deployed code matches this repo |
| `register_policy` | `0x820f107f…95554` | policy `northline-2026-v3`, `FROZEN` |
| `interpret_policy` | `0xfa0bc6a0…30d27` | `ACTIVE`, three grounded quotes |
| `check_claim` approved | `0x0cc34dff…` | `REFUND_APPROVED`, `RETURN_WINDOW`, 85% |
| `check_claim` late return (45 days) | `0x7390220b…` | `REFUND_DENIED`, `RETURN_WINDOW`, 0% |
| `check_claim` consumable | `0x9be400f6…` | `REFUND_DENIED`, `CATEGORY`, 0% |
| `check_claim` no receipt | `0x45f551bc…` | `REFUND_DENIED`, `PROOF_OF_PURCHASE`, 0% |
| `check_claim` opened box | `0x5406f8e5…` | `REFUND_DENIED`, `CONDITION`, 0% |
| `check_claim` marketplace | `0xc884923e…` | `REFUND_DENIED`, `CHANNEL`, 0% |

All nine were accepted with successful execution; full hashes are on the
[Studionet explorer](https://explorer-studio.genlayer.com/).

Interpreted profile for `northline-2026-v3`: mode `REFUND_PERCENT`, channels
`ONLINE`/`STORE`, eligible `APPAREL`/`ELECTRONICS`/`FURNITURE`/`GENERAL`, excluded
`CONSUMABLE`/`CUSTOM`, window 30 days, conditions `UNOPENED`, packaging and receipt
required, final sale counted in the window, refund 85%, restocking fee 15%.

---

## Limits, stated plainly

* **Order facts are caller-declared.** The contract does not authenticate that an
  order exists, that it was delivered, or that the item is really unopened. Every
  claim record says so in its `limitation` field. A real deployment would need signed
  order data or an order registry.
* **Interpretation is probabilistic.** Consensus greatly reduces the chance of a bad
  reading; it does not make reading a document deterministic. The vocabulary is
  closed on purpose, so a policy that needs a rule outside this vocabulary ends as
  `UNSUPPORTED` rather than a wrong rule.
* **`confirm_source` depends on the host being reachable and unchanged.** A moved page
  or a rewritten document simply leaves the policy at `FROZEN`. That is a failed
  attestation, not a broken contract.
* **`LIVE_VERIFIED` is not a stronger trust level.** It is a statement about bytes at
  a point in time.
* **No payments move here.** The contract returns an outcome and a percentage. It
  holds no funds and calls no token.

---

## Reusing it

`ReturnWindow` is a template for any "read a document once, apply it many times"
problem: warranty terms, service-level agreements, grant eligibility, expense
policies. Replace `_adjudicate` with the arithmetic your domain needs and adjust
`CATEGORIES`, `CONDITIONS`, and the profile fields the validators compare. The
freeze-then-interpret-then-decide structure and the validator logic carry over
unchanged.

## Requirements

Python 3.12 or newer (tested on 3.13), plus `pytest`, `genlayer-test`, and
`genvm-linter`, pinned in `requirements.txt`. The contract targets the `py-genlayer`
runner declared in its header line.

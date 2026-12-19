# ReturnWindow

A refund policy is a document written in English. Deciding who gets their money back
is a decision. ReturnWindow keeps those two things apart:

* **Reading the document** is open-ended, so it runs under GenLayer consensus.
* **Deciding the claim** is arithmetic over stored rules, so it runs as plain
  deterministic Python with no model in the loop.

A model that never returns a verdict cannot invent one.

---

## The split, in detail

**1. Freeze (`register_policy`)**: the policy text is stored together with its
SHA-256. The hash is recomputed from the supplied bytes, so a caller cannot register
text under a fingerprint that belongs to a different document. From that point the
bytes live in contract storage: no later edit, no swapped URL, no silent drift.

**2. Interpret (`interpret_policy`)**: the leader reads the frozen bytes and proposes
a *restricted rule profile*: mode, channels, categories, window in days, condition and
packaging requirements, refund percentage, and one quote per rule. Every validator
re-derives that profile from the same frozen bytes and rejects the leader unless the
substantive fields match, the mode is re-derived identically, and each quote actually
appears in the document. No agreement means no state change: the reading stays
unset and claims come back `UNCLEAR`.

**3. Attest (`confirm_source`)**: optional provenance upgrade. Re-fetches the
registered `source_url` under consensus and only accepts an exact hash match against
the registered fingerprint. This widens nothing; it records that the public copy of
the document still hashes to the same bytes as the frozen copy.

**4. Adjudicate (`check_claim`)**: pure Python. Compares declared order facts against
the stored profile and returns an outcome, a refund percentage, and the name of the
rule that decided it. The model never sees a claim.

The useful property is auditability: for any claim you can point at the sentence that
produced the rule and at the line of code that applied it.

---

## The final-sale rule: three cases, not one boolean

"Final sale" is not one rule. A merchant policy uses it in three different senses, and
the contract has to keep them apart because they produce different outcomes:

| What the document says | `final_sale_rule` | What the contract does |
| --- | --- | --- |
| final-sale items cannot be returned at all | `NOT_RETURNABLE` | denies, `decided_by` = `FINAL_SALE` |
| final-sale items can be returned, the time limit does not apply | `EXEMPT_FROM_DEADLINE` | approves a late claim, `decided_by` = `FINAL_SALE_EXEMPT` |
| final-sale items follow the ordinary time limit | `SAME_DEADLINE` | applies the ordinary window, `decided_by` = `RETURN_WINDOW` |
| the document never settles which one it is | `UNSTATED` | returns `UNCLEAR`, `decided_by` = `FINAL_SALE_UNDETERMINED` |

The first deployment carried a single boolean, `final_sale_counted_in_window`, and read
false as "not returnable". That collapsed the middle two rows into one, so a policy that
only removed the deadline, like the Northline fixture, denied every final-sale claim
instead of approving a late one. This build fixes it in four places:

* the profile field is `final_sale_rule`, a four state name, and the interpretation
  prompt asks for one of the four names and spells out the difference,
* a boolean answer, or any token outside the four names, is refused when the profile is
  validated rather than coerced, so the ambiguity cannot be stored in state,
* validators compare `final_sale_rule` as a substantive field, so a reader that saw
  "exempt from the deadline" never validates a reader that saw "not returnable",
* `UNSTATED` is a value rather than a guess: a final-sale claim on such a policy returns
  `UNCLEAR` with `FINAL_SALE_UNDETERMINED`, while ordinary claims on the same policy are
  still decided normally.

The exemption covers the deadline only. Receipt, packaging, condition and category still
decide a claim on an exempt final-sale item, and the regression tests assert exactly
that.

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

    policy_provenance : FROZEN | LIVE_VERIFIED
    policy_reading    : ""     | ACTIVE | UNSUPPORTED

Provenance says *where the bytes came from*. Reading says *whether the rules could be
extracted*. They are deliberately separate: a document can be perfectly attested and
still unreadable, and a readable document can be attested later.

### Enumerations accepted by `check_claim`

    channel   : ONLINE | STORE | MARKETPLACE
    category  : GENERAL | ELECTRONICS | APPAREL | FURNITURE | CONSUMABLE | CUSTOM
    condition : UNOPENED | OPENED | USED | DAMAGED

`days_since_delivery` is an integer from 0 to 3650. Any string outside these lists is
rejected with `UserError` before anything is stored.

### Outcomes

`REFUND_APPROVED` (with `refund_percent`), `REFUND_DENIED` (with the deciding rule in
`decided_by`), or `UNCLEAR` when the policy grants no checkable rule, was never
interpreted, or only grants returns through a merchant exception.

`decided_by` is one of `CHANNEL`, `CATEGORY`, `PROOF_OF_PURCHASE`, `PACKAGING`,
`FINAL_SALE`, `FINAL_SALE_EXEMPT`, `FINAL_SALE_UNDETERMINED`, `CONDITION`,
`RETURN_WINDOW`, `SPECIAL_ORDER`, `POLICY_UNSUPPORTED`, `POLICY_NOT_INTERPRETED`.

---

## Files

    contracts/return_window.py                        the contract
    tests/direct/test_return_window.py                89 direct tests
    fixtures/northline_return_policy.txt              30 day limit, final sale exempt from it
    fixtures/final_sale_prohibited.txt                final sale not returnable at all
    fixtures/final_sale_same_deadline.txt             final sale follows the ordinary limit
    fixtures/final_sale_unstated.txt                   final sale never mentioned
    requirements.txt                                  pinned toolchain

Every fixture is a single line, so it survives copy and paste into any form, and each
one is the document used for the on-chain regression claims below. Their SHA-256
digests, computed over the text as pasted with no trailing newline, are pinned in the
test suite:

| Fixture | SHA-256 |
| --- | --- |
| `northline_return_policy.txt` | `39ca0c8d2e37660feb315cb9d6eb425903b04fdcaff20bb42e79fc4b1fd4b824` |
| `final_sale_prohibited.txt` | `b3a4bb41c636bc6febd1359ef241d78093d26389f1fe86442b54ddc5041e332c` |
| `final_sale_same_deadline.txt` | `d7c6a79db9f77d19d88c4e99702a6edac232b8aae3114bde35f68f90f4631e5c` |
| `final_sale_unstated.txt` | `eb381eb4926f026a6f61e1d0ed817edb9ac9bc04b211cff1017f3caec45a2792` |

The contract tolerates a trailing newline when the same text arrives from an editor
that appends one, so the fingerprint stays stable across copy-paste.

Try it yourself:

    python3 -c "import hashlib; print(hashlib.sha256(open('fixtures/final_sale_prohibited.txt','rb').read().rstrip(b'\n')).hexdigest())"

---

## Running the tests

    python3 -m venv .venv && . .venv/bin/activate
    pip install -r requirements.txt
    pytest tests/direct/ -q

Expected: `89 passed`. The suite installs cleanly in a fresh virtualenv with the
pinned versions and needs no API key and no network access, because the model and the
web are mocked by `genlayer-test`.

Lint and schema check:

    genvm-lint check contracts/return_window.py

Expected: `Lint passed (3 checks)`, `Validation passed`, `Methods: 9 (5 view, 4 write)`.

### What the 89 tests cover

*Registration (no model):* hash verification, rejection of a hash that does not match
the text, short text, malformed hash, non-HTTPS source, duplicate ids, unknown ids,
and the frozen-text guarantee including trailing-newline tolerance.

*Interpretation (mocked model):* an ACTIVE reading with the expected profile, the
retry cap, rejection of a second interpretation, an UNSUPPORTED reading for a policy
with no checkable rule, and the rule that the nondeterministic block only ever sees
plain strings, never contract storage objects.

*Adjudication (no model at all):* every denial rule in isolation (`CHANNEL`,
`CATEGORY`, `PROOF_OF_PURCHASE`, `PACKAGING`, `FINAL_SALE`, `CONDITION`,
`RETURN_WINDOW`), the approval path with its percentage, `UNCLEAR` before
interpretation, `SPECIAL_ORDER` handling, `explain_claim` parity with `check_claim`,
and fact validation for ids, enums, ranges, and boolean typing.

*Final-sale regression (the review of the first deployment):* prohibited final-sale
returns denied at five days and at two hundred days, a final-sale return under the
ordinary deadline approved inside the window and denied after it, an exempt final-sale
return approved at two hundred days with `FINAL_SALE_EXEMPT` while receipt and
condition still deny it, an unstated policy returning `UNCLEAR` for a final-sale claim
and approving an ordinary claim on the same policy, the four named states and their
common phrasings accepted, a boolean or an off-schema token refused, the old boolean
field refused, `explain_claim` matching `check_claim`, and a validator rejecting both a
leader that reads `NOT_RETURNABLE` and one that reads `SAME_DEADLINE` when the agreed
reading is `EXEMPT_FROM_DEADLINE`.

*Fixtures (no model):* each demo fixture is one line and hashes to the pinned digest,
and each one registers and freezes with that hash.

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

Contract: `0x8F5deAD6858398FBa61D079Cd226E4680F984165`

This is the corrected build that answers the review of the first deployment. Deployment
transaction
`0xa6a5617e7fda15a838a63d7c768508a34340deefd8c78b39fcf9c2fbc6795227`
finished `FINALIZED` with `MAJORITY_AGREE`, leader `SUCCESS`, and the deployed code
matches this repository line for line after normalising the line endings the Studio
editor writes.

### Four policies, one per final-sale reading

| Policy | The sentence that matters | Rule the contract stored | Register | Interpret |
| --- | --- | --- | --- | --- |
| `final-exempt` | "Final-sale items are not covered by the 30-day limit." | `EXEMPT_FROM_DEADLINE` | `0xe1dec079…54e9` | `0x2c88cd3c…542b` |
| `final-prohibited` | "Final-sale items are not returnable at all" | `NOT_RETURNABLE` | `0xa6a7ef19…ddf2` | `0x36d095a5…4936` |
| `final-same` | "Final-sale items follow the standard 14-day return window" | `SAME_DEADLINE` | `0x83c4c739…bc44` | `0x6e4c2bf5…3eba` |
| `final-unstated` | nothing at all about final sale | `UNSTATED` | `0x3bc31f18…ed96` | `0xae21bbbf…a2b1` |

### Seven claims

| Claim | Policy | Final sale | Days | Outcome | decided_by | Transaction |
| --- | --- | --- | --- | --- | --- | --- |
| `fs-exempt-late` | `final-exempt` | yes | 200 | `REFUND_APPROVED` 85% | `FINAL_SALE_EXEMPT` | `0x441aead4…292d` |
| `fs-exempt-ordinary-late` | `final-exempt` | no | 45 | `REFUND_DENIED` 0% | `RETURN_WINDOW` | `0x11ec102b…b3d3` |
| `fs-prohibited` | `final-prohibited` | yes | 5 | `REFUND_DENIED` 0% | `FINAL_SALE` | `0x5db3e9c7…3c16` |
| `fs-same-inside` | `final-same` | yes | 10 | `REFUND_APPROVED` 100% | `RETURN_WINDOW` | `0x7ebe47ef…86ff` |
| `fs-same-late` | `final-same` | yes | 45 | `REFUND_DENIED` 0% | `RETURN_WINDOW` | `0xc6603e91…07ac2` |
| `fs-unstated` | `final-unstated` | yes | 10 | `UNCLEAR` 0% | `FINAL_SALE_UNDETERMINED` | `0x420821c7…85ec` |
| `fs-unstated-ordinary` | `final-unstated` | no | 10 | `REFUND_APPROVED` 70% | `RETURN_WINDOW` | `0x83092ebb…efcfa` |

Read the first two rows as a pair: the same policy and the same item type, and the day
count is the only reason one is approved and the other denied. Read rows one and three
as the pair the review asked for: same facts, opposite rules in the document, opposite
outcomes in code, and neither outcome came from a model.

### The disputed interpretation, kept in the record

The first attempt to interpret `final-same` did not reach consensus. Three validators
disagreed with the leader, so no reading was stored:
`0x195c9c646dfb9598b77c1801b87700698aa082c6264b98c375f1a196d4b3429e`. The cause was
the condition sentence, "opened items in complete condition are accepted", which one
model read as `OPENED` alone and another as `OPENED` and `UNOPENED`. The retry in the
table above was accepted with three agreeing validators and two idle, and the stored
reading settled on `OPENED`. This is the behaviour the contract is supposed to have: an
ambiguous sentence produces no state, not a guess.

Every hash above is also at
`https://explorer-studio.genlayer.com/tx/<hash>`.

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

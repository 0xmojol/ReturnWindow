tests/direct/test_return_window.py
"""Direct tests for ReturnWindow.

Four blocks:
1. registration and the frozen-text guarantee (no model)
2. consensus interpretation (mocked model answers)
3. deterministic adjudication (no model at all)
4. validator behaviour and provenance upgrade (mocked web)

The point of block 3 is to prove the refund outcome is computed in code, never
taken from a model answer.
"""

import hashlib
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
POLICY_TEXT = (ROOT / "fixtures" / "northline_return_policy.txt").read_text(encoding="utf-8")
POLICY_HASH = hashlib.sha256(POLICY_TEXT.encode("utf-8")).hexdigest()
SOLUTION_URL = (
    "https://raw.githubusercontent.com/0xmojol/ReturnWindow/"
    "main/fixtures/northline_return_policy.txt"
)
POLICY_ID = "northline-2026"
SDK_VERSION = "v0.2.16"
CONTRACT = "contracts/return_window.py"
FENCE = "`" * 3  # the contract spells its fence the same way

INTERPRETED_PROFILE = {
    "status": "INTERPRETED",
    "mode": "REFUND_PERCENT",
    "channels": ["ONLINE", "STORE"],
    "eligible_categories": ["APPAREL", "CUSTOM", "ELECTRONICS", "FURNITURE", "GENERAL"],
    "excluded_categories": ["CONSUMABLE"],
    "window_days": 30,
    "original_packaging_required": True,
    "proof_of_purchase_required": True,
    "final_sale_rule": "EXEMPT_FROM_DEADLINE",
    "allowed_conditions": ["UNOPENED"],
    "refund_percent": 85,
    "restocking_fee_percent": 15,
    "window_quote": "a return must start within 30 days of delivery",
    "condition_quote": "unopened, factory-sealed items only",
    "category_quote": "Non-returnable: CONSUMABLE and CUSTOM",
}

SPECIAL_ORDER_PROFILE = {
    "status": "INTERPRETED",
    "mode": "SPECIAL_ORDER",
    "channels": ["ONLINE", "STORE"],
    "eligible_categories": ["ELECTRONICS", "GENERAL"],
    "excluded_categories": ["CONSUMABLE"],
    "window_days": 30,
    "original_packaging_required": False,
    "proof_of_purchase_required": False,
    "final_sale_rule": "SAME_DEADLINE",
    "allowed_conditions": ["OPENED", "UNOPENED"],
    "requirement_quote": "Final-sale items are not covered by the 30-day limit",
}

GOOD_FACTS = {
    "channel": "ONLINE",
    "category": "ELECTRONICS",
    "days_since_delivery": 10,
    "condition": "UNOPENED",
    "has_receipt": True,
    "has_original_packaging": True,
    "is_final_sale": False,
}


def deploy(direct_deploy):
    return direct_deploy(CONTRACT, sdk_version=SDK_VERSION)


def register(contract, policy_id=POLICY_ID, source_url="", text=POLICY_TEXT):
    return contract.register_policy(
        policy_id,
        "Northline Supply Co.",
        "Pennsylvania, US",
        text,
        hashlib.sha256(text.encode("utf-8")).hexdigest(),
        source_url,
    )


def activate(contract, direct_vm, profile=None, source_url=""):
    register(contract, source_url=source_url)
    direct_vm.mock_llm(r".*", json.dumps(profile or INTERPRETED_PROFILE))
    return json.loads(contract.interpret_policy(POLICY_ID))


def claim(contract, claim_id, **overrides):
    facts = dict(GOOD_FACTS)
    facts.update(overrides)
    return json.loads(
        contract.check_claim(
            claim_id,
            POLICY_ID,
            facts["channel"],
            facts["category"],
            facts["days_since_delivery"],
            facts["condition"],
            facts["has_receipt"],
            facts["has_original_packaging"],
            facts["is_final_sale"],
        )
    )


# ---------------------------------------------------------------------------
# 1. registration and the frozen-text guarantee
# ---------------------------------------------------------------------------


def test_register_freezes_policy_text(direct_deploy):
    contract = deploy(direct_deploy)

    assert register(contract) == POLICY_ID

    policy = json.loads(contract.get_policy(POLICY_ID))
    assert policy["provenance"] == "FROZEN"
    assert policy["reading"] == ""
    assert policy["profile"] == ""
    assert policy["policy"]["policy_sha256"] == POLICY_HASH
    assert policy["policy"]["text_chars"] == len(POLICY_TEXT)
    assert policy["policy"]["merchant_name"] == "Northline Supply Co."
    assert policy["policy"]["source_url"] == ""
    assert contract.get_policy_text(POLICY_ID) == POLICY_TEXT


def test_register_rejects_a_hash_that_does_not_match_the_text(direct_deploy):
    contract = deploy(direct_deploy)

    with pytest.raises(Exception, match="does not match the supplied policy_text"):
        contract.register_policy(
            POLICY_ID,
            "Northline Supply Co.",
            "Pennsylvania, US",
            POLICY_TEXT,
            "0" * 64,
        )

    with pytest.raises(Exception, match="policy_id not found"):
        contract.get_policy(POLICY_ID)


def test_register_rejects_malformed_hash_short_text_and_duplicates(direct_deploy):
    contract = deploy(direct_deploy)

    with pytest.raises(Exception, match="64 hexadecimal"):
        contract.register_policy(POLICY_ID, "Merchant", "US", POLICY_TEXT, "abc123")

    with pytest.raises(Exception, match="policy_text must be between"):
        contract.register_policy(POLICY_ID, "Merchant", "US", "too short", POLICY_HASH)

    with pytest.raises(Exception, match="source_url must be HTTPS"):
        contract.register_policy(
            POLICY_ID, "Merchant", "US", POLICY_TEXT, POLICY_HASH, "http://insecure.example/p.txt"
        )

    register(contract)
    with pytest.raises(Exception, match="already exists"):
        register(contract)


@pytest.mark.parametrize("variant", ["exact", "no_trailing_newline", "extra_trailing_newline"])
def test_registration_tolerates_trailing_newline_editors(direct_deploy, variant):
    """The same policy pasted with or without a final newline freezes the same bytes."""
    contract = deploy(direct_deploy)
    text = {
        "exact": POLICY_TEXT,
        "no_trailing_newline": POLICY_TEXT.rstrip("\n"),
        "extra_trailing_newline": POLICY_TEXT + "\n",
    }[variant]

    contract.register_policy(
        POLICY_ID, "Northline Supply Co.", "Pennsylvania, US", text, POLICY_HASH
    )

    policy = json.loads(contract.get_policy(POLICY_ID))
    assert policy["policy"]["policy_sha256"] == POLICY_HASH
    assert policy["policy"]["text_sha256"] == POLICY_HASH
    assert contract.get_policy_text(POLICY_ID) == POLICY_TEXT
    assert policy["provenance"] == "FROZEN"


def test_unknown_policy_and_claim_are_rejected(direct_deploy):
    contract = deploy(direct_deploy)

    with pytest.raises(Exception, match="policy_id not found"):
        contract.interpret_policy("missing-policy")
    with pytest.raises(Exception, match="claim_id not found"):
        contract.get_claim("missing-claim")
    with pytest.raises(Exception, match="policy_id not found"):
        contract.confirm_source("missing-policy")


def test_claim_facts_are_validated_before_storage(direct_deploy):
    contract = deploy(direct_deploy)

    with pytest.raises(Exception, match="policy_id not found"):
        contract.check_claim("c1", "missing", "ONLINE", "GENERAL", 1, "UNOPENED", True, True, False)

    register(contract)
    with pytest.raises(Exception, match="unsupported product category"):
        contract.check_claim("c1", POLICY_ID, "ONLINE", "SPACECRAFT", 1, "UNOPENED", True, True, False)
    with pytest.raises(Exception, match="unsupported item condition"):
        contract.check_claim("c1", POLICY_ID, "ONLINE", "GENERAL", 1, "MELTED", True, True, False)
    with pytest.raises(Exception, match="unsupported sales channel"):
        contract.check_claim("c1", POLICY_ID, "CARRIER_PIGEON", "GENERAL", 1, "UNOPENED", True, True, False)
    with pytest.raises(Exception, match="days_since_delivery must be between"):
        contract.check_claim("c1", POLICY_ID, "ONLINE", "GENERAL", 5000, "UNOPENED", True, True, False)


# ---------------------------------------------------------------------------
# 1b. the demo fixtures used for the on-chain regression claims
#
# Each fixture states the final-sale rule in one of the four ways the profile can
# express, and each hash is pinned so the text a reviewer registers on chain is the
# same text this repository ships. The rule that a fixture is expected to produce is
# recorded beside it; interpretation itself is exercised with mocked model answers.
# ---------------------------------------------------------------------------

DEMO_FIXTURES = {
    # final-sale items can be returned but the deadline does not apply to them
    "northline_return_policy.txt": "39ca0c8d2e37660feb315cb9d6eb425903b04fdcaff20bb42e79fc4b1fd4b824",
    # final-sale items cannot be returned at all
    "final_sale_prohibited.txt": "b3a4bb41c636bc6febd1359ef241d78093d26389f1fe86442b54ddc5041e332c",
    # final-sale items follow the ordinary deadline
    "final_sale_same_deadline.txt": "d7c6a79db9f77d19d88c4e99702a6edac232b8aae3114bde35f68f90f4631e5c",
    # the document never mentions final sale
    "final_sale_unstated.txt": "eb381eb4926f026a6f61e1d0ed817edb9ac9bc04b211cff1017f3caec45a2792",
}


@pytest.mark.parametrize("name,expected_hash", sorted(DEMO_FIXTURES.items()))
def test_demo_fixture_matches_its_pinned_hash(name, expected_hash):
    text = (ROOT / "fixtures" / name).read_text(encoding="utf-8")
    assert text.count("\n") <= 1, "a demo fixture is one line so it survives copy and paste"
    assert hashlib.sha256(text.rstrip("\n").encode("utf-8")).hexdigest() == expected_hash


@pytest.mark.parametrize("name,expected_hash", sorted(DEMO_FIXTURES.items()))
def test_demo_fixture_registers_and_freezes(direct_deploy, name, expected_hash):
    text = (ROOT / "fixtures" / name).read_text(encoding="utf-8")
    contract = deploy(direct_deploy)

    policy_id = "demo-" + name.replace(".txt", "").replace("_", "-")
    contract.register_policy(
        policy_id, "Fixture Merchant", "Pennsylvania, US", text, expected_hash
    )

    stored = json.loads(contract.get_policy(policy_id))
    assert stored["policy"]["policy_sha256"] == expected_hash
    assert stored["provenance"] == "FROZEN"
    # the frozen form is the variant whose bytes matched the declared hash
    assert contract.get_policy_text(policy_id) == text.rstrip("\n")


# ---------------------------------------------------------------------------
# 2. consensus interpretation
# ---------------------------------------------------------------------------


def test_interpret_policy_stores_active_reading(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    interpreted = activate(contract, direct_vm)

    assert interpreted["reading"] == "ACTIVE"
    assert interpreted["provenance"] == "FROZEN"

    profile = json.loads(interpreted["profile"])
    assert profile["mode"] == "REFUND_PERCENT"
    assert profile["window_days"] == 30
    assert profile["refund_percent"] == 85
    assert profile["restocking_fee_percent"] == 15
    assert profile["allowed_conditions"] == ["UNOPENED"]
    assert profile["channels"] == ["ONLINE", "STORE"]
    assert profile["excluded_categories"] == ["CONSUMABLE"]
    assert profile["window_quote"] in " ".join(POLICY_TEXT.split())

    stored = json.loads(contract.get_policy(POLICY_ID))
    assert stored["reading"] == "ACTIVE"
    assert stored["profile"] == interpreted["profile"]


def test_second_interpretation_is_rejected(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    with pytest.raises(Exception, match="policy has already been interpreted"):
        contract.interpret_policy(POLICY_ID)


@pytest.mark.parametrize(
    "bad_profile,expected_error",
    [
        (
            {**INTERPRETED_PROFILE, "refund_percent": 90, "restocking_fee_percent": 15},
            "must sum to 100",
        ),
        ({**INTERPRETED_PROFILE, "window_days": 400}, "window_days must be between"),
        ({**INTERPRETED_PROFILE, "window_days": True}, "window_days must be between"),
        ({**INTERPRETED_PROFILE, "mode": "GUESS"}, "unsupported interpretation mode"),
        ({**INTERPRETED_PROFILE, "excluded_categories": ["GENERAL"]}, "both eligible and excluded"),
        ({**INTERPRETED_PROFILE, "channels": ["DRONE"]}, "channels contains an unsupported value"),
        ({**INTERPRETED_PROFILE, "allowed_conditions": []}, "must be a non-empty list"),
        ({**INTERPRETED_PROFILE, "status": "MAYBE"}, "invalid interpretation status"),
    ],
)
def test_malformed_model_answer_is_rejected(direct_vm, direct_deploy, bad_profile, expected_error):
    contract = deploy(direct_deploy)
    register(contract)
    direct_vm.mock_llm(r".*", json.dumps(bad_profile))

    with pytest.raises(Exception, match=expected_error):
        contract.interpret_policy(POLICY_ID)

    assert json.loads(contract.get_policy(POLICY_ID))["reading"] == ""


@pytest.mark.parametrize(
    "payload",
    [
        {k: v for k, v in INTERPRETED_PROFILE.items() if k != "status"},
        {"profile": INTERPRETED_PROFILE},
        json.dumps({"rule": INTERPRETED_PROFILE}),
    ],
)
def test_profile_without_status_or_inside_a_wrapper_is_accepted(direct_vm, direct_deploy, payload):
    """The live run failed with "invalid interpretation status" because the model
    omitted status. The profile is derived from validated fields, so that must work."""
    contract = deploy(direct_deploy)
    register(contract)
    direct_vm.mock_llm(r".*", json.dumps(payload))

    interpreted = json.loads(contract.interpret_policy(POLICY_ID))
    assert interpreted["reading"] == "ACTIVE"
    assert json.loads(interpreted["profile"])["window_days"] == 30


@pytest.mark.parametrize(
    "bad_answer",
    [
        {**INTERPRETED_PROFILE, "window_quote": "returns are accepted for 90 days"},
        {**INTERPRETED_PROFILE, "condition_quote": ""},
        {**INTERPRETED_PROFILE, "original_packaging_required": "yes"},
        {**INTERPRETED_PROFILE, "channels": "ONLINE and STORE"},
        {**INTERPRETED_PROFILE, "eligible_categories": ["general", "electronics"]},
        {**INTERPRETED_PROFILE, "window_days": "30 days"},
        {"status": "INTERPRETED", "profile": INTERPRETED_PROFILE},
        FENCE + "json\n" + json.dumps(INTERPRETED_PROFILE) + "\n" + FENCE,
        "Here is the policy:\n" + json.dumps(INTERPRETED_PROFILE),
    ],
)
def test_messy_model_output_is_repaired_not_rejected(direct_vm, direct_deploy, bad_answer):
    """A real model paraphrases, wraps JSON in a fence, or prepends a sentence.

    None of that changes the substantive reading, so it must not burn a consensus
    round. Only a genuine contradiction is rejected.
    """
    contract = deploy(direct_deploy)
    register(contract)
    direct_vm.mock_llm(r".*", bad_answer if isinstance(bad_answer, str) else json.dumps(bad_answer))

    interpreted = json.loads(contract.interpret_policy(POLICY_ID))
    assert interpreted["reading"] == "ACTIVE"

    profile = json.loads(interpreted["profile"])
    assert profile["window_days"] == 30
    assert profile["refund_percent"] == 85
    assert profile["channels"] == ["ONLINE", "STORE"]
    assert profile["excluded_categories"] == ["CONSUMABLE"]
    assert profile["allowed_conditions"] == ["UNOPENED"]
    # evidence is still anchored to the frozen bytes, never invented
    for field in ("window_quote", "condition_quote", "category_quote"):
        assert profile[field]
        assert profile[field] in " ".join(POLICY_TEXT.split())


def test_unsupported_reading_can_be_retried_then_capped(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    register(contract)
    direct_vm.mock_llm(r".*", json.dumps({"status": "UNSUPPORTED"}))

    assert json.loads(contract.interpret_policy(POLICY_ID))["reading"] == "UNSUPPORTED"

    direct_vm.clear_mocks()
    direct_vm.mock_llm(r".*", json.dumps(INTERPRETED_PROFILE))
    retried = json.loads(contract.interpret_policy(POLICY_ID))
    assert retried["reading"] == "ACTIVE"

    direct_vm.clear_mocks()
    with pytest.raises(Exception, match="already been interpreted"):
        contract.interpret_policy(POLICY_ID)


def test_interpretation_attempts_are_capped(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    register(contract)
    direct_vm.mock_llm(r".*", json.dumps({"status": "UNSUPPORTED"}))

    contract.interpret_policy(POLICY_ID)
    contract.interpret_policy(POLICY_ID)
    contract.interpret_policy(POLICY_ID)

    assert json.loads(contract.get_policy_stats(POLICY_ID))["interpret_attempts"] == 3
    with pytest.raises(Exception, match="attempt limit reached"):
        contract.interpret_policy(POLICY_ID)


def test_unsupported_policy_never_produces_a_guess(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    register(contract)
    direct_vm.mock_llm(r".*", json.dumps({"status": "UNSUPPORTED"}))

    interpreted = json.loads(contract.interpret_policy(POLICY_ID))
    assert interpreted["reading"] == "UNSUPPORTED"

    result = claim(contract, "claim-unsupported-policy")
    assert result["outcome"] == "UNCLEAR"
    assert result["decided_by"] == "POLICY_UNSUPPORTED"


# ---------------------------------------------------------------------------
# 3. deterministic adjudication
# ---------------------------------------------------------------------------


def test_claim_on_uninterpreted_policy_is_unclear(direct_deploy):
    contract = deploy(direct_deploy)
    register(contract)

    result = claim(contract, "claim-too-early")
    assert result["outcome"] == "UNCLEAR"
    assert result["decided_by"] == "POLICY_NOT_INTERPRETED"


def test_compliant_claim_is_approved(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    result = claim(contract, "claim-approved")
    assert result["outcome"] == "REFUND_APPROVED"
    assert result["refund_percent"] == 85
    assert result["decided_by"] == "RETURN_WINDOW"
    assert result["policy_reading"] == "ACTIVE"
    assert result["policy_provenance"] == "FROZEN"

    stored = json.loads(contract.get_claim("claim-approved"))
    assert stored["outcome"] == "REFUND_APPROVED"
    assert stored["limitation"].startswith("Order facts are caller-supplied")
    assert json.loads(contract.get_policy_stats(POLICY_ID))["claim_count"] == 1


def test_claim_on_the_last_deadline_day_is_approved(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    assert claim(contract, "claim-day-30", days_since_delivery=30)["outcome"] == "REFUND_APPROVED"


def test_claim_one_day_late_is_denied(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    result = claim(contract, "claim-day-31", days_since_delivery=31)
    assert result["outcome"] == "REFUND_DENIED"
    assert result["refund_percent"] == 0
    assert result["decided_by"] == "RETURN_WINDOW"


@pytest.mark.parametrize(
    "overrides,decided_by",
    [
        ({"channel": "MARKETPLACE"}, "CHANNEL"),
        ({"category": "CONSUMABLE"}, "CATEGORY"),
        ({"condition": "OPENED"}, "CONDITION"),
        ({"has_receipt": False}, "PROOF_OF_PURCHASE"),
        ({"has_original_packaging": False}, "PACKAGING"),
    ],
)
def test_each_policy_clause_denies_independently(direct_vm, direct_deploy, overrides, decided_by):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    result = claim(contract, f"claim-denied-{decided_by.lower()}", **overrides)
    assert result["outcome"] == "REFUND_DENIED"
    assert result["decided_by"] == decided_by


# ---------------------------------------------------------------------------
# 3a. regression: the final-sale rule is three cases, not one boolean
#
# The review of the first deployment reported that the interpretation prompt mapped
# both "final-sale returns are forbidden" and "final-sale returns are exempt from the
# deadline" onto the same false, and that _adjudicate then denied both. The profile now
# carries final_sale_rule with four named states, and each state is asserted here.
# ---------------------------------------------------------------------------


def profile_with_rule(rule):
    return {**INTERPRETED_PROFILE, "final_sale_rule": rule}


def test_final_sale_prohibited_denies_a_final_sale_claim_at_any_distance(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm, profile=profile_with_rule("NOT_RETURNABLE"))

    for claim_id, days in (("fs-prohibited-5", 5), ("fs-prohibited-200", 200)):
        result = claim(contract, claim_id, is_final_sale=True, days_since_delivery=days)
        assert result["outcome"] == "REFUND_DENIED"
        assert result["decided_by"] == "FINAL_SALE"
        assert result["refund_percent"] == 0

    ordinary = claim(contract, "fs-prohibited-ordinary", days_since_delivery=10)
    assert ordinary["outcome"] == "REFUND_APPROVED"


def test_final_sale_same_deadline_keeps_the_normal_window(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm, profile=profile_with_rule("SAME_DEADLINE"))

    inside = claim(contract, "fs-same-10", is_final_sale=True, days_since_delivery=10)
    assert inside["outcome"] == "REFUND_APPROVED"
    assert inside["decided_by"] == "RETURN_WINDOW"
    assert inside["refund_percent"] == 85

    late = claim(contract, "fs-same-45", is_final_sale=True, days_since_delivery=45)
    assert late["outcome"] == "REFUND_DENIED"
    assert late["decided_by"] == "RETURN_WINDOW"
    assert late["refund_percent"] == 0


def test_final_sale_exempt_from_deadline_allows_a_late_return(direct_vm, direct_deploy):
    """The fixture says final-sale items are not covered by the 30 day limit.

    That removes the deadline, it does not remove the right to return, so a late
    final-sale return is approved instead of being denied as a prohibition.
    """
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    result = claim(contract, "fs-exempt-200", is_final_sale=True, days_since_delivery=200)
    assert result["outcome"] == "REFUND_APPROVED"
    assert result["refund_percent"] == 85
    assert result["decided_by"] == "FINAL_SALE_EXEMPT"

    # the exemption covers the deadline only: the other clauses still deny
    no_receipt = claim(
        contract,
        "fs-exempt-noreceipt",
        is_final_sale=True,
        days_since_delivery=200,
        has_receipt=False,
    )
    assert no_receipt["outcome"] == "REFUND_DENIED"
    assert no_receipt["decided_by"] == "PROOF_OF_PURCHASE"

    opened = claim(
        contract,
        "fs-exempt-opened",
        is_final_sale=True,
        days_since_delivery=200,
        condition="OPENED",
    )
    assert opened["outcome"] == "REFUND_DENIED"
    assert opened["decided_by"] == "CONDITION"

    late_ordinary = claim(contract, "fs-exempt-ordinary-late", days_since_delivery=45)
    assert late_ordinary["outcome"] == "REFUND_DENIED"
    assert late_ordinary["decided_by"] == "RETURN_WINDOW"


def test_final_sale_unstated_makes_only_the_final_sale_claim_unclear(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm, profile=profile_with_rule("UNSTATED"))

    result = claim(contract, "fs-unstated", is_final_sale=True, days_since_delivery=10)
    assert result["outcome"] == "UNCLEAR"
    assert result["decided_by"] == "FINAL_SALE_UNDETERMINED"
    assert result["refund_percent"] == 0

    ordinary = claim(contract, "fs-unstated-ordinary", days_since_delivery=10)
    assert ordinary["outcome"] == "REFUND_APPROVED"


def test_explain_claim_matches_check_claim_on_the_exempt_case(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    dry = json.loads(
        contract.explain_claim(POLICY_ID, "ONLINE", "ELECTRONICS", 200, "UNOPENED", True, True, True)
    )
    assert dry["outcome"] == "REFUND_APPROVED"
    assert dry["decided_by"] == "FINAL_SALE_EXEMPT"
    assert dry["refund_percent"] == 85


def test_final_sale_rule_is_stored_by_the_interpreter(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    interpreted = activate(contract, direct_vm)

    profile = json.loads(interpreted["profile"])
    assert profile["final_sale_rule"] == "EXEMPT_FROM_DEADLINE"
    assert "final_sale_counted_in_window" not in profile


@pytest.mark.parametrize(
    "answer,expected",
    [
        ("EXEMPT_FROM_DEADLINE", "EXEMPT_FROM_DEADLINE"),
        ("no_deadline", "EXEMPT_FROM_DEADLINE"),
        ("not subject to the deadline", "EXEMPT_FROM_DEADLINE"),
        ("NOT_RETURNABLE", "NOT_RETURNABLE"),
        ("prohibited", "NOT_RETURNABLE"),
        ("SAME_DEADLINE", "SAME_DEADLINE"),
        ("counted in window", "SAME_DEADLINE"),
        ("UNSTATED", "UNSTATED"),
        ("not stated", "UNSTATED"),
    ],
)
def test_final_sale_rule_accepts_the_named_states_and_common_phrasings(
    direct_vm, direct_deploy, answer, expected
):
    contract = deploy(direct_deploy)
    register(contract)
    direct_vm.mock_llm(r".*", json.dumps({**INTERPRETED_PROFILE, "final_sale_rule": answer}))

    profile = json.loads(json.loads(contract.interpret_policy(POLICY_ID))["profile"])
    assert profile["final_sale_rule"] == expected


@pytest.mark.parametrize("answer", [False, True, "maybe", "partly exempt", None, ["EXEMPT"]])
def test_final_sale_rule_refuses_a_boolean_or_a_token_outside_the_schema(
    direct_vm, direct_deploy, answer
):
    payload = {k: v for k, v in INTERPRETED_PROFILE.items() if k != "final_sale_rule"}
    payload["final_sale_rule"] = answer

    contract = deploy(direct_deploy)
    register(contract)
    direct_vm.mock_llm(r".*", json.dumps(payload))

    with pytest.raises(Exception, match="final_sale_rule must be one of"):
        contract.interpret_policy(POLICY_ID)

    assert json.loads(contract.get_policy(POLICY_ID))["reading"] == ""


def test_the_old_boolean_field_is_no_longer_accepted(direct_vm, direct_deploy):
    legacy = {k: v for k, v in INTERPRETED_PROFILE.items() if k != "final_sale_rule"}
    legacy["final_sale_counted_in_window"] = False

    contract = deploy(direct_deploy)
    register(contract)
    direct_vm.mock_llm(r".*", json.dumps(legacy))

    with pytest.raises(Exception, match="final_sale_rule must be one of"):
        contract.interpret_policy(POLICY_ID)


def test_validator_rejects_a_leader_that_confuses_exemption_with_prohibition(
    direct_vm, direct_deploy
):
    """The exact defect the review reported: those two readings must not compare equal."""
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    direct_vm.clear_mocks()
    direct_vm.mock_llm(
        r".*", json.dumps({**INTERPRETED_PROFILE, "final_sale_rule": "NOT_RETURNABLE"})
    )
    assert direct_vm.run_validator() is False

    direct_vm.clear_mocks()
    direct_vm.mock_llm(
        r".*", json.dumps({**INTERPRETED_PROFILE, "final_sale_rule": "SAME_DEADLINE"})
    )
    assert direct_vm.run_validator() is False

    direct_vm.clear_mocks()
    direct_vm.mock_llm(r".*", json.dumps(INTERPRETED_PROFILE))
    assert direct_vm.run_validator() is True


def test_duplicate_claim_id_is_rejected(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    claim(contract, "claim-once")
    with pytest.raises(Exception, match="already exists"):
        claim(contract, "claim-once")


def test_special_order_policy_never_auto_approves(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm, profile=SPECIAL_ORDER_PROFILE)

    result = claim(contract, "claim-goodwill")
    assert result["outcome"] == "UNCLEAR"
    assert result["decided_by"] == "SPECIAL_ORDER"


def test_explain_claim_is_a_dry_run(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    approved = json.loads(
        contract.explain_claim(
            POLICY_ID, "ONLINE", "ELECTRONICS", 10, "UNOPENED", True, True, False
        )
    )
    assert approved["outcome"] == "REFUND_APPROVED"
    assert approved["refund_percent"] == 85

    denied = json.loads(
        contract.explain_claim(
            POLICY_ID, "ONLINE", "ELECTRONICS", 45, "UNOPENED", True, True, False
        )
    )
    assert denied["outcome"] == "REFUND_DENIED"
    assert denied["decided_by"] == "RETURN_WINDOW"

    with pytest.raises(Exception, match="claim_id not found"):
        contract.get_claim("claim-from-dry-run")


def test_claim_count_accumulates_per_policy(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    claim(contract, "claim-1")
    claim(contract, "claim-2", days_since_delivery=200)

    stats = json.loads(contract.get_policy_stats(POLICY_ID))
    assert stats["claim_count"] == 2
    assert stats["claim_seq"] == 2
    assert stats["reading"] == "ACTIVE"


# ---------------------------------------------------------------------------
# 3b. regression: the nondeterministic block must not read contract storage
# ---------------------------------------------------------------------------


def test_nondet_block_only_sees_plain_strings():
    """The first Studio run failed with Undetermined because the closure read state.

    Contract storage must not be read inside a nondeterministic block, so the text
    has to be captured as a plain string before the equivalence block. This pins that
    the nondet callables do not mention a storage attribute.
    """
    source = (ROOT / CONTRACT).read_text(encoding="utf-8")
    body = source[source.index("def leader_fn()"):source.index("agreed = json.loads")]
    for forbidden in ("self.policy_texts", "self.policies", "self.policy_profiles"):
        assert forbidden not in body, f"storage read leaked into the nondet block: {forbidden}"
    assert "rendered_prompt" in body
    assert "frozen_text" in body


# ---------------------------------------------------------------------------
# 4. validator behaviour and provenance upgrade
# ---------------------------------------------------------------------------


def test_validator_accepts_an_honest_leader(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    direct_vm.clear_mocks()
    direct_vm.mock_llm(r".*", json.dumps(INTERPRETED_PROFILE))
    assert direct_vm.run_validator() is True


def test_validator_accepts_an_agreed_unsupported_policy(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    register(contract)
    direct_vm.mock_llm(r".*", json.dumps({"status": "UNSUPPORTED"}))
    contract.interpret_policy(POLICY_ID)

    direct_vm.clear_mocks()
    direct_vm.mock_llm(r".*", json.dumps({"status": "UNSUPPORTED"}))
    assert direct_vm.run_validator() is True


def test_validator_rejects_a_leader_that_reads_the_wrong_deadline(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    direct_vm.clear_mocks()
    direct_vm.mock_llm(r".*", json.dumps({**INTERPRETED_PROFILE, "window_days": 90}))
    assert direct_vm.run_validator() is False


def test_validator_rejects_a_leader_that_overstates_the_refund(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    generous = {**INTERPRETED_PROFILE, "refund_percent": 100, "restocking_fee_percent": 0}

    direct_vm.clear_mocks()
    direct_vm.mock_llm(r".*", json.dumps(generous))
    assert direct_vm.run_validator() is False


def test_validator_rejects_a_leader_that_flips_the_mode(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    direct_vm.clear_mocks()
    direct_vm.mock_llm(r".*", json.dumps(SPECIAL_ORDER_PROFILE))
    assert direct_vm.run_validator() is False


def test_validator_repairs_a_fabricated_quote_but_rejects_a_wrong_number(direct_vm, direct_deploy):
    """A paraphrased quote is recovered from the document on both sides, so it agrees.
    A different deadline is a substantive disagreement and is rejected."""
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    direct_vm.clear_mocks()
    direct_vm.mock_llm(r".*", json.dumps({**INTERPRETED_PROFILE, "window_quote": "thirty days"}))
    assert direct_vm.run_validator() is True

    direct_vm.clear_mocks()
    direct_vm.mock_llm(r".*", json.dumps({**INTERPRETED_PROFILE, "window_days": 90}))
    assert direct_vm.run_validator() is False


def test_validator_rejects_a_leader_when_the_model_answer_is_unusable(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    direct_vm.clear_mocks()
    direct_vm.mock_llm(r".*", "the policy probably allows returns")
    assert direct_vm.run_validator() is False


def test_confirm_source_upgrades_provenance(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm, source_url=SOLUTION_URL)

    before = json.loads(contract.get_policy(POLICY_ID))
    assert before["provenance"] == "FROZEN"

    direct_vm.mock_web(SOLUTION_URL, {"status": 200, "body": POLICY_TEXT})
    confirmed = json.loads(contract.confirm_source(POLICY_ID))

    assert confirmed["provenance"] == "LIVE_VERIFIED"
    assert confirmed["reading"] == "ACTIVE"
    assert confirmed["source_verified_sha256"] == POLICY_HASH

    stored = json.loads(contract.get_policy(POLICY_ID))
    assert stored["provenance"] == "LIVE_VERIFIED"
    assert stored["policy"]["source_verified_sha256"] == POLICY_HASH


def test_confirm_source_rejects_a_changed_live_document(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm, source_url=SOLUTION_URL)

    direct_vm.mock_web(SOLUTION_URL, {"status": 200, "body": POLICY_TEXT + "\nlate edit\n"})
    with pytest.raises(Exception):
        contract.confirm_source(POLICY_ID)

    assert json.loads(contract.get_policy(POLICY_ID))["provenance"] == "FROZEN"


def test_confirm_source_requires_a_registered_url(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm)

    with pytest.raises(Exception, match="no registered source_url"):
        contract.confirm_source(POLICY_ID)


def test_claim_after_provenance_upgrade_still_decides_in_code(direct_vm, direct_deploy):
    contract = deploy(direct_deploy)
    activate(contract, direct_vm, source_url=SOLUTION_URL)
    direct_vm.mock_web(SOLUTION_URL, {"status": 200, "body": POLICY_TEXT})
    contract.confirm_source(POLICY_ID)

    approved = claim(contract, "claim-after-upgrade")
    assert approved["outcome"] == "REFUND_APPROVED"
    assert approved["policy_provenance"] == "LIVE_VERIFIED"

    denied = claim(contract, "claim-after-upgrade-late", days_since_delivery=60)
    assert denied["outcome"] == "REFUND_DENIED"

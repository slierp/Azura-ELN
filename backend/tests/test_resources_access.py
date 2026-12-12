"""Phase 4b — the category access-control cascade (defect C1, prompt 09).

The question this file answers, in one sentence: **a category is visible to a
restricted session iff it and every one of its ancestors grant that session's
prefix mask** — never more, never less (prompt 09 §3).

Fixture set: `tests/conftest.py` (prompt 08 §4), consumed unmodified —
`Root` (`restrict_access=True`, `runsheet_access=0b001`) -> `Child` -> `Grandchild`
with `Child`/`Grandchild` unrestricted underneath it, plus `Other` -> `OtherChild`
and the top-level `Locked` (`runsheet_access=0b100`); the sessions are `user_open`
(`res=false`), `user_a` (`acc=0b001`) and `user_b` (`acc=0b010`).

Pre-fix state (`resources/views.py:142-174`, pinned by `tests/test_resources_contract.py`
when prompt 08 froze the contract): the cascade reached exactly one level — the second
loop tested `instance.parent_id.id` against `excluded_categories` only, never against
the `excluded_children` set it was building — so `user_b` lost `Root` and `Child` but
**kept `Grandchild`**, together with `rec-Grandchild` and that category's
`ToolQualification`. Every test naming that leak fails before the fix and passes
after; both `pytest -q` runs are recorded in `prompts/90-session-log.md`.

Coverage required by prompt 09 §8: the grandchild leak, the positive case not
over-restricted, a 3-deep chain whose **middle** category is restricted, cycle
protection, the >32-bit mask guard, the `alphabet[i]` overflow of `get_prefix_list`,
plus the §4 decisions (a filtered queryset / an unresolvable ancestor fail **closed**),
the §5 write guards of the category-scoped endpoints, and the same leak through the
`runsheets` `add-step` door.
"""

import contextlib
import json
import re
import signal
import uuid
from pathlib import Path

import pytest
from django.db import connections
from django.test.utils import CaptureQueriesContext

from resources import views as resources_views
from resources.models import ProcessCategory
from resources.views import RestrictedCategoriesMixin, get_prefix_list

API = "/api/"

# The truth table prompt 09 §9 asks for: session x category -> visible/hidden.
VISIBLE = {
    "user_open": {"Child", "Grandchild", "Locked", "Other", "OtherChild", "Root"},
    "user_a": {"Child", "Grandchild", "Other", "OtherChild", "Root"},
    # `user_b` (bit 1) loses `Root` and therefore the **whole** subtree under it.
    "user_b": {"Other", "OtherChild"},
}

# `get_prefix_list` maps bit 0 -> 'A'; the alphabet ends at 'Z' (bit 25) while the
# access fields define 32 bits, so bits 26..31 name no prefix at all.
ALPHABET_SIZE = 26
MASK_BITS = 32


def body_of(response):
    return response.content.decode("utf-8", "replace")


def visible_names(client, body=False):
    """The category names `get-processcategories` returns for that session."""
    response = client.put(API + "get-processcategories", data=json.dumps(body),
                          content_type="application/json")
    assert response.status_code == 200, body_of(response)[:160]
    return [row["name"] for row in json.loads(body_of(response))]


def scanned(queryset, acc):
    """The mixin's own verdict, without an HTTP layer in between."""
    return RestrictedCategoriesMixin().getRestrictedCategories(queryset, {"res": True, "acc": acc})


def query_count(do_request):
    """Every SQL statement one request issues, off the default connection."""
    with CaptureQueriesContext(connections["default"]) as captured:
        do_request()
    return captured.captured_queries


@contextlib.contextmanager
def watchdog(seconds=5):
    """Turn a hang into a failure: SIGALRM is Linux/main-thread only, as this host is."""
    def trip(signum, frame):
        raise AssertionError(
            f"getRestrictedCategories did not return within {seconds}s - the pre-fix "
            f"walk spins forever on a parent cycle (prompt 09 §3)")

    previous = signal.signal(signal.SIGALRM, trip)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


# ----------------------------------------------------------------------------------
# §2 — the leak reproduced, and the positive case that must not over-restrict
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_user_b_sees_none_of_the_excluded_root_subtree(client_for, resource_users, resource_rows):
    """The reproduction prompt 09 §2 asks for: `user_b` must see none of `Root`,
    `Child`, `Grandchild`. **Fails pre-fix** on `Grandchild`, passes after."""
    seen = set(visible_names(client_for(resource_users["user_b"])))

    assert "Root" not in seen, seen
    assert "Child" not in seen, seen
    assert "Grandchild" not in seen, (
        f"the grandchild of an excluded root stayed visible: {sorted(seen)}")


@pytest.mark.django_db
def test_the_positive_case_is_not_over_restricted(client_for, resource_users, resource_rows):
    """`user_a` owns bit 0, which is all `Root` requires, so the whole subtree stays
    visible: the fix must not hide everything under a restricted root."""
    seen = set(visible_names(client_for(resource_users["user_a"])))

    assert {"Root", "Child", "Grandchild"} <= seen, sorted(seen)
    assert "Locked" not in seen, sorted(seen)  # bit 2: visible to neither fixture user


@pytest.mark.django_db
@pytest.mark.parametrize("user,expected", sorted(VISIBLE.items()),
                         ids=[f"visible[{user}]" for user, _ in sorted(VISIBLE.items())])
def test_the_visibility_of_every_session_is_exactly_the_truth_table(user, expected,
                                                                  client_for, resource_users,
                                                                  resource_rows):
    """Report §9.2: user x category -> visible/hidden, as one exact set per session."""
    seen = set(visible_names(client_for(resource_users[user])))
    assert seen == expected, f"{user} saw {sorted(seen)}"


@pytest.mark.django_db
def test_hiding_a_category_hides_the_rows_hanging_off_it(client_for, resource_users, resource_rows):
    """`get-active-resources` and `get-processrecipes` must not leak the protocol text
    or the qualification of a category the session may not see."""
    body = json.loads(body_of(
        client_for(resource_users["user_b"]).get(API + "get-active-resources")))
    assert [len(body[key]) for key in ("categories", "recipes", "qualifications")] == [2, 0, 1], (
        {key: len(body[key]) for key in body})
    # `Tool` rows carry no category FK, so tools/operators stay in the response (§5).
    assert [len(body[key]) for key in ("tools", "operators")] == [2, 1]

    listed = json.loads(body_of(
        client_for(resource_users["user_b"]).get(API + "get-processrecipes")))
    assert [row["name"] for row in listed] == [], listed



@pytest.mark.django_db
def test_the_hidden_category_recipe_read_keeps_the_list_shape(client_for, resource_users,
                                                             resource_rows):
    """Prompt 09 §5: switching the dead `return Response({}, 200)` branch at
    `views.py:344-345` on would turn the JSON **list** `[]` into the JSON **object** `{}`
    — a response-shape change. It is therefore flagged for the operator
    (`docs/api/resources.md` §6) and not shipped."""
    for category in ("Root", "Child", "Grandchild", "Locked"):
        response = client_for(resource_users["user_b"]).post(
            API + "get-processrecipes",
            data=json.dumps({"category_id": str(resource_rows["categories"][category].id)}),
            content_type="application/json")
        assert response.status_code == 200, (category, body_of(response)[:160])
        assert body_of(response) == "[]", (category, body_of(response)[:160])


# ----------------------------------------------------------------------------------
# §3 — the cascade at arbitrary depth
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_restriction_in_the_middle_of_a_chain_cascades_to_every_descendant(
        client_for, resource_users, category_tree):
    """`Other` -> `Mid` (restricted, bit 1) -> `Leaf` -> `Leaflet`.

    `user_a` lacks bit 1, so `Mid` **and both descendants** are hidden while the
    unrestricted top of that chain stays visible; `user_b` sees all four."""
    top = category_tree["Other"]
    mid = ProcessCategory.objects.create(name="Mid", parent_id=top, restrict_access=True,
                                         runsheet_access=0b010)
    leaf = ProcessCategory.objects.create(name="Leaf", parent_id=mid)
    leaflet = ProcessCategory.objects.create(name="Leaflet", parent_id=leaf)

    assert set(visible_names(client_for(resource_users["user_a"]))) == {
        "Root", "Child", "Grandchild", "Other", "OtherChild"}
    assert set(visible_names(client_for(resource_users["user_b"]))) == {
        "Mid", "Leaf", "Leaflet", "Other", "OtherChild"}

    excluded = scanned(ProcessCategory.objects.all(), 0b001)
    assert {str(mid.id), str(leaf.id), str(leaflet.id)} <= excluded, sorted(excluded)
    assert str(top.id) not in excluded


@pytest.mark.django_db
def test_a_restriction_on_a_leaf_hides_only_that_leaf(client_for, resource_users, category_tree):
    """The opposite direction: restricting the deepest row hides that row only — an
    ancestor is never hidden by one of its descendants."""
    root = category_tree["Root"]
    leaf = ProcessCategory.objects.create(name="DeepLeaf", parent_id=root,
                                          restrict_access=True, runsheet_access=0b100)

    for user in ("user_a", "user_b"):
        seen = set(visible_names(client_for(resource_users[user])))
        assert leaf.name not in seen, (user, sorted(seen))

    # `user_a` (bit 0) still sees the whole chain that leads down to that leaf.
    assert {"Root", "Child", "Grandchild"} <= set(visible_names(client_for(resource_users["user_a"])))



# ----------------------------------------------------------------------------------
# §4.1 — a filtered queryset must not break the walk: resolve, then fail closed
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_an_inactive_but_restricting_ancestor_still_hides_its_children(client_for,
                                                                     resource_users):
    """`GetProcessCategoriesView` applies `.filter(active=True)` (`views.py:187-188`)
    **before** the scan, so an inactive parent is absent from `objects`. The walk
    resolves the ancestor chain from the database instead: the restriction is
    honoured rather than guessed at, and an ancestor that could not be resolved at
    all would hide the row (fail closed)."""
    parent = ProcessCategory.objects.create(name="InactiveRoot", restrict_access=True,
                                            runsheet_access=0b001, active=False)
    kid = ProcessCategory.objects.create(name="KidOfInactive", parent_id=parent)

    # Body `true` -> only active rows are candidates; the restricting parent is not among
    # them, yet it still decides the child's visibility.
    assert set(visible_names(client_for(resource_users["user_a"]), body=True)) == {"KidOfInactive"}
    assert set(visible_names(client_for(resource_users["user_b"]), body=True)) == set()

    excluded = scanned(ProcessCategory.objects.filter(active=True), 0b010)
    assert str(kid.id) in excluded, sorted(excluded)
    assert str(parent.id) in excluded, "the resolved ancestor is reported too"


def test_an_unresolvable_ancestor_fails_closed():
    """The §4 decision spelled out: when the walk cannot resolve an ancestor at all
    (`parent_id_id` names no row), the category is **hidden**, never shown.

    `on_delete=CASCADE` makes that state unreachable through the API, so the internal
    walk is driven with a hand-built row map."""
    mixin = RestrictedCategoriesMixin()
    rows = {"kid": {"id": "kid", "parent_id_id": "gone", "restrict_access": False,
                    "runsheet_access": 0}}
    assert mixin._category_excluded("kid", rows, 0b1) is True
    assert mixin._category_excluded("gone", rows, 0b1) is True


# ----------------------------------------------------------------------------------
# §3 — a cycle in the self-FK must fail closed instead of spinning forever
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_parent_cycle_fails_closed_and_does_not_hang(client_for, resource_users):
    """`A -> B -> A` is legal for this self-FK (nothing constrains it), and the
    pre-fix `while True:` loop dereferenced `instance.parent_id` forever. Both rows on
    the cycle are hidden for every session; the `watchdog` turns a hang into a failure."""
    first = ProcessCategory.objects.create(name="CycA", restrict_access=True,
                                           runsheet_access=0b001)
    second = ProcessCategory.objects.create(name="CycB", parent_id=first,
                                            restrict_access=True, runsheet_access=0b001)
    first.parent_id = second  # A -> B -> A; both grant bit 0, only the cycle can deny
    first.save()

    with watchdog():
        excluded = scanned(ProcessCategory.objects.order_by("name"), 0b001)

    assert str(first.id) in excluded, sorted(excluded)
    assert str(second.id) in excluded, sorted(excluded)

    with watchdog():  # and the same through the HTTP layer
        seen = set(visible_names(client_for(resource_users["user_a"])))
    assert {"CycA", "CycB"}.isdisjoint(seen), sorted(seen)



# ----------------------------------------------------------------------------------
# §4.2 — the mask domain: never shift a comparison, never grant an unknown width
# ----------------------------------------------------------------------------------


def test_the_declared_mask_domain_is_the_one_the_tests_assume():
    """The constants the fix declares are the constants the fixtures and the frontend
    assume: 32 bits, 26 of them named by a prefix letter."""
    assert resources_views.ACCESS_MASK_BITS == MASK_BITS == 32
    assert len(resources_views.PREFIX_ALPHABET) == ALPHABET_SIZE == 26
    assert resources_views.PREFIX_ALPHABET[0] == "A"
    assert resources_views.PREFIX_ALPHABET[-1] == "Z"


@pytest.mark.django_db
def test_the_highest_bit_the_column_can_hold_still_grants_and_still_denies(client_for,
                                                                          resource_users):
    """`ACCESS_MASK_BITS = 32` is the domain the **code** declares; `PositiveIntegerField`
    can only store up to bit 30 (2**31-1), so bit 30 is the highest value a row can
    actually carry. After the fix a high bit behaves like any other bit — granted
    when the session holds it, denied when it does not."""
    top_bit = 1 << 30
    ProcessCategory.objects.create(name="TopBit", restrict_access=True, runsheet_access=top_bit)

    assert "TopBit" in set(visible_names(client_for(resource_users["user_a"], acc=top_bit)))
    assert "TopBit" not in set(visible_names(client_for(resource_users["user_a"])))


@pytest.mark.django_db
def test_an_oversized_session_mask_cannot_shift_a_bit_position(client_for, resource_users,
                                                              category_tree, caplog):
    """The hazard prompt 09 §4.2 names, reached on the **live** path: `payload['acc']`
    is a JWT claim, so a 33-bit value can arrive even though no column can store one.

    Pre-fix, `'{:032b}'.format(value)` produced a 33-character string and every bit
    position shifted: a session holding bits 32 and 31 was **granted** a category
    requiring bit 30, silently. Post-fix the mask is outside the domain, so the
    category is hidden and the event is logged as a security event (prompt 09 §4.2,
    defect class of C32)."""
    import logging

    ProcessCategory.objects.create(name="Bit30", restrict_access=True, runsheet_access=1 << 30)
    shifted = (1 << MASK_BITS) + (1 << 31)  # bits 32 and 31 — **not** bit 30

    with caplog.at_level(logging.WARNING, logger="azura"):
        seen = set(visible_names(client_for(resource_users["user_a"], acc=shifted)))

    assert "Bit30" not in seen, sorted(seen)
    assert not seen, ("an unusable claim mask fails closed for the whole scope, "
                      "not just for the category whose bit was misaligned")
    assert any("access_mask_out_of_domain" in record.message for record in caplog.records), caplog.text

    # The same session with a sane mask keeps working.
    assert "Bit30" in set(visible_names(client_for(resource_users["user_a"], acc=1 << 30)))


def test_an_oversized_category_mask_is_never_granted(caplog):
    """The other side of the same guard. No row can hold such a value today
    (`PositiveIntegerField`), so the internal walk is driven with a hand-built row
    map: this pins the behaviour a wider field type would inherit — **never granted**
    (which is what prompt 09 §4 means by fail closed for this phase), warning logged
    for the session that appears to hold the bit as well as for the one that does not."""
    import logging

    mixin = RestrictedCategoriesMixin()
    wide = 1 << MASK_BITS
    rows = {"wide": {"id": "wide", "parent_id_id": None, "restrict_access": True,
                     "runsheet_access": wide}}

    with caplog.at_level(logging.WARNING, logger="azura"):
        assert mixin._grants(rows["wide"], wide) is False
        assert mixin._grants(rows["wide"], 0) is False
        assert mixin._category_excluded("wide", rows, wide) is True

    assert [record.message for record in caplog.records if
            "category_mask_out_of_domain" in record.message], caplog.text


@pytest.mark.django_db
def test_a_session_mask_wider_than_the_domain_hides_every_category(client_for, resource_users,
                                                                  category_tree):
    """With an unusable session mask the scan hides everything in scope rather than
    guess a bit alignment — and a session without restrictions is unaffected."""
    outside = 1 << MASK_BITS
    assert set(visible_names(client_for(resource_users["user_a"], acc=outside))) == set()
    assert set(visible_names(client_for(resource_users["user_open"]))) != set()

    excluded = scanned(ProcessCategory.objects.all(), outside)
    assert excluded == {str(row.id) for row in category_tree.values()}, sorted(excluded)


@pytest.mark.django_db
def test_a_non_integer_session_mask_hides_every_category(client_for, resource_users):
    """`payload['acc']` is a JWT claim: whatever arrives, a value that cannot be
    interpreted hides instead of crashing (500) and instead of granting."""
    assert set(visible_names(client_for(resource_users["user_a"], acc="not-an-int"))) == set()
    assert set(visible_names(client_for(resource_users["user_a"], acc=-1))) == set()



# ----------------------------------------------------------------------------------
# §5, last row — the same leak through the `runsheets` door (prompt 09 coordinates
# with prompt 13 for that app; the fix itself lives here)
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_restricted_controller_cannot_build_a_step_from_a_hidden_category(client_for,
                                                                          resource_users,
                                                                          resource_rows):
    """A runsheet step copies `process_category` **by name** into its settings, so a step
    built from a recipe of a hidden category discloses that category's name, `tool`,
    `operator` and `protocol` text (`runsheets/views.py:788-800`).

    `runsheets/views.py:782` already had the guard — `if recipe.category_id in
    excluded_categories:` — but the set it tested against held **UUID** objects (and
    prompt 09 made it pk **text**), so the comparison was always False and the door
    stood open. Prompt 09 fixes the mixin that produces that set (`resources/views.py`)
    and closes this door with the one normalising call the other guards already use
    (`runsheets/views.py:20` already imported from `resources.views`); **no other
    `runsheets` file is edited here**, prompt 13 coordinates that app. `Step.objects`
    stays empty."""
    from datetime import datetime, timezone

    from runsheets.models import Header, Step

    categories = resource_rows["categories"]
    # `user_b` holds bit 1 only, i.e. prefix 'B': the header has to carry that prefix
    # or the route's own prefix gate (`runsheets/views.py:755-759`) answers first.
    header = Header.objects.create(code=900101, title="hidden door", prefix="B",
                                   name=resource_users["user_b"].name,
                                   created=datetime.now(timezone.utc),
                                   last_update=datetime.now(timezone.utc),
                                   earliest_date=datetime.now(timezone.utc),
                                   completion_date=datetime.now(timezone.utc),
                                   activation_date=datetime.now(timezone.utc))

    response = client_for(resource_users["user_b"], stf=True).post(
        "/api/add-step",
        data=json.dumps({"header_id": str(header.id),
                         "selected_recipe_id": str(resource_rows["recipes"]["Root"].id)}),
        content_type="application/json")

    assert response.status_code == 500, body_of(response)[:160]
    assert json.loads(body_of(response)) == {
        "detail": "No access to category that the recipe belongs to!"}, body_of(response)[:160]
    assert not Step.objects.filter(header_id=header.id).exists(), "a refused step writes nothing"
    assert ProcessCategory.objects.filter(name=categories["Root"].name).count() == 1


# ----------------------------------------------------------------------------------
# §6 — `get_prefix_list`: bit -> prefix, and the `alphabet[i]` overflow (C32)
# ----------------------------------------------------------------------------------


@pytest.mark.parametrize("mask,expected", [
    (0, []),
    (0b1, ["A"]),
    (0b101, ["A", "C"]),
    ((1 << ALPHABET_SIZE) - 1, [chr(code) for code in range(65, 91)]),
    (1 << 25, ["Z"]),
], ids=["empty", "bit0", "bits0and2", "all-26-prefix-bits", "top-prefix-bit"])
def test_get_prefix_list_maps_a_mask_to_its_prefixes_in_bit_order(mask, expected):
    """Bit 0 <-> 'A'; the order the frozen frontend receives is ascending bit."""
    assert get_prefix_list(mask) == expected


def test_get_prefix_list_rejects_a_bit_position_without_a_prefix():
    """C32: bit 26 made `alphabet[i]` raise `IndexError` -> a bare HTTP 500. A mask
    the prefix alphabet cannot name is now a **diagnosed** input error instead."""
    with pytest.raises(ValueError) as raised:
        get_prefix_list(1 << ALPHABET_SIZE)

    assert type(raised.value) is not IndexError
    assert "no prefix" in str(raised.value), str(raised.value)
    assert "26" in str(raised.value), str(raised.value)


def test_get_prefix_list_validates_the_mask_before_mapping_it():
    """`PositiveIntegerField` reaches bit 30 and a wider field reaches further: the
    mask's type and its domain are checked before any mapping runs."""
    with pytest.raises(ValueError) as raised:
        get_prefix_list(1 << MASK_BITS)
    assert "32-bit" in str(raised.value), str(raised.value)

    for unusable in (-1, "0b101", 1.5):
        with pytest.raises(ValueError):
            get_prefix_list(unusable)


def test_the_id_normalisation_compares_like_for_like():
    """The per-request guards compared a **str** from the request body — or a
    `ProcessCategory` instance read off an FK — against a set of **UUID** objects,
    so `in` was always False and every guard of that kind was dead code
    (`docs/api/resources.md` §6, prompt 09 §5). One normaliser, three call-site
    shapes, one answer."""
    normalise = resources_views.category_id_text
    identifier = "11111111-1111-1111-1111-111111111111"
    row = type("Row", (), {"id": uuid.UUID(identifier)})()

    assert normalise(identifier) == identifier
    assert normalise(uuid.UUID(identifier)) == identifier
    assert normalise(row) == identifier
    assert normalise(None) is None



# ----------------------------------------------------------------------------------
# §5 — the restriction applied where it was not: the per-request write guards
# ----------------------------------------------------------------------------------


def refusal_cases(resource_rows):
    """The eight guards prompt 09 §5 lists, as (route, verb, body, message).

    `docs/api/resources.md` §6 measured all eight as dead code, and the prompt 08
    contract test `test_a_restricted_controller_writes_through_its_own_category_filter`
    pinned every one of them as **accepted**; they are the leak this phase closes.
    The refusal envelope is the shape those routes already use for a prevented
    condition: HTTP 500 with `{"detail": "<the view's own message>"}`."""
    categories = resource_rows["categories"]
    recipes = resource_rows["recipes"]

    return [
        ("create-processrecipe", "post",
         {"selected_category": str(categories["Locked"].id), "name": "on-locked"},
         "No access to category selected for recipe!"),
        ("add-qualification", "post",
         {"category_id": str(categories["Locked"].id),
          "object_id": str(resource_rows["tools"]["tool_one"].id)},
         "No access to category selected for the qualification!"),
        ("delete-qualification", "post",
         str(resource_rows["qualifications"]["Child"].id),
         "No access to category that the qualification belongs to!"),
        ("edit-processcategories", "put",
         [{"id": str(categories["Root"].id), "active": False}],
         "No access to one or more categories!"),
        ("delete-processcategory", "put",
         {"category_id": str(categories["Locked"].id)},
         "No access to category selected for deletion!"),
        ("edit-processrecipe", "put",
         {"id": str(recipes["Child"].id), "active": False},
         "No access to category that the recipe belongs to!"),
        ("edit-processrecipes", "put",
         [{"id": str(recipes["Root"].id), "active": False}, str(categories["Root"].id)],
         "No access to category that the recipe belongs to!"),
        ("delete-processrecipe", "put",
         str(recipes["Root"].id),
         "No access to category that the recipe belongs to!"),
    ]


@pytest.mark.django_db
def test_a_restricted_controller_cannot_write_through_a_hidden_category(client_for, resource_users,
                                                                      resource_rows):
    """Every write that names a category the session cannot see is refused."""
    client = client_for(resource_users["user_b"], stf=True)

    for route, verb, payload, message in refusal_cases(resource_rows):
        response = getattr(client, verb)(API + route, data=json.dumps(payload),
                                        content_type="application/json")
        assert response.status_code == 500, (route, body_of(response)[:160])
        assert json.loads(body_of(response)) == {"detail": message}, (route, body_of(response)[:160])



@pytest.mark.django_db
def test_those_refusals_write_nothing_at_all(client_for, resource_users, resource_rows):
    """A refusal is a refusal: no row is created, edited or deleted."""
    from resources.models import ProcessCategory, ProcessRecipe, ToolQualification

    def counts():
        return {model.__name__: model.objects.count()
                for model in (ProcessCategory, ProcessRecipe, ToolQualification)}

    before = counts()
    assert before == {"ProcessCategory": 6, "ProcessRecipe": 3,
                      "ToolQualification": 4}, before

    client = client_for(resource_users["user_b"], stf=True)
    for route, verb, payload, _message in refusal_cases(resource_rows):
        getattr(client, verb)(API + route, data=json.dumps(payload),
                              content_type="application/json")

    assert counts() == before, "a refused write must not touch the tables"
    assert not ProcessRecipe.objects.filter(name="on-locked").exists()
    assert ProcessCategory.objects.get(name="Root").active is True


@pytest.mark.django_db
def test_an_unrestricted_controller_still_performs_those_writes(client_for, resource_users,
                                                              resource_rows):
    """The guards must not fire for a session without restrictions: the same calls
    succeed for `controller` (`res=false`), so the fix narrows access, it does not
    block the endpoints."""
    from resources.models import ProcessCategory

    client = client_for(resource_users["controller"])
    categories = resource_rows["categories"]

    created = client.post(API + "create-processrecipe",
                          data=json.dumps({"selected_category": str(categories["Locked"].id),
                                           "name": "on-locked"}),
                          content_type="application/json")
    assert created.status_code == 200, body_of(created)[:160]
    assert [row["name"] for row in json.loads(body_of(created))] == ["on-locked"]

    qualified = client.post(API + "add-qualification",
                            data=json.dumps({"category_id": str(categories["Locked"].id),
                                             "object_id": str(resource_rows["tools"]["tool_two"].id)}),
                            content_type="application/json")
    assert qualified.status_code == 200, body_of(qualified)[:160]

    # Prompt 10 §1: `Locked` carries a recipe and a qualification, so the delete needs
    # the explicit `cascade` flag - this test is about the **access** guards, not about
    # the cascade guard, so the flag is set and the access conclusion is unchanged.
    deleted = client.put(API + "delete-processcategory",
                         data=json.dumps({"category_id": str(categories["Locked"].id),
                                          "cascade": True}),
                         content_type="application/json")
    assert deleted.status_code == 200, body_of(deleted)[:160]
    assert not ProcessCategory.objects.filter(name="Locked").exists()


# ----------------------------------------------------------------------------------
# §7 — the query budget of the scan: bounded, and flat in the number of rows
# ----------------------------------------------------------------------------------


def build_tree(total):
    """A category tree of exactly `total` rows: 1 root, 9 branches under it, and the
    remaining `total - 10` rows as leaves spread over those branches (depth <= 3).

    Names stay inside `ProcessCategory.name`'s 16-char limit: `t<total>r/b/l<i>`."""
    root = ProcessCategory.objects.create(name=f"t{total}r")
    branches = ProcessCategory.objects.bulk_create([
        ProcessCategory(name=f"t{total}b{i}", parent_id=root)
        for i in range(9)])
    ProcessCategory.objects.bulk_create([
        ProcessCategory(name=f"t{total}l{i}", parent_id=branches[i % 9])
        for i in range(total - 10)])
    return root


@pytest.mark.django_db
def test_the_query_budget_of_a_100_category_tree_does_not_grow_with_the_rows(client_for,
                                                                           resource_users):
    """Prompt 09 §7: the old scan iterated the queryset twice and then dereferenced
    `instance.parent_id` per row — one SELECT per FK hop, per row — and serialising
    `parent_id` in the response cost one more query per row. Measured **before** the
    fix: a 10-row tree costs **11** queries, a 100-row tree costs **200**. **After**: a
    flat budget that does not move with the row count."""
    build_tree(10)
    small = len(query_count(
        lambda: visible_names(client_for(resource_users["user_a"]))))

    build_tree(100)
    hundred = len(query_count(
        lambda: visible_names(client_for(resource_users["user_a"]))))

    assert small == hundred, f"{small} queries for 10 rows vs {hundred} for 100"
    assert hundred <= 4, f"{hundred} queries for a 100-category tree"

    # An unrestricted session pays no scan at all: one query for the response.
    open_count = len(query_count(
        lambda: visible_names(client_for(resource_users["user_open"]))))
    assert open_count == 1, open_count


def test_no_print_survives_in_resources_views():
    """Prompt 09 §8: the `print(excluded_categories | excluded_children)` that ran in
    every restricted category request (`views.py:173`) is gone, and no other request
    path in `resources/views.py` prints (defect C20)."""
    source = Path(__file__).resolve().parent.parent / "resources" / "views.py"
    offenders = {number: line for number, line in enumerate(
        source.read_text(encoding="utf-8").splitlines(), start=1)
        if re.match(r"^\s*print\(", line)}
    assert not offenders, offenders


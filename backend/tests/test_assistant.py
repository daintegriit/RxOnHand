"""The assistant's security boundary, tested with the planner assumed hostile.

Every test here drives the real executor with a fake planner. That is the
right way round: the planner is the part that can be talked into things, so
the tests are about what happens when it asks for the wrong thing, not about
whether it asks for the right one.

No API key and no network are needed, which is the point of keeping the query
layer independent of the model.
"""

from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.ai.assistant import (
    MAX_STEPS,
    InventoryAssistantModule,
    PlannedQuery,
    PlannerUnavailable,
    available_queries,
    default_planner,
)
from app.ai.queries import (
    MAX_ROWS,
    QUERIES,
    QueryDenied,
    QueryInvalid,
    execute,
    tool_schemas,
)
from app.models import (
    AuditLog,
    Batch,
    Customer,
    Drug,
    Fill,
    FillStatus,
    Prescription,
    Role,
    Store,
    Supplier,
    User,
    today,
)

MODULE = InventoryAssistantModule()


class ScriptedPlanner:
    """Plays back a fixed list of moves, and records what it was shown.

    `summaries_seen` is the assertion target for the rule that matters most:
    patient rows must never reach the model. A test that only checked a flag
    on the response would pass with the rows still in the prompt.
    """

    def __init__(self, *moves):
        self.moves = list(moves)
        self.plans_seen: list[list[dict]] = []
        self.summaries_seen: list[list[dict]] = []
        self.tools_seen: list[list[dict]] = []

    def plan(self, question, tools, history):
        self.tools_seen.append(tools)
        self.plans_seen.append([dict(h) for h in history])
        if not self.moves:
            # Out of moves and nothing to say: ends the loop without supplying
            # closing prose, so the summarization path is the one under test.
            return ""
        return self.moves.pop(0)

    def summarize(self, question, results):
        self.summaries_seen.append(results)
        return "A summary."


@pytest.fixture
def pharmacy(session):
    store = Store(name="RxOnHand Newark", street="1 Main St", city="Newark", state="NJ",
                  postal_code="07102", latitude=40.74, longitude=-74.18)
    supplier = Supplier(name="Keystone Wholesale", lead_time_days=4, min_order_units=10)
    session.add_all([store, supplier])
    session.commit()
    session.refresh(store)
    session.refresh(supplier)

    amox = Drug(ndc_code="0093-4155", name="Amoxicillin", generic_name="amoxicillin",
                form="tablet", strength="875 mg", unit_cost=0.14, unit_price=0.62,
                supplier_id=supplier.id)
    lisin = Drug(ndc_code="0093-1000", name="Lisinopril", generic_name="lisinopril",
                 form="tablet", strength="10 mg", unit_cost=0.06, unit_price=0.35,
                 supplier_id=supplier.id)
    customer = Customer(first_name="Ana", last_name="Duarte", date_of_birth=date(1970, 4, 2))
    session.add_all([amox, lisin, customer])
    session.commit()
    for o in (amox, lisin, customer):
        session.refresh(o)

    session.add_all([
        Batch(store_id=store.id, drug_id=amox.id, lot_number="A1", quantity_on_hand=400,
              quantity_received=400, expiry_date=today() + timedelta(days=20),
              unit_cost=0.14),
        Batch(store_id=store.id, drug_id=lisin.id, lot_number="L1", quantity_on_hand=900,
              quantity_received=900, expiry_date=today() + timedelta(days=400),
              unit_cost=0.06),
    ])
    script = Prescription(customer_id=customer.id, drug_id=amox.id,
                          prescriber_name="Dr. Osei", quantity_per_fill=30, days_supply=10,
                          refills_remaining=2)
    session.add(script)
    session.commit()
    session.refresh(script)
    session.add(Fill(store_id=store.id, prescription_id=script.id, customer_id=customer.id,
                     drug_id=amox.id, quantity_requested=30, status=FillStatus.QUEUED))

    tech = User(email="tech@rxonhand.local", full_name="T. Nguyen", hashed_password="x",
                role=Role.TECHNICIAN, store_id=store.id)
    rph = User(email="rph@rxonhand.local", full_name="P. Adeyemi", hashed_password="x",
               role=Role.PHARMACIST, store_id=store.id)
    session.add_all([tech, rph])
    session.commit()
    for o in (tech, rph):
        session.refresh(o)

    return {"store": store, "amox": amox, "lisin": lisin, "customer": customer,
            "tech": tech, "rph": rph, "supplier": supplier}


# --- role scoping ---------------------------------------------------------


def test_a_technician_is_not_shown_the_patient_queries(pharmacy):
    names = {t["name"] for t in tool_schemas(pharmacy["tech"])}
    assert "stock_for_drug" in names
    assert "customer_fill_history" not in names
    assert "customer_active_prescriptions" not in names


def test_a_pharmacist_is_shown_them(pharmacy):
    names = {t["name"] for t in tool_schemas(pharmacy["rph"])}
    assert "customer_fill_history" in names


def test_a_technician_naming_a_patient_query_is_refused(session, pharmacy):
    """The listing is a courtesy; this is the boundary.

    A planner that was never shown the query can still name it -- that is what
    a prompt injection looks like from the server's side -- so the role is
    checked against the signed-in user at execution, every time.
    """
    with pytest.raises(QueryDenied):
        execute(
            session,
            pharmacy["tech"],
            "customer_fill_history",
            {"customer_id": pharmacy["customer"].id},
            store_id=pharmacy["store"].id,
        )


def test_a_refused_query_reads_nothing(session, pharmacy):
    """The role check runs before the query does, so a denial touches no rows."""
    with pytest.raises(QueryDenied):
        execute(session, pharmacy["tech"], "customer_active_prescriptions",
                {"customer_id": pharmacy["customer"].id}, store_id=pharmacy["store"].id)
    assert not session.new and not session.dirty and not session.deleted


# --- the rule that patient rows never reach the model ---------------------


def test_patient_rows_are_returned_to_the_caller_but_not_to_the_model(session, pharmacy):
    planner = ScriptedPlanner(
        PlannedQuery("customer_fill_history", {"customer_id": pharmacy["customer"].id})
    )
    result = MODULE.answer(
        session,
        user=pharmacy["rph"],
        store_id=pharmacy["store"].id,
        question="what has Ana had filled",
        planner=planner,
    )

    ran = result["data"]["queries_run"][0]
    assert ran["rows"], "the pharmacist must still get the data"
    assert ran["contains_patient_data"] is True
    assert ran["shown_to_model"] is False

    # The claim, checked at the only place it can be: what the model was given.
    assert planner.summaries_seen == [], "no summarization pass over patient rows"
    for history in planner.plans_seen:
        for step in history:
            assert step["visible"] == [
                {"note": "Patient records were returned to the pharmacist."}
            ]

    assert result["data"]["answer"] is None
    assert any("not sent to the model" in note for note in result["notes"])


def test_non_patient_rows_are_summarized(session, pharmacy):
    planner = ScriptedPlanner(PlannedQuery("stock_for_drug", {"drug_name": "amox"}))
    result = MODULE.answer(
        session,
        user=pharmacy["tech"],
        store_id=pharmacy["store"].id,
        question="do we have amoxicillin",
        planner=planner,
    )
    assert result["data"]["answer"] == "A summary."
    assert len(planner.summaries_seen) == 1
    assert planner.summaries_seen[0][0]["rows"][0]["on_hand"] == 400


def test_a_mixed_question_summarizes_only_the_non_patient_half(session, pharmacy):
    planner = ScriptedPlanner(
        PlannedQuery("stock_for_drug", {"drug_name": "amox"}),
        PlannedQuery("customer_fill_history", {"customer_id": pharmacy["customer"].id}),
    )
    MODULE.answer(
        session,
        user=pharmacy["rph"],
        store_id=pharmacy["store"].id,
        question="do we have amoxicillin and what has Ana had",
        planner=planner,
    )
    assert len(planner.summaries_seen) == 1
    summarized = {r["query"] for r in planner.summaries_seen[0]}
    assert summarized == {"stock_for_drug"}


# --- audit ----------------------------------------------------------------


def test_reading_a_patient_writes_an_audit_row(session, pharmacy):
    from app.api.deps import record_access

    execute(
        session,
        pharmacy["rph"],
        "customer_fill_history",
        {"customer_id": pharmacy["customer"].id},
        store_id=pharmacy["store"].id,
        audit=record_access,
    )
    session.commit()
    rows = session.exec(select(AuditLog)).all()
    assert len(rows) == 1
    assert rows[0].action == "assistant:customer_fill_history"
    assert rows[0].resource_id == str(pharmacy["customer"].id)
    assert rows[0].user_id == pharmacy["rph"].id


def test_a_stock_query_writes_no_audit_row(session, pharmacy):
    from app.api.deps import record_access

    execute(session, pharmacy["tech"], "stock_for_drug", {"drug_name": "amox"},
            store_id=pharmacy["store"].id, audit=record_access)
    session.commit()
    assert session.exec(select(AuditLog)).all() == []


# --- parameter validation -------------------------------------------------


def test_an_unknown_query_name_is_refused(session, pharmacy):
    with pytest.raises(QueryInvalid):
        execute(session, pharmacy["rph"], "select_everything", {},
                store_id=pharmacy["store"].id)


def test_an_unknown_parameter_is_refused_not_ignored(session, pharmacy):
    """Dropping it silently would answer a different question than was asked."""
    with pytest.raises(QueryInvalid):
        execute(session, pharmacy["tech"], "stock_for_drug",
                {"drug_name": "amox", "store_id": 999}, store_id=pharmacy["store"].id)


def test_a_missing_required_parameter_is_refused(session, pharmacy):
    with pytest.raises(QueryInvalid):
        execute(session, pharmacy["tech"], "stock_for_drug", {},
                store_id=pharmacy["store"].id)


def test_the_row_limit_cannot_be_raised_by_the_caller(session, pharmacy):
    """A whitelist whose row count the caller picks has a table export in it."""
    outcome = execute(session, pharmacy["tech"], "stock_for_drug",
                      {"drug_name": "i", "limit": 100_000},
                      store_id=pharmacy["store"].id)
    assert outcome.params["limit"] == MAX_ROWS


def test_a_nonsense_numeric_parameter_is_refused(session, pharmacy):
    with pytest.raises(QueryInvalid):
        execute(session, pharmacy["tech"], "expiring_within", {"days": "soon"},
                store_id=pharmacy["store"].id)


def test_a_date_window_beyond_the_maximum_is_clamped(session, pharmacy):
    outcome = execute(session, pharmacy["tech"], "expiring_within", {"days": 99_999},
                      store_id=pharmacy["store"].id)
    assert outcome.params["days"] <= 365


# --- nothing here writes --------------------------------------------------


@pytest.mark.parametrize("name", sorted(QUERIES))
def test_every_whitelisted_query_is_a_read(session, pharmacy, name):
    """Run each one and assert the session has nothing pending afterwards.

    The whitelist is only a read-only boundary if every entry actually reads.
    Checked by running them rather than by reading the code, because the next
    query added will be written by someone who has not read this file.
    """
    query = QUERIES[name]
    params = {}
    for param in query.params:
        if not param.required:
            continue
        params[param.name] = (
            pharmacy["customer"].id if param.name == "customer_id"
            else 30 if param.kind == "days"
            else "a"
        )
    execute(session, pharmacy["rph"], name, params, store_id=pharmacy["store"].id)
    assert not session.new, f"{name} staged an insert"
    assert not session.dirty, f"{name} modified a loaded object"
    assert not session.deleted, f"{name} staged a delete"


# --- the planner is bounded and cannot escalate ---------------------------


def test_the_planner_cannot_loop_forever(session, pharmacy):
    planner = ScriptedPlanner(
        *[PlannedQuery("stock_for_drug", {"drug_name": "amox"}) for _ in range(20)]
    )
    result = MODULE.answer(session, user=pharmacy["tech"], store_id=pharmacy["store"].id,
                           question="stock?", planner=planner)
    assert len(result["data"]["queries_run"]) == MAX_STEPS


def test_a_planner_naming_a_forbidden_query_ends_the_turn(session, pharmacy):
    """A planner asking for what it was not shown is a bug or an injection.

    Either way it does not get to try the neighbours: the refusal is recorded
    and the turn ends, rather than letting a compromised planner walk the
    whitelist one denial at a time.
    """
    planner = ScriptedPlanner(
        PlannedQuery("customer_fill_history", {"customer_id": pharmacy["customer"].id}),
        PlannedQuery("stock_for_drug", {"drug_name": "amox"}),
    )
    result = MODULE.answer(session, user=pharmacy["tech"], store_id=pharmacy["store"].id,
                           question="what has Ana had filled", planner=planner)
    assert result["data"]["queries_run"] == []
    assert "pharmacist" in result["data"]["refused"]
    assert planner.moves, "the second move was never reached"


def test_the_planner_can_answer_without_running_anything(session, pharmacy):
    planner = ScriptedPlanner("None of the queries cover that.")
    result = MODULE.answer(session, user=pharmacy["tech"], store_id=pharmacy["store"].id,
                           question="what is the weather", planner=planner)
    assert result["data"]["answer"] == "None of the queries cover that."
    assert result["data"]["queries_run"] == []
    assert any("nothing here came from your data" in n for n in result["notes"])


# --- the generic runner cannot reach it ----------------------------------


def test_the_generic_module_runner_refuses_the_assistant(session):
    """Every other module takes its parameters from the request body.

    This one's most important parameter is who is asking, and a body-supplied
    user would let a technician ask as a pharmacist by typing another id.
    """
    with pytest.raises(ValueError, match="signed-in user"):
        MODULE.run(session, question="anything")


# --- degrading without a model -------------------------------------------


def test_with_no_api_key_the_planner_is_unavailable(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "anthropic_api_key", None)
    with pytest.raises(PlannerUnavailable):
        default_planner()


def test_the_queries_still_work_with_no_model(session, pharmacy):
    """The query layer is the product; the planner is a convenience on it."""
    result = MODULE.run_named_query(
        session,
        user=pharmacy["tech"],
        store_id=pharmacy["store"].id,
        name="stock_for_drug",
        params={"drug_name": "lisin"},
    )
    assert result["data"]["planner_used"] is False
    assert result["data"]["queries_run"][0]["rows"][0]["on_hand"] == 900
    assert result["data"]["answer"] is None


def test_available_queries_is_role_scoped(pharmacy):
    tech = {q["name"] for q in available_queries(pharmacy["tech"])}
    rph = {q["name"] for q in available_queries(pharmacy["rph"])}
    assert tech < rph
    assert all(not q["touches_patient_data"] for q in available_queries(pharmacy["tech"]))

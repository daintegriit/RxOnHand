"""The whitelist of reads an assistant is allowed to perform.

This module is the security boundary of the natural-language assistant, and it
is written on the assumption that the layer above it is hostile. A model that
plans queries is a model that can be talked into planning the wrong ones: the
question arrives from a user, but drug names, supplier names and recall text
arrive from openFDA and NPPES, and patient notes are free text typed at a
counter. Any of it can contain a sentence addressed to the planner.

So nothing here trusts the planner's judgement:

  * There is no SQL in the planner's vocabulary. It names a query and supplies
    parameters, and this module owns both the query text and the parameter
    validation. An unknown name is refused; an unknown parameter is refused; a
    parameter out of range is clamped or refused, never passed through.
  * Role is checked here, against the signed-in user, not against anything the
    planner said. The planner cannot name a role, a user or a permission.
  * `limit` is capped server side. A whitelist whose row count the caller
    chooses is a whitelist with a table export hiding in it.
  * Every query is a read. Nothing in this module writes, and a test asserts
    that executing each one leaves the session with nothing pending.

The one rule that shapes the design more than any other: results from a query
marked `touches_phi` are never returned to the model. See `execute` and the
assistant module for what that costs and why it is still right.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from sqlmodel import Session, select

from app.models import (
    Batch,
    Drug,
    Fill,
    Prescription,
    Role,
    Store,
    Supplier,
    User,
    today,
)
from app.services import inventory

# A query may not return more than this many rows however it is asked. The
# planner can lower it and cannot raise it.
MAX_ROWS = 50
DEFAULT_ROWS = 20

# Longest window any date-ranged query will look back or forward.
MAX_DAYS = 365


class QueryDenied(Exception):
    """The caller's role does not allow this query. A 403, not an error."""


class QueryInvalid(Exception):
    """The query name or its parameters did not survive validation. A 400."""


@dataclass(frozen=True)
class Param:
    """One parameter a query accepts.

    `kind` is deliberately a tiny closed set rather than a general schema
    language. Every value the planner sends passes through `coerce` below, and
    a small set of kinds is a small set of things that can go wrong.
    """

    name: str
    kind: str  # "int" | "str" | "days"
    required: bool = False
    minimum: int | None = None
    maximum: int | None = None
    description: str = ""

    def coerce(self, raw: Any) -> Any:
        if self.kind in ("int", "days"):
            try:
                value = int(raw)
            except (TypeError, ValueError):
                raise QueryInvalid(f"{self.name} must be a whole number.") from None
            low = self.minimum if self.minimum is not None else 0
            ceiling = MAX_DAYS if self.kind == "days" else MAX_ROWS
            high = self.maximum if self.maximum is not None else ceiling
            # Clamped rather than refused: a planner asking for 10 years of
            # expiries has misjudged the window, not tried to break out, and
            # answering the nearest allowed question beats refusing.
            return max(low, min(high, value))
        if self.kind == "str":
            if not isinstance(raw, str):
                raise QueryInvalid(f"{self.name} must be text.")
            text = raw.strip()
            if not text:
                raise QueryInvalid(f"{self.name} cannot be empty.")
            # Length is bounded because this reaches a LIKE pattern. The
            # pattern is still parameterized; this is about absurd input, not
            # injection.
            return text[:120]
        raise QueryInvalid(f"Unsupported parameter kind {self.kind}.")


@dataclass(frozen=True)
class Query:
    name: str
    description: str
    params: tuple[Param, ...]
    run: Callable[..., list[dict]]
    # Minimum role. Technicians handle stock; anything about a patient needs a
    # pharmacist, matching the rule the REST API already enforces.
    roles: tuple[Role, ...] = (Role.TECHNICIAN, Role.PHARMACIST, Role.ADMIN)
    # True when any row can identify a patient. Drives both the audit row and
    # the hard rule that these rows never reach the model.
    touches_phi: bool = False
    # What the planner is told. Kept separate from `description` so the text
    # the model sees can be tuned without changing what staff read.
    planner_hint: str = ""
    examples: tuple[str, ...] = field(default=())

    def tool_schema(self) -> dict:
        """What the planner is shown. No table names, no columns, no SQL."""
        return {
            "name": self.name,
            "description": self.planner_hint or self.description,
            "parameters": [
                {
                    "name": p.name,
                    "type": "integer" if p.kind in ("int", "days") else "string",
                    "required": p.required,
                    "description": p.description,
                }
                for p in self.params
            ],
        }


# --- the queries ----------------------------------------------------------
#
# Each one takes (session, store_id, **params) and returns a list of flat
# dicts. Flat because the rows are rendered as a table for a human to check
# the prose against, and nested rows do not render.


def _stock_for_drug(session: Session, store_id: int, *, drug_name: str, limit: int) -> list[dict]:
    drugs = session.exec(
        select(Drug)
        .where(Drug.is_active == True)  # noqa: E712
        .where(Drug.name.ilike(f"%{drug_name}%"))
        .limit(limit)
    ).all()
    rows = []
    for drug in drugs:
        batches = inventory.pickable_batches(session, drug.id, store_id)
        rows.append(
            {
                "drug_id": drug.id,
                "name": drug.name,
                "strength": drug.strength,
                "form": drug.form,
                "on_hand": inventory.on_hand(session, drug.id, store_id),
                "lots": len(batches),
                "earliest_expiry": (
                    min(b.expiry_date for b in batches).isoformat() if batches else None
                ),
                "requires_rx": drug.requires_rx,
                "controlled_schedule": drug.controlled_schedule,
            }
        )
    return rows


def _expiring_within(session: Session, store_id: int, *, days: int, limit: int) -> list[dict]:
    cutoff = today() + timedelta(days=days)
    batches = session.exec(
        select(Batch)
        .where(Batch.store_id == store_id)
        .where(Batch.quantity_on_hand > 0)
        .where(Batch.expiry_date <= cutoff)
        .order_by(Batch.expiry_date)
        .limit(limit)
    ).all()
    drugs = {d.id: d for d in session.exec(select(Drug)).all()}
    rows = []
    for batch in batches:
        drug = drugs.get(batch.drug_id)
        rows.append(
            {
                "drug_name": drug.name if drug else None,
                "lot_number": batch.lot_number,
                "quantity_on_hand": batch.quantity_on_hand,
                "expiry_date": batch.expiry_date.isoformat(),
                "days_until_expiry": (batch.expiry_date - today()).days,
                "value_at_risk": round(batch.quantity_on_hand * batch.unit_cost, 2),
                "quarantined": batch.quarantined,
            }
        )
    rows.sort(key=lambda r: -r["value_at_risk"])
    return rows


def _drugs_below_reorder_point(
    session: Session, store_id: int, *, limit: int
) -> list[dict]:
    # Reorder points are a purchasing concern; this reads the same suggestion
    # list the purchasing screen shows rather than recomputing it differently
    # and giving the assistant its own opinion.
    from app.services import purchasing

    rows = purchasing.suggestions(session, store_id)[:limit]
    return [
        {
            "drug_name": r["drug_name"],
            "on_hand": r["on_hand"],
            "reorder_point": r["reorder_point"],
            "recommended_units": r["recommended_units"],
            "supplier_name": r["supplier_name"],
            "lead_time_days": r["lead_time_days"],
            "estimated_cost": r["estimated_cost"],
            "forecast_confidence": r["confidence"],
        }
        for r in rows
    ]


def _supplier_lead_times(session: Session, store_id: int, *, limit: int) -> list[dict]:
    suppliers = session.exec(select(Supplier).order_by(Supplier.name).limit(limit)).all()
    return [
        {
            "supplier_name": s.name,
            "lead_time_days": s.lead_time_days,
            "min_order_units": s.min_order_units,
            "contact_email": s.contact_email,
        }
        for s in suppliers
    ]


def _stock_across_stores(
    session: Session, store_id: int, *, drug_name: str, limit: int
) -> list[dict]:
    """Which branches hold a drug. The transfer question, asked in words."""
    drug = session.exec(
        select(Drug)
        .where(Drug.is_active == True)  # noqa: E712
        .where(Drug.name.ilike(f"%{drug_name}%"))
    ).first()
    if drug is None:
        return []
    by_store = inventory.on_hand_by_store(session, drug.id)
    stores = {s.id: s for s in session.exec(select(Store)).all()}
    rows = [
        {
            "drug_name": drug.name,
            "store_name": stores[sid].name if sid in stores else None,
            "city": stores[sid].city if sid in stores else None,
            "state": stores[sid].state if sid in stores else None,
            "on_hand": qty,
            "is_this_store": sid == store_id,
        }
        for sid, qty in by_store.items()
        if qty > 0
    ]
    rows.sort(key=lambda r: (-r["is_this_store"], -r["on_hand"]))
    return rows[:limit]


def _queue_summary(session: Session, store_id: int, *, limit: int) -> list[dict]:
    """How the fill queue stands. Counts by status, so no patient appears."""
    from app.models import FillStatus

    open_statuses = (
        FillStatus.QUEUED,
        FillStatus.IN_PROGRESS,
        FillStatus.AWAITING_VERIFICATION,
        FillStatus.READY,
        FillStatus.ON_HOLD,
    )
    fills = session.exec(
        select(Fill).where(Fill.store_id == store_id).where(Fill.status.in_(open_statuses))
    ).all()
    counts: dict[str, int] = {}
    for fill in fills:
        counts[fill.status] = counts.get(fill.status, 0) + 1
    return [{"status": status, "fills": n} for status, n in sorted(counts.items())][:limit]


def _customer_fill_history(
    session: Session, store_id: int, *, customer_id: int, limit: int
) -> list[dict]:
    """PHI. Pharmacist only, audited, and never shown to the model."""
    fills = session.exec(
        select(Fill)
        .where(Fill.customer_id == customer_id)
        .order_by(Fill.created_at.desc())
        .limit(limit)
    ).all()
    drugs = {d.id: d for d in session.exec(select(Drug)).all()}
    rows = []
    for fill in fills:
        drug = drugs.get(fill.drug_id)
        rows.append(
            {
                "fill_id": fill.id,
                "drug_name": drug.name if drug else None,
                "strength": drug.strength if drug else None,
                "quantity_requested": fill.quantity_requested,
                "quantity_dispensed": fill.quantity_dispensed,
                "status": fill.status,
                "created_at": fill.created_at.isoformat(),
                "picked_up_at": fill.picked_up_at.isoformat() if fill.picked_up_at else None,
            }
        )
    return rows


def _customer_active_prescriptions(
    session: Session, store_id: int, *, customer_id: int, limit: int
) -> list[dict]:
    """PHI. Pharmacist only, audited, and never shown to the model."""
    scripts = session.exec(
        select(Prescription)
        .where(Prescription.customer_id == customer_id)
        .where(Prescription.is_active == True)  # noqa: E712
        .limit(limit)
    ).all()
    drugs = {d.id: d for d in session.exec(select(Drug)).all()}
    return [
        {
            "prescription_id": s.id,
            "drug_name": drugs[s.drug_id].name if s.drug_id in drugs else None,
            "quantity_per_fill": s.quantity_per_fill,
            "days_supply": s.days_supply,
            "refills_remaining": s.refills_remaining,
            "written_at": s.written_at.isoformat(),
            "prescriber_name": s.prescriber_name,
        }
        for s in scripts
    ]


_LIMIT = Param(
    "limit",
    "int",
    minimum=1,
    maximum=MAX_ROWS,
    description=f"How many rows to return, at most {MAX_ROWS}.",
)

QUERIES: dict[str, Query] = {
    q.name: q
    for q in (
        Query(
            name="stock_for_drug",
            description="Current on-hand and earliest lot expiry for a named drug.",
            planner_hint=(
                "On-hand quantity and earliest expiry at this store for drugs whose name "
                "contains the given text. Use for 'do we have', 'how much', 'are we out of'."
            ),
            params=(
                Param("drug_name", "str", required=True, description="Part of the drug's name."),
                _LIMIT,
            ),
            run=_stock_for_drug,
            examples=("do we have amoxicillin", "how much lisinopril is left"),
        ),
        Query(
            name="expiring_within",
            description="Lots expiring within N days, ranked by value at risk.",
            planner_hint=(
                "Lots at this store expiring within the given number of days, highest value "
                "first. Use for 'what is expiring', 'what should I pull'."
            ),
            params=(
                Param(
                    "days",
                    "days",
                    required=True,
                    minimum=1,
                    maximum=MAX_DAYS,
                    description="Window in days.",
                ),
                _LIMIT,
            ),
            run=_expiring_within,
            examples=("what expires in the next 30 days",),
        ),
        Query(
            name="drugs_below_reorder_point",
            description="Drugs under their reorder point, with the suggested order.",
            planner_hint=(
                "Drugs at this store that have fallen under their reorder point, with the "
                "recommended order quantity and supplier. Use for 'what should I order'."
            ),
            params=(_LIMIT,),
            run=_drugs_below_reorder_point,
            examples=("what do we need to order",),
        ),
        Query(
            name="supplier_lead_times",
            description="Lead time and minimum order quantity by supplier.",
            planner_hint="Lead time and minimum order quantity for each supplier.",
            params=(_LIMIT,),
            run=_supplier_lead_times,
            examples=("how long does McKesson take",),
        ),
        Query(
            name="stock_across_stores",
            description="Which branches hold a named drug, this store first.",
            planner_hint=(
                "On-hand quantity of a named drug at every branch that has any. Use for "
                "'who has', 'can we transfer', 'which store has'."
            ),
            params=(
                Param("drug_name", "str", required=True, description="Part of the drug's name."),
                _LIMIT,
            ),
            run=_stock_across_stores,
            examples=("which store has insulin glargine",),
        ),
        Query(
            name="queue_summary",
            description="Open fills at this store, counted by status.",
            planner_hint=(
                "How many fills are waiting at this store, counted by status. Counts only; "
                "no patient details. Use for 'how busy', 'what is waiting'."
            ),
            params=(_LIMIT,),
            run=_queue_summary,
            examples=("how many fills are waiting to be verified",),
        ),
        Query(
            name="customer_fill_history",
            description="Fill history for one customer.",
            planner_hint=(
                "Recent fills for one customer, by customer id. Requires a pharmacist. The "
                "rows are shown to the pharmacist directly and are not returned to you, so "
                "do not attempt to describe them."
            ),
            params=(
                Param("customer_id", "int", required=True, minimum=1, maximum=10**9,
                      description="The customer's id."),
                _LIMIT,
            ),
            run=_customer_fill_history,
            roles=(Role.PHARMACIST, Role.ADMIN),
            touches_phi=True,
        ),
        Query(
            name="customer_active_prescriptions",
            description="Active prescriptions for one customer.",
            planner_hint=(
                "Active prescriptions for one customer, by customer id. Requires a "
                "pharmacist. The rows are shown to the pharmacist directly and are not "
                "returned to you, so do not attempt to describe them."
            ),
            params=(
                Param("customer_id", "int", required=True, minimum=1, maximum=10**9,
                      description="The customer's id."),
                _LIMIT,
            ),
            run=_customer_active_prescriptions,
            roles=(Role.PHARMACIST, Role.ADMIN),
            touches_phi=True,
        ),
    )
}


def tool_schemas(user: User) -> list[dict]:
    """The queries this user may run, in the shape the planner is shown.

    Scoped by role before the planner ever sees the list, so a technician's
    assistant is not told that patient queries exist. That is not the security
    boundary -- `execute` is -- but a planner that cannot name a query is a
    planner that cannot be talked into trying it.
    """
    return [q.tool_schema() for q in QUERIES.values() if user.role in q.roles]


def validate(name: str, raw_params: dict[str, Any] | None) -> tuple[Query, dict[str, Any]]:
    """Resolve a query name and coerce its parameters. Raises QueryInvalid."""
    query = QUERIES.get(name)
    if query is None:
        # Deliberately does not list the valid names: the planner was given
        # them, and a caller guessing names is not owed a map.
        raise QueryInvalid(f"No query named {name!r}.")

    supplied = dict(raw_params or {})
    known = {p.name for p in query.params}
    unknown = set(supplied) - known
    if unknown:
        # Refused rather than ignored. A silently dropped parameter means the
        # answer does not match the question that was asked.
        raise QueryInvalid(f"{name} does not take {', '.join(sorted(unknown))}.")

    coerced: dict[str, Any] = {}
    for param in query.params:
        if param.name in supplied and supplied[param.name] is not None:
            coerced[param.name] = param.coerce(supplied[param.name])
        elif param.required:
            raise QueryInvalid(f"{name} needs {param.name}.")
        elif param.name == "limit":
            coerced["limit"] = DEFAULT_ROWS

    return query, coerced


@dataclass
class QueryOutcome:
    """What one executed query produced, and who may see it.

    `visible_to_model` is the field worth reading twice. When it is False the
    rows go to the pharmacist's screen and nowhere else: the assistant answers
    that it ran the query and attaches the table, without a sentence of prose
    about what is in it.

    That costs the thing people most want from an assistant -- "she's due for
    a refill next week" instead of a table to read. It is still right. Prose
    about a patient means the patient's record leaves the building and lands
    with a third-party model, and no amount of care in the prompt turns that
    into a thing a pharmacy can promise its patients. The pharmacist reads
    eight rows instead. Nothing else about the system changes, and the
    sentence we cannot write is the one we would not be able to stand behind
    anyway.
    """

    query: Query
    params: dict[str, Any]
    rows: list[dict]
    visible_to_model: bool
    truncated: bool = False

    def as_payload(self) -> dict:
        return {
            "query": self.query.name,
            "description": self.query.description,
            "params": self.params,
            "rows": self.rows,
            "row_count": len(self.rows),
            "truncated": self.truncated,
            "contains_patient_data": self.query.touches_phi,
            "shown_to_model": self.visible_to_model,
        }


def execute(
    session: Session,
    user: User,
    name: str,
    raw_params: dict[str, Any] | None,
    *,
    store_id: int,
    audit: Callable[[Session, User, str, str, str | None], None] | None = None,
) -> QueryOutcome:
    """Run one whitelisted query as `user`. The security boundary.

    Order matters here. The name is resolved and the parameters coerced before
    the role is checked, so a malformed call cannot be used to probe which
    queries exist; and the role is checked before anything is read, so a
    refused call touches no rows at all.

    `audit` is injected rather than imported to keep this module free of the
    API layer, but it is not optional in practice: the route passes
    `deps.record_access`, and a PHI read with no audit row is the thing the
    whole design exists to avoid.
    """
    query, params = validate(name, raw_params)

    if user.role not in query.roles:
        # The message names the requirement, not the data. A technician asking
        # after a patient should learn that they cannot, not what was there.
        raise QueryDenied(f"{query.name} needs a pharmacist account.")

    if query.touches_phi and audit is not None:
        # Written before the read, not after. A read that raises halfway still
        # happened, and an audit trail that only records successes is not one.
        audit(
            session,
            user,
            f"assistant:{query.name}",
            "customer",
            str(params.get("customer_id")) if "customer_id" in params else None,
        )

    rows = query.run(session, store_id, **params)
    limit = params.get("limit")
    truncated = limit is not None and len(rows) >= limit

    return QueryOutcome(
        query=query,
        params=params,
        rows=rows,
        visible_to_model=not query.touches_phi,
        truncated=truncated,
    )

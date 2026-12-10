"""Domain model.

Design notes:
- Stock lives on Batch (lot), never on Drug. A pharmacy dispenses from a specific
  lot with a specific expiry, and expiry/recall work is impossible without lots.
- Every quantity change writes an InventoryTxn row. The ledger is the source of
  truth; Batch.quantity_on_hand is a cached projection of it.
- Customer rows are PHI. Reads go through the audit dependency (see api/deps.py).
- Stock is scoped to a Store. The drug catalog is shared across stores; price and
  availability are not. Public availability lookups read this scoping.
"""

from datetime import UTC, date, datetime
from enum import StrEnum

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def today() -> date:
    """The current UTC date, and never the machine's local one.

    Every timestamp in this schema is written by utcnow(), so a default
    "today" has to be the UTC day or the two do not line up. date.today()
    returns the local day, and on any machine west of UTC that is yesterday
    for the last few hours of the evening -- five hours in New York, eight in
    California.

    The symptom is not an error. A query for everything up to the end of
    "today" silently excludes rows written in those hours, so an evening
    forecast is computed from a truncated series and a reorder point comes
    out low. It was found by a test that had passed all day failing at 23:25,
    which is the only way this kind of bug is ever found.
    """
    return datetime.now(UTC).date()


class Role(StrEnum):
    PHARMACIST = "pharmacist"
    TECHNICIAN = "technician"
    ADMIN = "admin"


class TxnReason(StrEnum):
    RECEIPT = "receipt"
    DISPENSE = "dispense"
    ADJUSTMENT = "adjustment"
    WASTE_EXPIRED = "waste_expired"
    RETURN = "return"


class FillStatus(StrEnum):
    QUEUED = "queued"                              # accepted, nothing pulled yet
    IN_PROGRESS = "in_progress"                    # technician is pulling stock
    AWAITING_VERIFICATION = "awaiting_verification" # stock pulled, needs a pharmacist
    READY = "ready"                                # verified, bagged, on the pickup shelf
    PICKED_UP = "picked_up"
    ON_HOLD = "on_hold"                            # no stock, or a question for the prescriber
    CANCELLED = "cancelled"


class POStatus(StrEnum):
    DRAFT = "draft"          # being built, nothing promised to anyone
    SUBMITTED = "submitted"  # sent to the wholesaler, stock is on its way
    PARTIAL = "partial"      # some lines landed, some didn't
    RECEIVED = "received"
    CANCELLED = "cancelled"


class AlertKind(StrEnum):
    TRANSFER_SUGGESTION = "transfer_suggestion"
    STOCKOUT_RISK = "stockout_risk"
    REORDER_DUE = "reorder_due"
    EXPIRY_RISK = "expiry_risk"
    DISPENSE_ANOMALY = "dispense_anomaly"
    RECALL = "recall"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class Store(SQLModel, table=True):
    """A physical pharmacy location. Coordinates are stored, not geocoded at read time."""

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    street: str
    city: str
    state: str
    postal_code: str
    latitude: float
    longitude: float
    phone: str | None = None
    hours_note: str = "Mon-Fri 9-7, Sat 9-5, Sun closed"
    accepts_transfers: bool = True
    is_active: bool = True

    # Provenance, when the site was imported from the national provider
    # registry. The NPI identifies the real pharmacy whose address this is;
    # source_name records its real operator. Neither is ever displayed.
    #
    # Everything this system reports about stock and price is simulated.
    # Showing an invented figure under a real business's name would be a
    # fabricated record about that business, which is the line GoodRx stays
    # on the right side of by publishing contracted prices and saying
    # nothing whatsoever about inventory.
    npi: str | None = Field(default=None, index=True)
    source_name: str | None = None


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True)
    full_name: str
    hashed_password: str
    role: Role = Role.TECHNICIAN
    store_id: int | None = Field(default=None, foreign_key="store.id")
    is_active: bool = True
    created_at: datetime = Field(default_factory=utcnow)


class Supplier(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    contact_email: str | None = None
    lead_time_days: int = 7
    min_order_units: int = 1


class Drug(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ndc_code: str = Field(index=True, unique=True)
    name: str = Field(index=True)
    generic_name: str
    # Comma-separated trade names. Customers search the name on the bottle,
    # which is almost never the generic. Free text until RxNorm lands.
    brand_names: str = ""
    form: str  # tablet, capsule, solution, injection
    strength: str  # "500 mg"
    pack_size: int = 1
    requires_rx: bool = True
    controlled_schedule: str | None = None  # "CII".."CV" or None
    # Pharmacologic classes as openFDA states them, comma-separated, e.g.
    # "Penicillin-class Antibacterial [EPC],Penicillins [CS]". Allergy and
    # duplicate-therapy checks read this; without it both would be a
    # hand-maintained list of drug names that silently goes stale.
    pharm_classes: str = ""
    # CMS NADAC: the national average of what pharmacies PAY per unit. The one
    # real price in this system, and not a retail price -- a cash price is this
    # plus a dispensing fee plus margin, and varies by store and by insurer.
    # The unit (EA/ML/GM) and the week are stored beside it because a price
    # without them cannot be labelled honestly on a screen.
    nadac_per_unit: float | None = None
    nadac_pricing_unit: str = ""
    nadac_effective: str = ""      # as published, e.g. "02/11/2026"
    unit_cost: float = 0.0
    unit_price: float = 0.0
    supplier_id: int | None = Field(default=None, foreign_key="supplier.id")
    # Per-drug overrides for the forecasting defaults in settings.
    lead_time_days: int | None = None
    service_level: float | None = None
    is_active: bool = True


class StorePrice(SQLModel, table=True):
    """Per-store cash price override. Absent means the catalog price applies."""

    id: int | None = Field(default=None, primary_key=True)
    store_id: int = Field(foreign_key="store.id", index=True)
    drug_id: int = Field(foreign_key="drug.id", index=True)
    unit_price: float
    updated_at: datetime = Field(default_factory=utcnow)


class Batch(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    store_id: int = Field(foreign_key="store.id", index=True)
    drug_id: int = Field(foreign_key="drug.id", index=True)
    lot_number: str = Field(index=True)
    quantity_on_hand: int = 0
    quantity_received: int = 0
    expiry_date: date = Field(index=True)
    received_at: datetime = Field(default_factory=utcnow)
    unit_cost: float = 0.0
    # Quarantined stock is excluded from FEFO picking and from on-hand counts.
    # The reason travels with the flag: a lot pulled off the shelf without a
    # recorded cause is one nobody can confidently release later.
    quarantined: bool = False
    quarantined_at: datetime | None = None
    quarantine_reason: str | None = None


class InventoryTxn(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    store_id: int = Field(foreign_key="store.id", index=True)
    drug_id: int = Field(foreign_key="drug.id", index=True)
    batch_id: int | None = Field(default=None, foreign_key="batch.id", index=True)
    qty_delta: int  # negative for dispense/waste
    reason: TxnReason
    reference: str | None = None  # dispense id, PO number, note
    created_at: datetime = Field(default_factory=utcnow, index=True)
    created_by: int | None = Field(default=None, foreign_key="user.id")


class Customer(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    first_name: str
    last_name: str = Field(index=True)
    date_of_birth: date
    phone: str | None = None
    email: str | None = None
    allergies: str | None = None  # comma-separated; normalize when the module lands
    insurance_provider: str | None = None
    notes: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Prescription(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    customer_id: int = Field(foreign_key="customer.id", index=True)
    drug_id: int = Field(foreign_key="drug.id", index=True)
    prescriber_name: str
    prescriber_npi: str | None = None
    quantity_per_fill: int
    days_supply: int = 30
    refills_remaining: int = 0
    directions: str = ""
    written_at: date = Field(default_factory=lambda: utcnow().date())
    expires_at: date | None = None
    is_active: bool = True


class Fill(SQLModel, table=True):
    """One prescription passing across the counter.

    The state machine lives in services/fills.py. Two rules it exists to enforce:
    a technician can pull stock but cannot be the one who verifies it, and stock
    is committed when it is physically pulled - not when the fill is queued, and
    not when the customer collects.
    """

    id: int | None = Field(default=None, primary_key=True)
    store_id: int = Field(foreign_key="store.id", index=True)
    prescription_id: int | None = Field(default=None, foreign_key="prescription.id", index=True)
    customer_id: int = Field(foreign_key="customer.id", index=True)
    drug_id: int = Field(foreign_key="drug.id", index=True)

    quantity_requested: int
    quantity_dispensed: int = 0
    status: FillStatus = Field(default=FillStatus.QUEUED, index=True)

    # A partial fill owes the customer the balance. The follow-up fill points back here.
    owed_from_fill_id: int | None = Field(default=None, foreign_key="fill.id")
    # A prescription authorises one original fill plus N refills. The original
    # doesn't burn a refill, and neither does the balance owed from a partial -
    # that's the same fill finishing. consumes_refill records which kind this is
    # at queue time; refill_consumed records whether it has actually been charged.
    consumes_refill: bool = False
    refill_consumed: bool = False

    note: str = ""
    hold_reason: str | None = None

    created_at: datetime = Field(default_factory=utcnow, index=True)
    created_by: int | None = Field(default=None, foreign_key="user.id")
    filled_at: datetime | None = None
    filled_by: int | None = Field(default=None, foreign_key="user.id")
    verified_at: datetime | None = None
    verified_by: int | None = Field(default=None, foreign_key="user.id")
    picked_up_at: datetime | None = None
    cancelled_at: datetime | None = None


class DispenseEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    store_id: int = Field(foreign_key="store.id", index=True)
    fill_id: int | None = Field(default=None, foreign_key="fill.id", index=True)
    prescription_id: int | None = Field(default=None, foreign_key="prescription.id")
    customer_id: int | None = Field(default=None, foreign_key="customer.id", index=True)
    drug_id: int = Field(foreign_key="drug.id", index=True)
    batch_id: int = Field(foreign_key="batch.id")
    quantity: int
    unit_price: float = 0.0
    dispensed_at: datetime = Field(default_factory=utcnow, index=True)
    dispensed_by: int | None = Field(default=None, foreign_key="user.id")
    # Set when a fill is cancelled after stock was pulled. The row stays for the
    # audit trail, but voided events are excluded from demand history - a
    # cancelled fill was never demand, and counting it would bias every forecast.
    voided_at: datetime | None = None


class PurchaseOrder(SQLModel, table=True):
    """An order to one supplier for one store.

    Orders are per supplier because that's how they're actually placed, and per
    store because that's where the stock lands. A reorder recommendation that
    spans three suppliers becomes three orders.
    """

    id: int | None = Field(default=None, primary_key=True)
    store_id: int = Field(foreign_key="store.id", index=True)
    supplier_id: int = Field(foreign_key="supplier.id", index=True)
    status: POStatus = Field(default=POStatus.DRAFT, index=True)
    reference: str = ""            # the wholesaler's order number, once known
    note: str = ""

    created_at: datetime = Field(default_factory=utcnow, index=True)
    created_by: int | None = Field(default=None, foreign_key="user.id")
    submitted_at: datetime | None = None
    expected_at: date | None = None   # submitted date + supplier lead time
    closed_at: datetime | None = None


class PurchaseOrderLine(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    purchase_order_id: int = Field(foreign_key="purchaseorder.id", index=True)
    drug_id: int = Field(foreign_key="drug.id", index=True)
    quantity_ordered: int
    quantity_received: int = 0
    unit_cost: float = 0.0
    # What the forecaster said at the time, kept so the order can be audited
    # against the reasoning that produced it rather than today's numbers.
    forecast_note: str = ""


class Alert(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: AlertKind = Field(index=True)
    severity: Severity = Severity.WARNING
    store_id: int | None = Field(default=None, foreign_key="store.id", index=True)
    drug_id: int | None = Field(default=None, foreign_key="drug.id", index=True)
    batch_id: int | None = Field(default=None, foreign_key="batch.id")
    customer_id: int | None = Field(default=None, foreign_key="customer.id")
    title: str
    detail: str = ""
    payload_json: str = "{}"  # module output that produced the alert
    source_module: str = ""
    created_at: datetime = Field(default_factory=utcnow, index=True)
    acknowledged_at: datetime | None = None
    dedupe_key: str = Field(default="", index=True)


class Recall(SQLModel, table=True):
    """An openFDA enforcement record we have seen.

    Stored whether or not it matched anything on our shelves: "this recall was
    checked and did not affect us" is an answer worth being able to give, and
    re-checking a recall every night against the same inventory should not
    re-alert.
    """

    id: int | None = Field(default=None, primary_key=True)
    recall_number: str = Field(index=True, unique=True)
    classification: str = ""          # Class I / II / III — I is the dangerous one
    status: str = ""                  # Ongoing, Completed, Terminated
    recalling_firm: str = ""
    product_description: str = ""
    reason_for_recall: str = ""
    code_info: str = ""               # free text; lot codes live in here
    product_ndcs: str = ""            # comma-separated, as published
    all_lots: bool = False            # the record says every lot is affected
    report_date: date | None = None
    first_seen_at: datetime = Field(default_factory=utcnow)
    last_checked_at: datetime = Field(default_factory=utcnow)
    # Set when a human has looked at a match this system could not make
    # confidently. Until then the open question stays visible.
    reviewed_at: datetime | None = None


class AuditLog(SQLModel, table=True):
    """Append-only record of PHI access. Required for any HIPAA conversation later."""

    id: int | None = Field(default=None, primary_key=True)
    user_id: int | None = Field(default=None, foreign_key="user.id")
    action: str
    resource: str
    resource_id: str | None = None
    at: datetime = Field(default_factory=utcnow, index=True)

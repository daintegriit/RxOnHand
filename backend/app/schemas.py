from datetime import date, datetime

from pydantic import BaseModel, EmailStr, Field


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds, so the client can refresh before expiry rather than on 401


class RefreshIn(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    store_id: int | None = None


class DrugIn(BaseModel):
    ndc_code: str
    name: str
    generic_name: str
    form: str
    strength: str
    pack_size: int = 1
    requires_rx: bool = True
    controlled_schedule: str | None = None
    unit_cost: float = 0.0
    unit_price: float = 0.0
    supplier_id: int | None = None
    lead_time_days: int | None = None
    service_level: float | None = None


class DrugStock(BaseModel):
    id: int
    ndc_code: str
    name: str
    strength: str
    form: str
    controlled_schedule: str | None
    on_hand: int
    lots: int
    earliest_expiry: date | None
    unit_price: float = 0.0
    mean_daily_demand: float | None = None
    days_of_supply: float | None = None


class ReceiveIn(BaseModel):
    store_id: int | None = None
    drug_id: int
    lot_number: str
    quantity: int = Field(gt=0)
    expiry_date: date
    unit_cost: float = 0.0


class DispenseIn(BaseModel):
    store_id: int | None = None
    drug_id: int
    quantity: int = Field(gt=0)
    customer_id: int | None = None
    prescription_id: int | None = None


class DispenseOut(BaseModel):
    dispense_ids: list[int]
    lots_used: list[dict]
    remaining_on_hand: int


class CustomerIn(BaseModel):
    first_name: str
    last_name: str
    date_of_birth: date
    phone: str | None = None
    email: EmailStr | None = None
    allergies: str | None = None
    insurance_provider: str | None = None
    notes: str | None = None


class CustomerOut(CustomerIn):
    id: int
    created_at: datetime


class PrescriptionIn(BaseModel):
    customer_id: int
    drug_id: int
    prescriber_name: str
    prescriber_npi: str | None = None
    quantity_per_fill: int = Field(gt=0)
    days_supply: int = 30
    refills_remaining: int = 0
    directions: str = ""


class FillCreate(BaseModel):
    customer_id: int
    prescription_id: int | None = None
    drug_id: int | None = None       # required only for a walk-in with no script on file
    quantity: int | None = None      # defaults to the prescription's quantity per fill
    store_id: int | None = None
    note: str = ""


class PullIn(BaseModel):
    allow_partial: bool = True


class RejectIn(BaseModel):
    reason: str


class HoldIn(BaseModel):
    reason: str = ""


class FillOut(BaseModel):
    id: int
    store_id: int
    customer_id: int
    drug_id: int
    prescription_id: int | None
    quantity_requested: int
    quantity_dispensed: int
    status: str
    hold_reason: str | None
    note: str
    created_at: datetime
    filled_at: datetime | None
    verified_at: datetime | None
    picked_up_at: datetime | None


class OrderLineIn(BaseModel):
    drug_id: int
    quantity: int = Field(gt=0)
    unit_cost: float | None = None
    forecast_note: str = ""


class OrderCreate(BaseModel):
    supplier_id: int
    lines: list[OrderLineIn]
    store_id: int | None = None
    note: str = ""


class ReceiptIn(BaseModel):
    line_id: int
    quantity: int = Field(gt=0)
    lot_number: str
    expiry_date: date
    unit_cost: float | None = None


class ReceiveShipment(BaseModel):
    receipts: list[ReceiptIn]


class ReasonIn(BaseModel):
    reason: str = ""


class AlertOut(BaseModel):
    id: int
    kind: str
    severity: str
    title: str
    detail: str
    drug_id: int | None
    batch_id: int | None
    source_module: str
    created_at: datetime
    acknowledged_at: datetime | None

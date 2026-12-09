"""Module 3 - natural language assistant over inventory and customer data.

Scaffolded, not implemented. The hard part here is not the model call, it is the
retrieval boundary: an assistant with unrestricted read access to a patient table
is a HIPAA incident waiting for a prompt injection. The intended design:

  1. The LLM never sees the database. It emits a query intent against a fixed
     whitelist of parameterized queries (defined in QUERY_TOOLS below).
  2. The intent is executed server side, scoped to the caller's role. A
     technician's assistant cannot read prescription notes.
  3. Results are summarized back with the raw rows attached, so the pharmacist
     can check the answer against the data rather than trusting prose.
  4. Every customer record touched writes an AuditLog row, same as the UI.

Implement in this order: QUERY_TOOLS -> executor -> role scoping -> LLM layer.
"""

from typing import Any

from sqlmodel import Session

from app.ai.base import AIModule, ModuleResult, ModuleStatus, NotImplementedYet, register

QUERY_TOOLS: dict[str, str] = {
    "stock_for_drug": "Current on-hand and lot expiries for a named drug",
    "drugs_below_reorder_point": "Drugs whose stock has fallen under their reorder point",
    "customer_fill_history": "Fill history for one customer (pharmacist role only)",
    "expiring_within": "Lots expiring within N days, ranked by value at risk",
    "supplier_lead_times": "Lead time and minimum order quantity by supplier",
}


class InventoryAssistantModule(AIModule):
    key = "assistant"
    name = "Ask the pharmacy"
    description = (
        "Answers plain-language questions about stock, fills, and customers by planning over a "
        "whitelist of server-side queries rather than free SQL."
    )
    status = ModuleStatus.PLANNED
    requires = ["ANTHROPIC_API_KEY", "role scoping on every query tool", "audit logging"]

    def run(self, session: Session, **kwargs: Any) -> ModuleResult:
        raise NotImplementedYet(
            "Assistant is scaffolded only. Query whitelist is defined in app/ai/assistant.py; "
            "implement the executor and role scoping before connecting a model."
        )


assistant_module = register(InventoryAssistantModule())

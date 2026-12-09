"""The assistant's endpoints.

Separate from intelligence.py because the assistant is the one module that
cannot go through the generic runner: the generic runner takes its parameters
from the request body, and this module's most important parameter is who is
asking. See InventoryAssistantModule.run for what happens if you try.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.ai.assistant import (
    PlannerUnavailable,
    assistant_module,
    available_queries,
)
from app.ai.queries import QueryDenied, QueryInvalid
from app.api.deps import get_current_user, record_access, resolve_store
from app.core.config import settings
from app.core.db import get_session
from app.models import User

router = APIRouter(prefix="/api/ai/assistant", tags=["assistant"])


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class NamedQuery(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    params: dict = Field(default_factory=dict)


@router.get("/queries")
def list_queries(user: User = Depends(get_current_user)):
    """What this account can ask, which depends on its role.

    A technician is not shown the patient queries. That is not the permission
    boundary -- the executor is -- but a UI that offers a button it will then
    refuse is a UI that teaches people to ignore refusals.

    `planner_available` is here for the same reason. Without it the only way a
    client can discover that plain-language questions are off is to offer the
    box, let someone type a question and hand back a failure.
    """
    return {
        "queries": available_queries(user),
        "planner_available": bool(settings.anthropic_api_key),
    }


@router.post("/ask")
def ask(
    body: Question,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    try:
        result = assistant_module.answer(
            session,
            user=user,
            store_id=store_id,
            question=body.question,
            audit=record_access,
        )
    except PlannerUnavailable as exc:
        # 503 with the query list attached: the feature is degraded, not gone,
        # and the client can fall back to /query without another round trip.
        session.commit()  # any audit rows written before the planner failed
        raise HTTPException(
            status_code=503,
            detail={"error": str(exc), "queries": available_queries(user)},
        ) from exc
    except QueryDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except QueryInvalid as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.commit()
    return result


@router.post("/query")
def run_query(
    body: NamedQuery,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    """Run one whitelisted query directly. No model involved.

    The same executor, role check and audit row as the plain-language path.
    Worth saying twice: the planner was never what enforced any of that.
    """
    try:
        result = assistant_module.run_named_query(
            session,
            user=user,
            store_id=store_id,
            name=body.name,
            params=body.params,
            audit=record_access,
        )
    except QueryDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except QueryInvalid as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.commit()
    return result

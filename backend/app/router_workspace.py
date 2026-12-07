"""Workspace routes: recovery-code generation and resolution.

No-login model (workflow doc §1): the client keeps a workspace UUID in
localStorage and sends X-Workspace-ID on every request. A short human-readable
recovery code lets the same user return from another device/browser.
"""
import secrets

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .database import get_session
from .errors import AppError, NotFoundError
from .models import Workspace
from .router_ingest import get_workspace_id

router = APIRouter()

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no I/O/0/1 — copy-safe
CODE_LENGTH = 12


def _new_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    return "-".join((raw[0:4], raw[4:8], raw[8:12]))


async def ensure_workspace_code(session: AsyncSession, workspace: Workspace) -> str:
    """Backfill a recovery code for workspaces created before this router
    (auto-seeded rows carry workspace_code="")."""
    if workspace.workspace_code:
        return workspace.workspace_code
    for _ in range(5):
        code = _new_code()
        clash = (await session.execute(
            select(Workspace).where(Workspace.workspace_code == code)
        )).scalar_one_or_none()
        if clash is None:
            workspace.workspace_code = code
            await session.commit()
            return code
    raise AppError("Could not allocate a recovery code.", "internal_error")


class ResolveRequest(BaseModel):
    code: str = Field(min_length=4, max_length=64)


@router.post("/workspaces/resolve")
async def resolve_workspace(
    body: ResolveRequest,
    session: AsyncSession = Depends(get_session),
):
    """Map a short recovery code back to its workspace UUID (workflow doc §1)."""
    normalized = body.code.strip().upper().replace(" ", "")
    row = (await session.execute(
        select(Workspace).where(Workspace.workspace_code == normalized)
    )).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Unknown recovery code. Check the code and try again.")
    return {"workspace_id": row.id, "workspace_code": row.workspace_code}


@router.get("/workspaces/me")
async def get_my_workspace(
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    """Return the caller's workspace id and its recovery code, generating one
    if the workspace predates recovery codes."""
    ws = await session.get(Workspace, workspace_id)
    if ws is None:
        raise NotFoundError("Workspace not found. It will be created on first use.")
    code = await ensure_workspace_code(session, ws)
    return {"workspace_id": ws.id, "workspace_code": code}


@router.post("/workspaces/init")
async def init_workspace(
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    """Create-or-return the workspace, assigning a fresh recovery code for
    new workspaces. Used by the frontend on first load."""
    from .router_ingest import ensure_workspace

    ws = await ensure_workspace(session, workspace_id)
    code = await ensure_workspace_code(session, ws)
    return {"workspace_id": ws.id, "workspace_code": code}

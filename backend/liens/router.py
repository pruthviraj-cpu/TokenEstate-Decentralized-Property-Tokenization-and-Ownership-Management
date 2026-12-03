from uuid import UUID

from fastapi import APIRouter, Depends, Query

from authentication.services.dependencies import AuthenticatedUser, get_current_principal, require_principal_roles
from chain import get_chain
from database import get_db
from liens.schemas import CaveatCreate, CaveatResolve, CaveatResponse, EncumbranceResponse, LienCreate, LienResponse
from liens.service import LienService

router = APIRouter(tags=["Liens & Caveats"])


def get_lien_service(db=Depends(get_db), chain=Depends(get_chain)) -> LienService:
    return LienService(db, chain)


@router.post("/liens", response_model=LienResponse, status_code=201)
async def register_lien(payload: LienCreate, user: AuthenticatedUser = Depends(require_principal_roles("lender")),
                        service: LienService = Depends(get_lien_service)):
    return await service.register_lien(user, payload)


@router.get("/liens", response_model=list[LienResponse])
async def list_liens(property_id: UUID | None = Query(None), mine: bool = Query(False),
                     user: AuthenticatedUser = Depends(get_current_principal), service: LienService = Depends(get_lien_service)):
    return await service.list_liens(user, property_id, mine)


@router.post("/liens/{lien_id}/release", response_model=LienResponse)
async def release_lien(lien_id: UUID, user: AuthenticatedUser = Depends(require_principal_roles("lender", "officer")),
                       service: LienService = Depends(get_lien_service)):
    return await service.release_lien(lien_id, user)


@router.post("/caveats", response_model=CaveatResponse, status_code=201)
async def file_caveat(payload: CaveatCreate, user: AuthenticatedUser = Depends(get_current_principal),
                      service: LienService = Depends(get_lien_service)):
    return await service.file_caveat(user, payload)


@router.get("/caveats", response_model=list[CaveatResponse])
async def list_caveats(property_id: UUID | None = Query(None), status: str | None = Query(None),
                       user: AuthenticatedUser = Depends(get_current_principal), service: LienService = Depends(get_lien_service)):
    return await service.list_caveats(user, property_id, status)


@router.post("/caveats/{caveat_id}/resolve", response_model=CaveatResponse)
async def resolve_caveat(caveat_id: UUID, payload: CaveatResolve, user: AuthenticatedUser = Depends(require_principal_roles("officer")),
                         service: LienService = Depends(get_lien_service)):
    return await service.resolve_caveat(caveat_id, user, payload)


@router.get("/properties/{property_id}/encumbrance", response_model=EncumbranceResponse)
async def encumbrance(property_id: UUID, user: AuthenticatedUser = Depends(get_current_principal),
                      service: LienService = Depends(get_lien_service)):
    return await service.encumbrance(property_id)

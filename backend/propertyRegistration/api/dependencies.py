from fastapi import Depends

from authentication.services.dependencies import (  # noqa: F401  (re-exported for routers/tests)
    AuthenticatedUser,
    get_current_principal as get_current_user,
    require_principal_roles as require_property_roles,
)
from chain import get_chain
from database import get_db
from propertyRegistration.services.document_service import DocumentService, TokenizationService
from propertyRegistration.services.property_service import PropertyService
from propertyRegistration.utils.wallet import DatabaseWalletVerificationService, WalletVerificationService


def get_wallet_verifier() -> WalletVerificationService:
    return DatabaseWalletVerificationService()


def get_blockchain_service(chain=Depends(get_chain)):
    return chain


def get_property_service(db=Depends(get_db), blockchain=Depends(get_chain), wallet_verifier=Depends(get_wallet_verifier)) -> PropertyService:
    return PropertyService(db, blockchain, wallet_verifier)


def get_document_service(db=Depends(get_db), chain=Depends(get_chain), wallet_verifier=Depends(get_wallet_verifier)) -> DocumentService:
    return DocumentService(db, chain, wallet_verifier)


def get_tokenization_service(db=Depends(get_db), chain=Depends(get_chain), wallet_verifier=Depends(get_wallet_verifier)) -> TokenizationService:
    return TokenizationService(db, chain, wallet_verifier)

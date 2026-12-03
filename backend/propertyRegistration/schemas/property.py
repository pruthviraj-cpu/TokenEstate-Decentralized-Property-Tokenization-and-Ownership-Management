
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from propertyRegistration.schemas.document import DocumentResponse


def _wei_to_str(value: Any) -> str | None:
    if value is None:
        return None
    return str(int(value))


WeiStr = Annotated[str | None, BeforeValidator(_wei_to_str)]


class PropertyRegistrationRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    survey_number: str = Field(min_length=1, max_length=100)
    property_type: str = Field(min_length=1, max_length=50)
    address: str = Field(min_length=1, max_length=1000)
    city: str = Field(min_length=1, max_length=100)
    district: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    pin_code: str = Field(pattern=r"^\d{6}$")
    area: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    land_type: str = Field(min_length=1, max_length=100)

    latitude: Decimal | None = Field(
        default=None, ge=-90, le=90, max_digits=10, decimal_places=7
    )
    longitude: Decimal | None = Field(
        default=None, ge=-180, le=180, max_digits=10, decimal_places=7
    )

    ownership_type: str = Field(
        default="Sole Ownership", min_length=1, max_length=50
    )
    registration_date: date | None = None
    government_registration_ref: str | None = Field(
        default=None, max_length=150
    )
    valuation_in_inr: Decimal | None = Field(
        default=None, gt=0, max_digits=20, decimal_places=2
    )
    wallet_signature: str | None = None
    signature_message: str | None = None
    tx_hash: str | None = None
    boundary_geojson: dict[str, Any] | None = Field(
        default=None, description="Parcel boundary as a GeoJSON Polygon (or Feature with a Polygon geometry), WGS84 lon/lat"
    )
    ulpin: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{14}$", description="14-character Bhu-Aadhaar / ULPIN")


class ConfirmTransactionRequest(BaseModel):
    tx_hash: str = Field(min_length=64, max_length=66)


class PropertyResponse(PropertyRegistrationRequest):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    property_id: str
    owner_user_id: str
    owner_wallet: str

    metadata_hash: str
    blockchain_property_id: str
    transaction_hash: str | None
    block_number: int | None
    contract_address: str | None
    network_chain_id: int | None

    registration_status: str
    blockchain_status: str
    reviewed_by_wallet: str | None = None
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    verify_tx_hash: str | None = None
    attestation_uid: str | None = None
    token_id: str | None = None
    token_contract: str | None = None
    mint_tx_hash: str | None = None
    token_uri: str | None = None
    tokenized_at: datetime | None = None
    is_listed: bool = False
    listing_price_wei: WeiStr = None
    listing_price_inr: Decimal | None = None
    listed_at: datetime | None = None
    boundary_hash: str | None = None
    computed_area_sqm: Decimal | None = None
    geo_flags: list[dict[str, Any]] | None = None
    documents: list[DocumentResponse] = []
    encumbrance: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class ListingRequest(BaseModel):
    price_wei: str = Field(pattern=r"^[1-9][0-9]{0,40}$", description="Asking price in wei (POL/ETH base units)")
    price_inr: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=2)


class TokenizeRequest(BaseModel):
    owner_address: str | None = None
    wallet_signature: str | None = None
    signature_message: str | None = None


class TokenizeResponse(BaseModel):
    token_id: str
    tx_hash: str
    contract_address: str
    block_number: int | None
    token_uri: str
    metadata_cid: str


class PropertyAdjudicationRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)
    reason: str | None = Field(default=None, max_length=2000)
    wallet_signature: str | None = None
    signature_message: str | None = None


class PaginatedProperties(BaseModel):
    items: list[PropertyResponse]
    page: int
    page_size: int
    total: int


class BlockchainDetailsResponse(BaseModel):
    property_id: str
    blockchain_property_id: str
    owner: str
    metadata_hash: str
    transaction_hash: str | None
    block_number: int | None
    contract_address: str | None
    chain_id: int | None
    registration_status: str


class VerificationResponse(BaseModel):
    verified: bool
    database_hash: str
    on_chain_hash: str | None
    status: str
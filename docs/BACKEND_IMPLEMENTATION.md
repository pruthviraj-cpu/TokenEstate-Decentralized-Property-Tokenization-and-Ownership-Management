# Backend Implementation

FastAPI (async) + SQLAlchemy 2 / asyncpg + PostgreSQL/PostGIS + Alembic + web3.py. Entry point `backend/main.py`, API prefix `/api/v1`, OpenAPI at `/docs`.

## Layout

| Package | Responsibility |
| :--- | :--- |
| `core/` | `settings.py` (pydantic-settings, production safety checks), `errors.py` (`ApiError`), `migrations.py` (`ensure_schema`), `ratelimit.py` |
| `chain/` | Chain abstraction: `web3_chain.Web3Chain`, `mock.MockChain`, shared `types.py`, `attestations.py` (EAS schemas, best-effort `try_attest`), ABIs. `get_chain()` is the FastAPI dependency |
| `authentication/` | JWT login, registration (owner/buyer only), EIP-191 wallet binding, role management, `get_current_principal` / `require_principal_roles` |
| `propertyRegistration/` | Parcels, geospatial checks (`services/geo.py`), documents (`DocumentService`), tokenization and listing |
| `documentVerification/` | Forensics pipeline (metadata, ELA, CLIP, optional Gemini, OCR cross-check), dual Keccak hashing, Pinata pinning, public tamper check |
| `transfers/` | Escrow deals: `TransferService`, `apply_deal_state` (shared with the indexer) |
| `liens/` | Liens and caveats (`LienService`) |
| `audit/` | `record()` app audit trail, `indexer.py`, audit/chain routers |
| `fraud/` | Cross-record fraud signals and `/stats` |
| `public/` | Unauthenticated verification for QR codes, plus parcel GeoJSON (rate-limited) |

## Roles
`owner`, `buyer` (self-registration), plus `lender`, `verifier`, `auditor`, `officer`, `registrar` and `admin`, which an admin or registrar grants. Only admins can grant or alter `admin`, and the last admin cannot be demoted. Officers and registrars approve parcels, documents and transfers. Lenders record liens. Any user with a verified wallet can file a caveat.

## API summary

| Area | Endpoints |
| :--- | :--- |
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `PATCH /auth/profile`, `POST /auth/wallet/nonce`, `POST /auth/wallet/verify`, `GET /auth/roles`, `GET /users`, `PATCH /users/{id}/role` |
| Properties | `POST/GET /properties` (`listed=true` for the marketplace), `GET /properties/{id}`, `/blockchain`, `/verify`, `POST /confirm`, `POST /approve`, `POST /reject`, `POST /transfer` (admin resync from chain) |
| Documents | `POST/GET /properties/{id}/documents` (multipart `doc_type` + `file`), `GET …/{doc}`, `POST …/{doc}/approve`, `/reject`, `/revoke` |
| Tokenization | `GET /properties/{id}/tokenize/preflight`, `POST /properties/{id}/tokenize` |
| Listing | `POST /properties/{id}/listing` `{price_wei, price_inr}`, `DELETE /properties/{id}/listing` |
| Transfers | `POST /transfers` `{property_id, tx_hash}` (buyer's offer tx), `GET /transfers`, `GET /transfers/{id}`, `POST …/accept` `{tx_hash}`, `/approve`, `/complete`, `/cancel`, `/expire`, `/sync`, `GET /transfers/withdrawable` |
| Liens | `POST/GET /liens`, `POST /liens/{id}/release`, `POST/GET /caveats`, `POST /caveats/{id}/resolve`, `GET /properties/{id}/encumbrance` |
| Audit & chain | `GET /audit/events` (`source=all\|chain\|app`, filters, paging; owners see only their parcels), `GET /audit/events/export.csv`, `GET /chain/info`, `GET /chain/tx/{hash}` |
| Fraud & stats | `GET /fraud/overview`, `GET /fraud/properties/{id}`, `GET /stats` |
| Public | `GET /public/properties/{uuid or PROP-…}`, `GET /public/parcels?bbox=` |
| Document engine | `GET /documents/engine-status`, `POST /documents/verify-and-hash` (reviewer roles), `POST /documents/tamper-check` (public) |

### Error mapping
`ApiError` → its status. Contract revert (`ChainRevert`) → **409** with `{message, reason}`, where `reason` is the custom error name such as `PropertyEncumbered` or `DealNotExpired`. RPC unavailable → 503. Other transaction failure → 502. Validation → 422.

## Document pipeline
An upload is validated (PDF, `MAX_UPLOAD_MB`) and hashed twice: a Keccak of the bytes and a Keccak of the normalised text. The forensics layers then run: metadata/producer, ELA, CLIP (skipped when `FORENSICS_LIGHT=true`), optional Gemini, and an OCR cross-check of the survey number and owner name. Authentic files become `PENDING_REVIEW`; others become `FRAUD_DETECTED`. On approval an officer anchors the file on `DocumentRegistry`, pins the JSON report to IPFS, and writes a `DocumentForensics` attestation. Uploading the same file twice to one parcel is refused. Reusing a file across parcels is reported as a fraud signal.

## Geospatial checks
`boundary_geojson` (Polygon, WGS84) is canonicalised: coordinates rounded to 7 decimals and serialised as sorted JSON. Its Keccak becomes `boundary_hash` and is included in the anchored metadata hash. PostGIS then validates it:
* `ST_IsValid` fails → 400.
* Overlap above `OVERLAP_TOLERANCE` with any live parcel → 409 listing the conflicts.
* A smaller overlap, or a declared area that differs from the mapped area by more than `AREA_MISMATCH_TOLERANCE`, is stored in `geo_flags`.

The ULPIN (14 alphanumeric characters) is optional.

## Indexer
It runs embedded in the API process by default (`INDEXER_EMBEDDED=true`). In production, set it to `false` and run `uv run python indexer_main.py`, or `--once` to catch up and exit. Its handlers are idempotent, so replays after a rewind are safe.

## Tests

```bash
cd backend
uv run pytest -q                       # 35 tests on MockChain + PostGIS (database tokenestate_test)
RUN_CHAIN_TESTS=1 uv run pytest -m chain   # Hardhat node + deployed contracts (Web3Chain)
```

`tests/conftest.py` creates the test database, applies migrations, truncates between tests, overrides `get_chain` with a fresh `MockChain`, and builds JWT users per role. Synthetic deeds come from `generate_deed.py`. Suites are organised by phase: `test_phase0_foundations`, `test_phase1_documents`, `test_phase2_tokenization`, `test_phase3_escrow`, `test_phase4_indexer_audit`, `test_phase6_8_geo_liens_eas` and `test_chain_integration`. The old script-style checks are kept in `tests/legacy/` and are not collected.

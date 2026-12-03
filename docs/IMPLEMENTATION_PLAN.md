# Implementation Plan

> **Status (2026-12-03): implemented.** Phases P0–P8 are in place and tested: 41 contract tests with 100% line coverage, 36 backend tests (one of them on a real Hardhat chain), a clean frontend typecheck and build, and a browser smoke test in `e2e/`. Deviations from this plan:
> * Polygon drawing uses a small click-to-place editor built on Leaflet (`components/map/ParcelMap.tsx`) instead of `leaflet-draw`.
> * The E2E test uses `playwright-core` with a system Chromium instead of the full Playwright test runner.
> * The indexer runs inside the API process by default (`INDEXER_EMBEDDED`) as well as standalone (`indexer_main.py`).


This is the task-level plan for building everything in [ROADMAP.md](./ROADMAP.md). Each task lists the files to touch, the work to do, and the point at which it is done. Task IDs (`P1-03` and so on) are meant to be used as branch names and PR titles.

**Assumes the six decisions in [ROADMAP.md §A.0](./ROADMAP.md#a0-guiding-decisions):**

- D1: the title NFT moves only through escrow.
- D2: there is no AuditLogger contract.
- D3: the backend relayer sends institutional transactions, and buyers deposit from their own wallet.
- D4: the property UUID is the API ID everywhere.
- D5: schema changes go through Alembic.
- D6: owners can submit documents for forensics, but only officers verify them.

If any of these change, the tasks marked ⚑ need revisiting.

---

## 0. Conventions

**Branching and PRs**

- One branch per task, or per small group of tasks, named `feat/P2-03-title-nft`.
- Keep PRs under about 600 changed lines.
- A PR merges only when the phase's tests pass locally (see each phase's "Definition of done").

**Where code goes**

| Layer | New code location |
| :--- | :--- |
| Contracts | `contracts/contracts/*.sol`, tests in `contracts/test/*.ts`, deploy in `contracts/scripts/` |
| Backend modules | Follow the existing `propertyRegistration/` layering: `models/`, `schemas/`, `repositories/`, `services/`, `api/routers/` |
| New backend domains | `backend/transfers/`, `backend/audit/` (indexer + audit API), `backend/chain/` (shared Web3 clients) |
| Backend tests | Move the root `test_*.py` files into `backend/tests/` and run them with pytest |
| Frontend | Existing `services/`, `pages/` and `components/`. Replace localStorage services in place, keeping their exported method names so pages change as little as possible. |

**Status vocabularies.** These are used on both the backend and the frontend.

| Entity | Values |
| :--- | :--- |
| `properties.registration_status` | `PENDING_BLOCKCHAIN`, `REGISTERED`, `VERIFIED`, `REJECTED`, `TOKENIZED` *(new)*, `FROZEN` *(new)*, `REVOKED` *(new)*, `RECONCILIATION_REQUIRED`, `FAILED` |
| `property_documents.status` | `PENDING_REVIEW`, `FRAUD_DETECTED`, `VERIFIED`, `REJECTED`, `REVOKED` |
| `transfers.state` (mirrors on-chain) | `OFFERED`, `ACCEPTED`, `APPROVED`, `COMPLETED`, `CANCELLED`, `EXPIRED` |

---

## Phase 0: Hardening and foundations

**Goal:** a safe and migratable base, with one source of truth for contract addresses.

### P0-01 Fix authentication on `/documents/verify-and-hash`

- **Files:** `backend/documentVerification/routers/verification_router.py`
- **Work:**
  - Remove the manual `Authorization` header parsing.
  - Add `user = Depends(require_property_roles("admin","officer","registrar","verifier","auditor"))`.
  - Change `property_id: int` to `property_id: UUID | None` (optional, because this becomes a stateless dry run per P1-04).
- **Done when:**
  - A request with no token returns 401.
  - A buyer or owner token returns 403.
  - An officer token returns 200.
  - A pytest test covers all three.

### P0-02 Configuration and secrets hygiene

- **Files:**
  - `backend/authentication/services/jwt_handler.py`
  - `backend/main.py`
  - `backend/propertyRegistration/core/config.py`
  - `backend/authentication/services/supabase_client.py`
  - `backend/.env.example`
- **Work:**
  - Add `APP_ENV` (`dev` or `prod`) to settings.
  - `JWT_SECRET`: when `APP_ENV=prod` and it is unset, raise at import time. In dev, keep the fallback but log a warning.
  - CORS: read `CORS_ORIGINS` (comma-separated, default `http://localhost:5173`).
  - `BLOCKCHAIN_SERVICE=mock` combined with `APP_ENV=prod` causes a startup error.
  - Delete `supabase_client.py`, since nothing imports it, and remove `supabase` from `pyproject.toml`. Rotate the committed publishable key in the Supabase dashboard.
  - Gate demo seeding behind `SEED_DEMO_USERS=true`.
- **Done when:** the app boots in dev with the same behaviour as today, and `APP_ENV=prod` with missing secrets refuses to boot.

### P0-03 Consolidate authentication dependencies

- **Files:**
  - `backend/authentication/services/dependencies.py`
  - `backend/propertyRegistration/api/dependencies.py`
- **Work:** there are two `get_current_user` implementations. Keep the property one, which loads the user from the DB and returns `AuthenticatedUser`. Move it and `require_property_roles` into `backend/authentication/services/dependencies.py` as `get_current_user` and `require_roles`. Re-export them from the old path so imports keep working.
- **Done when:** every router imports auth from one module, and `tests/test_rbac_matrix.py` passes.

### P0-04 Introduce Alembic ⚑D5

- **Files:**
  - new `backend/migrations/`
  - `backend/alembic.ini`
  - `backend/main.py`
  - `backend/pyproject.toml` (add `alembic`)
- **Work:**
  1. Run `uv add alembic` and `uv run alembic init -t async migrations`.
  2. In `env.py`, import `Base` and all models, and read `DATABASE_URL`.
  3. Generate the baseline revision `0001_baseline` with autogenerate. It must match the current tables, including the `reviewed_*` columns.
  4. Remove `create_all` and the `ALTER`s from the lifespan. Replace them with a startup check that fails with "run `alembic upgrade head`" if the DB is behind.
  5. Document both paths: a fresh DB runs `alembic upgrade head`; an existing dev DB runs `alembic stamp 0001_baseline`.
- **Done when:** a fresh Postgres plus `alembic upgrade head` plus app start works, and `docs/SETUP_AND_DEVELOPMENT.md` is updated.

### P0-05 Test harness

- **Files:** `backend/pyproject.toml` (dev group: `pytest`, `pytest-asyncio`, `httpx`), `backend/tests/conftest.py`
- **Work:**
  - Move the `test_*.py` files into `tests/`.
  - In `conftest.py`, provide:
    - an async test DB, either a `TEST_DATABASE_URL` Postgres or a testcontainers Postgres;
    - an `AsyncClient` against the app;
    - factories for users in each role, with JWTs;
    - dependency overrides that inject the Mock chain clients.
- **Done when:** `uv run pytest` runs all existing tests green.

### P0-06 Unified deployment manifest

- **Files:**
  - `contracts/scripts/deploy.ts`
  - new `contracts/deployments/` (gitignore `31337.json` and keep `80002.json`)
  - `backend/propertyRegistration/core/config.py`
  - `frontend/src/constants/index.ts`
- **Work:**
  - The deploy script writes `deployments/<chainId>.json`:
    `{ chainId, deployBlock, contracts: { PropertyRegistry: {address, abi}, … } }`.
  - It grows as later phases add contracts.
  - Add a `contracts/scripts/export-abis.ts` step that copies each ABI into `frontend/src/abi/*.json` and `backend/chain/abi/*.json`.
  - Backend: add a `DEPLOYMENT_MANIFEST` path setting. Addresses come from the manifest, and env vars can override them.
  - Frontend: `VITE_*_ADDRESS` env vars. Remove the placeholder `propertyNFT`, `escrowManager` and `auditLogger` addresses.
- **Done when:** `npx hardhat run scripts/deploy.ts --network localhost` produces the manifest, and the backend boots in `polygon` mode using it.

### P0-07 Shared chain layer in the backend

- **Files:**
  - new `backend/chain/__init__.py`
  - new `backend/chain/tx_sender.py`
  - new `backend/chain/clients.py`
  - new `backend/chain/mock.py`
  - `backend/propertyRegistration/services/blockchain/polygon_service.py` becomes a thin wrapper
- **Work:**
  - Move the nonce, gas (legacy vs EIP-1559), signing and receipt-wait code from `polygon_service.py` into `TxSender.send(contract_fn) -> Receipt`.
  - Use an `asyncio.Lock` plus `pending` nonce tracking so concurrent relayer calls don't reuse a nonce.
  - Run Web3 calls in `asyncio.to_thread` if the sync provider is still used.
  - Define one Protocol per contract in `clients.py`: `RegistryClient`, `DocumentRegistryClient`, `TitleNFTClient`, `EscrowClient`. Each has a Web3 implementation and an in-memory Mock in `mock.py`.
  - Add `get_chain()` FastAPI dependency returning a `Chain` bundle of all four, chosen by `BLOCKCHAIN_SERVICE`.
- **Done when:** existing property registration works unchanged in both mock and Hardhat modes, using the new layer.

**Phase 0 definition of done:** `npx hardhat test`, `uv run pytest` and `npm run build` all pass. A fresh clone can follow SETUP_AND_DEVELOPMENT.md end to end.

---

## Phase 1: Document persistence and live forensics

**Goal:** every uploaded deed is analysed by the real 4-layer pipeline, stored, and reviewable by officers.

### P1-01 Model and migration: `property_documents`

- **Files:** new `backend/propertyRegistration/models/document.py`, `models/property.py` (relationship), migration `0002_property_documents`
- **Columns:**
  - `id UUID PK`
  - `property_id UUID FK → properties.id ON DELETE CASCADE`
  - `doc_type VARCHAR(32)`: one of `DEED`, `SEVEN_TWELVE`, `TAX_RECEIPT`, `SURVEY_MAP`, `ENCUMBRANCE`, `MUTATION`, `OTHER`
  - `file_name`, `file_size`
  - `keccak256_hash CHAR(66)`, `content_keccak256_hash CHAR(66)`, `sha256_hash CHAR(64)`
  - `ipfs_cid`, `is_mock_cid BOOL`
  - `risk_score SMALLINT`, `fraud_report JSONB`
  - `status VARCHAR(20)`
  - `uploaded_by_user_id`, `reviewed_by_user_id`, `reviewed_by_wallet`, `review_notes`, `reviewed_at`
  - `anchored_tx_hash`, `anchored_block`
  - `created_at`, `updated_at`
- **Constraints and indexes:**
  - `UNIQUE(property_id, keccak256_hash)`
  - `INDEX(content_keccak256_hash)`, used for the reuse check in P4
- **Done when:** the migration applies cleanly up and down.

### P1-02 Extract a reusable forensic pipeline

- **Files:**
  - new `backend/documentVerification/services/pipeline.py`
  - `verification_router.py`
- **Work:** move the body of `verify_and_hash_document` (fraud analysis, dual hashing, conditional Pinata upload) into:

  ```python
  async def run_pipeline(file_bytes: bytes, filename: str, *, survey_number: str | None,
                         owner_name: str | None, pin: bool) -> PipelineResult
  ```

  - Run the CPU-heavy steps (CLIP, ELA, OCR) with `await asyncio.to_thread(...)` so the event loop is not blocked.
  - Load the CLIP model once at startup (lifespan warm-up), not per request.
  - Enforce a 15 MB upload size limit before reading the whole body.
- **Done when:** `/verify-and-hash` and `/tamper-check` behave exactly as before, but call `run_pipeline`.

### P1-03 Document service and endpoints ⚑D6

- **Files:**
  - new `backend/propertyRegistration/schemas/document.py`
  - new `repositories/document_repository.py`
  - new `services/document_service.py`
  - `api/routers/properties.py`, or a new `api/routers/documents.py` mounted under `/properties`
- **Endpoints:**

| Method | Path | Roles | Behaviour |
| :--- | :--- | :--- | :--- |
| `POST` | `/properties/{id}/documents` (multipart: `doc_type`, `file`) | owner of the property, admin, officer, registrar | Runs `run_pipeline` with `survey_number` and owner name taken **from the DB record**, not the client. If `risk < 40`, pins to IPFS and sets status `PENDING_REVIEW`; otherwise sets `FRAUD_DETECTED`. Returns `DocumentResponse`. A duplicate `keccak256_hash` returns 409. |
| `GET` | `/properties/{id}/documents` | any authenticated user who can see the property | List of documents. |
| `GET` | `/properties/{id}/documents/{doc_id}` | same | Detail, including `fraud_report`. |
| `POST` | `/properties/{id}/documents/{doc_id}/approve` | officer, registrar, admin + verified wallet + EIP-191 `signature` | `PENDING_REVIEW` → `VERIFIED`, stores the reviewer fields. In P2-05 this also anchors the document on-chain. |
| `POST` | `/properties/{id}/documents/{doc_id}/reject` | same + `reason` | → `REJECTED`. |

  - Add `documents: list[DocumentResponse]` to `PropertyResponse`, loaded with `selectinload`.
- **Done when:** pytest covers owner upload of a clean deed (`PENDING_REVIEW`), the Canva deed (`FRAUD_DETECTED`, not pinned), a non-owner owner-role user (403), officer approve and reject, and the duplicate (409). Use the `generate_deed.py` fixtures, and stub CLIP and Gemini in tests.

### P1-04 Make `/documents/verify-and-hash` a dry run

- **Files:** `verification_router.py`
- **Work:**
  - Keep the route for officers' ad-hoc checks, but pass `pin=False` unless `property_id` is given.
  - `/tamper-check` accepts either `onchain_hash` or `property_id` + `doc_id`, and looks up the stored hashes.
- **Done when:** `DocumentVerificationPage` keeps working, and it can pick a stored document instead of pasting a hash.

### P1-05 Frontend: real uploads

- **Files:**
  - `frontend/src/services/blockchain/documentService.ts`
  - `services/blockchain/propertyService.ts` (`attachDocument`)
  - `components/ui/FileUpload.tsx`
  - new `components/documents/ForensicReportCard.tsx`
  - `pages/properties/PropertyRegisterPage.tsx`
  - `pages/documents/*`
  - `components/property/PropertyDocuments.tsx`
- **Work:**
  - `attachDocument(propertyId, file, docType)` sends `FormData`, and `api.ts` needs a multipart variant that doesn't set a JSON `Content-Type`. It returns the stored document.
  - `ForensicReportCard` shows four layer rows (pass or fail, penalty, detail), the total risk gauge, the hashes and the CID link.
  - **Registration wizard reorder:** step 3 keeps `File` objects in state. After `POST /properties` succeeds (step 5), upload each file in turn with progress, then route to the property page.
  - `DocumentsPage` and `DocumentDetailsPage` read `GET /properties/{id}/documents`.
  - Delete the `IPFSService.uploadToIPFS` simulated CID path. Keep the client-side SHA-256 preview only as an optional pre-check.
  - Government review page: add document approve and reject buttons, with an EIP-191 signature through the existing `signAction`.
- **Done when:** a manual run registers a property, uploads the genuine and the Canva deeds, shows one pending and one fraud, and an officer approves the genuine one.

**Phase 1 definition of done:** the Phase 1 pytest suite is green, the manual flow above works, and no frontend code path generates a fake CID.

---

## Phase 2: Document anchoring, Registry v2 and the title NFT

**Goal:** a verified property with verified documents can be minted as a 1:1 title NFT that cannot be transferred freely.

### P2-01 `PropertyRegistry` v2

- **Files:** `contracts/contracts/PropertyRegistry.sol`, `contracts/test/PropertyRegistry.ts`
- **Work:** keep the existing `registerProperty` signature and the `PropertyRegistered` event byte-for-byte, so `polygon_service.py` keeps parsing them. Then add:

  ```solidity
  bytes32 public constant OFFICER_ROLE = keccak256("OFFICER_ROLE");
  bytes32 public constant CONVEYANCER_ROLE = keccak256("CONVEYANCER_ROLE");
  enum Status { None, Registered, Verified, Frozen, Revoked }
  // add `Status status;` to the struct (set Registered in registerProperty)

  function setStatus(bytes32 id, Status s) external onlyRole(OFFICER_ROLE);   // not to None/Registered
  function updateOwner(bytes32 id, address newOwner) external onlyRole(CONVEYANCER_ROLE);
  function ownerOf(bytes32 id) external view returns (address);
  function statusOf(bytes32 id) external view returns (Status);

  event PropertyStatusChanged(bytes32 indexed id, Status from, Status to, address indexed by);
  event OwnershipUpdated(bytes32 indexed id, address indexed from, address indexed to);
  error PropertyNotFound(bytes32 id); error InvalidStatusTransition(Status from, Status to);
  ```

  Allowed status transitions:
  - `Registered → Verified | Revoked`
  - `Verified → Frozen | Revoked`
  - `Frozen → Verified | Revoked`

  `updateOwner` requires `Verified`.
- **Done when:** the old tests pass, and new tests cover every transition (allowed and reverted), role checks, `updateOwner` gating, and events.

### P2-02 `DocumentRegistry.sol`

- **Files:** new `contracts/contracts/DocumentRegistry.sol`, `contracts/test/DocumentRegistry.ts`
- **Work:**

  ```solidity
  enum DocType { Deed, SevenTwelve, TaxReceipt, SurveyMap, Encumbrance, Mutation, Other } // index = bit
  struct Doc { bytes32 contentHash; uint8 docType; uint64 anchoredAt; bool revoked; string cid; }
  mapping(bytes32 propertyId => mapping(bytes32 fileHash => Doc)) docs;
  mapping(bytes32 propertyId => uint256 bitmap) anchoredTypes; // count per type kept in a separate mapping
  uint256 public requiredTypesMask; // default: Deed | SevenTwelve, set by DEFAULT_ADMIN_ROLE

  function anchorDocument(bytes32 pid, bytes32 fileHash, bytes32 contentHash, uint8 docType, string calldata cid) external onlyRole(OFFICER_ROLE);
  function revokeDocument(bytes32 pid, bytes32 fileHash, string calldata reason) external onlyRole(OFFICER_ROLE);
  function isAnchored(bytes32 pid, bytes32 fileHash) external view returns (bool);
  function areAllDocumentsVerified(bytes32 pid) public view returns (bool); // (bitmap & mask) == mask
  event DocumentAnchored(bytes32 indexed pid, bytes32 indexed fileHash, bytes32 contentHash, uint8 docType, string cid);
  event DocumentRevoked(bytes32 indexed pid, bytes32 indexed fileHash, string reason);
  ```

  - Require `registry.propertyExists(pid)` before anchoring.
  - Keep a per-type count, so that revoking one of two deeds doesn't clear the bit.
- **Done when:** tests cover anchoring, duplicates, revoking, the mask logic with multiple documents of one type, and role checks.

### P2-03 `PropertyTitleNFT.sol` ⚑D1

- **Files:** new `contracts/contracts/PropertyTitleNFT.sol`, `contracts/test/PropertyTitleNFT.ts`
- **Work:** inherit `ERC721`, `ERC721URIStorage` and `AccessControl`, and implement ERC-5192.

  ```solidity
  bytes32 MINTER_ROLE, CONVEYANCER_ROLE;
  IPropertyRegistry public immutable registry; IDocumentRegistry public immutable docs;

  function mint(bytes32 pid, string calldata uri) external onlyRole(MINTER_ROLE) returns (uint256 tokenId) {
      // require registry.statusOf(pid) == Verified, docs.areAllDocumentsVerified(pid), _ownerOf(tokenId)==0
      tokenId = uint256(pid);
      _safeMint(registry.ownerOf(pid), tokenId); _setTokenURI(tokenId, uri);
      emit Locked(tokenId);
  }
  function convey(address from, address to, uint256 tokenId) external onlyRole(CONVEYANCER_ROLE) {
      if (ownerOf(tokenId) != from) revert NotOwner();
      _update(to, tokenId, address(0));   // auth=0 skips approval check
  }
  function _update(address to, uint256 tokenId, address auth) internal override returns (address) {
      address from = _ownerOf(tokenId);
      if (from != address(0) && to != address(0) && !hasRole(CONVEYANCER_ROLE, _msgSender()))
          revert TransferRestricted();
      return super._update(to, tokenId, auth);
  }
  function locked(uint256) external pure returns (bool) { return true; }  // ERC-5192
  // supportsInterface: ERC721URIStorage, AccessControl, 0xb45a3c0e (ERC-5192)
  ```

- **Done when:** tests cover:
  - minting requires Verified and complete documents;
  - a double mint reverts;
  - `transferFrom` and `safeTransferFrom` from the owner revert with `TransferRestricted`;
  - `convey` by a conveyancer works;
  - `supportsInterface(0xb45a3c0e)` returns true;
  - `tokenId == uint256(pid)`.

### P2-04 Deploy script and roles

- **Files:** `contracts/scripts/deploy.ts`, `export-abis.ts`
- **Work:**
  1. Deploy Registry, then DocumentRegistry, then TitleNFT.
  2. Grant `OFFICER_ROLE` on Registry and DocumentRegistry, and `MINTER_ROLE` on TitleNFT, to `RELAYER_ADDRESS` (the backend key, defaulting to the deployer).
  3. Write all addresses and the deploy block to the manifest.
- **Done when:** a fresh local deploy produces the manifest and a smoke script can run register → verify → anchor → mint.

### P2-05 Backend: anchoring and status sync

- **Files:** `backend/chain/clients.py`, `services/property_service.py`, `services/document_service.py`
- **Work:**
  - Officer `approve` on a property (existing route) now also calls `registry.setStatus(pid, Verified)` through the relayer and stores `verify_tx_hash`.
  - `reject` on a `REGISTERED` property calls `setStatus(Revoked)`.
  - Document `approve` calls `docs.anchorDocument(pid, keccak, contentKeccak, type, cid)`. It refuses if `is_mock_cid` is true while `APP_ENV=prod`.
  - On-chain failures leave the DB status unchanged and return 502 with the revert reason.
  - Migration `0003_property_chain_fields` adds `verify_tx_hash`, `token_id NUMERIC(78)`, `token_contract`, `mint_tx_hash`, `token_uri` and `tokenized_at`.
- **Done when:** pytest with the Mock chain covers approval → mock status Verified, and an integration test against Hardhat (marked `@pytest.mark.chain`) passes.

### P2-06 `POST /properties/{id}/tokenize`

- **Files:**
  - `api/routers/properties.py`
  - new `services/tokenization_service.py`
  - new `utils/nft_metadata.py`
- **Rules:**
  1. The caller's role is owner or admin, and their verified wallet equals `owner_wallet`.
  2. The status is `VERIFIED`.
  3. The required document types are `VERIFIED`, anchored, and the chain agrees (`docs.areAllDocumentsVerified`).
  4. The property is not already tokenized. If it is, return 409.
- **Work:**
  1. Build ERC-721 metadata JSON: name, description, image (property image CID or a placeholder), and `attributes` (survey number, district, state, area, land type, `metadata_hash`, the document CIDs and content hashes, and `registry_property_id`).
  2. Pin it to Pinata.
  3. Call `nft.mint(pid, "ipfs://<cid>")`.
  4. Persist the result and set status `TOKENIZED`.
  5. Response: `{token_id, tx_hash, contract_address, block_number, token_uri}`, matching `propertyService.tokenizeProperty`.
  - Accept an optional EIP-191 `signature` from the owner authorising the mint, verified like registration.
- **Done when:** pytest covers each failing precondition with a clear 4xx message and the success path.

### P2-07 Frontend: tokenization hub

- **Files:**
  - `pages/tokenization/TokenizationHubPage.tsx`
  - `services/blockchain/nftService.ts`
  - `components/nft/NFTPropertyCard.tsx`
  - `types/index.ts`
- **Work:**
  - Show a pre-flight checklist from property and documents data: Verified ✓, Deed anchored ✓, 7/12 anchored ✗ (with an upload link), and so on. The Mint button is disabled until every item passes.
  - `nftService` reads `tokenURI`, `ownerOf` and `locked` through an ethers `JsonRpcProvider` with the exported ABI, and fetches metadata from the IPFS gateway.
  - Add an "Add to MetaMask" button (`wallet_watchAsset` with type ERC721).
  - Map `registration_status: TOKENIZED` to `status: 'tokenized'` in `propertyService` mapping.
- **Done when:** a manual run mints the property, the NFT card shows on-chain data, and MetaMask shows the NFT.

**Phase 2 definition of done:** all Hardhat tests pass (aim for 100% line coverage on the three contracts using `npx hardhat coverage`), pytest is green, and the full local flow runs register → upload → officer approve (property and documents) → mint.

---

## Phase 3: Escrow and conveyance

**Goal:** a buyer can buy a tokenized property. Funds are locked on-chain, and title and payment move together in one transaction after officer approval.

### P3-01 `EscrowManager.sol`

- **Files:** new `contracts/contracts/EscrowManager.sol`, `contracts/test/EscrowManager.ts`
- **Work:**

  ```solidity
  // AccessControl, ReentrancyGuard, Pausable
  enum State { None, Offered, Accepted, Approved, Completed, Cancelled, Expired }
  struct Deal { bytes32 pid; address buyer; address seller; uint128 price; uint128 fee; uint64 createdAt; uint64 deadline; State state; }
  uint16 public feeBps = 100;            // 1%, admin-settable, max 500
  uint64 public dealTtl = 14 days;       // admin-settable
  address public treasury;
  mapping(uint256 => Deal) public deals; uint256 public nextDealId = 1;
  mapping(bytes32 => uint256) public activeDealOf;   // one active deal per property
  mapping(address => uint256) public pendingWithdrawals;

  offer(bytes32 pid, uint128 price) payable whenNotPaused  // msg.value == price + fee; registry status Verified; NFT minted; buyer != seller; no active deal
  accept(uint256 id)                                       // msg.sender == registry.ownerOf(pid); Offered → Accepted
  approve(uint256 id) onlyRole(OFFICER_ROLE)               // Accepted → Approved
  complete(uint256 id) nonReentrant                        // anyone; Approved; status Verified (not Frozen); seller still owner
      → nft.convey(seller, buyer, uint256(pid)); registry.updateOwner(pid, buyer);
        pendingWithdrawals[seller] += price; pendingWithdrawals[treasury] += fee; clear activeDealOf
  cancel(uint256 id)                                       // buyer|seller while Offered/Accepted; OFFICER any time before Completed → refund to pendingWithdrawals[buyer]
  expire(uint256 id)                                       // anyone after deadline, if not Completed → refund
  withdraw() nonReentrant                                  // pull payment
  events: DealOffered, DealAccepted, DealApproved, DealCompleted, DealCancelled, DealExpired, Withdrawn
  ```

- **Invariant and fuzz tests:**
  1. `address(this).balance == Σ open deal (price+fee) + Σ pendingWithdrawals`.
  2. After `complete`: `nft.ownerOf == registry.ownerOf == buyer`.
  3. There is never more than one active deal per property.
  4. A frozen property blocks `offer`, `accept` and `complete`.
  5. A reentrancy attempt through a malicious `receive` in `withdraw` fails.
- **Done when:** every state transition and revert is tested, plus the invariants. Add a Foundry invariant suite in `contracts/foundry/` if time permits (optional).

### P3-02 Deploy and roles

- **Work:** deploy EscrowManager(registry, nft, treasury). Grant `CONVEYANCER_ROLE` on Registry and on TitleNFT to the escrow, and `OFFICER_ROLE` on the escrow to the relayer. Update the manifest and the ABIs.

### P3-03 Backend: listings

- **Files:** migration `0004_listings_transfers`, `properties.py` router, `property_service.py`
- **Work:**
  - Add columns to `properties`: `is_listed BOOL`, `listing_price_wei NUMERIC(78)`, `listing_price_inr NUMERIC`, `listed_at`.
  - `POST /properties/{id}/listing` `{price_wei, price_inr}` and `DELETE /properties/{id}/listing`: owner only, and the property must be `TOKENIZED`.
  - `GET /properties?listed=true` for the marketplace.
- **Done when:** the pytest owner-listing and non-owner-403 tests pass.

### P3-04 Backend: transfers domain

- **Files:** new `backend/transfers/{models,schemas,repository,service,router}.py`, mounted at `/api/v1/transfers`
- **Table `transfers`:**
  - `id UUID`, `deal_id BIGINT UNIQUE`, `property_id FK`
  - `buyer_user_id`, `seller_user_id`, `buyer_wallet`, `seller_wallet`
  - `price_wei`, `fee_wei`, `state`, `deadline`
  - `offer_tx`, `accept_tx`, `approve_tx`, `complete_tx`, `cancel_tx`
  - `officer_user_id`, `officer_signature`, `cancel_reason`, timestamps
- **Endpoints:**

| Method | Path | Who | Behaviour |
| :--- | :--- | :--- | :--- |
| `POST` | `/transfers` `{property_id, tx_hash}` | buyer | Fetches the receipt, decodes `DealOffered`, checks the buyer wallet equals the caller's verified wallet, and inserts the row. Idempotent on `deal_id`. |
| `GET` | `/transfers?role=buyer\|seller\|officer&state=` | authenticated | Lists the caller's transfers. Officers and admins see all. |
| `GET` | `/transfers/{id}` | parties, officer, admin, auditor | Detail plus the on-chain deal struct. |
| `POST` | `/transfers/{id}/accept` `{tx_hash}` | seller | Verifies the `DealAccepted` receipt. |
| `POST` | `/transfers/{id}/approve` `{signature, notes}` | officer, registrar, admin | Verifies the EIP-191 signature, then the relayer calls `approve(dealId)`. |
| `POST` | `/transfers/{id}/complete` | any party | The relayer calls `complete`, or the client sends it and posts `{tx_hash}`. |
| `POST` | `/transfers/{id}/cancel` `{tx_hash? , reason}` | parties (user tx) or officer (relayer tx) | |

  - On `COMPLETED`, update `properties.owner_wallet` and `owner_user_id` (look up the user by wallet; it may be null if the buyer has no account), and clear the listing.
  - The P4 indexer will also do this. Both writes must be idempotent.
  - `POST /properties/{id}/transfer` (called by the existing frontend) becomes an admin-only "resync owner from chain" route.
- **Done when:** pytest runs the full deal lifecycle against the Mock escrow, covering forged-receipt rejection (wrong buyer) and the idempotent re-post.

### P3-05 Frontend: marketplace and transfers

- **Files:**
  - `services/blockchain/transferService.ts` (rewrite)
  - new `services/blockchain/escrowContract.ts`
  - `pages/marketplace/MarketplacePage.tsx`
  - `pages/transfers/*`
  - `components/transfer/*`
  - `components/government/GovernmentApprovalPanel.tsx`
  - `types/index.ts`
- **Work:**
  - `escrowContract.ts` provides ethers wrappers: `offer(pid, priceWei)` (computes the fee from `feeBps()`), `accept`, `cancel`, `complete` and `withdraw`. Each waits for one confirmation and returns `txHash`.
  - Keep `transferService` method names:
    - `initiatePurchaseRequest` = `escrow.offer` + `POST /transfers`
    - `approveTransferByGovernment` = sign + `POST /approve`
    - `finalizeTransferAndReleaseEscrow` = `POST /complete`
    - `cancelTransfer`
  - Add `acceptOffer` (seller) and `withdrawProceeds`.
  - Replace the `TransferStatus`/`EscrowState` pair with one `TransferState` that mirrors the contract. Update `EscrowStatusCard` to a 4-step tracker: Offered → Accepted → Approved → Completed.
  - Marketplace lists `GET /properties?listed=true`. Owners get a "List for sale" dialog on the property page.
  - Add a `/government/transfers` queue (the route already exists) for `ACCEPTED` deals.
  - Show the "Withdraw proceeds" balance on the dashboard when `pendingWithdrawals(me) > 0`.
  - Delete the `cadastra_transfers` code and the transfer seeds in `mockData.ts`.
- **Done when:** a manual run on Hardhat with three MetaMask accounts (owner, buyer, officer) completes the purchase. MetaMask shows the NFT moved, and the seller withdraws.

**Phase 3 definition of done:** escrow tests including invariants are green, the transfer pytest is green, and a 3-account manual purchase works.

---

## Phase 4: Indexer, audit trail and the remaining mocked pages

**Goal:** the chain is the source of truth for ownership and history, and no page reads mock data.

### P4-01 Chain event indexer

- **Files:**
  - new `backend/audit/models.py` (`chain_sync`, `chain_events`)
  - new `backend/audit/indexer.py`
  - new `backend/audit/handlers.py`
  - new entrypoint `backend/indexer_main.py`
  - migration `0005_chain_events_audit`
- **Work:**
  - `chain_events`: `id`, `chain_id`, `contract`, `event_name`, `block_number`, `block_time`, `tx_hash`, `log_index`, `property_id UUID NULL`, `actor`, `args JSONB`. Constraint `UNIQUE(chain_id, tx_hash, log_index)`.
  - The loop runs every `INDEXER_POLL_SECONDS` (default 3):
    1. `head = block_number - CONFIRMATIONS` (0 on 31337, 5 on 80002).
    2. For each contract in the manifest, call `get_logs(from=last+1, to=min(head, last+2000))` and decode with the ABI.
    3. Upsert the events, run the handlers, and advance `chain_sync.last_block` in the same DB transaction.
  - On start, rewind `REORG_DEPTH` (default 10) blocks and re-process. Upserts make this safe.
  - Handlers:
    - `OwnershipUpdated` → `properties.owner_wallet`
    - `PropertyStatusChanged` → `registration_status`
    - `DocumentAnchored` / `Revoked` → `property_documents`
    - `Deal*` → `transfers.state`
    - `Transfer` (ERC-721 mint) → `token_id`
  - Map `bytes32 pid` to a property by `blockchain_property_id`.
  - Run it as a separate process: `uv run python indexer_main.py`.
- **Done when:** after running the Phase 3 manual flow, `chain_events` contains every event once. Killing the indexer mid-way and restarting it causes no duplicates.

### P4-02 Application audit events and the audit API

- **Files:** `backend/audit/{service,router}.py`, the services that call it
- **Work:**
  - Table `audit_events`: `id`, `occurred_at`, `actor_user_id`, `actor_wallet`, `role`, `action`, `property_id`, `entity_type`, `entity_id`, `details JSONB`, `ip`.
  - Call `audit.record(...)` for login, wallet bind, role change, property registration, document upload or forensic result, approvals, rejections, listing, and the transfer actions.
  - `GET /api/v1/audit/events?property_id&actor&type&source=chain|app|all&from&to&page`. The roles are auditor, officer, registrar and admin. Owners can see only their own properties.
  - `GET /api/v1/audit/events/export.csv`.
  - `GET /api/v1/chain/tx/{hash}`: receipt, gas, status, and logs decoded against the manifest ABIs.
- **Done when:** pytest covers role filters, and the export returns CSV.

### P4-03 Fraud overview API

- **Files:** new `backend/fraud/{service,router}.py`
- **Work:** `GET /api/v1/fraud/overview` (institutional roles) returns:
  - duplicate `(survey_number, district, state)` groups;
  - `content_keccak256_hash` values shared across different properties (the same deed text reused);
  - `FRAUD_DETECTED` documents, with their top penalties;
  - "rapid flips": more than one completed transfer for a property within 90 days;
  - wallets owning more than N properties registered within 7 days.

  `GET /api/v1/fraud/properties/{id}` returns the same checks for one property. This replaces `getFraudReport`.

### P4-04 Frontend: remove the remaining mocks

- **Files:**
  - `services/blockchain/auditService.ts`
  - `pages/audit/AuditTrailPage.tsx`
  - `pages/transactions/TransactionDetailsPage.tsx`
  - `pages/admin/FraudDetectionPage.tsx`
  - `pages/dashboard/DashboardPage.tsx`
  - `components/property/PropertyTimeline.tsx`
- **Work:**
  - The audit page uses server-side filters and pagination, with a CSV export button.
  - The timeline uses `GET /audit/events?property_id=`.
  - The transaction page uses `/chain/tx/{hash}`, with `provider.getTransactionReceipt` as a fallback.
  - The fraud page reads `/fraud/overview`.
  - Dashboard stats come from a new `GET /api/v1/stats` (counts by status, open deals, fraud flags).
  - Remove every `recordEvent` call that writes to localStorage, because the backend records them now.
  - Delete `mockData.ts`. `npm run build` will catch any leftover imports.

### P4-05 QR verification and the public verify page

- **Files:**
  - `pages/verification/QRVerificationPage.tsx`
  - new `pages/public/PublicVerifyPage.tsx`
  - `App.tsx`
  - backend: new public `GET /api/v1/public/properties/{id}`
- **Work:**
  - Install `qrcode` and `html5-qrcode`.
  - Generate a QR for `${origin}/verify/${uuid}` on the property page, with downloadable PNG and SVG.
  - Scan with the camera through `html5-qrcode`, or accept an image upload.
  - Public route `/verify/:id`, with no auth. It shows:
    - registry status read **directly from the chain** with a read-only provider, compared against the API;
    - the owner wallet, masked;
    - the NFT token and its lock;
    - the anchored documents (type, content hash, CID);
    - an inline tamper-check upload.
  - The public API returns only non-sensitive fields: no owner name or user IDs. Add rate limiting (`slowapi`).
- **Done when:** a phone camera scan of the QR on the laptop screen opens the verify page, and it shows the on-chain status.

**Phase 4 definition of done:** `grep -r "localStorage" frontend/src/services` returns only the auth token, nothing in the codebase imports `mockData`, and the indexer restart test passes.

---

## Phase 5: Admin, quality and documentation

### P5-01 Admin user management

- **Files:** new `frontend/src/pages/admin/UsersPage.tsx`, `services/userService.ts`, `App.tsx`, `Sidebar.tsx`, `utils/permissions.ts`
- **Work:**
  - Table from `GET /api/v1/users` with search and role filter.
  - A role select calls `PATCH /users/{id}/role` with a confirm dialog.
  - When the new role is officer or registrar, prompt the admin, in their own MetaMask, to grant `OFFICER_ROLE` on the three contracts. This is optional; D3 lets the relayer act for officers.
  - Backend: deny registrars from making themselves admin, and deny admins from demoting the last admin. Add tests for both.

### P5-02 End-to-end tests

- **Backend integration** (`tests/integration/test_lifecycle.py`, marker `chain`): starts against a running Hardhat node with deployed contracts, and runs the whole lifecycle register → docs → verify → anchor → mint → list → offer → accept → approve → complete → indexer sync. It asserts DB/chain agreement.
- **Frontend:** add Playwright to `frontend/`. Write one smoke test per role using the API and pre-seeded state. MetaMask steps run through a stubbed injected provider pointing at the Hardhat accounts, using an `ethers.Wallet`-backed EIP-1193 shim in `e2e/fixtures`.

### P5-03 CI

- **File:** `.github/workflows/ci.yml`
- **Jobs:**
  - `contracts`: `npm ci`, `npx hardhat test`, `npx hardhat coverage`
  - `backend`: Postgres service, `uv sync`, `alembic upgrade head`, `pytest -m "not chain"`
  - `frontend`: `npm ci`, `npm run lint`, `npm run build`
  - `integration` (on main only): Hardhat node, deploy, `pytest -m chain`

  Cache the HF CLIP model, or stub it with `FORENSICS_LIGHT=1`, which skips CLIP and Gemini in CI.

### P5-04 Documentation

Update `ARCHITECTURE.md` (diagram, schema tables, the implemented-vs-planned table), `SMART_CONTRACTS.md` (four contracts), `BACKEND_IMPLEMENTATION.md` (new modules and endpoints), `FRONTEND_IMPLEMENTATION.md`, `SETUP_AND_DEVELOPMENT.md` (Alembic, indexer process, manifest) and `USE_CASE_AND_WORKFLOWS.md` (purchase workflow).

---

## Phases 6–8: Differentiators (top three from ROADMAP Part B)

These start after Phase 3. Phase 6 can run in parallel from Phase 1.

### P6: Geospatial parcel integrity

| ID | Task |
| :- | :--- |
| P6-01 | Enable PostGIS (Supabase: `create extension postgis`). Migration adds `boundary geometry(Polygon,4326)`, `ulpin VARCHAR(14)` and `ulpin_history JSONB` to `properties`, plus a GiST index. |
| P6-02 | Wizard step 1: Leaflet + `leaflet-draw` map to draw the boundary, or import GeoJSON or KML. Validate the polygon client-side. Send GeoJSON. |
| P6-03 | Service: validate with `ST_IsValid`, compute `ST_Area(geography)`, and compare against the declared area (flag a difference over 10%). Overlap check: `ST_Intersects` and `ST_Area(ST_Intersection)/ST_Area(new) > OVERLAP_TOLERANCE` (default 2%). Above tolerance the registration is blocked with 409 and lists the conflicting parcels; below it, the registration is flagged. |
| P6-04 | Include `keccak256(canonical GeoJSON)` in the metadata hash and in the NFT metadata. |
| P6-05 | Fraud console overlap section, a public parcel map (`GET /public/parcels?bbox=`), and the boundary on the property page and the verify page. |

### P7: Liens and dispute caveats

| ID | Task |
| :- | :--- |
| P7-01 | Contract `LienRegistry.sol`: `registerLien(pid, lender, amountRef, cid)` (`LENDER_ROLE`), `releaseLien(lienId)` (that lender), `fileCaveat(pid, cid)` (any verified address, with an optional stake), `resolveCaveat(id, upheld)` (`OFFICER_ROLE`). It holds `OFFICER_ROLE` on Registry, sets `Frozen` while any lien or caveat is active, and sets `Verified` back when it is cleared. Tests include the escrow being blocked while frozen. |
| P7-02 | Backend: `lender` role in `roles.py`, `liens` and `caveats` tables (indexed from events), `/api/v1/liens` and `/api/v1/caveats` routers, and an encumbrance summary in `PropertyResponse`. |
| P7-03 | Frontend: lender workspace (register and release liens), "File a caveat" on the property page, officer caveat queue, and an "Encumbrance: Clear / 1 active lien / Disputed" badge on the property, marketplace and verify pages. |

### P8: EAS attestations

| ID | Task |
| :- | :--- |
| P8-01 | Register schemas on Amoy (EAS SchemaRegistry) through a script, and store the UIDs in the manifest. Schemas: `PropertyVerified(bytes32 pid, bytes32 metadataHash, string notes)`, `DocumentForensics(bytes32 pid, bytes32 fileHash, bytes32 contentHash, uint8 riskScore, string reportCid)`, `TransferApproved(bytes32 pid, uint256 dealId)`, `LienReleased(bytes32 pid, uint256 lienId)`. For local development, deploy the EAS contracts from `@ethereum-attestation-service/eas-contracts` onto Hardhat. |
| P8-02 | Backend `chain/attestations.py`: the relayer attests on each officer action, storing `attestation_uid` next to the matching tx hash. Pin the full forensic report JSON to IPFS and reference it by CID. |
| P8-03 | Frontend: "View attestation ↗" links to `polygon-amoy.easscan.org/attestation/view/<uid>` on the property, document and transfer pages, and on the public verify page. |
| P8-04 | Optional: an EAS resolver (or a mint check) that requires a valid `PropertyVerified` attestation before minting. |

---

## Dependency graph and milestones

```mermaid
flowchart LR
    P0[Phase 0 Foundations] --> P1[Phase 1 Documents]
    P1 --> P2[Phase 2 Anchor + NFT]
    P2 --> P3[Phase 3 Escrow]
    P3 --> P4[Phase 4 Indexer + mocks gone]
    P4 --> P5[Phase 5 Admin, tests, CI]
    P1 -.parallel.-> P6[P6 Geospatial]
    P3 --> P7[P7 Liens]
    P4 --> P8[P8 EAS]
```

| Milestone | After | What you can demo | Est. (1 dev) |
| :--- | :--- | :--- | :- |
| **M1: Secure base** | P0 | Same app, migrations, auth hole closed | wk 1 |
| **M2: Real forensics** | P1 | Upload a forged deed and watch it get rejected, layer by layer | wk 2 |
| **M3: Title NFT** | P2 | Officer verifies, owner mints a non-transferable title NFT that shows in MetaMask | wk 3 |
| **M4: Atomic sale** | P3 | Buyer pays into escrow, officer approves, title and money swap in one transaction | wk 4–5 |
| **M5: No more mocks** | P4–P5 | Audit trail, explorer, fraud console and QR, all real; CI green | wk 6 |
| **M6: Differentiators** | P6–P8 | Overlap detection, liens freezing sales, EAS-verifiable verdicts | wk 7–9 |

With two developers, give one the contracts (P2-01 to P2-04, P3-01/02, P7-01) and the other backend and frontend. The deploy manifest (P0-06) and exported ABIs are the contract between them. Agree on the event and function signatures above before starting.

---

## Risks and mitigations

| Risk | Mitigation |
| :--- | :--- |
| A Registry v2 redeploy loses the existing on-chain records | Local and Amoy are test data. Re-register through the backend, or add `scripts/migrate-registry.ts` that replays the `properties` table. Keep the old `registerProperty` ABI so the backend parser is unchanged. |
| Relayer nonce collisions under concurrent requests | Single `TxSender` with a lock (P0-07). If throughput matters later, move relayer calls into a job queue. |
| CLIP or OCR blocks the API or is slow in CI | `to_thread` plus startup warm-up (P1-02), and a `FORENSICS_LIGHT` flag for CI. |
| DB and chain disagree after partial failures | The chain is the source of truth. The indexer handlers reconcile, and every handler is idempotent. The existing `RECONCILIATION_REQUIRED` status flags anything the handlers cannot fix. |
| Escrow funds get stuck | Pull payments, `expire()` after the TTL, officer `cancel`, `Pausable` (pausing still allows `withdraw`), and invariant tests. |
| Amoy RPC rate limits on `eth_getLogs` | 2,000-block batches, backoff, and a configurable RPC URL (Alchemy or QuickNode free tier). |
| Legal over-claim | Keep `legalDisclaimer` visible on the marketplace, the tokenization hub and the verify page. In the UI, the NFT is a "verifiable title record", not the title itself. |

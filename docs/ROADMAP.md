# Roadmap: Completing TokenEstate and Making It Distinctive

Status as of 2026-12-02 (written before implementation). Everything in the plan has since been built: see the status note in [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md).

This document has two parts:

- **Part A** is the build plan for every feature that is still pending or mocked, in dependency order.
- **Part B** is research on what would make TokenEstate stand out from the usual "property NFT" project.

---

# Part A — Completing the Pending Features

## A.0 Guiding decisions

These decisions shape everything below. They are recommendations; change them before Phase 1 starts if you disagree.

| # | Decision | Recommendation | Why |
| :- | :--- | :--- | :--- |
| D1 | Can the title NFT move freely? | **No.** It is a *restricted* ERC-721. Only `EscrowManager` (holding `CONVEYANCER_ROLE`) can transfer it. | A land title cannot change hands without registrar sanction. If the NFT could be sent wallet-to-wallet, the chain would disagree with the registry. |
| D2 | Do we need a separate `AuditLogger` contract? | **No.** Use the events emitted by Registry, DocumentRegistry, NFT and Escrow as the audit log, indexed by the backend. Drop `auditLogger` from `constants/index.ts`. | A logger contract duplicates the events and doubles gas. Events are already immutable and cheap. |
| D3 | Who sends institutional transactions? | **Backend relayer** (the existing `REGISTRAR_PRIVATE_KEY` pattern) sends mint, document anchoring and officer approval. The officer's EIP-191 signature is stored in the DB as proof. **Buyer deposits always come from the buyer's own MetaMask.** | This keeps the current adjudication flow. Officers need no gas, and money only ever moves from a wallet its owner controls. |
| D4 | ID scheme across modules | **`properties.id` (UUID)** is the API key everywhere. `blockchain_property_id` (bytes32) is the on-chain key. The `property_id: int` form field in `verify-and-hash` changes to a UUID string. | Removes the int/UUID/`PROP-…` mismatch between `documentVerification` and `propertyRegistration`. |
| D5 | Schema migrations | **Introduce Alembic** before adding any tables. Replace the ad-hoc `ALTER TABLE` statements in `main.py` lifespan with a baseline migration. | We are about to add 4–5 tables. Hand-written ALTERs will not scale. |
| D6 | Can owners run forensics on their own deeds? | **Yes, but scoped.** An owner may submit documents for *their own* property, and the result is stored as `PENDING_REVIEW`. Only officers, registrars and admins can mark a document `VERIFIED` and anchor it on-chain. | The current rule (owner gets 403) blocks the registration wizard from ever using the real pipeline. |

## A.1 Target architecture after completion

```mermaid
flowchart LR
    subgraph Chain
        REG[PropertyRegistry v2]
        DOC[DocumentRegistry]
        NFT[PropertyTitleNFT ERC-721 restricted]
        ESC[EscrowManager]
    end
    ESC -- transfers --> NFT
    ESC -- updateOwner --> REG
    NFT -- requires VERIFIED + docs --> REG & DOC

    subgraph Backend
        API[FastAPI routers]
        IDX[Chain event indexer]
        DB[(PostgreSQL)]
    end
    API -- relayer txs --> REG & DOC & NFT & ESC
    IDX -- eth_getLogs --> REG & DOC & NFT & ESC
    IDX --> DB
    API --> DB

    FE[React frontend] -- REST --> API
    FE -- buyer deposit / MetaMask --> ESC
```

## Phase 0 — Hardening and foundations (do first, about 2–3 days)

The other phases depend on this.

**Security fixes**

| Fix | File | Change |
| :--- | :--- | :--- |
| Unauthenticated `/verify-and-hash` | `backend/documentVerification/routers/verification_router.py` | Replace the manual header parsing with the same `get_current_user` and role dependencies `properties.py` uses. A missing token must return 401. |
| Broken Supabase client | `backend/authentication/services/supabase_client.py` | Use `os.getenv("SUPABASE_URL")` / `os.getenv("SUPABASE_KEY")`, or delete the file since nothing imports it. The literal project URL and publishable key are committed in git: rotate the key if the project is still live. |
| JWT secret fallback | `backend/authentication/services/jwt_handler.py` | Fail at startup if `JWT_SECRET` is unset and `ENV != "dev"`. |
| CORS `*` | `backend/main.py` | Read `CORS_ORIGINS` from env (default `http://localhost:5173`). |
| Mock chain default | `backend/propertyRegistration/core/config.py` | Keep `mock` for dev, but log a loud warning at startup and refuse to run `mock` when `ENV=prod`. |
| Demo user seeding | `backend/main.py` | Gate `seed_demo_users_if_needed` behind `SEED_DEMO_USERS=true`. |

**Foundations**

1. **Alembic** (D5): `alembic init`, write a baseline migration for `users`, `wallet_nonces` and `properties`, and remove the lifespan `ALTER`s.
2. **One deployment manifest:** `contracts/scripts/deploy.ts` deploys all contracts, wires their roles, and writes `contracts/deployments/<chainId>.json` with addresses, ABIs and deploy block. Both backend (`config.py`) and frontend (`constants/index.ts`) read addresses from it, or from env vars generated from it. This removes the hard-coded placeholder addresses.
3. **Generalise the blockchain adapter:** split `BlockchainService` into one Protocol per contract (`RegistryClient`, `DocumentRegistryClient`, `TitleNFTClient`, `EscrowClient`). Each gets a Polygon and a Mock implementation, so all tests stay offline.
4. **Shared tx helper:** pull the nonce, gas and EIP-1559 handling and the receipt wait out of `polygon_service.py` into one `TxSender`. All relayer calls go through it, with a DB-backed nonce lock so concurrent requests don't collide.

## Phase 1 — Document persistence and live forensics (about 3–4 days)

**Backend**

- New table `property_documents`:
  `id UUID PK, property_id FK→properties.id, doc_type (DEED|TAX_RECEIPT|SURVEY|ENCUMBRANCE|7_12_EXTRACT|MUTATION), file_name, keccak256_hash, content_keccak256_hash, sha256_hash, ipfs_cid, risk_score, fraud_report JSONB, status (PENDING_REVIEW|VERIFIED|REJECTED|FRAUD_DETECTED), uploaded_by_user_id, reviewed_by_user_id, review_notes, anchored_tx_hash, created_at, updated_at`.
  Add a unique constraint on `(property_id, keccak256_hash)`.
- Add a `documents` relationship on `Property`, and include documents in `PropertyResponse`.
- `POST /api/v1/properties/{id}/documents` (multipart). Runs the existing forensic pipeline, persists the row, and pins to IPFS only when `risk_score < 40`. Auto-fills `survey_number` and `owner_name` from the property record instead of trusting the client.
- `GET /api/v1/properties/{id}/documents`, and `POST /api/v1/properties/{id}/documents/{doc_id}/approve|reject` for officers.
- Keep `/documents/verify-and-hash` as a stateless "dry run" (D4: UUID, auth fixed). Change `/tamper-check` so it can look up the stored hash by `property_id` + `doc_id`.
- Run the CLIP/OCR pipeline in a worker (`asyncio.to_thread` at minimum, or an ARQ/RQ queue) so a 20-second analysis does not block the event loop. Return `202` and a status URL if it runs longer than a few seconds.

**Frontend**

- `FileUpload.tsx` and the step 3 of `PropertyRegisterPage.tsx`: replace `IPFSService.uploadToIPFS` with the real endpoint. Show the per-layer forensic result (metadata, ELA, CLIP/Gemini, OCR) as a scorecard.
- Because the property must exist before documents attach, reorder the wizard: create property → upload docs → review → sign. Or keep files client-side until registration succeeds, then upload.
- `DocumentsPage` and `DocumentDetailsPage` read from the API instead of the store.

## Phase 2 — DocumentRegistry, title NFT and tokenization (about 4–5 days)

**Contracts** (Solidity 0.8.24, OpenZeppelin 5.x)

1. **`PropertyRegistry` v2.** Contracts are immutable, so this is a redeploy. Changes:
   - `enum Status { None, Registered, Verified, Revoked, Frozen }`
   - `setStatus(bytes32 id, Status s)`, with `OFFICER_ROLE`, plus `event PropertyStatusChanged`
   - `updateOwner(bytes32 id, address newOwner)`, with `CONVEYANCER_ROLE` (granted to EscrowManager only), plus `event OwnershipUpdated(id, from, to)`
   - `revokeProperty`, a special case of `setStatus`
   - Optional `ownershipHistory` via events only. Don't store arrays.
2. **`DocumentRegistry.sol`**
   - `anchorDocument(bytes32 propertyId, bytes32 docHash, bytes32 contentHash, string cid, uint8 docType)`, with `OFFICER_ROLE`
   - `revokeDocument(...)`
   - `isDocumentAnchored(propertyId, docHash)`
   - `areAllDocumentsVerified(propertyId)`: true when the required doc types (bitmask, e.g. DEED and 7/12) are anchored and not revoked
   - Events: `DocumentAnchored` and `DocumentRevoked`
3. **`PropertyTitleNFT.sol`** (ERC-721 + ERC-721URIStorage + AccessControl)
   - `tokenId = uint256(blockchainPropertyId)`. This gives a 1:1 mapping with no extra storage.
   - `mint(bytes32 propertyId, string tokenURI)`, with `MINTER_ROLE`. It requires `registry.status == Verified`, `docs.areAllDocumentsVerified`, and no existing token, and mints to `registry.owner(propertyId)`.
   - Override `_update` so a transfer reverts unless `msg.sender` has `CONVEYANCER_ROLE` (D1). Mints and burns are allowed.
   - Implement **ERC-5192** (`locked(tokenId) → true`) so wallets and marketplaces show it as non-transferable.
   - `tokenURI` points to IPFS JSON metadata: property attributes, document CIDs, and the content hash. The backend builds and pins it.

**Backend**

- Add columns `token_id`, `token_contract`, `mint_tx_hash` and `tokenized_at` to `properties` (Alembic migration). Add the `TOKENIZED` status.
- `POST /api/v1/properties/{id}/tokenize`:
  1. The caller is the owner, with a verified wallet equal to `owner_wallet`.
  2. The property is `VERIFIED`, and all required docs are `VERIFIED` and anchored.
  3. Build metadata JSON and pin it.
  4. The relayer calls `mint`.
  5. Persist the result and return `{token_id, tx_hash, contract_address, block_number}`. This is already the shape `propertyService.tokenizeProperty` expects.
- Officer document approval (Phase 1) now also calls `DocumentRegistry.anchorDocument`, and stores `anchored_tx_hash`.

**Frontend**

- `TokenizationHubPage.tsx` works once the endpoint exists. Add a pre-flight checklist showing why minting is disabled (not verified, missing 7/12 extract, and so on).
- `nftService.ts` reads `tokenURI`, `ownerOf` and `locked` from chain instead of building metadata client-side.

## Phase 3 — Escrow and conveyance (about 5–6 days; the hardest phase)

**`EscrowManager.sol`** (ReentrancyGuard, AccessControl, Pausable)

```
enum State { None, Offered, Accepted, Approved, Completed, Cancelled, Refunded }

offer(bytes32 propertyId, uint256 price) payable   // buyer; msg.value == price + fee
accept(uint256 dealId)                              // current owner (seller)
approve(uint256 dealId)                             // OFFICER_ROLE (relayer, D3)
complete(uint256 dealId)                            // anyone, once Approved:
    NFT.transferFrom(seller → buyer)                //   via CONVEYANCER_ROLE
    registry.updateOwner(propertyId, buyer)
    pendingWithdrawals[seller] += price             //   pull payment
    pendingWithdrawals[treasury] += fee
cancel(uint256 dealId)                              // buyer or seller before Approved; officer any time before Completed
withdraw()                                          // pull-payment withdrawal
expire(uint256 dealId)                              // anyone, after deadline, refunds buyer
```

Invariants to test:

- Only one active deal per property.
- The seller is checked to still own the property at `accept` and at `complete`.
- No ETH or POL is stuck: the contract balance equals the sum of open deposits plus pending withdrawals.
- The NFT, the registry owner and the DB owner always agree after `complete`.
- If the property is `Frozen` (dispute or lien, see Part B), `offer`, `accept` and `complete` revert.

Start with native POL only. Add an ERC-20 stablecoin path later if needed.

**Backend**

- Table `transfers`: `id UUID, deal_id (on-chain uint), property_id FK, buyer_user_id, seller_user_id, buyer_wallet, seller_wallet, price_wei, fee_wei, state, offer_tx, accept_tx, approve_tx, complete_tx, cancel_tx, officer_user_id, officer_signature, notes, timestamps`.
- Router `/api/v1/transfers`:
  - `POST /` records a buyer's `offer` tx hash. The backend verifies the receipt and event before saving it.
  - `GET /`, `GET /{id}`
  - `POST /{id}/accept`, `/approve`, `/complete` and `/cancel`. Each one either verifies a user-sent tx or sends a relayer tx, per D3.
- `POST /api/v1/properties/{id}/transfer` becomes internal. Ownership is updated by the indexer when it sees `OwnershipUpdated`, not by a client call. Keep the route only as a "sync from chain" admin action.

**Frontend**

- Rewrite `transferService.ts` against the API and the EscrowManager ABI. Delete the `cadastra_transfers` localStorage code and `mockData` seeding.
- `MarketplacePage`: listings are `TOKENIZED` properties with an owner-set asking price. This needs `listing_price_wei` and `is_listed` columns on `properties`, and `POST /properties/{id}/listing`.
- `TransfersPage` and `TransferDetailsPage`: state machine UI driven by on-chain `State`.

## Phase 4 — Indexer, audit trail and the remaining mocked pages (about 4 days)

**Chain event indexer (backend)**

- Background task started in lifespan, or a separate `indexer.py` process. Better: run it separately so API restarts don't affect it.
- Table `chain_sync(contract, last_block)` and table `chain_events(id, chain_id, contract, event_name, block_number, tx_hash, log_index, property_id, args JSONB, block_time)`, unique on `(tx_hash, log_index)`.
- Poll `eth_getLogs` in batches of 2,000 blocks. Wait N confirmations (5 on Amoy, 0 on Hardhat). On restart, re-scan the last N blocks to handle reorgs.
- Handlers update `properties.owner_wallet`, `transfers.state` and `property_documents.anchored_tx_hash`, which makes the chain the source of truth.
- Application-level actions (login, role change, forensic rejection) go into an `audit_events` table written by the services. The audit API merges the two streams.
- Endpoints: `GET /api/v1/audit/events?property_id=&actor=&type=&from=&to=` and `GET /api/v1/chain/tx/{hash}` (receipt plus decoded logs through the ABIs).

**Frontend**

- `AuditTrailPage` and `auditService.ts` read from `/audit/events`. Delete `cadastra_audit_events`.
- `TransactionDetailsPage` reads `/chain/tx/{hash}`, falling back to `provider.getTransactionReceipt`. Remove the synthetic receipts.
- `FraudDetectionPage` calls a new `GET /api/v1/fraud/overview`, which returns:
  - duplicate `survey_number` + district matches (SQL),
  - documents whose `content_keccak256_hash` is reused across properties,
  - documents with `FRAUD_DETECTED`,
  - rapid-flip transfers,
  - and, after Part B #1, parcel boundary overlaps.

  Remove `FRAUD_CHECKS` and `propertyService.getFraudReport`.
- `QRVerificationPage`:
  - Generate: the `qrcode` npm package encodes `https://<app>/verify/<property_uuid>?doc=<content_hash>`.
  - Scan: `html5-qrcode`, or the native `BarcodeDetector` with a fallback.
  - The `/verify/:id` route is **public** and read-only. It shows registry status, owner (masked), NFT, and document hashes, and offers a tamper-check upload.

## Phase 5 — Admin UI, cleanup, tests and docs (about 3 days)

- **Admin user management page** (`/admin/users`): table from `GET /api/v1/users`, plus a role change through `PATCH /users/{id}/role`. Give officer and registrar role changes a matching on-chain role grant. The admin signs this from MetaMask, because the backend should not hold `DEFAULT_ADMIN_ROLE`.
- Delete `mockData.ts` once nothing imports it, and remove `DEMO_WALLETS` from constants.
- **Tests**
  - Contracts: Hardhat tests for every function above, plus the invariants in Phase 3. Add a Foundry fuzz or invariant suite for EscrowManager if time permits.
  - Backend: pytest for each new router using the Mock clients. One integration test runs the full lifecycle against a Hardhat node: register → verify → upload doc → anchor → mint → offer → accept → approve → complete.
  - Frontend: Playwright smoke test of the same lifecycle with the demo accounts.
- **CI**: a GitHub Actions workflow running `npx hardhat test`, `pytest`, `npm run build` and `npm run lint`.
- Update ARCHITECTURE.md §3, SMART_CONTRACTS.md and BACKEND_IMPLEMENTATION.md as each phase lands.

## Effort summary

| Phase | Scope | Est. |
| :- | :--- | :- |
| 0 | Security fixes, Alembic, deploy manifest, adapter refactor | 2–3 d |
| 1 | Document persistence + live forensics in UI | 3–4 d |
| 2 | DocumentRegistry, Registry v2, Title NFT, `/tokenize` | 4–5 d |
| 3 | EscrowManager, transfers API, marketplace listings | 5–6 d |
| 4 | Indexer, audit API, tx explorer, fraud console, QR | 4 d |
| 5 | Admin UI, mock removal, tests, CI, docs | 3 d |
| | **Total (one developer)** | **about 21–25 days** |

Phases 1 and 2's contract work can run in parallel across two people: contracts with one, backend and frontend with the other. The Phase 0 deploy manifest is the handoff point between them.

---

# Part B — Research: Making TokenEstate Distinctive

Most student and hackathon land-registry dApps stop at "hash a deed and mint an NFT." TokenEstate already goes further, with AI forensics, dual content and binary hashing, and officer adjudication. The ideas below build on those strengths and on how land records actually work in India. They are ranked by **uniqueness × feasibility**.

## Context worth knowing

- **ULPIN / Bhu-Aadhaar.** India's Department of Land Resources is assigning a 14-character alphanumeric ID to every land parcel. The ID is derived from the parcel's geo-coordinates and is generated after drone or satellite maps are matched with cadastral maps. Reports put it at 36+ crore parcels across 29 States/UTs by late 2025, with completion targeted for the DILRMP sunset in March 2026. The ID **can change when a mutation changes the parcel's geometry**, so it must be modelled as an attribute with history, not as the primary key.
- **Legal status.** Under the Registration Act 1908, the registered sale deed and the state record of rights are the legal title. TokenEstate should be positioned as a **tamper-evident, verifiable mirror** of the official record, not the title itself. The existing `legalDisclaimer` already says this. Keep it prominent.
- **Anon Aadhaar** (Privacy & Scaling Explorations, Ethereum Foundation). A zero-knowledge proof that someone holds a valid, government-signed Aadhaar. The holder can reveal selected fields only (for example age over 18 or state), and a Solidity verifier checks the proof on-chain.
- **ERC-3643 (T-REX).** The standard for permissioned real-world-asset tokens: transfers succeed only between wallets whose on-chain identity holds the required claims (KYC and so on) from trusted issuers.
- **Ethereum Attestation Service (EAS).** An open protocol for signed, schema-typed attestations on EVM chains. It is live on Polygon and Polygon Amoy, with an explorer at easscan.org.

## Ranked ideas

### 1. Geospatial parcel integrity: boundary-overlap fraud detection ⭐ (signature feature)

Store each parcel's boundary polygon (GeoJSON) and use **PostGIS** in Supabase Postgres to reject or flag any new registration whose polygon overlaps an existing one beyond a tolerance. Anchor `keccak256(canonical GeoJSON)` in the metadata hash. Add a ULPIN field with a mutation history.

- **Why it's unique:** duplicate and overlapping sale of the same land is the most common real-world land fraud in India. Survey-number dedup misses it, because different survey numbers can still overlap. Very few blockchain registries do spatial checks.
- **Build:**
  - A map draw tool in the wizard (Leaflet + `leaflet-draw`, OSM tiles).
  - A PostGIS `geometry(Polygon, 4326)` column with a GiST index, queried with `ST_Intersects` + `ST_Area(ST_Intersection)`.
  - Feed the result into the fraud console.
  - A public parcel map on the landing page.
- **Effort:** about 4–5 days.

### 2. On-chain encumbrance and lien registry, plus dispute caveats ⭐

Banks (a new `lender` role) register a **lien** against a property. Any citizen or advocate can file a **caveat** or dispute with a reason and evidence CID. While either is active, `PropertyRegistry.status = Frozen`, and EscrowManager refuses to `offer` or `complete`. An officer resolves it, or the lender releases the lien when the loan closes.

- **Why it's unique:** India's Encumbrance Certificate is slow to obtain and often incomplete. A live, verifiable "is this land free to sell?" check is the question every buyer and bank actually asks. It also gives the escrow a real reason to exist beyond moving money.
- **Build:** a `LienRegistry` contract (or functions on Registry v2), a `lender` role, and an "Encumbrance status" panel on the property and public verify pages.
- **Effort:** about 3–4 days.

### 3. Portable verification via EAS attestations ⭐

Publish officer verdicts, forensic reports (risk score plus report hash) and lien releases as **EAS attestations** on Amoy, instead of only DB rows and custom events.

- **Why it's unique:** a bank, court or another app can verify "Officer X attested deed Y as authentic on date Z" with the standard EAS SDK and explorer, without trusting TokenEstate's API. It turns the platform from a silo into a trust layer.
- **Build:** register 3–4 schemas, have the backend relayer attest, link each record to easscan.org, and optionally use an EAS resolver contract to gate NFT minting on the presence of the attestation.
- **Effort:** about 2–3 days. Pairs well with D2 (no AuditLogger).

### 4. Privacy-preserving buyer and seller KYC with Anon Aadhaar

Gate `EscrowManager.offer` and `accept` on a valid Anon Aadhaar proof: Indian resident, 18 or older, and optionally state. Store only a nullifier per wallet, never the Aadhaar number. This is a lightweight take on ERC-3643's identity-gated transfers, without the full T-REX stack.

- **Why it's unique:** it solves the KYC versus privacy tension that blocks real-estate tokenization. The protocol has an Ethereum Foundation pedigree, which is a strong talking point in a project review or demo.
- **Caveat:** check the current audit status and the gas cost of the Groth16 verifier on Amoy before committing. Keep a mock-proof mode for the demo.
- **Effort:** about 3–4 days.

### 5. Explainable AI forensics and cross-document consistency

- **ELA heatmap overlay:** return the per-block error map as a PNG and overlay it on the page render, so officers *see* the spliced region.
- **Cross-document checks:** deed vs 7/12 extract vs tax receipt. Extract owner name, survey number and area from each (Gemini structured output or OCR plus regex) and flag mismatches.
- **Auto-fill the wizard** from an uploaded deed.
- **Circle-rate sanity check:** compare the declared value against the state ready-reckoner rate to flag under-valuation (stamp duty evasion) and show the estimated stamp duty.
- **Why:** it strengthens the feature TokenEstate already does best. Explainability also matters when the AI's verdict blocks a citizen.
- **Effort:** 2–4 days, depending on which subset you pick.

### 6. Verifiable paper: QR-stamped deed certificate

Generate a printable PDF certificate for each verified property containing a QR code (from Phase 4). Embed the content hash in the PDF's XMP metadata. Optionally sign the PDF with a C2PA content credential. Anyone can scan the QR, or drag the PDF onto the public page, and get "authentic / modified / revoked" in seconds.

- **Why:** it bridges the paper world, where Indian property transactions still happen, to the chain. Most dApps ignore paper entirely.
- **Effort:** about 2 days on top of Phase 4.

### 7. Lifecycle events beyond sale: inheritance, partition and merger

- **Succession:** heirs plus an officer multi-approve, and the NFT is reissued.
- **Partition:** burn the parent NFT and mint child NFTs whose polygons union to the parent. This uses idea #1 and records lineage on-chain.
- **Merger:** the reverse of partition.
- **Why:** these are the mutations that change ULPIN, and a real registry has to model them. It's rare in projects of this kind.
- **Effort:** about 4–5 days. Depends on #1.

### 8. Gasless citizen UX

Citizens should not need POL to interact. Options are EIP-712 meta-transactions through the existing relayer, or ERC-4337 smart accounts with a paymaster (for example Pimlico or Alchemy on Amoy). The buyer's deposit stays a normal transaction, because it moves value.

- **Effort:** 2–3 days.

### Lower priority / stretch

- **Fractional ownership** (ERC-1155 or ERC-3643): popular, but legally risky in India outside SEBI's REIT and SM-REIT framework. Present it only as a research prototype with that caveat.
- **Rental rights NFT (ERC-4907):** time-bound "user" rights for leases. Easy, but low impact.
- **Account-bound NFT for the property** (ERC-6551): lets the property NFT hold its own documents and attestations. Interesting, but overlaps with #3.
- **AI property Q&A assistant:** "Is this land safe to buy?", answered from indexed events, liens and forensic reports. A good demo after #2 and #3 exist.

## Recommended combination

If you can only pick three, build **#1 (geospatial overlap), #2 (liens and caveats) and #3 (EAS attestations)** after Part A's Phase 3. Together they give TokenEstate a clear story:

> *"Before you buy land, TokenEstate tells you: is the document genuine (AI forensics), is the parcel unique (geospatial), is it free to sell (liens and caveats), and who vouched for each fact (portable attestations). Then it settles the sale atomically through escrow."*

That is a coherent product rather than a collection of features. Each part addresses a fraud vector that the "hash + NFT" pattern does not.

### Suggested sequencing with Part A

```
Phase 0 → Phase 1 → Phase 2 ──┬→ Phase 3 (escrow) → B#2 liens (needs Frozen) → Phase 4 (indexer) → B#3 EAS → Phase 5
                               └→ B#1 geospatial (independent, can run in parallel from Phase 1)
```

---

## Sources

- ULPIN / Bhu-Aadhaar: [DoLR ULPIN page](https://dolr.gov.in/ulpin/), [DoLR concept note (PDF)](https://dolr.gov.in:443/sites/default/files/ULPIN%20or%20Bhu%20Aadhar%20Concept%20Note.pdf), [ThePrint: push for completion by 2026](https://theprint.in/india/governance/3-years-on-30-of-rural-land-parcels-have-bhu-aadhaar-centre-pushes-for-completion-by-2026/2325001), [Wikipedia: ULPIN](https://www.Wikipedia.org/wiki/Unique_Land_Parcel_Identification_Number_(ULPIN))
- Anon Aadhaar: [GitHub (PSE)](https://github.com/privacy-scaling-explorations/anon-aadhaar), [Documentation blog](https://documentation.anon-aadhaar.pse.dev/blog)
- ERC-3643: [EIP-3643](https://eips.ethereum.org/EIPS/eip-3643), [erc3643.org](https://www.erc3643.org/), [QuickNode guide](https://www.quicknode.com/guides/real-world-assets/erc-3643)
- EAS: [EASScan Polygon Amoy](https://polygon-amoy.easscan.org/), [eas-contracts](https://github.com/smartcontracts/eas-contracts)

# Use Case, Personas & End-to-End Workflows

## 1. Problem Statement & Use Case

Traditional real estate and land registry systems suffer from four structural vulnerabilities:

1. **Document Forgery & "Garbage In, Garbage Out" (GIGO):** Simply hashing an uploaded PDF and storing it on IPFS or a blockchain does not prove the deed is genuine—an attacker can edit a price, survey number, or owner name in Photoshop/Canva, export a PDF, and anchor a forged document on-chain.
2. **Container vs. Content Ambiguity:** Re-saving or re-scanning a legitimate PDF alters its binary bytes (changing a raw SHA-256/Keccak-256 file hash), even when the underlying legal clauses are completely intact.
3. **Opaque, Fragmented Verification:** Buyers, banks, and surveyors lack a fast, cryptographic, zero-trust way to verify whether a paper/PDF deed matches the official government-approved record.
4. **Weak Identity Binding & Unauthorized Changes:** Land registration and officer adjudication require strong non-repudiation linking a user's institutional/citizen account to a cryptographically verified Web3 wallet.

**TokenEstate** addresses these challenges by combining:
* **Cryptographic Wallet Identity (SIWE-style EIP-191):** Every user must prove ownership of a unique MetaMask wallet before registering or adjudicating properties.
* **4-Layer AI & Forensic Gatekeeping:** Automated inspection catches software tampering, pixel splicing (ELA), non-document uploads (CLIP/Gemini), and mismatched survey numbers or owner names (RapidOCR) *before* anchoring to IPFS.
* **Dual Cryptographic Fingerprinting:** Computes both a **Raw Binary Keccak-256** hash (strict byte immutability) and a **Canonical Content Keccak-256** hash (normalized OCR/digital text fingerprint).
* **On-Chain Registry + Officer Adjudication:** Property metadata hashes are anchored in `PropertyRegistry.sol` on Polygon/Hardhat, and Cadastral Officers/Registrars must sign off (`VERIFIED` or `REJECTED`) after on-chain confirmation.

---

## 2. User Roles & RBAC Matrix

TokenEstate defines **8 system roles** in `backend/authentication/models/roles.py`:

| Role Key | Title | Primary Responsibilities |
| :--- | :--- | :--- |
| `admin` | System Administrator | Full access across all modules, user role management, fraud console, and emergency overrides. |
| `registrar` | Government Registrar | Approves/rejects property registrations, manages user roles, runs document verification and audits. |
| `officer` | Cadastral Officer | Reviews submitted properties, verifies metadata against on-chain state, approves/rejects registrations, runs document verification. |
| `owner` | Property Owner | Registers land parcels, attaches deeds, views personal properties/transfers, accesses tokenization hub UI. |
| `buyer` | Property Buyer / Investor | Browses marketplace listings, initiates escrow purchase requests, checks deed authenticity. |
| `verifier` | Document Verifier | Runs forensic deed verification, cryptographic hash checks, and tamper checks. |
| `auditor` | Third-Party Auditor | Read-only oversight of audit trails, consensus events, and compliance verification. |
| `lender` | Bank / Lender | Records and releases liens (mortgages) on parcels it finances. |

Only `owner` and `buyer` can self-register. Every other role is granted by an admin (or a registrar, for non-admin roles) on `/admin/users`. Role changes are audited.

### Frontend & Backend Permission Matrix

Enforced on the frontend by `frontend/src/utils/permissions.ts` (`RoleGuard`) and on the backend via `require_roles` / `require_property_roles` / endpoint role checks:

| Module / Action | `admin` | `officer` / `registrar` | `owner` | `buyer` | `auditor` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Register Property (`POST /api/v1/properties`) | Allowed | Denied (403) | Allowed | Denied (403) | Denied (403) |
| Tokenization Hub (`/tokenization`) | Allowed | Denied | Allowed | Denied | Denied |
| Marketplace (`/marketplace`) | Allowed | Denied | Denied | Allowed | Denied |
| Officer Adjudication (`approve` / `reject` / `verify`) | Allowed | Allowed | Denied (403) | Denied (403) | Denied (403) |
| Forensic Pinning (`POST /api/v1/documents/verify-and-hash`) | Allowed | Allowed | Denied (403)* | Denied (403)* | Allowed |
| Public Tamper Check (`POST /api/v1/documents/tamper-check`) | Allowed | Allowed | Allowed | Allowed | Allowed |
| Audit Trail (`/audit`) | Allowed | Allowed | Denied | Denied | Allowed |
| Institutional Portals (`/government`, `/admin`) | Allowed | Allowed | Denied | Denied | Denied |
| User Role Management (`/api/v1/users`) | Allowed | Allowed (`registrar`) | Denied (403) | Denied (403) | Denied (403) |
| Upload documents to own parcel | Allowed | Allowed | Allowed (owner of the parcel) | Denied | Denied |
| Approve/anchor documents, approve transfers | Allowed | Allowed | Denied | Denied | Denied |
| Escrow offer / accept / cancel / withdraw | Own wallet | — | Seller side | Buyer side | — |
| Fraud Intelligence (`/fraud/*`) | Allowed | Allowed | Denied | Denied | Allowed |
| File a caveat | Allowed | Allowed | Allowed | Allowed | Allowed |
| Record / release a lien | Allowed | Release only | Denied | Denied | Denied (`lender` role) |
| Public verification (`/verify/:id`) | Anyone, no login | | | | |

*\*Note: In `verification_router.py`, `/verify-and-hash` explicitly blocks authenticated `buyer` and `owner` JWTs with `403 Forbidden`, while allowing officers, registrars, admins, verifiers, and auditors.*

---

## 3. Core End-to-End Workflows

### Workflow 1: Account Onboarding & Mandatory Wallet Verification
1. User registers (`/signup` -> `POST /api/v1/auth/register`) or logs in (`/login` -> `POST /api/v1/auth/login`) and receives a 24-hour HS256 JWT.
2. Frontend `WalletGuard` checks `user.wallet_address && user.wallet_verified`. If unverified, the user is redirected to `/connect-wallet`.
3. User connects MetaMask (`eth_requestAccounts`) and switches to the target chain (`31337` Hardhat Localhost or `80002` Polygon Amoy).
4. Frontend requests a single-use 5-minute nonce (`POST /api/v1/auth/wallet/nonce`).
5. User signs the structured verification message in MetaMask (`personal_sign` / EIP-191).
6. Backend (`POST /api/v1/auth/wallet/verify`) recovers the signer address, ensures the wallet is not already verified on another account, marks `wallet_verified = True`, and issues an updated JWT containing the verified `wallet_address`.

### Workflow 2: Cadastral Property Registration & On-Chain Anchoring
1. An authenticated, wallet-verified `owner` (or `admin`) completes the 5-step wizard at `/properties/register`:
   - **Step 1:** Geographic & municipal parcel details (Title, Survey Number, Property Type, Address, City, District, State, 6-digit PIN Code, Area, Land Type, GPS coordinates).
   - **Step 2:** Ownership type (`Sole Ownership`, `Joint Tenancy`, `Corporate Title`) & valuation (INR / MATIC).
   - **Step 3:** Parcel boundary drawn on a map (GeoJSON) and optional 14-character ULPIN. The boundary is checked by PostGIS for validity, overlaps with registered parcels, and agreement with the declared area.
   - **Step 4:** Dossier review.
   - **Step 5:** MetaMask EIP-191 signature authorizing the registration payload. After confirmation the owner uploads the title documents (Workflow 6).
2. Backend `POST /api/v1/properties`:
   - Confirms verified wallet ownership (and optional per-action signature).
   - Generates deterministic `property_id` (`PROP-<16-char SHA256>`) and `blockchain_property_id` (`keccak256(property_id)`).
   - Computes canonical `metadata_hash` (`SHA-256` of sorted, normalized JSON metadata).
   - Persists the property record in PostgreSQL (`PENDING_BLOCKCHAIN`).
   - Anchors `(blockchain_property_id, owner_wallet, metadata_hash)` onto `PropertyRegistry.sol` via `PolygonBlockchainService` (using the registrar key) or `MockBlockchainService`, verifies the `PropertyRegistered` event log, and updates status to `REGISTERED` / `CONFIRMED`.

### Workflow 3: AI Forensic Document Verification & IPFS Pinning
1. An officer, registrar, verifier, or admin submits a PDF deed + optional `survey_number` and `owner_name` to `POST /api/v1/documents/verify-and-hash`.
2. The 4-layer pipeline computes a cumulative `risk_score` (0–100):
   - **Layer 1:** PDF metadata & timestamp tampering (`PyMuPDF`).
   - **Layer 2:** 32x32 block Error Level Analysis (`PIL` + `NumPy`).
   - **Layer 3A/3B:** Visual classification (`openai/clip-vit-base-patch32`) and optional deep multimodal forgery check (`gemini-2.5-flash`).
   - **Layer 4:** Hybrid digital text + `RapidOCR` extraction and cross-check against `survey_number` & `owner_name`.
3. If `risk_score >= 40`, the document is **rejected** (`REJECTED_FRAUD_DETECTED`) and **blocked from IPFS**.
4. If `risk_score < 40`, the file is pinned to **Pinata IPFS** (or assigned a `mock-` CID in offline dev mode) and returned alongside `keccak256_hash`, `content_keccak256_hash`, and `sha256_hash`.

### Workflow 4: Government Officer Adjudication
1. On `/government/registrations`, an `officer`, `registrar`, or `admin` reviews `REGISTERED` (pending verification) parcels.
2. The officer can verify hash integrity via `GET /api/v1/properties/{id}/verify` (compares recomputed DB metadata hash against stored hash and on-chain `PropertyRegistry.getProperty()`).
3. To approve or reject, the officer signs an EIP-191 adjudication message in MetaMask and submits `POST /api/v1/properties/{id}/approve` or `/reject`.
4. Backend requires the property to already exist on-chain before allowing `VERIFIED` status, and persists the reviewer's wallet, user ID, notes/reason, and timestamp.

### Workflow 5: Zero-Trust Public Tamper Check
1. Any user navigates to `/verification` (or calls `POST /api/v1/documents/tamper-check`), selects a property or enters an `onchain_hash`, and uploads a PDF.
2. Backend computes both the raw binary Keccak-256 hash and the normalized OCR/digital content Keccak-256 hash:
   - **Exact Binary Match:** File is 100% byte-for-byte identical to the anchored record.
   - **Content Match Only:** Legal text is untouched, but PDF metadata or compression changed.
   - **Tampered / Mismatch:** Both file bytes and extracted legal text differ from the on-chain hash.

### Workflow 6: Title Documents Attached to a Parcel
1. The owner uploads each document (`DEED`, `SEVEN_TWELVE`, …) on the property page (`POST /properties/{id}/documents`).
2. The forensic pipeline runs, the file is pinned to IPFS, and the document is stored as `PENDING_REVIEW` (or `FRAUD_DETECTED`).
3. An officer approves it. The backend anchors `(fileHash, contentHash, docType, cid)` on `DocumentRegistry`, pins the report and records a `DocumentForensics` EAS attestation. Rejection and revocation are also recorded.

### Workflow 7: Verification and Tokenization
1. Officer approval sets the parcel to **Verified** on-chain and records a `PropertyVerified` attestation.
2. The owner opens `/tokenization`. The preflight checklist must be all green (verified, deed and 7/12 anchored, not yet minted).
3. Minting pins ERC-721 metadata to IPFS and mints the **locked** title NFT to the owner's wallet.

### Workflow 8: Escrow Sale
1. The owner lists the title with an asking price in wei (`POST /properties/{id}/listing`).
2. The buyer clicks **Make escrow offer**. MetaMask sends `EscrowManager.offer` with price + fee, and the app registers the deal from the transaction receipt.
3. The seller accepts from MetaMask. A registrar or officer approves (relayer transaction plus a `TransferApproved` attestation). Either party or the officer completes.
4. Completion conveys the NFT, updates the registry owner and credits the seller and the treasury. The seller then withdraws from `/transfers`.
5. Either party can cancel before approval, and an officer at any time. Expired deals refund the buyer.

### Workflow 9: Liens and Caveats
1. A lender records a lien and the parcel is frozen on-chain, so it can be neither listed nor sold. Releasing the last encumbrance unfreezes it and records a `LienReleased` attestation.
2. Anyone with a verified wallet can file a caveat (a dispute), which also freezes the parcel. An officer dismisses it (the parcel unfreezes) or upholds it (the title is **revoked**).

### Workflow 10: Public QR Verification
Each parcel has a public page at `/verify/{id}` with a downloadable QR code. It shows live registry status, a metadata-hash check, a masked owner, anchored documents, encumbrances, the attestation and the mapped boundary, with no login required. `/verification/qr` scans codes with the device camera.

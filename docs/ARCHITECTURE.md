# System Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI[React app] -->|MetaMask| W[(User wallet)]
  end
  UI -->|REST /api/v1| API[FastAPI]
  W -->|offer / accept / cancel / withdraw| ESC
  API -->|relayer tx| REG[PropertyRegistry]
  API --> DOC[DocumentRegistry]
  API --> NFT[PropertyTitleNFT]
  API --> ESC[EscrowManager]
  API --> LIEN[LienRegistry]
  API --> EAS[EAS]
  API --> DB[(PostgreSQL + PostGIS)]
  API --> IPFS[(Pinata IPFS)]
  IDX[Indexer] -->|eth_getLogs| REG & DOC & NFT & ESC & LIEN
  IDX --> DB
```

## Responsibilities

* **Chain (source of truth)**: ownership, parcel status, anchored document hashes, title NFTs, escrowed funds, encumbrances and attestations.
* **Backend relayer** (decision D3): sends institutional transactions with `REGISTRAR_PRIVATE_KEY`. That covers registration, status changes, anchoring, minting, deal approval and completion, liens and caveats, and attestations. **Users sign their own money movements** (escrow offer, accept, cancel, withdraw) in MetaMask. The API verifies those transactions by their receipts.
* **Indexer** (`audit/indexer.py`): polls logs in batches after N confirmations and rewinds by `INDEXER_REORG_DEPTH` on start. It stores each event once (unique `chain_id, tx_hash, log_index`) and runs idempotent handlers that bring PostgreSQL in line with the chain: owners, statuses, documents, deals (via the shared `apply_deal_state`), mints, liens and caveats. Actions taken outside the app, such as a sale completed directly on-chain, are therefore reflected.
* **PostgreSQL**: application state, search, the audit trail (`audit_events` for app actions, `chain_events` for indexed logs) and parcel geometry (PostGIS `GEOMETRY(POLYGON, 4326)` with a GiST index).

## Identifiers (decision D4)
The property **UUID** (`properties.id`) is the ID in every URL and API path. The human code is `PROP-…`. The on-chain key is `keccak256(PROP-…)` (`blockchain_property_id`), and the title NFT `tokenId` is that key as `uint256`.

## Lifecycle

```mermaid
sequenceDiagram
  participant O as Owner
  participant API
  participant Off as Officer
  participant B as Buyer
  O->>API: register parcel (+ boundary, ULPIN)
  API->>API: PostGIS validity / overlap / area checks
  API-->>Chain: registerProperty (relayer)
  O->>API: upload deed + 7/12 (forensics, IPFS)
  Off->>API: approve documents
  API-->>Chain: anchorDocument + EAS DocumentForensics
  Off->>API: approve parcel
  API-->>Chain: setStatus(Verified) + EAS PropertyVerified
  O->>API: tokenize
  API-->>Chain: mint title NFT (metadata pinned to IPFS)
  O->>API: list for sale
  B-->>Chain: EscrowManager.offer (MetaMask, price + fee)
  B->>API: POST /transfers {tx_hash}
  O-->>Chain: accept (MetaMask)
  Off->>API: approve transfer → relayer approve + EAS TransferApproved
  B->>API: complete → relayer complete: NFT conveyed, owner updated, seller credited
  O-->>Chain: withdraw proceeds (MetaMask)
```

## Database (Alembic, decision D5)
Migrations live in `backend/migrations/versions/0001…0008`. The app runs `alembic upgrade head` on startup (`AUTO_MIGRATE`). A database created before Alembic is adopted by stamping it at the baseline first.

| Table | Contents |
| :--- | :--- |
| `users`, `wallet_nonces` | Accounts, roles, EIP-191 wallet binding |
| `properties` | Parcel record, chain references, token, listing, boundary/ULPIN/geo flags |
| `property_documents` | Uploaded documents, hashes, forensic report, review and anchoring |
| `transfers` | Escrow deals mirrored from `EscrowManager` |
| `liens`, `caveats` | Encumbrances mirrored from `LienRegistry` |
| `chain_events`, `chain_sync` | Indexed logs and the indexer checkpoint |
| `audit_events` | Application audit trail (logins, role changes, reviews, …) |

## Development chain modes
`BLOCKCHAIN_SERVICE=polygon` uses `chain/web3_chain.py` (Hardhat or Amoy). `mock` uses `chain/mock.py`, an in-memory chain that enforces the same rules and emits the same events and error names as the contracts. It is used by the test suite and for UI work without a node.

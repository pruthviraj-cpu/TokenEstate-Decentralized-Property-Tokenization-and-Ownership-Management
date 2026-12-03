# Frontend Implementation

React 19 + TypeScript + Vite + Tailwind v4 + ethers v6, with Leaflet (parcel maps), `qrcode` and `html5-qrcode`.

## Data access
* `src/services/api/tokenestate.ts`: the typed client for every backend endpoint (properties, documents, tokenization, listing, transfers, liens and caveats, audit, chain, fraud, stats, public, users), plus helpers (`formatWei`, `errorMessage`).
* `src/services/blockchain/escrowContract.ts`: the user-signed `EscrowManager` calls (`offer` with the on-chain `quote`, `accept`, `cancel`, `complete`, `withdraw`). Contract addresses come from `GET /chain/info`, falling back to the `VITE_*_ADDRESS` variables.
* `transferService.ts` combines a MetaMask transaction with the matching API call for each escrow step. `auditService.ts` reads the merged audit trail.
* There is **no mock data**: `mockData.ts` and the localStorage-backed transfer and audit stores were removed.

## Pages

| Route | Page |
| :--- | :--- |
| `/verify/:id` | **Public** title verification: live on-chain checks, anchored documents, encumbrance, EAS attestation, parcel map and a downloadable QR code. No login needed |
| `/verification/qr` | Camera QR scanner, or lookup by ID |
| `/properties/register` | Wizard: details → title → **parcel boundary drawn on a map and ULPIN** → review → submit. The real document upload follows registration |
| `/properties/:id` | Overview, ownership (with the owner's **listing panel**), **documents** (upload, forensic report, officer approve/reject/revoke), **liens and caveats**, chain of title (indexed and app events), blockchain proofs |
| `/tokenization` | Preflight checklist (verified, required documents anchored, not minted) before minting |
| `/marketplace` | Listed titles with asking price and encumbrance; **Make escrow offer** sends `offer()` from MetaMask |
| `/transfers`, `/transfers/:id` | Role-aware actions (accept, approve, complete, cancel, expire, sync), escrow timeline with a link to every transaction, withdraw panel |
| `/audit` | Merged on-chain and app events, filters, paging, CSV export |
| `/transactions/:hash` | Decoded events and attestations for any transaction |
| `/admin/fraud-detection` | Fraud signals (duplicate surveys, reused or forged documents, rapid flips, bulk registration, boundary issues) |
| `/liens` | Lender workspace and the officer's caveat queue |
| `/admin/users` | User and role administration |

Signup offers only **owner** and **buyer**. Institutional roles are granted on `/admin/users`. `src/utils/permissions.ts` adds the `users`, `liens` and `fraud` modules.

## Environment
`VITE_BACKEND_URL`, `VITE_CHAIN_ID`, `VITE_RPC_URL`, the optional `VITE_PROPERTY_REGISTRY_ADDRESS` / `VITE_DOCUMENT_REGISTRY_ADDRESS` / `VITE_PROPERTY_NFT_ADDRESS` / `VITE_ESCROW_MANAGER_ADDRESS` / `VITE_LIEN_REGISTRY_ADDRESS` fallbacks, and `VITE_MAP_TILE_URL` (default OpenStreetMap tiles).

## Checks
`npx tsc -b`, `npx oxlint src`, `npm run build`. The browser smoke test is in `e2e/` (see its README).

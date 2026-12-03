# TokenEstate Documentation

Welcome to the **TokenEstate** documentation. TokenEstate (also titled **TokenizeEstate Web3** in the web client) is a decentralized real estate registration, AI-powered document forensics, and property ownership management platform built on **Solidity (Hardhat / Polygon Amoy)**, **FastAPI + PostgreSQL**, and **React + TypeScript + Ethers.js**.

---

## Documentation Index

| Document | Description |
| :--- | :--- |
| [01. Use Case & Workflows](./USE_CASE_AND_WORKFLOWS.md) | Real-world problem solved, user personas, RBAC permission matrix, and end-to-end lifecycle workflows. |
| [02. System Architecture](./ARCHITECTURE.md) | High-level 3-tier architecture, Mermaid data-flow diagrams, PostgreSQL schema, and implemented vs. simulated/planned scope. |
| [03. Smart Contracts](./SMART_CONTRACTS.md) | The six-contract suite, roles, invariants, EAS schemas, deployment manifest, and tests. |
| [04. Backend Implementation](./BACKEND_IMPLEMENTATION.md) | Deep dive into Authentication/SIWE, Property Registration, 4-Layer AI Document Forensics, Dual Keccak-256 hashing, Pinata IPFS, and REST API reference. |
| [05. Frontend Implementation](./FRONTEND_IMPLEMENTATION.md) | React + Vite + Ethers.js v6 architecture, Auth/Wallet/Role guards, contexts, services, and page-by-page breakdown. |
| [06. Setup & Development Guide](./SETUP_AND_DEVELOPMENT.md) | Prerequisites, environment variables, local startup commands, and test suites. |
| [07. Roadmap](./ROADMAP.md) | Pending features, design decisions, and research on differentiating features. |
| [08. Implementation Plan](./IMPLEMENTATION_PLAN.md) | Task-level plan (P0–P8) with files, contract interfaces, endpoints, acceptance criteria, and milestones. |

---

## Quick Project Summary

* **Domain:** Decentralized Land Registry & Property Title Verification (modeled for Indian cadastral metadata: survey numbers, taluka/district/state/PIN code, 7/12 & mutation certificates, INR & POL/MATIC valuations).
* **Smart Contract Layer:** `PropertyRegistry` (status lifecycle), `DocumentRegistry` (anchored document hashes), `PropertyTitleNFT` (locked ERC-721 title deeds), `EscrowManager` (offer → accept → approve → complete, with pull payments), `LienRegistry` (liens and caveats that freeze titles) and EAS attestations. Targets Hardhat (`31337`) or Polygon Amoy (`80002`).
* **Backend Layer:** Async **FastAPI** + **PostgreSQL/PostGIS** (Alembic migrations) with a backend relayer for institutional transactions and a chain-event **indexer** that keeps the database consistent with the chain. Modules: authentication and roles; property registration with geospatial checks; per-parcel documents with 4-layer forensics and IPFS; tokenization and listing; escrow transfers; liens and caveats; audit trail; fraud intelligence; public verification.
* **Frontend Layer:** **React 19 + TypeScript + Tailwind CSS v4 + Ethers.js v6** backed entirely by the API (no mock data). It covers parcel maps, document review, tokenization preflight, a marketplace with MetaMask escrow offers, transfer workflows, the audit trail and transaction explorer, fraud intelligence, liens and caveats, user administration, and public QR verification.

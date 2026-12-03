# Setup & Development Guide

## 1. Prerequisites

* **Node.js** (v18+ / v20+) & **npm** (for `contracts/` and `frontend/`)
* **Python >= 3.11** & **`uv`** (or `pip`, for `backend/`)
* **PostgreSQL 14+ with PostGIS** (for example the `postgis/postgis` Docker image: `docker run -p 5432:5432 -e POSTGRES_PASSWORD=postgres postgis/postgis:16-3.4`)
* **MetaMask** browser extension (required by `WalletGuard` to access authenticated workspace routes)

---

## 2. Environment Variables

### Contracts (`contracts/.env`)
```env
POLYGON_AMOY_RPC_URL=https://polygon-amoy-bor-rpc.publicnode.com
DEPLOYER_PRIVATE_KEY=0x...
RELAYER_ADDRESS=0x...     # Optional; receives the institutional roles. Defaults to the deployer
TREASURY_ADDRESS=0x...    # Optional; escrow fee recipient. Defaults to the deployer
```

### Backend (`backend/.env`)
Copy `backend/.env.example`; every variable is documented there. The essentials:
```env
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/tokenestate   # PostGIS required
JWT_SECRET=                     # required in production (>= 32 random characters)
BLOCKCHAIN_SERVICE=polygon      # or mock (in-memory chain for UI work and tests)
POLYGON_RPC_URL=http://127.0.0.1:8545
POLYGON_CHAIN_ID=31337
REGISTRAR_PRIVATE_KEY=0x...     # relayer; Hardhat account #0 holds every role after deploy.ts
FORENSICS_LIGHT=false           # true skips CLIP/Gemini
PINATA_JWT=                     # optional; without it, mock CIDs are used
```
Contract addresses are read from `contracts/deployments/<chainId>.json`, which `deploy.ts` writes.

### Frontend (`frontend/.env`)
```env
VITE_BACKEND_URL=http://localhost:8000
VITE_CHAIN_ID=31337
VITE_RPC_URL=http://127.0.0.1:8545
# Contract addresses come from the backend (/api/v1/chain/info); VITE_*_ADDRESS variables are fallbacks only.
```

---

## 3. Running the Stack Locally

### Step 1: Smart Contracts (Optional if using `BLOCKCHAIN_SERVICE=mock`)
```bash
cd contracts
npm install
npx hardhat compile
npx hardhat node
# In a second terminal (contracts/):
npx hardhat run scripts/deploy.ts --network localhost
```

### Step 2: Backend API Server
```bash
cd backend
uv sync                     # or: pip install -e .
uv run uvicorn main:app --reload --port 8000   # applies Alembic migrations and seeds demo users (dev)
```
* Health check: `http://127.0.0.1:8000/`
* Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

### Step 3: Frontend Web Client
```bash
cd frontend
npm install
npm run dev
```
* App URL: `http://localhost:5173`
* Build check: `npm run build` (`tsc -b && vite build`)
* Lint: `npm run lint` (`oxlint`)

---

## 4. Testing & Synthetic Deed Generation

### Smart Contract Tests
```bash
cd contracts
npx hardhat test        # 41 tests
npm run coverage        # 100% line coverage
```

### Backend Tests
```bash
cd backend
uv run pytest -q                              # uses database tokenestate_test (created automatically); TEST_DATABASE_URL overrides it
RUN_CHAIN_TESTS=1 uv run pytest -m chain      # needs `npx hardhat node` + deploy.ts
uv run alembic check                          # models and migrations agree
```
The suites are under `backend/tests/` and grouped by phase; see [Backend Implementation](./BACKEND_IMPLEMENTATION.md#tests).

### Frontend Checks
```bash
cd frontend
npx tsc -b && npx oxlint src && npm run build
```

### End-to-end smoke test
`e2e/` seeds a full scenario through the API and real Hardhat transactions, then drives the UI in headless Chromium. See `e2e/README.md`.

### Continuous integration
`.github/workflows/ci.yml` runs the contract tests (and checks that exported ABIs are current), the backend tests against a PostGIS service and a Hardhat node, and the frontend typecheck, lint and build.

### Generating Synthetic Test Sale Deeds
`backend/generate_deed.py` generates 4 synthetic Indian-style PDF sale deeds in `test_deeds/` (for testing Module 3):
1. `genuine_digital_deed.pdf` — Real text layer + clean metadata (expected pass).
2. `genuine_scanned_deed.pdf` — Tilted/noisy image scan (tests RapidOCR path, expected pass).
3. `fake_tampered_scan.pdf` — Scan with spliced/edited price digits (tests ELA Layer 2).
4. `fake_canva_edited.pdf` — Digital PDF with Canva producer metadata (tests Layer 1 rejection).

```bash
cd backend
uv run python generate_deed.py
```

# End-to-end smoke test

Drives the real stack: Hardhat chain → FastAPI backend (Web3 relayer, embedded indexer) → React app in headless Chromium.

1. `cd contracts && npx hardhat node` and, in another terminal, `npx hardhat run scripts/deploy.ts --network localhost`
2. Start the backend against a **separate, empty** database (seeding demo users is on outside production):
   ```bash
   cd backend
   DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/tokenestate_e2e \
   BLOCKCHAIN_SERVICE=polygon POLYGON_RPC_URL=http://127.0.0.1:8545 POLYGON_CHAIN_ID=31337 \
   REGISTRAR_PRIVATE_KEY=<hardhat account #0 key> FORENSICS_LIGHT=true \
   uv run uvicorn main:app --port 8000
   ```
3. `cd frontend && VITE_BACKEND_URL=http://127.0.0.1:8000 npx vite --port 5173`
4. `cd e2e && npm install && npm run seed && npm run smoke`

`seed.py` registers a parcel with a boundary, uploads two synthetic deeds (forensics run for real), has the officer
anchor them and approve the parcel (EAS attestation), mints the title NFT, lists it, then makes and accepts an
escrow offer with signed Hardhat transactions. `smoke.mjs` visits every rewritten page as the public, owner, buyer,
officer and admin, fails on missing content or console errors, saves screenshots to `e2e/shots/`, and finally
approves and completes the transfer through the UI. Set `CHROMIUM_PATH` if Chromium is not at `/usr/bin/chromium`.

The seed is not idempotent per database (the same owner cannot register the same survey number twice): use a fresh
database and a fresh Hardhat node for each run.

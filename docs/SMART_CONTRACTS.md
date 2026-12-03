# Smart Contracts

Solidity `0.8.24` (optimizer on, `evmVersion: cancun`), OpenZeppelin `5.x`, Hardhat `2.26`. Sources live in `contracts/contracts/`.

## Contract suite

| Contract | Purpose | Key roles |
| :--- | :--- | :--- |
| `PropertyRegistry` | Source of truth for each parcel: owner, metadata hash, registration time and a **status** (`None → Registered → Verified ⇄ Frozen`, any → `Revoked`). | `REGISTRAR_ROLE` registers; `OFFICER_ROLE` sets status; `CONVEYANCER_ROLE` (escrow) updates the owner. |
| `DocumentRegistry` | Anchors document hashes per parcel (`fileHash`, `contentHash`, `docType`, IPFS CID). `areAllDocumentsVerified` checks the required types bitmask (default: Deed + 7/12). | `OFFICER_ROLE` anchors/revokes and sets the mask. |
| `PropertyTitleNFT` | ERC-721 title deed ("TEPT"). `tokenId = uint256(propertyId)`. Minting requires a **Verified** parcel with complete documents. Tokens are ERC-5192 **locked**: ordinary transfers revert; only escrow can `convey`. | `MINTER_ROLE` mints; `CONVEYANCER_ROLE` conveys; burn on revocation. |
| `EscrowManager` | Deals: buyer `offer` (pays price + fee) → seller `accept` → officer `approve` → anyone `complete` (conveys NFT, updates registry owner, credits seller and treasury). Cancel/expire refund the buyer. **Pull payments** via `withdraw`; `ReentrancyGuard`, `Pausable` (withdraw still works while paused). Fee 1% (max 5%), deal TTL 14 days. | `OFFICER_ROLE` approves/cancels; admin sets fee, TTL, treasury, pause. |
| `LienRegistry` | Liens (lender, reference hash, CID) and caveats (disputes). The first encumbrance freezes a Verified parcel; clearing the last one unfreezes it. An **upheld** caveat revokes the parcel. | `RECORDER_ROLE` (relayer) or `LENDER_ROLE` (self); `OFFICER_ROLE` resolves caveats. |
| `eas/LocalEAS` | ABI-compatible stand-in for the Ethereum Attestation Service on Hardhat (on Amoy/mainnet point `EAS_ADDRESS` at the real EAS). | — |

Interfaces shared between contracts are in `contracts/interfaces/IPropertyRegistry.sol`.

### Invariants enforced
* A parcel can only be minted, listed or sold while **Verified** and unencumbered.
* `EscrowManager` holds exactly `totalEscrowed + totalPendingWithdrawals` (checked by a fuzz test).
* The title NFT owner always equals the registry owner after `complete`.

### EAS schemas
Registered by the deploy script (UID = `keccak256(abi.encodePacked(schema, address(0), true))`):

| Name | Schema |
| :--- | :--- |
| `PropertyVerified` | `bytes32 propertyId,bytes32 metadataHash,string notes` |
| `DocumentForensics` | `bytes32 propertyId,bytes32 fileHash,bytes32 contentHash,uint8 riskScore,string reportCid` |
| `TransferApproved` | `bytes32 propertyId,uint256 dealId` |
| `LienReleased` | `bytes32 propertyId,uint256 lienId` |

## Deploy

```bash
cd contracts
npx hardhat node                                         # terminal 1
npx hardhat run scripts/deploy.ts --network localhost    # terminal 2
```

`scripts/deploy.ts` deploys and wires the suite, grants the institutional roles to the relayer (`RELAYER_ADDRESS`, default: the deployer), deploys LocalEAS on chain 31337 and registers the schemas. It writes `deployments/<chainId>.json` (addresses, deploy block, schema UIDs), which the backend reads, and exports ABIs to `backend/chain/abi/` and `frontend/src/abi/` (`npm run export-abis` does only the export).

Fresh Hardhat addresses: PropertyRegistry `0x5FbDB…0aa3`, DocumentRegistry `0xe7f1…0512`, PropertyTitleNFT `0x9fE4…a6e0`, EscrowManager `0xCf7E…0Fc9`, LienRegistry `0xDc64…6C9`.

## Tests

```bash
npx hardhat test        # 41 tests
npm run coverage        # 100% line coverage on every contract
```

Suites: `PropertyRegistry.ts`, `DocumentRegistry.ts`, `PropertyTitleNFT.ts`, `EscrowManager.ts` (including a reentrancy attacker and a randomized invariant run) and `LienRegistry.ts` (including LocalEAS). Shared fixtures are in `test/fixtures.ts`.

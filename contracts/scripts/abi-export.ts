import * as fs from "fs";
import * as path from "path";

/** Contracts whose ABIs the backend and frontend consume. LocalEAS doubles as the EAS ABI. */
export const ABI_CONTRACTS: Record<string, string> = {
  PropertyRegistry: "contracts/PropertyRegistry.sol/PropertyRegistry.json",
  DocumentRegistry: "contracts/DocumentRegistry.sol/DocumentRegistry.json",
  PropertyTitleNFT: "contracts/PropertyTitleNFT.sol/PropertyTitleNFT.json",
  EscrowManager: "contracts/EscrowManager.sol/EscrowManager.json",
  LienRegistry: "contracts/LienRegistry.sol/LienRegistry.json",
  EAS: "contracts/eas/LocalEAS.sol/LocalEAS.json",
  SchemaRegistry: "contracts/eas/LocalEAS.sol/LocalSchemaRegistry.json",
};

const ROOT = path.resolve(__dirname, "..");
const TARGETS = [path.resolve(ROOT, "../backend/chain/abi"), path.resolve(ROOT, "../frontend/src/abi")];

export function loadAbi(name: string): unknown[] {
  const file = path.join(ROOT, "artifacts", ABI_CONTRACTS[name]);
  return JSON.parse(fs.readFileSync(file, "utf8")).abi;
}

export function exportAbis(): void {
  for (const dir of TARGETS) {
    fs.mkdirSync(dir, { recursive: true });
    for (const name of Object.keys(ABI_CONTRACTS)) {
      fs.writeFileSync(path.join(dir, `${name}.json`), JSON.stringify(loadAbi(name), null, 2) + "\n");
    }
  }
  console.log(`Exported ${Object.keys(ABI_CONTRACTS).length} ABIs to:\n  ${TARGETS.join("\n  ")}`);
}

if (require.main === module) exportAbis();

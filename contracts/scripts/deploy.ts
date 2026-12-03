import * as fs from "fs";
import * as path from "path";
import { ethers, network } from "hardhat";
import { exportAbis, loadAbi } from "./abi-export";

/** EAS schemas used by the backend relayer (see backend/chain/attestations.py). */
export const SCHEMAS: Record<string, string> = {
  PropertyVerified: "bytes32 propertyId,bytes32 metadataHash,string notes",
  DocumentForensics: "bytes32 propertyId,bytes32 fileHash,bytes32 contentHash,uint8 riskScore,string reportCid",
  TransferApproved: "bytes32 propertyId,uint256 dealId",
  LienReleased: "bytes32 propertyId,uint256 lienId",
};

async function main() {
  const [deployer] = await ethers.getSigners();
  const chainId = Number((await ethers.provider.getNetwork()).chainId);
  const relayer = process.env.RELAYER_ADDRESS || deployer.address;
  const treasury = process.env.TREASURY_ADDRESS || deployer.address;
  const deployBlock = await ethers.provider.getBlockNumber();

  const deploy = async (name: string, ...args: unknown[]) => {
    const c = await (await ethers.getContractFactory(name)).deploy(...args);
    await c.waitForDeployment();
    console.log(`${name.padEnd(20)} ${await c.getAddress()}`);
    return c;
  };

  const registry = await deploy("PropertyRegistry", deployer.address, relayer);
  const docs = await deploy("DocumentRegistry", deployer.address, await registry.getAddress());
  const nft = await deploy("PropertyTitleNFT", deployer.address, await registry.getAddress(), await docs.getAddress());
  const escrow = await deploy("EscrowManager", deployer.address, await registry.getAddress(), await nft.getAddress(), treasury);
  const liens = await deploy("LienRegistry", deployer.address, await registry.getAddress());

  const grant = async (c: any, role: string, who: string) => (await c.grantRole(await c[role](), who)).wait();
  await grant(registry, "OFFICER_ROLE", relayer);
  await grant(registry, "OFFICER_ROLE", await liens.getAddress());
  await grant(registry, "CONVEYANCER_ROLE", await escrow.getAddress());
  await grant(docs, "OFFICER_ROLE", relayer);
  await grant(nft, "MINTER_ROLE", relayer);
  await grant(nft, "CONVEYANCER_ROLE", await escrow.getAddress());
  await grant(escrow, "OFFICER_ROLE", relayer);
  await grant(liens, "RECORDER_ROLE", relayer);
  await grant(liens, "OFFICER_ROLE", relayer);
  await (await (escrow as any).setLienRegistry(await liens.getAddress())).wait();

  // ---- EAS: local test double on Hardhat, official deployment elsewhere (if configured)
  let easAddress = process.env.EAS_ADDRESS || "";
  let schemaRegistryAddress = process.env.EAS_SCHEMA_REGISTRY_ADDRESS || "";
  if (chainId === 31337) {
    const schemaRegistry = await deploy("LocalSchemaRegistry");
    const eas = await deploy("LocalEAS", await schemaRegistry.getAddress());
    easAddress = await eas.getAddress();
    schemaRegistryAddress = await schemaRegistry.getAddress();
  }
  const schemas: Record<string, string> = {};
  if (easAddress && schemaRegistryAddress) {
    const sr = new ethers.Contract(schemaRegistryAddress, loadAbi("SchemaRegistry") as any, deployer);
    for (const [name, schema] of Object.entries(SCHEMAS)) {
      const uid = ethers.solidityPackedKeccak256(["string", "address", "bool"], [schema, ethers.ZeroAddress, true]);
      const existing = await sr.getSchema(uid);
      if (existing.uid === ethers.ZeroHash) await (await sr.register(schema, ethers.ZeroAddress, true)).wait();
      schemas[name] = uid;
    }
  } else {
    console.log("EAS not configured for this network: set EAS_ADDRESS and EAS_SCHEMA_REGISTRY_ADDRESS to enable attestations.");
  }

  const contracts: Record<string, { address: string }> = {
    PropertyRegistry: { address: await registry.getAddress() },
    DocumentRegistry: { address: await docs.getAddress() },
    PropertyTitleNFT: { address: await nft.getAddress() },
    EscrowManager: { address: await escrow.getAddress() },
    LienRegistry: { address: await liens.getAddress() },
  };
  const manifest = {
    chainId,
    network: network.name,
    deployBlock,
    deployedAt: new Date().toISOString(),
    admin: deployer.address,
    relayer,
    treasury,
    contracts,
    eas: easAddress ? { address: easAddress, schemaRegistry: schemaRegistryAddress, schemas } : null,
  };

  const dir = path.resolve(__dirname, "../deployments");
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, `${chainId}.json`);
  fs.writeFileSync(file, JSON.stringify(manifest, null, 2) + "\n");
  console.log(`\nManifest written to ${file}`);
  exportAbis();
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

import { ethers, network } from "hardhat";

async function main() {
  const [deployer] = await ethers.getSigners();
  const registrar = process.env.REGISTRAR_ADDRESS || deployer.address;
  const auditor = process.env.AUDITOR_ADDRESS || deployer.address;

  const Registry = await ethers.getContractFactory("PropertyRegistry");
  const registry = await Registry.deploy(deployer.address, registrar);
  await registry.waitForDeployment();

  const AuditRegistry = await ethers.getContractFactory("AuditHistoryRegistry");
  const auditRegistry = await AuditRegistry.deploy(deployer.address, registrar, auditor);
  await auditRegistry.waitForDeployment();

  console.log(`Network: ${network.name}`);
  console.log(`Chain ID: ${(await ethers.provider.getNetwork()).chainId}`);
  console.log(`Admin: ${deployer.address}`);
  console.log(`Registrar: ${registrar}`);
  console.log(`Auditor: ${auditor}`);
  console.log(`PropertyRegistry: ${await registry.getAddress()}`);
  console.log(`AuditHistoryRegistry: ${await auditRegistry.getAddress()}`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

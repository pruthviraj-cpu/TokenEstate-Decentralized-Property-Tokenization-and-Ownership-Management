import { ethers } from "hardhat";

export const Status = { None: 0, Registered: 1, Verified: 2, Frozen: 3, Revoked: 4 } as const;
export const DocType = { Deed: 0, SevenTwelve: 1, TaxReceipt: 2, SurveyMap: 3, Encumbrance: 4, Mutation: 5, Other: 6 } as const;
export const DealState = { None: 0, Offered: 1, Accepted: 2, Approved: 3, Completed: 4, Cancelled: 5, Expired: 6 } as const;

export const pid = (name: string) => ethers.keccak256(ethers.toUtf8Bytes(name));
export const h = (s: string) => ethers.keccak256(ethers.toUtf8Bytes(s));

/** Deploys the full contract suite and wires roles exactly like scripts/deploy.ts. */
export async function deploySuite() {
  const [admin, registrar, officer, owner, buyer, other, lender, treasury] = await ethers.getSigners();

  const registry = await (await ethers.getContractFactory("PropertyRegistry")).deploy(admin.address, registrar.address);
  const docs = await (await ethers.getContractFactory("DocumentRegistry")).deploy(admin.address, await registry.getAddress());
  const nft = await (await ethers.getContractFactory("PropertyTitleNFT")).deploy(
    admin.address,
    await registry.getAddress(),
    await docs.getAddress(),
  );
  const escrow = await (await ethers.getContractFactory("EscrowManager")).deploy(
    admin.address,
    await registry.getAddress(),
    await nft.getAddress(),
    treasury.address,
  );
  const liens = await (await ethers.getContractFactory("LienRegistry")).deploy(admin.address, await registry.getAddress());

  const OFFICER = await registry.OFFICER_ROLE();
  const CONVEYANCER = await registry.CONVEYANCER_ROLE();
  await registry.grantRole(OFFICER, officer.address);
  await registry.grantRole(OFFICER, await liens.getAddress());
  await registry.grantRole(CONVEYANCER, await escrow.getAddress());
  await docs.grantRole(await docs.OFFICER_ROLE(), officer.address);
  await nft.grantRole(await nft.MINTER_ROLE(), officer.address);
  await nft.grantRole(await nft.CONVEYANCER_ROLE(), await escrow.getAddress());
  await escrow.grantRole(await escrow.OFFICER_ROLE(), officer.address);
  await escrow.setLienRegistry(await liens.getAddress());
  await liens.grantRole(await liens.RECORDER_ROLE(), officer.address);
  await liens.grantRole(await liens.OFFICER_ROLE(), officer.address);
  await liens.grantRole(await liens.LENDER_ROLE(), lender.address);

  return { registry, docs, nft, escrow, liens, admin, registrar, officer, owner, buyer, other, lender, treasury };
}

export type Suite = Awaited<ReturnType<typeof deploySuite>>;

export async function registerParcel(s: Suite, name = "PROP-1", owner = s.owner.address) {
  const id = pid(name);
  await s.registry.connect(s.registrar).registerProperty(id, owner, h(`meta:${name}`));
  return id;
}

export async function verifiedParcel(s: Suite, name = "PROP-1") {
  const id = await registerParcel(s, name);
  await s.registry.connect(s.officer).setStatus(id, Status.Verified);
  return id;
}

export async function anchorRequiredDocs(s: Suite, id: string) {
  await s.docs.connect(s.officer).anchorDocument(id, h(`deed:${id}`), h(`deed-text:${id}`), DocType.Deed, "bafydeed");
  await s.docs.connect(s.officer).anchorDocument(id, h(`712:${id}`), h(`712-text:${id}`), DocType.SevenTwelve, "bafy712");
}

export async function tokenizedParcel(s: Suite, name = "PROP-1") {
  const id = await verifiedParcel(s, name);
  await anchorRequiredDocs(s, id);
  await s.nft.connect(s.officer).mint(id, `ipfs://meta-${name}`);
  return id;
}

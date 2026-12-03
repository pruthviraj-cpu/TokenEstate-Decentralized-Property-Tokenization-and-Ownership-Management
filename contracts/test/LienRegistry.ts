import { expect } from "chai";
import { ethers } from "hardhat";
import { loadFixture } from "@nomicfoundation/hardhat-network-helpers";
import { deploySuite, registerParcel, verifiedParcel, Status, h, pid } from "./fixtures";

describe("LienRegistry", function () {
  it("freezes a verified parcel while a lien is active and unfreezes on release", async function () {
    const s = await loadFixture(deploySuite);
    const id = await verifiedParcel(s);
    await expect(s.liens.connect(s.lender).registerLien(id, s.lender.address, h("loan"), "bafy"))
      .to.emit(s.liens, "LienRegistered")
      .withArgs(1, id, s.lender.address, h("loan"), "bafy")
      .and.to.emit(s.registry, "PropertyStatusChanged")
      .withArgs(id, Status.Verified, Status.Frozen, await s.liens.getAddress());
    expect(await s.liens.isEncumbered(id)).to.equal(true);
    expect((await s.liens.getLien(1)).active).to.equal(true);

    // second lien: still frozen; releasing one keeps it frozen
    await s.liens.connect(s.officer).registerLien(id, s.other.address, h("loan2"), "bafy2");
    await s.liens.connect(s.lender).releaseLien(1);
    expect(await s.registry.statusOf(id)).to.equal(Status.Frozen);
    await expect(s.liens.connect(s.lender).releaseLien(2)).to.be.revertedWithCustomError(s.liens, "NotAuthorized");
    await s.liens.connect(s.officer).releaseLien(2);
    expect(await s.registry.statusOf(id)).to.equal(Status.Verified);
    expect(await s.liens.isEncumbered(id)).to.equal(false);
    await expect(s.liens.connect(s.lender).releaseLien(1)).to.be.revertedWithCustomError(s.liens, "LienNotActive");
  });

  it("enforces who may register liens", async function () {
    const s = await loadFixture(deploySuite);
    const id = await registerParcel(s);
    await expect(s.liens.connect(s.other).registerLien(id, s.other.address, h("x"), "c")).to.be.revertedWithCustomError(s.liens, "NotAuthorized");
    await expect(s.liens.connect(s.lender).registerLien(id, s.other.address, h("x"), "c")).to.be.revertedWithCustomError(s.liens, "NotAuthorized");
    await expect(s.liens.connect(s.officer).registerLien(id, ethers.ZeroAddress, h("x"), "c")).to.be.revertedWithCustomError(s.liens, "InvalidAddress");
    await expect(s.liens.connect(s.officer).registerLien(pid("missing"), s.lender.address, h("x"), "c")).to.be.revertedWithCustomError(
      s.liens,
      "PropertyNotFound",
    );
    // a lien on a not-yet-verified parcel encumbers without changing status
    await s.liens.connect(s.lender).registerLien(id, s.lender.address, h("x"), "c");
    expect(await s.registry.statusOf(id)).to.equal(Status.Registered);
    expect(await s.liens.isEncumbered(id)).to.equal(true);
  });

  it("caveats: anyone files for themselves, dismissal unfreezes, upholding revokes", async function () {
    const s = await loadFixture(deploySuite);
    const id = await verifiedParcel(s);
    await expect(s.liens.connect(s.other).fileCaveat(id, s.buyer.address, "c")).to.be.revertedWithCustomError(s.liens, "NotAuthorized");
    await expect(s.liens.connect(s.other).fileCaveat(id, s.other.address, "bafyclaim"))
      .to.emit(s.liens, "CaveatFiled")
      .withArgs(1, id, s.other.address, "bafyclaim");
    expect(await s.registry.statusOf(id)).to.equal(Status.Frozen);
    expect((await s.liens.getCaveat(1)).state).to.equal(1);

    await expect(s.liens.connect(s.other).resolveCaveat(1, false)).to.be.revertedWithCustomError(s.liens, "AccessControlUnauthorizedAccount");
    await expect(s.liens.connect(s.officer).resolveCaveat(1, false)).to.emit(s.liens, "CaveatResolved").withArgs(1, id, false, s.officer.address);
    expect(await s.registry.statusOf(id)).to.equal(Status.Verified);
    await expect(s.liens.connect(s.officer).resolveCaveat(1, true)).to.be.revertedWithCustomError(s.liens, "CaveatNotOpen");

    await s.liens.connect(s.officer).fileCaveat(id, s.buyer.address, "bafy2");
    await s.liens.connect(s.officer).resolveCaveat(2, true);
    expect(await s.registry.statusOf(id)).to.equal(Status.Revoked);
    expect((await s.liens.getCaveat(2)).state).to.equal(2);
    expect(await s.liens.isEncumbered(id)).to.equal(false);
    await expect(s.liens.connect(s.officer).fileCaveat(pid("missing"), s.buyer.address, "x")).to.be.revertedWithCustomError(s.liens, "PropertyNotFound");
    await expect(s.liens.connect(s.officer).fileCaveat(id, ethers.ZeroAddress, "x")).to.be.revertedWithCustomError(s.liens, "InvalidAddress");
  });

  it("rejects a zero admin", async function () {
    const s = await loadFixture(deploySuite);
    const F = await ethers.getContractFactory("LienRegistry");
    await expect(F.deploy(ethers.ZeroAddress, await s.registry.getAddress())).to.be.revertedWithCustomError(s.liens, "InvalidAddress");
  });
});

describe("LocalEAS (test double)", function () {
  it("registers schemas and records attestations like EAS", async function () {
    const [attester, recipient] = await ethers.getSigners();
    const reg = await (await ethers.getContractFactory("LocalSchemaRegistry")).deploy();
    const eas = await (await ethers.getContractFactory("LocalEAS")).deploy(await reg.getAddress());
    const schema = "bytes32 propertyId,bytes32 metadataHash,string notes";
    const uid = ethers.solidityPackedKeccak256(["string", "address", "bool"], [schema, ethers.ZeroAddress, true]);
    await expect(reg.register(schema, ethers.ZeroAddress, true)).to.emit(reg, "Registered");
    expect((await reg.getSchema(uid)).schema).to.equal(schema);
    await expect(reg.register(schema, ethers.ZeroAddress, true)).to.be.revertedWithCustomError(reg, "AlreadyExists");

    const data = ethers.AbiCoder.defaultAbiCoder().encode(["bytes32", "bytes32", "string"], [h("p"), h("m"), "ok"]);
    const req = { schema: uid, data: { recipient: recipient.address, expirationTime: 0, revocable: true, refUID: ethers.ZeroHash, data, value: 0 } };
    const tx = await eas.attest(req);
    const receipt = await tx.wait();
    const log = receipt!.logs.map((l) => eas.interface.parseLog(l)).find((l) => l?.name === "Attested")!;
    const attUid = log.args.uid as string;
    const att = await eas.getAttestation(attUid);
    expect(att.attester).to.equal(attester.address);
    expect(att.recipient).to.equal(recipient.address);
    expect(att.data).to.equal(data);
    expect(await eas.isAttestationValid(attUid)).to.equal(true);
    expect(await eas.getSchemaRegistry()).to.equal(await reg.getAddress());
    await expect(eas.attest({ ...req, schema: h("unknown") })).to.be.revertedWithCustomError(eas, "InvalidSchema");
  });
});

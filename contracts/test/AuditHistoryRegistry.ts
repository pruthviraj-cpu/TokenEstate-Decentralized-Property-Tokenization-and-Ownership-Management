import { expect } from "chai";
import { ethers } from "hardhat";

describe("AuditHistoryRegistry", function () {
  async function deploy() {
    const [admin, registrar, auditor, owner1, owner2, owner3, other] = await ethers.getSigners();
    const factory = await ethers.getContractFactory("AuditHistoryRegistry");
    const registry = await factory.deploy(admin.address, registrar.address, auditor.address);
    await registry.waitForDeployment();
    return { registry, admin, registrar, auditor, owner1, owner2, owner3, other };
  }

  it("initializes ownership timeline and emits OwnershipInitialized + AuditEventLogged", async function () {
    const { registry, registrar, owner1 } = await deploy();
    const propId = ethers.keccak256(ethers.toUtf8Bytes("PROP-101"));
    const deedHash = ethers.keccak256(ethers.toUtf8Bytes("sale-deed-v1"));
    const txRef = ethers.keccak256(ethers.toUtf8Bytes("tx-reg-101"));
    const detailsHash = ethers.keccak256(ethers.toUtf8Bytes("registered"));

    await expect(
      registry.connect(registrar).recordInitialOwnership(propId, owner1.address, deedHash, txRef, detailsHash)
    )
      .to.emit(registry, "OwnershipInitialized")
      .and.to.emit(registry, "AuditEventLogged");

    const history = await registry.getOwnershipHistory(propId);
    expect(history.length).to.equal(1);
    expect(history[0].owner).to.equal(owner1.address);
    expect(history[0].previousOwner).to.equal(ethers.ZeroAddress);
    expect(history[0].transferType).to.equal("INITIAL_REGISTRATION");
    expect(await registry.getCurrentOwner(propId)).to.equal(owner1.address);
    expect(await registry.getPropertyByTransaction(txRef)).to.equal(propId);
    expect(await registry.verifyOwnershipChain(propId)).to.equal(true);
    expect(await registry.verifyCurrentOwner(propId, owner1.address)).to.equal(true);
  });

  it("tracks multi-step ownership transfers and verifies full chain continuity", async function () {
    const { registry, registrar, owner1, owner2, owner3 } = await deploy();
    const propId = ethers.keccak256(ethers.toUtf8Bytes("PROP-202"));
    const deed1 = ethers.keccak256(ethers.toUtf8Bytes("deed-1"));
    const deed2 = ethers.keccak256(ethers.toUtf8Bytes("deed-2"));
    const deed3 = ethers.keccak256(ethers.toUtf8Bytes("deed-3"));

    await registry.connect(registrar).recordInitialOwnership(
      propId,
      owner1.address,
      deed1,
      ethers.keccak256(ethers.toUtf8Bytes("tx-1")),
      ethers.keccak256(ethers.toUtf8Bytes("d-1"))
    );

    await expect(
      registry.connect(registrar).recordOwnershipTransfer(
        propId,
        owner2.address,
        "SALE_CONVEYANCE",
        deed2,
        ethers.keccak256(ethers.toUtf8Bytes("tx-2")),
        ethers.keccak256(ethers.toUtf8Bytes("d-2"))
      )
    ).to.emit(registry, "OwnershipTransferred");

    await registry.connect(registrar).recordOwnershipTransfer(
      propId,
      owner3.address,
      "ESCROW_SETTLEMENT",
      deed3,
      ethers.keccak256(ethers.toUtf8Bytes("tx-3")),
      ethers.keccak256(ethers.toUtf8Bytes("d-3"))
    );

    const history = await registry.getOwnershipHistory(propId);
    expect(history.length).to.equal(3);
    expect(history[1].previousOwner).to.equal(owner1.address);
    expect(history[1].owner).to.equal(owner2.address);
    expect(history[2].previousOwner).to.equal(owner2.address);
    expect(history[2].owner).to.equal(owner3.address);

    expect(await registry.getCurrentOwner(propId)).to.equal(owner3.address);
    expect(await registry.verifyCurrentOwner(propId, owner1.address)).to.equal(false);
    expect(await registry.verifyCurrentOwner(propId, owner3.address)).to.equal(true);
    expect(await registry.verifyOwnershipChain(propId)).to.equal(true);
  });

  it("logs audit events and verifies audit entry hashes", async function () {
    const { registry, registrar, owner1 } = await deploy();
    const propId = ethers.keccak256(ethers.toUtf8Bytes("PROP-303"));
    const detailsHash = ethers.keccak256(ethers.toUtf8Bytes("doc-verified-payload"));
    const evidenceHash = ethers.keccak256(ethers.toUtf8Bytes("ipfs-cid-hash"));
    const txRef = ethers.keccak256(ethers.toUtf8Bytes("tx-doc-1"));

    await expect(
      registry.connect(registrar).logAuditEvent(
        propId,
        "DocumentVerified",
        owner1.address,
        "Government Registrar",
        detailsHash,
        evidenceHash,
        txRef
      )
    ).to.emit(registry, "AuditEventLogged");

    const logs = await registry.getAuditHistory(propId);
    expect(logs.length).to.equal(1);
    expect(logs[0].eventType).to.equal("DocumentVerified");
    expect(await registry.verifyAuditHash(propId, 0, detailsHash)).to.equal(true);
    expect(
      await registry.verifyAuditHash(propId, 0, ethers.keccak256(ethers.toUtf8Bytes("tampered")))
    ).to.equal(false);
  });

  it("enforces role permissions and rejects invalid ownership transitions", async function () {
    const { registry, registrar, owner1, other } = await deploy();
    const propId = ethers.keccak256(ethers.toUtf8Bytes("PROP-404"));
    const hash = ethers.keccak256(ethers.toUtf8Bytes("hash"));

    await expect(
      registry.connect(other).recordInitialOwnership(propId, owner1.address, hash, hash, hash)
    ).to.be.reverted;

    await registry.connect(registrar).recordInitialOwnership(propId, owner1.address, hash, hash, hash);

    await expect(
      registry.connect(registrar).recordInitialOwnership(propId, owner1.address, hash, hash, hash)
    ).to.be.revertedWithCustomError(registry, "OwnershipAlreadyInitialized");

    await expect(
      registry.connect(registrar).recordOwnershipTransfer(propId, owner1.address, "SELF", hash, hash, hash)
    ).to.be.revertedWithCustomError(registry, "InvalidPreviousOwner");
  });
});

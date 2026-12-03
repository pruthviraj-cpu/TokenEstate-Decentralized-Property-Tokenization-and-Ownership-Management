import { expect } from "chai";
import { ethers } from "hardhat";

describe("PropertyRegistry", function () {
  async function deploy() {
    const [admin, registrar, owner, other] = await ethers.getSigners();
    const factory = await ethers.getContractFactory("PropertyRegistry");
    const registry = await factory.deploy(admin.address, registrar.address);
    await registry.waitForDeployment();
    return { registry, admin, registrar, owner, other };
  }

  it("assigns admin and registrar roles", async function () {
    const { registry, admin, registrar } = await deploy();
    expect(await registry.hasRole(await registry.DEFAULT_ADMIN_ROLE(), admin.address)).to.equal(true);
    expect(await registry.hasRole(await registry.REGISTRAR_ROLE(), registrar.address)).to.equal(true);
  });

  it("registers and retrieves a property", async function () {
    const { registry, registrar, owner } = await deploy();
    const id = ethers.keccak256(ethers.toUtf8Bytes("PROP-1"));
    const hash = ethers.keccak256(ethers.toUtf8Bytes("metadata"));
    await expect(registry.connect(registrar).registerProperty(id, owner.address, hash)).to.emit(registry, "PropertyRegistered");
    const property = await registry.getProperty(id);
    expect(property.propertyId).to.equal(id);
    expect(property.owner).to.equal(owner.address);
    expect(property.metadataHash).to.equal(hash);
    expect(property.exists).to.equal(true);
    expect(await registry.propertyExists(id)).to.equal(true);
  });

  it("rejects unauthorized registration", async function () {
    const { registry, other, owner } = await deploy();
    const id = ethers.keccak256(ethers.toUtf8Bytes("PROP-1"));
    const hash = ethers.keccak256(ethers.toUtf8Bytes("metadata"));
    await expect(registry.connect(other).registerProperty(id, owner.address, hash)).to.be.reverted;
  });

  it("rejects duplicate property IDs", async function () {
    const { registry, registrar, owner } = await deploy();
    const id = ethers.keccak256(ethers.toUtf8Bytes("PROP-1"));
    const hash = ethers.keccak256(ethers.toUtf8Bytes("metadata"));
    await registry.connect(registrar).registerProperty(id, owner.address, hash);
    await expect(registry.connect(registrar).registerProperty(id, owner.address, hash)).to.be.revertedWithCustomError(registry, "PropertyAlreadyExists");
  });

  it("rejects zero owner and zero property ID", async function () {
    const { registry, registrar } = await deploy();
    const id = ethers.keccak256(ethers.toUtf8Bytes("PROP-1"));
    const hash = ethers.keccak256(ethers.toUtf8Bytes("metadata"));
    await expect(registry.connect(registrar).registerProperty(id, ethers.ZeroAddress, hash)).to.be.revertedWithCustomError(registry, "InvalidOwner");
    await expect(registry.connect(registrar).registerProperty(ethers.ZeroHash, registrar.address, hash)).to.be.revertedWithCustomError(registry, "InvalidPropertyId");
  });

  it("grants and revokes registrar role", async function () {
    const { registry, admin, other, owner } = await deploy();
    const role = await registry.REGISTRAR_ROLE();
    await registry.connect(admin).grantRole(role, other.address);
    expect(await registry.hasRole(role, other.address)).to.equal(true);
    const id = ethers.keccak256(ethers.toUtf8Bytes("PROP-2"));
    const hash = ethers.keccak256(ethers.toUtf8Bytes("metadata"));
    await registry.connect(other).registerProperty(id, owner.address, hash);
    await registry.connect(admin).revokeRole(role, other.address);
    expect(await registry.hasRole(role, other.address)).to.equal(false);
    const id2 = ethers.keccak256(ethers.toUtf8Bytes("PROP-3"));
    await expect(registry.connect(other).registerProperty(id2, owner.address, hash)).to.be.reverted;
  });
});

import { deploySuite, registerParcel, Status, pid } from "./fixtures";
import { loadFixture } from "@nomicfoundation/hardhat-network-helpers";

describe("PropertyRegistry v2 lifecycle", function () {
  it("starts registered and exposes ownerOf/statusOf", async function () {
    const s = await loadFixture(deploySuite);
    const id = await registerParcel(s);
    expect(await s.registry.statusOf(id)).to.equal(Status.Registered);
    expect(await s.registry.ownerOf(id)).to.equal(s.owner.address);
    expect(await s.registry.statusOf(pid("nope"))).to.equal(Status.None);
  });

  it("allows only the documented status transitions", async function () {
    const s = await loadFixture(deploySuite);
    const id = await registerParcel(s);
    const r = s.registry.connect(s.officer);
    await expect(r.setStatus(id, Status.Frozen)).to.be.revertedWithCustomError(s.registry, "InvalidStatusTransition");
    await expect(r.setStatus(id, Status.Registered)).to.be.revertedWithCustomError(s.registry, "InvalidStatusTransition");
    await expect(r.setStatus(id, Status.Verified))
      .to.emit(s.registry, "PropertyStatusChanged")
      .withArgs(id, Status.Registered, Status.Verified, s.officer.address);
    await expect(r.setStatus(id, Status.Registered)).to.be.revertedWithCustomError(s.registry, "InvalidStatusTransition");
    await r.setStatus(id, Status.Frozen);
    await r.setStatus(id, Status.Verified);
    await r.setStatus(id, Status.Revoked);
    for (const next of [Status.Registered, Status.Verified, Status.Frozen, Status.Revoked, Status.None]) {
      await expect(r.setStatus(id, next)).to.be.revertedWithCustomError(s.registry, "InvalidStatusTransition");
    }
    const id2 = await registerParcel(s, "PROP-2");
    await r.setStatus(id2, Status.Revoked);
    expect(await s.registry.statusOf(id2)).to.equal(Status.Revoked);
  });

  it("restricts setStatus to officers and requires existence", async function () {
    const s = await loadFixture(deploySuite);
    const id = await registerParcel(s);
    await expect(s.registry.connect(s.other).setStatus(id, Status.Verified)).to.be.revertedWithCustomError(
      s.registry,
      "AccessControlUnauthorizedAccount",
    );
    await expect(s.registry.connect(s.officer).setStatus(pid("missing"), Status.Verified)).to.be.revertedWithCustomError(
      s.registry,
      "PropertyNotFound",
    );
  });

  it("updateOwner requires conveyancer role and a verified parcel", async function () {
    const s = await loadFixture(deploySuite);
    const id = await registerParcel(s);
    const CONVEYANCER = await s.registry.CONVEYANCER_ROLE();
    await s.registry.grantRole(CONVEYANCER, s.other.address);
    await expect(s.registry.connect(s.owner).updateOwner(id, s.buyer.address)).to.be.revertedWithCustomError(
      s.registry,
      "AccessControlUnauthorizedAccount",
    );
    await expect(s.registry.connect(s.other).updateOwner(id, s.buyer.address)).to.be.revertedWithCustomError(
      s.registry,
      "PropertyNotVerified",
    );
    await s.registry.connect(s.officer).setStatus(id, Status.Verified);
    await expect(s.registry.connect(s.other).updateOwner(id, ethers.ZeroAddress)).to.be.revertedWithCustomError(
      s.registry,
      "InvalidOwner",
    );
    await expect(s.registry.connect(s.other).updateOwner(id, s.buyer.address))
      .to.emit(s.registry, "OwnershipUpdated")
      .withArgs(id, s.owner.address, s.buyer.address);
    expect(await s.registry.ownerOf(id)).to.equal(s.buyer.address);
    expect((await s.registry.getProperty(id)).owner).to.equal(s.buyer.address);
    await expect(s.registry.connect(s.other).updateOwner(pid("missing"), s.buyer.address)).to.be.revertedWithCustomError(
      s.registry,
      "PropertyNotFound",
    );
  });
});

import { expect } from "chai";
import { ethers } from "hardhat";
import { loadFixture } from "@nomicfoundation/hardhat-network-helpers";
import { deploySuite, registerParcel, DocType, h, pid } from "./fixtures";

describe("DocumentRegistry", function () {
  it("anchors a document and emits DocumentAnchored", async function () {
    const s = await loadFixture(deploySuite);
    const id = await registerParcel(s);
    await expect(s.docs.connect(s.officer).anchorDocument(id, h("f1"), h("c1"), DocType.Deed, "bafy1"))
      .to.emit(s.docs, "DocumentAnchored")
      .withArgs(id, h("f1"), h("c1"), DocType.Deed, "bafy1");
    const doc = await s.docs.getDocument(id, h("f1"));
    expect(doc.contentHash).to.equal(h("c1"));
    expect(doc.cid).to.equal("bafy1");
    expect(doc.revoked).to.equal(false);
    expect(await s.docs.isAnchored(id, h("f1"))).to.equal(true);
    expect(await s.docs.isAnchored(id, h("f2"))).to.equal(false);
  });

  it("validates inputs, roles and duplicates", async function () {
    const s = await loadFixture(deploySuite);
    const id = await registerParcel(s);
    const d = s.docs.connect(s.officer);
    await expect(s.docs.connect(s.other).anchorDocument(id, h("f"), h("c"), 0, "x")).to.be.revertedWithCustomError(
      s.docs,
      "AccessControlUnauthorizedAccount",
    );
    await expect(d.anchorDocument(pid("missing"), h("f"), h("c"), 0, "x")).to.be.revertedWithCustomError(s.docs, "PropertyNotFound");
    await expect(d.anchorDocument(id, ethers.ZeroHash, h("c"), 0, "x")).to.be.revertedWithCustomError(s.docs, "InvalidHash");
    await expect(d.anchorDocument(id, h("f"), h("c"), 7, "x")).to.be.revertedWithCustomError(s.docs, "InvalidDocType");
    await d.anchorDocument(id, h("f"), h("c"), 0, "x");
    await expect(d.anchorDocument(id, h("f"), h("c"), 0, "x")).to.be.revertedWithCustomError(s.docs, "DocumentAlreadyAnchored");
  });

  it("requires deed + 7/12 by default and counts per type", async function () {
    const s = await loadFixture(deploySuite);
    const id = await registerParcel(s);
    const d = s.docs.connect(s.officer);
    expect(await s.docs.areAllDocumentsVerified(id)).to.equal(false);
    await d.anchorDocument(id, h("deed1"), h("c"), DocType.Deed, "a");
    await d.anchorDocument(id, h("deed2"), h("c"), DocType.Deed, "b");
    expect(await s.docs.areAllDocumentsVerified(id)).to.equal(false);
    await d.anchorDocument(id, h("712"), h("c"), DocType.SevenTwelve, "c");
    expect(await s.docs.areAllDocumentsVerified(id)).to.equal(true);

    // revoking one of two deeds keeps the requirement satisfied
    await expect(d.revokeDocument(id, h("deed1"), "superseded")).to.emit(s.docs, "DocumentRevoked").withArgs(id, h("deed1"), "superseded");
    expect(await s.docs.isAnchored(id, h("deed1"))).to.equal(false);
    expect(await s.docs.areAllDocumentsVerified(id)).to.equal(true);
    await d.revokeDocument(id, h("deed2"), "forged");
    expect(await s.docs.areAllDocumentsVerified(id)).to.equal(false);
    await expect(d.revokeDocument(id, h("deed2"), "again")).to.be.revertedWithCustomError(s.docs, "DocumentAlreadyRevoked");
    await expect(d.revokeDocument(id, h("none"), "x")).to.be.revertedWithCustomError(s.docs, "DocumentNotFound");
  });

  it("lets the admin change the required mask", async function () {
    const s = await loadFixture(deploySuite);
    const id = await registerParcel(s);
    await expect(s.docs.connect(s.officer).setRequiredTypesMask(1)).to.be.revertedWithCustomError(s.docs, "AccessControlUnauthorizedAccount");
    await expect(s.docs.setRequiredTypesMask(1 << 7)).to.be.revertedWithCustomError(s.docs, "InvalidMask");
    await expect(s.docs.setRequiredTypesMask(1)).to.emit(s.docs, "RequiredTypesMaskChanged").withArgs(3, 1);
    await s.docs.connect(s.officer).anchorDocument(id, h("deed"), h("c"), DocType.Deed, "a");
    expect(await s.docs.areAllDocumentsVerified(id)).to.equal(true);
    await s.docs.setRequiredTypesMask(0);
    expect(await s.docs.areAllDocumentsVerified(pid("anything"))).to.equal(true);
  });
});

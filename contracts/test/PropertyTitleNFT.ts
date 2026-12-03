import { expect } from "chai";
import { ethers } from "hardhat";
import { loadFixture } from "@nomicfoundation/hardhat-network-helpers";
import { deploySuite, registerParcel, verifiedParcel, anchorRequiredDocs, tokenizedParcel, Status } from "./fixtures";

describe("PropertyTitleNFT", function () {
  it("mints a locked 1:1 title to the registry owner", async function () {
    const s = await loadFixture(deploySuite);
    const id = await verifiedParcel(s);
    await anchorRequiredDocs(s, id);
    const tokenId = BigInt(id);
    await expect(s.nft.connect(s.officer).mint(id, "ipfs://meta"))
      .to.emit(s.nft, "Locked")
      .withArgs(tokenId)
      .and.to.emit(s.nft, "TitleMinted")
      .withArgs(id, tokenId, s.owner.address, "ipfs://meta");
    expect(await s.nft.ownerOf(tokenId)).to.equal(s.owner.address);
    expect(await s.nft.tokenURI(tokenId)).to.equal("ipfs://meta");
    expect(await s.nft.locked(tokenId)).to.equal(true);
    await expect(s.nft.locked(123n)).to.be.revertedWithCustomError(s.nft, "ERC721NonexistentToken");
  });

  it("enforces mint preconditions", async function () {
    const s = await loadFixture(deploySuite);
    const id = await registerParcel(s);
    await expect(s.nft.connect(s.other).mint(id, "x")).to.be.revertedWithCustomError(s.nft, "AccessControlUnauthorizedAccount");
    await expect(s.nft.connect(s.officer).mint(id, "x")).to.be.revertedWithCustomError(s.nft, "PropertyNotVerified");
    await s.registry.connect(s.officer).setStatus(id, Status.Verified);
    await expect(s.nft.connect(s.officer).mint(id, "x")).to.be.revertedWithCustomError(s.nft, "DocumentsIncomplete");
    await anchorRequiredDocs(s, id);
    await s.nft.connect(s.officer).mint(id, "x");
    await expect(s.nft.connect(s.officer).mint(id, "x")).to.be.revertedWithCustomError(s.nft, "AlreadyMinted");
  });

  it("blocks holder transfers and approvals-based transfers", async function () {
    const s = await loadFixture(deploySuite);
    const id = await tokenizedParcel(s);
    const tokenId = BigInt(id);
    await expect(s.nft.connect(s.owner).transferFrom(s.owner.address, s.buyer.address, tokenId)).to.be.revertedWithCustomError(
      s.nft,
      "TransferRestricted",
    );
    await expect(
      s.nft.connect(s.owner)["safeTransferFrom(address,address,uint256)"](s.owner.address, s.buyer.address, tokenId),
    ).to.be.revertedWithCustomError(s.nft, "TransferRestricted");
    await s.nft.connect(s.owner).approve(s.other.address, tokenId);
    await expect(s.nft.connect(s.other).transferFrom(s.owner.address, s.other.address, tokenId)).to.be.revertedWithCustomError(
      s.nft,
      "TransferRestricted",
    );
  });

  it("lets only conveyancers convey, with ownership checks", async function () {
    const s = await loadFixture(deploySuite);
    const id = await tokenizedParcel(s);
    const tokenId = BigInt(id);
    await expect(s.nft.connect(s.other).convey(s.owner.address, s.buyer.address, tokenId)).to.be.revertedWithCustomError(
      s.nft,
      "AccessControlUnauthorizedAccount",
    );
    await s.nft.grantRole(await s.nft.CONVEYANCER_ROLE(), s.other.address);
    await expect(s.nft.connect(s.other).convey(s.buyer.address, s.other.address, tokenId)).to.be.revertedWithCustomError(
      s.nft,
      "NotTokenOwner",
    );
    await expect(s.nft.connect(s.other).convey(s.owner.address, ethers.ZeroAddress, tokenId)).to.be.revertedWithCustomError(
      s.nft,
      "ERC721InvalidReceiver",
    );
    await expect(s.nft.connect(s.other).convey(s.owner.address, s.buyer.address, tokenId))
      .to.emit(s.nft, "TitleConveyed")
      .withArgs(tokenId, s.owner.address, s.buyer.address);
    expect(await s.nft.ownerOf(tokenId)).to.equal(s.buyer.address);
  });

  it("burns titles only after registry revocation", async function () {
    const s = await loadFixture(deploySuite);
    const id = await tokenizedParcel(s);
    await expect(s.nft.connect(s.officer).burnRevoked(id)).to.be.revertedWithCustomError(s.nft, "PropertyNotRevoked");
    await s.registry.connect(s.officer).setStatus(id, Status.Revoked);
    await s.nft.connect(s.officer).burnRevoked(id);
    await expect(s.nft.ownerOf(BigInt(id))).to.be.revertedWithCustomError(s.nft, "ERC721NonexistentToken");
  });

  it("advertises ERC-721, ERC-5192 and AccessControl interfaces", async function () {
    const s = await loadFixture(deploySuite);
    expect(await s.nft.supportsInterface("0x80ac58cd")).to.equal(true); // ERC-721
    expect(await s.nft.supportsInterface("0xb45a3c0e")).to.equal(true); // ERC-5192
    expect(await s.nft.supportsInterface("0x7965db0b")).to.equal(true); // AccessControl
    expect(await s.nft.supportsInterface("0x49064906")).to.equal(true); // ERC-4906 (URIStorage)
    expect(await s.nft.supportsInterface("0xffffffff")).to.equal(false);
  });
});

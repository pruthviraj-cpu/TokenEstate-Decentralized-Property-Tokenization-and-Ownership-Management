import { expect } from "chai";
import { ethers } from "hardhat";
import { loadFixture, time } from "@nomicfoundation/hardhat-network-helpers";
import { deploySuite, tokenizedParcel, verifiedParcel, anchorRequiredDocs, DealState, Status, Suite, h } from "./fixtures";

const PRICE = ethers.parseEther("10");
const FEE = (PRICE * 100n) / 10_000n;
const TOTAL = PRICE + FEE;

async function offered(s: Suite) {
  const id = await tokenizedParcel(s);
  await s.escrow.connect(s.buyer).offer(id, PRICE, { value: TOTAL });
  return { id, dealId: 1n };
}

async function approved(s: Suite) {
  const r = await offered(s);
  await s.escrow.connect(s.owner).accept(r.dealId);
  await s.escrow.connect(s.officer).approve(r.dealId);
  return r;
}

async function expectSolvent(s: Suite) {
  const balance = await ethers.provider.getBalance(await s.escrow.getAddress());
  const escrowed = await s.escrow.totalEscrowed();
  const pending = await s.escrow.totalPendingWithdrawals();
  expect(balance).to.equal(escrowed + pending);
}

describe("EscrowManager", function () {
  describe("offer", function () {
    it("locks price + fee and records the deal", async function () {
      const s = await loadFixture(deploySuite);
      const id = await tokenizedParcel(s);
      expect(await s.escrow.quote(PRICE)).to.deep.equal([FEE, TOTAL]);
      const tx = s.escrow.connect(s.buyer).offer(id, PRICE, { value: TOTAL });
      await expect(tx).to.emit(s.escrow, "DealOffered");
      await expect(tx).to.changeEtherBalances([s.buyer, s.escrow], [-TOTAL, TOTAL]);
      const deal = await s.escrow.getDeal(1);
      expect(deal.buyer).to.equal(s.buyer.address);
      expect(deal.seller).to.equal(s.owner.address);
      expect(deal.state).to.equal(DealState.Offered);
      expect(await s.escrow.activeDealOf(id)).to.equal(1n);
      await expectSolvent(s);
    });

    it("rejects bad payments, untradable parcels and duplicates", async function () {
      const s = await loadFixture(deploySuite);
      const e = s.escrow.connect(s.buyer);

      const registeredOnly = await verifiedParcel(s, "VERIFIED-NO-NFT");
      await expect(e.offer(registeredOnly, PRICE, { value: TOTAL })).to.be.revertedWithCustomError(s.escrow, "NotTokenized");

      const id = await tokenizedParcel(s);
      await expect(e.offer(id, 0, { value: 0 })).to.be.revertedWithCustomError(s.escrow, "InvalidPrice");
      await expect(e.offer(id, PRICE, { value: PRICE })).to.be.revertedWithCustomError(s.escrow, "IncorrectPayment");
      await expect(s.escrow.connect(s.owner).offer(id, PRICE, { value: TOTAL })).to.be.revertedWithCustomError(s.escrow, "BuyerIsSeller");
      await e.offer(id, PRICE, { value: TOTAL });
      await expect(s.escrow.connect(s.other).offer(id, PRICE, { value: TOTAL })).to.be.revertedWithCustomError(s.escrow, "ActiveDealExists");

      const frozen = await tokenizedParcel(s, "FROZEN");
      await s.registry.connect(s.officer).setStatus(frozen, Status.Frozen);
      await expect(e.offer(frozen, PRICE, { value: TOTAL })).to.be.revertedWithCustomError(s.escrow, "PropertyNotTradable");
    });

    it("refuses encumbered parcels", async function () {
      const s = await loadFixture(deploySuite);
      const id = await tokenizedParcel(s);
      await s.liens.connect(s.lender).registerLien(id, s.lender.address, h("loan-1"), "bafyloan");
      // registry status is now Frozen; with the lien check alone it would still be refused
      await expect(s.escrow.connect(s.buyer).offer(id, PRICE, { value: TOTAL })).to.be.revertedWithCustomError(
        s.escrow,
        "PropertyNotTradable",
      );
    });

    it("refuses when the lien registry reports encumbrance even if status is verified", async function () {
      const s = await loadFixture(deploySuite);
      const id = await registerAndLienBeforeVerify(s);
      await expect(s.escrow.connect(s.buyer).offer(id, PRICE, { value: TOTAL })).to.be.revertedWithCustomError(
        s.escrow,
        "PropertyEncumbered",
      );
    });
  });

  describe("accept / approve / complete", function () {
    it("settles atomically: NFT, registry and balances agree", async function () {
      const s = await loadFixture(deploySuite);
      const { id, dealId } = await offered(s);

      await expect(s.escrow.connect(s.buyer).accept(dealId)).to.be.revertedWithCustomError(s.escrow, "NotAuthorized");
      await expect(s.escrow.connect(s.officer).approve(dealId)).to.be.revertedWithCustomError(s.escrow, "InvalidState");
      await expect(s.escrow.connect(s.owner).accept(dealId)).to.emit(s.escrow, "DealAccepted").withArgs(dealId, id, s.owner.address);
      await expect(s.escrow.connect(s.owner).approve(dealId)).to.be.revertedWithCustomError(s.escrow, "AccessControlUnauthorizedAccount");
      await expect(s.escrow.connect(s.other).complete(dealId)).to.be.revertedWithCustomError(s.escrow, "InvalidState");
      await expect(s.escrow.connect(s.officer).approve(dealId)).to.emit(s.escrow, "DealApproved").withArgs(dealId, id, s.officer.address);

      await expect(s.escrow.connect(s.other).complete(dealId))
        .to.emit(s.escrow, "DealCompleted")
        .withArgs(dealId, id, s.buyer.address, s.owner.address, PRICE, FEE)
        .and.to.emit(s.registry, "OwnershipUpdated")
        .withArgs(id, s.owner.address, s.buyer.address);

      expect(await s.nft.ownerOf(BigInt(id))).to.equal(s.buyer.address);
      expect(await s.registry.ownerOf(id)).to.equal(s.buyer.address);
      expect(await s.escrow.pendingWithdrawals(s.owner.address)).to.equal(PRICE);
      expect(await s.escrow.pendingWithdrawals(s.treasury.address)).to.equal(FEE);
      expect(await s.escrow.activeDealOf(id)).to.equal(0n);
      expect((await s.escrow.getDeal(dealId)).state).to.equal(DealState.Completed);
      await expectSolvent(s);

      await expect(s.escrow.connect(s.owner).withdraw()).to.changeEtherBalance(s.owner, PRICE);
      await expect(s.escrow.connect(s.treasury).withdraw()).to.changeEtherBalance(s.treasury, FEE);
      await expect(s.escrow.connect(s.owner).withdraw()).to.be.revertedWithCustomError(s.escrow, "NothingToWithdraw");
      expect(await ethers.provider.getBalance(await s.escrow.getAddress())).to.equal(0n);
      await expect(s.escrow.connect(s.other).complete(dealId)).to.be.revertedWithCustomError(s.escrow, "InvalidState");
    });

    it("the new owner can resell to someone else", async function () {
      const s = await loadFixture(deploySuite);
      const { id, dealId } = await approved(s);
      await s.escrow.complete(dealId);
      await s.escrow.connect(s.other).offer(id, PRICE, { value: TOTAL });
      await s.escrow.connect(s.buyer).accept(2);
      await s.escrow.connect(s.officer).approve(2);
      await s.escrow.complete(2);
      expect(await s.nft.ownerOf(BigInt(id))).to.equal(s.other.address);
      expect(await s.registry.ownerOf(id)).to.equal(s.other.address);
      await expectSolvent(s);
    });

    it("blocks completion when the parcel is frozen after approval", async function () {
      const s = await loadFixture(deploySuite);
      const { id, dealId } = await approved(s);
      await s.liens.connect(s.officer).fileCaveat(id, s.other.address, "bafydispute");
      expect(await s.registry.statusOf(id)).to.equal(Status.Frozen);
      await expect(s.escrow.complete(dealId)).to.be.revertedWithCustomError(s.escrow, "PropertyNotTradable");
      // dismissing the caveat unfreezes and the deal can settle
      await s.liens.connect(s.officer).resolveCaveat(1, false);
      await s.escrow.complete(dealId);
      expect(await s.registry.ownerOf(id)).to.equal(s.buyer.address);
    });
  });

  describe("cancel / expire", function () {
    it("lets parties cancel before approval and refunds the buyer", async function () {
      const s = await loadFixture(deploySuite);
      const { id, dealId } = await offered(s);
      await expect(s.escrow.connect(s.other).cancel(dealId)).to.be.revertedWithCustomError(s.escrow, "NotAuthorized");
      await expect(s.escrow.connect(s.owner).cancel(dealId)).to.emit(s.escrow, "DealCancelled").withArgs(dealId, id, s.owner.address);
      expect(await s.escrow.pendingWithdrawals(s.buyer.address)).to.equal(TOTAL);
      expect(await s.escrow.activeDealOf(id)).to.equal(0n);
      await expectSolvent(s);
      await expect(s.escrow.connect(s.buyer).withdraw()).to.changeEtherBalance(s.buyer, TOTAL);
      await expect(s.escrow.connect(s.buyer).cancel(dealId)).to.be.revertedWithCustomError(s.escrow, "InvalidState");
    });

    it("only officers cancel approved deals", async function () {
      const s = await loadFixture(deploySuite);
      const { dealId } = await approved(s);
      await expect(s.escrow.connect(s.buyer).cancel(dealId)).to.be.revertedWithCustomError(s.escrow, "NotAuthorized");
      await s.escrow.connect(s.officer).cancel(dealId);
      expect((await s.escrow.getDeal(dealId)).state).to.equal(DealState.Cancelled);
      await expectSolvent(s);
    });

    it("expires stale deals after the TTL", async function () {
      const s = await loadFixture(deploySuite);
      const { id, dealId } = await offered(s);
      await expect(s.escrow.expire(dealId)).to.be.revertedWithCustomError(s.escrow, "DealNotExpired");
      await time.increase(14 * 24 * 3600 + 1);
      await expect(s.escrow.connect(s.owner).accept(dealId)).to.be.revertedWithCustomError(s.escrow, "DealExpired");
      await expect(s.escrow.connect(s.other).expire(dealId)).to.emit(s.escrow, "DealLapsed").withArgs(dealId, id);
      expect(await s.escrow.pendingWithdrawals(s.buyer.address)).to.equal(TOTAL);
      await expect(s.escrow.expire(dealId)).to.be.revertedWithCustomError(s.escrow, "InvalidState");
      await expectSolvent(s);
    });

    it("blocks completion of an approved deal after the deadline", async function () {
      const s = await loadFixture(deploySuite);
      const { dealId } = await approved(s);
      await time.increase(14 * 24 * 3600 + 1);
      await expect(s.escrow.complete(dealId)).to.be.revertedWithCustomError(s.escrow, "DealExpired");
      await s.escrow.expire(dealId);
      await expectSolvent(s);
    });
  });

  describe("admin & safety", function () {
    it("pauses trading but never withdrawals", async function () {
      const s = await loadFixture(deploySuite);
      const { dealId } = await offered(s);
      await s.escrow.connect(s.owner).cancel(dealId);
      await expect(s.escrow.connect(s.buyer).pause()).to.be.revertedWithCustomError(s.escrow, "AccessControlUnauthorizedAccount");
      await s.escrow.pause();
      const id2 = await tokenizedParcel(s, "PROP-2");
      await expect(s.escrow.connect(s.buyer).offer(id2, PRICE, { value: TOTAL })).to.be.revertedWithCustomError(s.escrow, "EnforcedPause");
      await expect(s.escrow.connect(s.buyer).withdraw()).to.changeEtherBalance(s.buyer, TOTAL);
      await s.escrow.unpause();
      await s.escrow.connect(s.buyer).offer(id2, PRICE, { value: TOTAL });
    });

    it("validates admin setters", async function () {
      const s = await loadFixture(deploySuite);
      await expect(s.escrow.setFeeBps(501)).to.be.revertedWithCustomError(s.escrow, "FeeTooHigh");
      await expect(s.escrow.setFeeBps(250)).to.emit(s.escrow, "FeeChanged").withArgs(250);
      expect((await s.escrow.quote(10_000n))[0]).to.equal(250n);
      await expect(s.escrow.setDealTtl(60)).to.be.revertedWithCustomError(s.escrow, "InvalidTtl");
      await expect(s.escrow.setDealTtl(3600)).to.emit(s.escrow, "DealTtlChanged").withArgs(3600);
      await expect(s.escrow.setTreasury(ethers.ZeroAddress)).to.be.revertedWithCustomError(s.escrow, "InvalidAddress");
      await expect(s.escrow.setTreasury(s.other.address)).to.emit(s.escrow, "TreasuryChanged").withArgs(s.other.address);
      await expect(s.escrow.setLienRegistry(ethers.ZeroAddress)).to.emit(s.escrow, "LienRegistryChanged");
      await expect(s.escrow.connect(s.other).setFeeBps(1)).to.be.revertedWithCustomError(s.escrow, "AccessControlUnauthorizedAccount");
    });

    it("rejects zero addresses in the constructor", async function () {
      const s = await loadFixture(deploySuite);
      const F = await ethers.getContractFactory("EscrowManager");
      await expect(F.deploy(ethers.ZeroAddress, await s.registry.getAddress(), await s.nft.getAddress(), s.treasury.address)).to.be.revertedWithCustomError(
        s.escrow,
        "InvalidAddress",
      );
    });

    it("defeats re-entrancy through withdraw", async function () {
      const s = await loadFixture(deploySuite);
      const id = await tokenizedParcel(s);
      const attacker = await (await ethers.getContractFactory("ReentrantBuyer")).deploy(await s.escrow.getAddress());
      await attacker.makeOffer(id, PRICE, { value: TOTAL });
      await attacker.cancelDeal(1);
      await expect(attacker.pull()).to.be.revertedWithCustomError(s.escrow, "WithdrawFailed");
      expect(await s.escrow.pendingWithdrawals(await attacker.getAddress())).to.equal(TOTAL);
      await expectSolvent(s);
    });
  });

  describe("invariants under random operation sequences", function () {
    it("keeps the escrow solvent and title/registry ownership consistent", async function () {
      const s = await loadFixture(deploySuite);
      const signers = await ethers.getSigners();
      const traders = [s.owner, s.buyer, s.other, signers[8], signers[9]];
      const parcels: string[] = [];
      for (let i = 0; i < 3; i++) parcels.push(await tokenizedParcel(s, `FUZZ-${i}`));

      // deterministic PRNG so failures are reproducible
      let seed = 0x5eed;
      const rnd = (n: number) => {
        seed = (seed * 1103515245 + 12345) & 0x7fffffff;
        return seed % n;
      };

      for (let step = 0; step < 120; step++) {
        const op = rnd(7);
        const parcel = parcels[rnd(parcels.length)];
        const dealId = await s.escrow.activeDealOf(parcel);
        const actor = traders[rnd(traders.length)];
        try {
          if (op === 0) {
            const price = ethers.parseEther(String(1 + rnd(5)));
            const [, total] = await s.escrow.quote(price);
            await s.escrow.connect(actor).offer(parcel, price, { value: total });
          } else if (op === 1 && dealId) {
            const d = await s.escrow.getDeal(dealId);
            await s.escrow.connect(traders.find((t) => t.address === d.seller) ?? actor).accept(dealId);
          } else if (op === 2 && dealId) {
            await s.escrow.connect(s.officer).approve(dealId);
          } else if (op === 3 && dealId) {
            await s.escrow.connect(actor).complete(dealId);
          } else if (op === 4 && dealId) {
            await s.escrow.connect(rnd(2) ? actor : s.officer).cancel(dealId);
          } else if (op === 5) {
            await s.escrow.connect(actor).withdraw();
          } else if (op === 6) {
            await time.increase(rnd(4) * 5 * 24 * 3600);
            if (dealId) await s.escrow.connect(actor).expire(dealId);
          }
        } catch {
          // reverts are expected for invalid random operations
        }

        await expectSolvent(s);
        for (const p of parcels) {
          expect(await s.nft.ownerOf(BigInt(p))).to.equal(await s.registry.ownerOf(p));
          const active = await s.escrow.activeDealOf(p);
          if (active) {
            const st = (await s.escrow.getDeal(active)).state;
            expect([DealState.Offered, DealState.Accepted, DealState.Approved]).to.include(Number(st));
          }
        }
      }
    });
  });
});

/** A lien registered while the parcel is only Registered does not freeze it; the escrow's
 *  own lien check must still block trading after verification. */
async function registerAndLienBeforeVerify(s: Suite) {
  const { pid } = await import("./fixtures");
  const id = pid("LIEN-BEFORE-VERIFY");
  await s.registry.connect(s.registrar).registerProperty(id, s.owner.address, h("m"));
  await s.liens.connect(s.lender).registerLien(id, s.lender.address, h("loan"), "bafy");
  expect(await s.registry.statusOf(id)).to.equal(Status.Registered);
  await s.registry.connect(s.officer).setStatus(id, Status.Verified);
  await anchorRequiredDocs(s, id);
  await s.nft.connect(s.officer).mint(id, "ipfs://x");
  return id;
}

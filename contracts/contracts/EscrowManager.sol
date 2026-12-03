// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {Pausable} from "@openzeppelin/contracts/utils/Pausable.sol";
import {IPropertyRegistry, IPropertyTitleNFT, ILienRegistry} from "./interfaces/IPropertyRegistry.sol";

/// @title EscrowManager
/// @notice Registrar-gated property conveyance. The buyer locks price + fee, the seller
///         accepts, an officer approves, and `complete` atomically moves the title NFT,
///         updates the registry owner and credits the seller (pull payments).
contract EscrowManager is AccessControl, ReentrancyGuard, Pausable {
    bytes32 public constant OFFICER_ROLE = keccak256("OFFICER_ROLE");

    uint8 private constant STATUS_VERIFIED = 2;
    uint16 public constant MAX_FEE_BPS = 500;

    enum State {
        None,
        Offered,
        Accepted,
        Approved,
        Completed,
        Cancelled,
        Expired
    }

    struct Deal {
        bytes32 propertyId;
        address buyer;
        address seller;
        uint128 price;
        uint128 fee;
        uint64 createdAt;
        uint64 deadline;
        State state;
    }

    IPropertyRegistry public immutable registry;
    IPropertyTitleNFT public immutable titleNft;
    ILienRegistry public lienRegistry;
    address public treasury;
    uint16 public feeBps = 100;
    uint64 public dealTtl = 14 days;

    uint256 public nextDealId = 1;
    mapping(uint256 => Deal) private deals;
    mapping(bytes32 => uint256) public activeDealOf;
    mapping(address => uint256) public pendingWithdrawals;
    /// @dev Sum of all deposits still held for open deals (for invariant checks).
    uint256 public totalEscrowed;
    uint256 public totalPendingWithdrawals;

    error InvalidAddress();
    error InvalidPrice();
    error IncorrectPayment(uint256 expected, uint256 received);
    error PropertyNotTradable(bytes32 propertyId);
    error PropertyEncumbered(bytes32 propertyId);
    error NotTokenized(bytes32 propertyId);
    error SellerMismatch(address registryOwner, address tokenOwner);
    error BuyerIsSeller();
    error ActiveDealExists(bytes32 propertyId, uint256 dealId);
    error InvalidState(uint256 dealId, State state);
    error NotAuthorized();
    error DealExpired(uint256 dealId);
    error DealNotExpired(uint256 dealId);
    error NothingToWithdraw();
    error WithdrawFailed();
    error FeeTooHigh(uint16 feeBps);
    error InvalidTtl();

    event DealOffered(
        uint256 indexed dealId,
        bytes32 indexed propertyId,
        address indexed buyer,
        address seller,
        uint256 price,
        uint256 fee,
        uint64 deadline
    );
    event DealAccepted(uint256 indexed dealId, bytes32 indexed propertyId, address indexed seller);
    event DealApproved(uint256 indexed dealId, bytes32 indexed propertyId, address indexed officer);
    event DealCompleted(
        uint256 indexed dealId,
        bytes32 indexed propertyId,
        address indexed buyer,
        address seller,
        uint256 price,
        uint256 fee
    );
    event DealCancelled(uint256 indexed dealId, bytes32 indexed propertyId, address indexed by);
    event DealLapsed(uint256 indexed dealId, bytes32 indexed propertyId);
    event Withdrawn(address indexed account, uint256 amount);
    event FeeChanged(uint16 feeBps);
    event DealTtlChanged(uint64 dealTtl);
    event TreasuryChanged(address treasury);
    event LienRegistryChanged(address lienRegistry);

    constructor(address admin, IPropertyRegistry registry_, IPropertyTitleNFT titleNft_, address treasury_) {
        if (admin == address(0) || treasury_ == address(0)) revert InvalidAddress();
        registry = registry_;
        titleNft = titleNft_;
        treasury = treasury_;
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
    }

    // ------------------------------------------------------------------ deal flow

    function quote(uint256 price) public view returns (uint256 fee, uint256 total) {
        fee = (price * feeBps) / 10_000;
        total = price + fee;
    }

    function offer(bytes32 propertyId, uint128 price) external payable whenNotPaused returns (uint256 dealId) {
        if (price == 0) revert InvalidPrice();
        (uint256 fee, uint256 total) = quote(price);
        if (msg.value != total) revert IncorrectPayment(total, msg.value);
        address seller = _requireTradable(propertyId);
        if (msg.sender == seller) revert BuyerIsSeller();
        uint256 existing = activeDealOf[propertyId];
        if (existing != 0) revert ActiveDealExists(propertyId, existing);

        dealId = nextDealId++;
        uint64 deadline = uint64(block.timestamp) + dealTtl;
        deals[dealId] = Deal(propertyId, msg.sender, seller, price, uint128(fee), uint64(block.timestamp), deadline, State.Offered);
        activeDealOf[propertyId] = dealId;
        totalEscrowed += total;
        emit DealOffered(dealId, propertyId, msg.sender, seller, price, fee, deadline);
    }

    function accept(uint256 dealId) external whenNotPaused {
        Deal storage deal = _requireState(dealId, State.Offered);
        _requireNotExpired(dealId, deal);
        if (msg.sender != deal.seller || registry.ownerOf(deal.propertyId) != deal.seller) revert NotAuthorized();
        deal.state = State.Accepted;
        emit DealAccepted(dealId, deal.propertyId, msg.sender);
    }

    function approve(uint256 dealId) external whenNotPaused onlyRole(OFFICER_ROLE) {
        Deal storage deal = _requireState(dealId, State.Accepted);
        _requireNotExpired(dealId, deal);
        deal.state = State.Approved;
        emit DealApproved(dealId, deal.propertyId, msg.sender);
    }

    function complete(uint256 dealId) external nonReentrant whenNotPaused {
        Deal storage deal = _requireState(dealId, State.Approved);
        _requireNotExpired(dealId, deal);
        address seller = _requireTradable(deal.propertyId);
        if (seller != deal.seller) revert SellerMismatch(seller, deal.seller);

        deal.state = State.Completed;
        activeDealOf[deal.propertyId] = 0;
        uint256 total = uint256(deal.price) + deal.fee;
        totalEscrowed -= total;
        pendingWithdrawals[deal.seller] += deal.price;
        pendingWithdrawals[treasury] += deal.fee;
        totalPendingWithdrawals += total;

        titleNft.convey(deal.seller, deal.buyer, uint256(deal.propertyId));
        registry.updateOwner(deal.propertyId, deal.buyer);
        emit DealCompleted(dealId, deal.propertyId, deal.buyer, deal.seller, deal.price, deal.fee);
    }

    /// @notice Buyer or seller may cancel before officer approval; an officer may cancel any open deal.
    function cancel(uint256 dealId) external {
        Deal storage deal = deals[dealId];
        State s = deal.state;
        bool isParty = msg.sender == deal.buyer || msg.sender == deal.seller;
        bool isOfficer = hasRole(OFFICER_ROLE, msg.sender);
        if (s == State.Offered || s == State.Accepted) {
            if (!isParty && !isOfficer) revert NotAuthorized();
        } else if (s == State.Approved) {
            if (!isOfficer) revert NotAuthorized();
        } else {
            revert InvalidState(dealId, s);
        }
        deal.state = State.Cancelled;
        _refund(deal);
        emit DealCancelled(dealId, deal.propertyId, msg.sender);
    }

    /// @notice Anyone can expire a stale open deal after its deadline; the buyer is refunded.
    function expire(uint256 dealId) external {
        Deal storage deal = deals[dealId];
        State s = deal.state;
        if (s != State.Offered && s != State.Accepted && s != State.Approved) revert InvalidState(dealId, s);
        if (block.timestamp <= deal.deadline) revert DealNotExpired(dealId);
        deal.state = State.Expired;
        _refund(deal);
        emit DealLapsed(dealId, deal.propertyId);
    }

    /// @notice Pull-payment withdrawal. Deliberately available while paused.
    function withdraw() external nonReentrant {
        uint256 amount = pendingWithdrawals[msg.sender];
        if (amount == 0) revert NothingToWithdraw();
        pendingWithdrawals[msg.sender] = 0;
        totalPendingWithdrawals -= amount;
        (bool ok, ) = payable(msg.sender).call{value: amount}("");
        if (!ok) revert WithdrawFailed();
        emit Withdrawn(msg.sender, amount);
    }

    // ------------------------------------------------------------------ views

    function getDeal(uint256 dealId) external view returns (Deal memory) {
        return deals[dealId];
    }

    // ------------------------------------------------------------------ admin

    function setFeeBps(uint16 newFeeBps) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (newFeeBps > MAX_FEE_BPS) revert FeeTooHigh(newFeeBps);
        feeBps = newFeeBps;
        emit FeeChanged(newFeeBps);
    }

    function setDealTtl(uint64 newTtl) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (newTtl < 1 hours || newTtl > 365 days) revert InvalidTtl();
        dealTtl = newTtl;
        emit DealTtlChanged(newTtl);
    }

    function setTreasury(address newTreasury) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (newTreasury == address(0)) revert InvalidAddress();
        treasury = newTreasury;
        emit TreasuryChanged(newTreasury);
    }

    function setLienRegistry(ILienRegistry newLienRegistry) external onlyRole(DEFAULT_ADMIN_ROLE) {
        lienRegistry = newLienRegistry;
        emit LienRegistryChanged(address(newLienRegistry));
    }

    function pause() external onlyRole(DEFAULT_ADMIN_ROLE) {
        _pause();
    }

    function unpause() external onlyRole(DEFAULT_ADMIN_ROLE) {
        _unpause();
    }

    // ------------------------------------------------------------------ internals

    function _requireTradable(bytes32 propertyId) private view returns (address seller) {
        if (registry.statusOf(propertyId) != STATUS_VERIFIED) revert PropertyNotTradable(propertyId);
        if (address(lienRegistry) != address(0) && lienRegistry.isEncumbered(propertyId)) {
            revert PropertyEncumbered(propertyId);
        }
        seller = registry.ownerOf(propertyId);
        address tokenOwner;
        try titleNft.ownerOf(uint256(propertyId)) returns (address o) {
            tokenOwner = o;
        } catch {
            revert NotTokenized(propertyId);
        }
        if (tokenOwner != seller) revert SellerMismatch(seller, tokenOwner);
    }

    function _requireState(uint256 dealId, State expected) private view returns (Deal storage deal) {
        deal = deals[dealId];
        if (deal.state != expected) revert InvalidState(dealId, deal.state);
    }

    function _requireNotExpired(uint256 dealId, Deal storage deal) private view {
        if (block.timestamp > deal.deadline) revert DealExpired(dealId);
    }

    function _refund(Deal storage deal) private {
        if (activeDealOf[deal.propertyId] != 0) activeDealOf[deal.propertyId] = 0;
        uint256 total = uint256(deal.price) + deal.fee;
        totalEscrowed -= total;
        pendingWithdrawals[deal.buyer] += total;
        totalPendingWithdrawals += total;
    }
}

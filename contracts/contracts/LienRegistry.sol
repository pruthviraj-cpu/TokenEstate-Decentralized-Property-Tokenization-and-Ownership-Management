// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {IPropertyRegistry} from "./interfaces/IPropertyRegistry.sol";

/// @title LienRegistry
/// @notice On-chain encumbrance register. Lenders record liens (mortgages) and anyone can
///         file a caveat (dispute). While any lien or open caveat exists the parcel is
///         encumbered: a Verified parcel is moved to Frozen and escrow refuses to trade it.
contract LienRegistry is AccessControl {
    /// @dev Held by the platform relayer, which records liens/caveats on behalf of
    ///      authenticated users. Lender wallets may also hold LENDER_ROLE directly.
    bytes32 public constant RECORDER_ROLE = keccak256("RECORDER_ROLE");
    bytes32 public constant LENDER_ROLE = keccak256("LENDER_ROLE");
    bytes32 public constant OFFICER_ROLE = keccak256("OFFICER_ROLE");

    uint8 private constant STATUS_VERIFIED = 2;
    uint8 private constant STATUS_FROZEN = 3;
    uint8 private constant STATUS_REVOKED = 4;

    enum CaveatState {
        None,
        Open,
        Upheld,
        Dismissed
    }

    struct Lien {
        bytes32 propertyId;
        address lender;
        bytes32 referenceHash;
        string cid;
        uint64 createdAt;
        bool active;
    }

    struct Caveat {
        bytes32 propertyId;
        address filer;
        string cid;
        uint64 createdAt;
        CaveatState state;
    }

    IPropertyRegistry public immutable registry;
    uint256 public nextLienId = 1;
    uint256 public nextCaveatId = 1;
    mapping(uint256 => Lien) private liens;
    mapping(uint256 => Caveat) private caveats;
    mapping(bytes32 => uint256) public activeEncumbrances;

    error PropertyNotFound(bytes32 propertyId);
    error InvalidAddress();
    error NotAuthorized();
    error LienNotActive(uint256 lienId);
    error CaveatNotOpen(uint256 caveatId);

    event LienRegistered(uint256 indexed lienId, bytes32 indexed propertyId, address indexed lender, bytes32 referenceHash, string cid);
    event LienReleased(uint256 indexed lienId, bytes32 indexed propertyId, address indexed by);
    event CaveatFiled(uint256 indexed caveatId, bytes32 indexed propertyId, address indexed filer, string cid);
    event CaveatResolved(uint256 indexed caveatId, bytes32 indexed propertyId, bool upheld, address indexed officer);

    constructor(address admin, IPropertyRegistry registry_) {
        if (admin == address(0)) revert InvalidAddress();
        registry = registry_;
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
    }

    // ------------------------------------------------------------------ liens

    function registerLien(bytes32 propertyId, address lender, bytes32 referenceHash, string calldata cid)
        external
        returns (uint256 lienId)
    {
        bool recorder = hasRole(RECORDER_ROLE, msg.sender);
        if (!recorder) {
            if (!hasRole(LENDER_ROLE, msg.sender) || lender != msg.sender) revert NotAuthorized();
        }
        if (lender == address(0)) revert InvalidAddress();
        if (!registry.propertyExists(propertyId)) revert PropertyNotFound(propertyId);

        lienId = nextLienId++;
        liens[lienId] = Lien(propertyId, lender, referenceHash, cid, uint64(block.timestamp), true);
        emit LienRegistered(lienId, propertyId, lender, referenceHash, cid);
        _increment(propertyId);
    }

    function releaseLien(uint256 lienId) external {
        Lien storage lien = liens[lienId];
        if (!lien.active) revert LienNotActive(lienId);
        if (!hasRole(RECORDER_ROLE, msg.sender) && msg.sender != lien.lender) revert NotAuthorized();
        lien.active = false;
        emit LienReleased(lienId, lien.propertyId, msg.sender);
        _decrement(lien.propertyId);
    }

    // ------------------------------------------------------------------ caveats

    /// @notice A recorder may file for any `filer`; anyone else files for themselves.
    function fileCaveat(bytes32 propertyId, address filer, string calldata cid) external returns (uint256 caveatId) {
        if (!hasRole(RECORDER_ROLE, msg.sender) && filer != msg.sender) revert NotAuthorized();
        if (filer == address(0)) revert InvalidAddress();
        if (!registry.propertyExists(propertyId)) revert PropertyNotFound(propertyId);

        caveatId = nextCaveatId++;
        caveats[caveatId] = Caveat(propertyId, filer, cid, uint64(block.timestamp), CaveatState.Open);
        emit CaveatFiled(caveatId, propertyId, filer, cid);
        _increment(propertyId);
    }

    /// @notice Dismissed caveats lift the encumbrance. An upheld caveat revokes the title.
    function resolveCaveat(uint256 caveatId, bool upheld) external onlyRole(OFFICER_ROLE) {
        Caveat storage caveat = caveats[caveatId];
        if (caveat.state != CaveatState.Open) revert CaveatNotOpen(caveatId);
        caveat.state = upheld ? CaveatState.Upheld : CaveatState.Dismissed;
        emit CaveatResolved(caveatId, caveat.propertyId, upheld, msg.sender);
        if (upheld && registry.statusOf(caveat.propertyId) != STATUS_REVOKED) {
            registry.setStatus(caveat.propertyId, STATUS_REVOKED);
        }
        _decrement(caveat.propertyId);
    }

    // ------------------------------------------------------------------ views

    function isEncumbered(bytes32 propertyId) external view returns (bool) {
        return activeEncumbrances[propertyId] > 0;
    }

    function getLien(uint256 lienId) external view returns (Lien memory) {
        return liens[lienId];
    }

    function getCaveat(uint256 caveatId) external view returns (Caveat memory) {
        return caveats[caveatId];
    }

    // ------------------------------------------------------------------ internals

    function _increment(bytes32 propertyId) private {
        activeEncumbrances[propertyId] += 1;
        if (activeEncumbrances[propertyId] == 1 && registry.statusOf(propertyId) == STATUS_VERIFIED) {
            registry.setStatus(propertyId, STATUS_FROZEN);
        }
    }

    function _decrement(bytes32 propertyId) private {
        activeEncumbrances[propertyId] -= 1;
        if (activeEncumbrances[propertyId] == 0 && registry.statusOf(propertyId) == STATUS_FROZEN) {
            registry.setStatus(propertyId, STATUS_VERIFIED);
        }
    }
}

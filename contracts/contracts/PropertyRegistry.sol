// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";

/// @title PropertyRegistry (v2)
/// @notice Tamper-evident registry of land parcels. Stores the canonical metadata hash,
///         the current owner wallet and a lifecycle status for every parcel.
/// @dev `registerProperty`, `getProperty` and the `PropertyRegistered` event are kept
///      byte-for-byte compatible with v1 so existing backend parsers keep working.
contract PropertyRegistry is AccessControl {
    bytes32 public constant REGISTRAR_ROLE = keccak256("REGISTRAR_ROLE");
    bytes32 public constant OFFICER_ROLE = keccak256("OFFICER_ROLE");
    bytes32 public constant CONVEYANCER_ROLE = keccak256("CONVEYANCER_ROLE");

    enum Status {
        None,
        Registered,
        Verified,
        Frozen,
        Revoked
    }

    struct Property {
        bytes32 propertyId;
        address owner;
        bytes32 metadataHash;
        uint256 registeredAt;
        bool exists;
    }

    mapping(bytes32 => Property) private properties;
    mapping(bytes32 => Status) private statuses;

    error InvalidPropertyId();
    error InvalidOwner();
    error PropertyAlreadyExists(bytes32 propertyId);
    error PropertyNotFound(bytes32 propertyId);
    error InvalidStatusTransition(Status from, Status to);
    error PropertyNotVerified(bytes32 propertyId, Status status);

    event PropertyRegistered(
        bytes32 indexed propertyId,
        address indexed owner,
        bytes32 metadataHash,
        uint256 registeredAt
    );
    event PropertyStatusChanged(bytes32 indexed propertyId, Status from, Status to, address indexed by);
    event OwnershipUpdated(bytes32 indexed propertyId, address indexed from, address indexed to);

    constructor(address admin, address registrar) {
        if (admin == address(0) || registrar == address(0)) revert InvalidOwner();
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(REGISTRAR_ROLE, registrar);
    }

    function registerProperty(bytes32 propertyId, address owner, bytes32 metadataHash)
        external
        onlyRole(REGISTRAR_ROLE)
    {
        if (propertyId == bytes32(0)) revert InvalidPropertyId();
        if (owner == address(0)) revert InvalidOwner();
        if (properties[propertyId].exists) revert PropertyAlreadyExists(propertyId);

        uint256 timestamp = block.timestamp;
        properties[propertyId] = Property(propertyId, owner, metadataHash, timestamp, true);
        statuses[propertyId] = Status.Registered;
        emit PropertyRegistered(propertyId, owner, metadataHash, timestamp);
    }

    /// @notice Officer lifecycle transitions.
    ///         Registered -> Verified | Revoked
    ///         Verified   -> Frozen | Revoked
    ///         Frozen     -> Verified | Revoked
    function setStatus(bytes32 propertyId, Status newStatus) external onlyRole(OFFICER_ROLE) {
        Status current = _requireExists(propertyId);
        if (!_isAllowed(current, newStatus)) revert InvalidStatusTransition(current, newStatus);
        statuses[propertyId] = newStatus;
        emit PropertyStatusChanged(propertyId, current, newStatus, msg.sender);
    }

    /// @notice Called by the escrow contract when a sale settles.
    function updateOwner(bytes32 propertyId, address newOwner) external onlyRole(CONVEYANCER_ROLE) {
        Status current = _requireExists(propertyId);
        if (current != Status.Verified) revert PropertyNotVerified(propertyId, current);
        if (newOwner == address(0)) revert InvalidOwner();
        address previous = properties[propertyId].owner;
        properties[propertyId].owner = newOwner;
        emit OwnershipUpdated(propertyId, previous, newOwner);
    }

    function getProperty(bytes32 propertyId) external view returns (Property memory) {
        return properties[propertyId];
    }

    function propertyExists(bytes32 propertyId) external view returns (bool) {
        return properties[propertyId].exists;
    }

    function ownerOf(bytes32 propertyId) external view returns (address) {
        return properties[propertyId].owner;
    }

    function statusOf(bytes32 propertyId) external view returns (Status) {
        return statuses[propertyId];
    }

    function _requireExists(bytes32 propertyId) private view returns (Status) {
        if (!properties[propertyId].exists) revert PropertyNotFound(propertyId);
        return statuses[propertyId];
    }

    function _isAllowed(Status from, Status to) private pure returns (bool) {
        if (from == Status.Registered) return to == Status.Verified || to == Status.Revoked;
        if (from == Status.Verified) return to == Status.Frozen || to == Status.Revoked;
        if (from == Status.Frozen) return to == Status.Verified || to == Status.Revoked;
        return false;
    }
}

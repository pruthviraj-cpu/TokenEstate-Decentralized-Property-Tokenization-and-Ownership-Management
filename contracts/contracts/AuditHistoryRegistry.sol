// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";

/**
 * @title AuditHistoryRegistry
 * @notice Stores immutable on-chain audit events, transaction references,
 *         chronological ownership history, and cryptographic chain verification
 *         for tokenized real estate parcels.
 */
contract AuditHistoryRegistry is AccessControl {
    bytes32 public constant REGISTRAR_ROLE = keccak256("REGISTRAR_ROLE");
    bytes32 public constant AUDITOR_ROLE = keccak256("AUDITOR_ROLE");

    struct OwnershipRecord {
        address owner;
        address previousOwner;
        uint256 acquiredAt;
        uint256 blockNumber;
        bytes32 transactionRef;
        bytes32 deedHash;
        string transferType;
    }

    struct AuditEntry {
        bytes32 eventId;
        bytes32 propertyId;
        string eventType;
        address actor;
        string role;
        bytes32 detailsHash;
        bytes32 evidenceHash;
        uint256 blockNumber;
        uint256 timestamp;
    }

    mapping(bytes32 => OwnershipRecord[]) private ownershipHistory;
    mapping(bytes32 => AuditEntry[]) private auditLogs;
    mapping(bytes32 => bytes32) private transactionToProperty;

    error InvalidPropertyId();
    error InvalidAddress();
    error InvalidHash();
    error EmptyEventType();
    error OwnershipAlreadyInitialized(bytes32 propertyId);
    error OwnershipNotInitialized(bytes32 propertyId);
    error InvalidPreviousOwner(address expected, address provided);
    error IndexOutOfBounds();

    event OwnershipInitialized(
        bytes32 indexed propertyId,
        address indexed initialOwner,
        bytes32 deedHash,
        bytes32 transactionRef,
        uint256 timestamp
    );

    event OwnershipTransferred(
        bytes32 indexed propertyId,
        address indexed previousOwner,
        address indexed newOwner,
        string transferType,
        bytes32 deedHash,
        bytes32 transactionRef,
        uint256 timestamp
    );

    event AuditEventLogged(
        bytes32 indexed propertyId,
        bytes32 indexed eventId,
        address indexed actor,
        string eventType,
        string role,
        bytes32 detailsHash,
        bytes32 evidenceHash,
        uint256 blockNumber,
        uint256 timestamp
    );

    constructor(address admin, address registrar, address auditor) {
        if (admin == address(0) || registrar == address(0)) revert InvalidAddress();
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(REGISTRAR_ROLE, registrar);
        if (auditor != address(0)) {
            _grantRole(AUDITOR_ROLE, auditor);
        }
    }

    function recordInitialOwnership(
        bytes32 propertyId,
        address initialOwner,
        bytes32 deedHash,
        bytes32 transactionRef,
        bytes32 detailsHash
    ) external onlyRole(REGISTRAR_ROLE) {
        if (propertyId == bytes32(0)) revert InvalidPropertyId();
        if (initialOwner == address(0)) revert InvalidAddress();
        if (ownershipHistory[propertyId].length > 0) revert OwnershipAlreadyInitialized(propertyId);

        uint256 ts = block.timestamp;
        uint256 blk = block.number;

        ownershipHistory[propertyId].push(
            OwnershipRecord({
                owner: initialOwner,
                previousOwner: address(0),
                acquiredAt: ts,
                blockNumber: blk,
                transactionRef: transactionRef,
                deedHash: deedHash,
                transferType: "INITIAL_REGISTRATION"
            })
        );

        if (transactionRef != bytes32(0)) {
            transactionToProperty[transactionRef] = propertyId;
        }

        emit OwnershipInitialized(propertyId, initialOwner, deedHash, transactionRef, ts);

        _appendAuditEntry(
            propertyId,
            "PropertyRegistered",
            initialOwner,
            "Owner",
            detailsHash,
            deedHash,
            blk,
            ts
        );
    }

    function recordOwnershipTransfer(
        bytes32 propertyId,
        address newOwner,
        string calldata transferType,
        bytes32 deedHash,
        bytes32 transactionRef,
        bytes32 detailsHash
    ) external onlyRole(REGISTRAR_ROLE) {
        if (propertyId == bytes32(0)) revert InvalidPropertyId();
        if (newOwner == address(0)) revert InvalidAddress();

        OwnershipRecord[] storage history = ownershipHistory[propertyId];
        if (history.length == 0) revert OwnershipNotInitialized(propertyId);

        address previousOwner = history[history.length - 1].owner;
        if (previousOwner == newOwner) revert InvalidPreviousOwner(previousOwner, newOwner);

        uint256 ts = block.timestamp;
        uint256 blk = block.number;

        history.push(
            OwnershipRecord({
                owner: newOwner,
                previousOwner: previousOwner,
                acquiredAt: ts,
                blockNumber: blk,
                transactionRef: transactionRef,
                deedHash: deedHash,
                transferType: transferType
            })
        );

        if (transactionRef != bytes32(0)) {
            transactionToProperty[transactionRef] = propertyId;
        }

        emit OwnershipTransferred(
            propertyId,
            previousOwner,
            newOwner,
            transferType,
            deedHash,
            transactionRef,
            ts
        );

        _appendAuditEntry(
            propertyId,
            "TransferCompleted",
            msg.sender,
            "Government Registrar",
            detailsHash,
            deedHash,
            blk,
            ts
        );
    }

    function logAuditEvent(
        bytes32 propertyId,
        string calldata eventType,
        address actor,
        string calldata role,
        bytes32 detailsHash,
        bytes32 evidenceHash,
        bytes32 transactionRef
    ) external onlyRole(REGISTRAR_ROLE) returns (bytes32 eventId) {
        if (propertyId == bytes32(0)) revert InvalidPropertyId();
        if (actor == address(0)) revert InvalidAddress();
        if (bytes(eventType).length == 0) revert EmptyEventType();
        if (detailsHash == bytes32(0)) revert InvalidHash();

        if (transactionRef != bytes32(0)) {
            transactionToProperty[transactionRef] = propertyId;
        }

        return _appendAuditEntry(
            propertyId,
            eventType,
            actor,
            role,
            detailsHash,
            evidenceHash,
            block.number,
            block.timestamp
        );
    }

    function _appendAuditEntry(
        bytes32 propertyId,
        string memory eventType,
        address actor,
        string memory role,
        bytes32 detailsHash,
        bytes32 evidenceHash,
        uint256 blk,
        uint256 ts
    ) internal returns (bytes32 eventId) {
        uint256 idx = auditLogs[propertyId].length;
        eventId = keccak256(abi.encodePacked(propertyId, idx, eventType, actor, detailsHash, ts));

        auditLogs[propertyId].push(
            AuditEntry({
                eventId: eventId,
                propertyId: propertyId,
                eventType: eventType,
                actor: actor,
                role: role,
                detailsHash: detailsHash,
                evidenceHash: evidenceHash,
                blockNumber: blk,
                timestamp: ts
            })
        );

        emit AuditEventLogged(
            propertyId,
            eventId,
            actor,
            eventType,
            role,
            detailsHash,
            evidenceHash,
            blk,
            ts
        );
    }

    function getOwnershipHistory(bytes32 propertyId) external view returns (OwnershipRecord[] memory) {
        return ownershipHistory[propertyId];
    }

    function getOwnershipCount(bytes32 propertyId) external view returns (uint256) {
        return ownershipHistory[propertyId].length;
    }

    function getCurrentOwner(bytes32 propertyId) external view returns (address) {
        OwnershipRecord[] storage history = ownershipHistory[propertyId];
        if (history.length == 0) return address(0);
        return history[history.length - 1].owner;
    }

    function getAuditHistory(bytes32 propertyId) external view returns (AuditEntry[] memory) {
        return auditLogs[propertyId];
    }

    function getAuditCount(bytes32 propertyId) external view returns (uint256) {
        return auditLogs[propertyId].length;
    }

    function getPropertyByTransaction(bytes32 transactionRef) external view returns (bytes32) {
        return transactionToProperty[transactionRef];
    }

    function verifyCurrentOwner(bytes32 propertyId, address expectedOwner) external view returns (bool) {
        OwnershipRecord[] storage history = ownershipHistory[propertyId];
        if (history.length == 0) return false;
        return history[history.length - 1].owner == expectedOwner;
    }

    function verifyOwnershipChain(bytes32 propertyId) external view returns (bool) {
        OwnershipRecord[] storage history = ownershipHistory[propertyId];
        if (history.length == 0) return false;
        if (history[0].previousOwner != address(0)) return false;
        if (history[0].owner == address(0)) return false;

        for (uint256 i = 1; i < history.length; i++) {
            if (history[i].owner == address(0)) return false;
            if (history[i].previousOwner != history[i - 1].owner) return false;
        }
        return true;
    }

    function verifyAuditHash(
        bytes32 propertyId,
        uint256 index,
        bytes32 expectedDetailsHash
    ) external view returns (bool) {
        if (index >= auditLogs[propertyId].length) revert IndexOutOfBounds();
        return auditLogs[propertyId][index].detailsHash == expectedDetailsHash;
    }
}

// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {IPropertyRegistry} from "./interfaces/IPropertyRegistry.sol";

/// @title DocumentRegistry
/// @notice Anchors officer-verified property documents (binary Keccak-256, normalised
///         content Keccak-256 and IPFS CID) and answers whether a parcel has every
///         required document type anchored.
contract DocumentRegistry is AccessControl {
    bytes32 public constant OFFICER_ROLE = keccak256("OFFICER_ROLE");

    /// @dev Index doubles as the bit position in `requiredTypesMask`.
    enum DocType {
        Deed,
        SevenTwelve,
        TaxReceipt,
        SurveyMap,
        Encumbrance,
        Mutation,
        Other
    }
    uint8 public constant DOC_TYPE_COUNT = 7;

    struct Doc {
        bytes32 contentHash;
        uint8 docType;
        uint64 anchoredAt;
        bool revoked;
        string cid;
    }

    IPropertyRegistry public immutable registry;
    uint256 public requiredTypesMask;

    mapping(bytes32 => mapping(bytes32 => Doc)) private docs;
    mapping(bytes32 => mapping(uint8 => uint256)) public activeCountByType;

    error PropertyNotFound(bytes32 propertyId);
    error InvalidHash();
    error InvalidDocType(uint8 docType);
    error DocumentAlreadyAnchored(bytes32 propertyId, bytes32 fileHash);
    error DocumentNotFound(bytes32 propertyId, bytes32 fileHash);
    error DocumentAlreadyRevoked(bytes32 propertyId, bytes32 fileHash);
    error InvalidMask(uint256 mask);

    event DocumentAnchored(
        bytes32 indexed propertyId,
        bytes32 indexed fileHash,
        bytes32 contentHash,
        uint8 docType,
        string cid
    );
    event DocumentRevoked(bytes32 indexed propertyId, bytes32 indexed fileHash, string reason);
    event RequiredTypesMaskChanged(uint256 previousMask, uint256 newMask);

    constructor(address admin, IPropertyRegistry registry_) {
        registry = registry_;
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        requiredTypesMask = (1 << uint8(DocType.Deed)) | (1 << uint8(DocType.SevenTwelve));
    }

    function anchorDocument(
        bytes32 propertyId,
        bytes32 fileHash,
        bytes32 contentHash,
        uint8 docType,
        string calldata cid
    ) external onlyRole(OFFICER_ROLE) {
        if (!registry.propertyExists(propertyId)) revert PropertyNotFound(propertyId);
        if (fileHash == bytes32(0)) revert InvalidHash();
        if (docType >= DOC_TYPE_COUNT) revert InvalidDocType(docType);
        if (docs[propertyId][fileHash].anchoredAt != 0) revert DocumentAlreadyAnchored(propertyId, fileHash);

        docs[propertyId][fileHash] = Doc(contentHash, docType, uint64(block.timestamp), false, cid);
        activeCountByType[propertyId][docType] += 1;
        emit DocumentAnchored(propertyId, fileHash, contentHash, docType, cid);
    }

    function revokeDocument(bytes32 propertyId, bytes32 fileHash, string calldata reason)
        external
        onlyRole(OFFICER_ROLE)
    {
        Doc storage doc = docs[propertyId][fileHash];
        if (doc.anchoredAt == 0) revert DocumentNotFound(propertyId, fileHash);
        if (doc.revoked) revert DocumentAlreadyRevoked(propertyId, fileHash);
        doc.revoked = true;
        activeCountByType[propertyId][doc.docType] -= 1;
        emit DocumentRevoked(propertyId, fileHash, reason);
    }

    function setRequiredTypesMask(uint256 mask) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (mask >= (1 << DOC_TYPE_COUNT)) revert InvalidMask(mask);
        emit RequiredTypesMaskChanged(requiredTypesMask, mask);
        requiredTypesMask = mask;
    }

    function getDocument(bytes32 propertyId, bytes32 fileHash) external view returns (Doc memory) {
        return docs[propertyId][fileHash];
    }

    function isAnchored(bytes32 propertyId, bytes32 fileHash) external view returns (bool) {
        Doc storage doc = docs[propertyId][fileHash];
        return doc.anchoredAt != 0 && !doc.revoked;
    }

    function areAllDocumentsVerified(bytes32 propertyId) public view returns (bool) {
        uint256 mask = requiredTypesMask;
        for (uint8 t = 0; t < DOC_TYPE_COUNT; t++) {
            if (mask & (1 << t) != 0 && activeCountByType[propertyId][t] == 0) return false;
        }
        return true;
    }
}

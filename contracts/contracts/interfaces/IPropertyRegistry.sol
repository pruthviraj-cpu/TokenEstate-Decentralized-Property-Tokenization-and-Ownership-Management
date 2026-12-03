// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @dev Status values mirror PropertyRegistry.Status: 0 None, 1 Registered, 2 Verified, 3 Frozen, 4 Revoked.
interface IPropertyRegistry {
    function propertyExists(bytes32 propertyId) external view returns (bool);
    function ownerOf(bytes32 propertyId) external view returns (address);
    function statusOf(bytes32 propertyId) external view returns (uint8);
    function setStatus(bytes32 propertyId, uint8 newStatus) external;
    function updateOwner(bytes32 propertyId, address newOwner) external;
}

interface IDocumentRegistry {
    function areAllDocumentsVerified(bytes32 propertyId) external view returns (bool);
}

interface IPropertyTitleNFT {
    function ownerOf(uint256 tokenId) external view returns (address);
    function convey(address from, address to, uint256 tokenId) external;
}

interface ILienRegistry {
    function isEncumbered(bytes32 propertyId) external view returns (bool);
}

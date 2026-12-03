// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ERC721} from "@openzeppelin/contracts/token/ERC721/ERC721.sol";
import {ERC721URIStorage} from "@openzeppelin/contracts/token/ERC721/extensions/ERC721URIStorage.sol";
import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {IPropertyRegistry, IDocumentRegistry} from "./interfaces/IPropertyRegistry.sol";

/// @title PropertyTitleNFT
/// @notice One ERC-721 per verified parcel (tokenId == uint256(registry propertyId)).
///         Tokens are locked (ERC-5192): they cannot be moved by their holder and only
///         change hands through an authorised conveyancer (the escrow contract).
contract PropertyTitleNFT is ERC721, ERC721URIStorage, AccessControl {
    bytes32 public constant MINTER_ROLE = keccak256("MINTER_ROLE");
    bytes32 public constant CONVEYANCER_ROLE = keccak256("CONVEYANCER_ROLE");

    uint8 private constant STATUS_VERIFIED = 2;
    uint8 private constant STATUS_REVOKED = 4;
    bytes4 private constant ERC5192_INTERFACE_ID = 0xb45a3c0e;

    IPropertyRegistry public immutable registry;
    IDocumentRegistry public immutable documents;

    error PropertyNotVerified(bytes32 propertyId);
    error DocumentsIncomplete(bytes32 propertyId);
    error AlreadyMinted(uint256 tokenId);
    error TransferRestricted();
    error NotTokenOwner(address expected, address actual);
    error PropertyNotRevoked(bytes32 propertyId);

    /// @dev ERC-5192 events
    event Locked(uint256 tokenId);
    event Unlocked(uint256 tokenId);
    event TitleMinted(bytes32 indexed propertyId, uint256 indexed tokenId, address indexed owner, string tokenURI);
    event TitleConveyed(uint256 indexed tokenId, address indexed from, address indexed to);

    constructor(address admin, IPropertyRegistry registry_, IDocumentRegistry documents_)
        ERC721("TokenEstate Property Title", "TEPT")
    {
        registry = registry_;
        documents = documents_;
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
    }

    function mint(bytes32 propertyId, string calldata uri) external onlyRole(MINTER_ROLE) returns (uint256 tokenId) {
        if (registry.statusOf(propertyId) != STATUS_VERIFIED) revert PropertyNotVerified(propertyId);
        if (!documents.areAllDocumentsVerified(propertyId)) revert DocumentsIncomplete(propertyId);
        tokenId = uint256(propertyId);
        if (_ownerOf(tokenId) != address(0)) revert AlreadyMinted(tokenId);

        address owner = registry.ownerOf(propertyId);
        _mint(owner, tokenId);
        _setTokenURI(tokenId, uri);
        emit Locked(tokenId);
        emit TitleMinted(propertyId, tokenId, owner, uri);
    }

    /// @notice Moves a title between wallets. Only the escrow contract holds this role.
    function convey(address from, address to, uint256 tokenId) external onlyRole(CONVEYANCER_ROLE) {
        address current = _ownerOf(tokenId);
        if (current != from) revert NotTokenOwner(from, current);
        if (to == address(0)) revert ERC721InvalidReceiver(address(0));
        _update(to, tokenId, address(0));
        emit TitleConveyed(tokenId, from, to);
    }

    /// @notice Burns the title of a parcel whose registry record was revoked.
    function burnRevoked(bytes32 propertyId) external onlyRole(MINTER_ROLE) {
        if (registry.statusOf(propertyId) != STATUS_REVOKED) revert PropertyNotRevoked(propertyId);
        _burn(uint256(propertyId));
    }

    /// @notice ERC-5192: every title is permanently locked for its holder.
    function locked(uint256 tokenId) external view returns (bool) {
        _requireOwned(tokenId);
        return true;
    }

    function _update(address to, uint256 tokenId, address auth) internal override returns (address) {
        address from = _ownerOf(tokenId);
        if (from != address(0) && to != address(0) && !hasRole(CONVEYANCER_ROLE, _msgSender())) {
            revert TransferRestricted();
        }
        return super._update(to, tokenId, auth);
    }

    function tokenURI(uint256 tokenId) public view override(ERC721, ERC721URIStorage) returns (string memory) {
        return super.tokenURI(tokenId);
    }

    function supportsInterface(bytes4 interfaceId)
        public
        view
        override(ERC721, ERC721URIStorage, AccessControl)
        returns (bool)
    {
        return interfaceId == ERC5192_INTERFACE_ID || super.supportsInterface(interfaceId);
    }
}

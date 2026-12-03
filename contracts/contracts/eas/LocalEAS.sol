// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title Local EAS test double
/// @notice ABI-compatible subset of the Ethereum Attestation Service (SchemaRegistry.register,
///         EAS.attest, EAS.getAttestation and the Registered / Attested events), deployed
///         ONLY on the local Hardhat network. On Polygon Amoy / mainnet the backend points at
///         the official EAS deployment instead (see docs/SMART_CONTRACTS.md).

struct SchemaRecord {
    bytes32 uid;
    address resolver;
    bool revocable;
    string schema;
}

struct AttestationRequestData {
    address recipient;
    uint64 expirationTime;
    bool revocable;
    bytes32 refUID;
    bytes data;
    uint256 value;
}

struct AttestationRequest {
    bytes32 schema;
    AttestationRequestData data;
}

struct Attestation {
    bytes32 uid;
    bytes32 schema;
    uint64 time;
    uint64 expirationTime;
    uint64 revocationTime;
    bytes32 refUID;
    address recipient;
    address attester;
    bool revocable;
    bytes data;
}

contract LocalSchemaRegistry {
    mapping(bytes32 => SchemaRecord) private registry;

    error AlreadyExists();

    event Registered(bytes32 indexed uid, address indexed registerer, SchemaRecord schema);

    function register(string calldata schema, address resolver, bool revocable) external returns (bytes32 uid) {
        uid = keccak256(abi.encodePacked(schema, resolver, revocable));
        if (registry[uid].uid != bytes32(0)) revert AlreadyExists();
        SchemaRecord memory record = SchemaRecord(uid, resolver, revocable, schema);
        registry[uid] = record;
        emit Registered(uid, msg.sender, record);
    }

    function getSchema(bytes32 uid) external view returns (SchemaRecord memory) {
        return registry[uid];
    }
}

contract LocalEAS {
    LocalSchemaRegistry public immutable schemaRegistry;
    mapping(bytes32 => Attestation) private attestations;
    uint32 private bump;

    error InvalidSchema();

    event Attested(address indexed recipient, address indexed attester, bytes32 uid, bytes32 indexed schemaUID);

    constructor(LocalSchemaRegistry registry_) {
        schemaRegistry = registry_;
    }

    function getSchemaRegistry() external view returns (address) {
        return address(schemaRegistry);
    }

    function attest(AttestationRequest calldata request) external payable returns (bytes32 uid) {
        if (schemaRegistry.getSchema(request.schema).uid == bytes32(0)) revert InvalidSchema();
        AttestationRequestData calldata d = request.data;
        uid = keccak256(
            abi.encodePacked(
                request.schema, d.recipient, msg.sender, uint64(block.timestamp), d.expirationTime, d.revocable, d.refUID, d.data, bump++
            )
        );
        attestations[uid] = Attestation(
            uid, request.schema, uint64(block.timestamp), d.expirationTime, 0, d.refUID, d.recipient, msg.sender, d.revocable, d.data
        );
        emit Attested(d.recipient, msg.sender, uid, request.schema);
    }

    function getAttestation(bytes32 uid) external view returns (Attestation memory) {
        return attestations[uid];
    }

    function isAttestationValid(bytes32 uid) external view returns (bool) {
        return attestations[uid].uid != bytes32(0);
    }
}

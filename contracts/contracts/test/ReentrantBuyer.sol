// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

interface IEscrowForAttack {
    function offer(bytes32 propertyId, uint128 price) external payable returns (uint256);
    function cancel(uint256 dealId) external;
    function withdraw() external;
}

/// @dev Test-only buyer that tries to re-enter `withdraw` from its receive hook.
contract ReentrantBuyer {
    IEscrowForAttack public immutable escrow;
    bool public attempted;

    constructor(IEscrowForAttack escrow_) {
        escrow = escrow_;
    }

    function makeOffer(bytes32 propertyId, uint128 price) external payable returns (uint256) {
        return escrow.offer{value: msg.value}(propertyId, price);
    }

    function cancelDeal(uint256 dealId) external {
        escrow.cancel(dealId);
    }

    function pull() external {
        escrow.withdraw();
    }

    receive() external payable {
        if (!attempted) {
            attempted = true;
            escrow.withdraw();
        }
    }
}

// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

// Test-only recipients used by bench.py to attack the payout path. Not part of the design.

interface IPathB { function withdraw() external; }

/// Refuses every payment.
contract Reverter {
    receive() external payable { revert("no"); }
}

/// Tries to burn all gas it is given.
contract GasBurner {
    uint256 public n;
    receive() external payable { while (true) { ++n; } }
}

/// Smart-contract wallet whose receive() needs more than the 2,300-gas stipend
/// (it writes storage), so a stipend push fails and it must pull.
contract Wallet {
    uint256 public received;
    receive() external payable { received += msg.value; }
    function pull(address p) external { IPathB(p).withdraw(); }
}

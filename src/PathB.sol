// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// Single funded epoch. The root represents an authenticated swap-presence index.
contract PathB {
    uint256 constant R = 0x73eda753299d7d483339d80809a1d80553bda402fffe5bfeffffffff00000001;
    uint256 constant W = 39033254847818212395286706435128746857159659164139250548781411570340225835782;
    address immutable sequencer;
    address immutable insurance;
    uint256 immutable bond;
    uint64 immutable epoch;
    bytes32 public posted;
    bytes32 public root;
    uint256 public deadline;
    bool public slashed;
    /// Payouts a recipient could not accept during slash(); collected later with withdraw().
    mapping(address => uint256) public owed;
    event Slashed(bytes32 indexed digest, address indexed challenger, address victim, uint256 amount);
    event Credited(address indexed recipient, uint256 amount);

    constructor(uint64 e, address insurer) payable {
        require(msg.value > 0 && insurer != address(0));
        sequencer = msg.sender;
        insurance = insurer;
        bond = msg.value;
        epoch = e;
    }

    function post(bytes32 stateRoot) external {
        require(msg.sender == sequencer && posted == 0 && blobhash(0) != 0);
        posted = blobhash(0);
        root = stateRoot;
        deadline = block.number + 256;
    }

    function slash(address victim, bytes32 swapId, uint16 slot, uint8 v, bytes32 r, bytes32 s,
                   uint256 y, bytes calldata commitment, bytes calldata proof, bytes32[20] calldata siblings) external {
        require(!slashed && block.number <= deadline && slot < 4096 && victim != address(0), "inactive");
        uint256 digest = uint256(keccak256(abi.encode(victim, swapId))) % (R-1) + 1;
        bytes32 message = keccak256(abi.encode(block.chainid, address(this), digest, epoch, slot));
        require(uint256(s) <= 0x7fffffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a0 &&
                ecrecover(message,v,r,s) == sequencer, "signature");
        require(y != digest && commitment.length == 48 && proof.length == 48, "slot");
        // Ethereum blob array indices are bit reversed relative to the powers of W.
        uint256 z = 1;
        for (uint256 j; j < 12; ++j) {
            z = mulmod(z,z,R);
            if ((slot >> j) & 1 != 0) z = mulmod(z,W,R);
        }
        (bool valid, bytes memory result) = address(10).staticcall{gas:50000}(
            abi.encodePacked(posted,z,y,commitment,proof));
        require(valid && result.length == 64, "opening");
        (uint256 n, uint256 modulus) = abi.decode(result,(uint256,uint256));
        require(n == 4096 && modulus == R);
        // Zero leaf means empty bucket. Occupied buckets cannot prove absence.
        bytes32 h;
        for (uint256 j; j < 20; ++j) {
            h = (digest >> j) & 1 == 0 ? keccak256(abi.encode(h,siblings[j]))
                                      : keccak256(abi.encode(siblings[j],h));
        }
        require(h == root, "state");
        slashed = true;
        uint256 reward = bond / 10;
        pay(victim, bond - 2*reward);
        pay(msg.sender, reward);
        pay(insurance, reward);
        emit Slashed(bytes32(digest),msg.sender,victim,bond);
    }

    /// Push with only the 2,300-gas stipend (gas argument 0, value > 0) and no return data
    /// copied. A recipient that reverts, burns gas or needs more gas is credited instead,
    /// so no recipient, including the sequencer-chosen insurer, can block a slash.
    function pay(address recipient, uint256 amount) private {
        bool ok;
        assembly { ok := call(0, recipient, amount, 0, 0, 0, 0) }
        if (!ok) {
            owed[recipient] += amount;
            emit Credited(recipient, amount);
        }
    }

    /// Pull path for credited payouts. Checks-effects-interactions: the balance is
    /// cleared before the transfer, so re-entering withdraw() finds nothing to take.
    function withdraw() external {
        uint256 amount = owed[msg.sender];
        require(amount != 0, "nothing");
        owed[msg.sender] = 0;
        (bool ok,) = msg.sender.call{value: amount}("");
        require(ok, "withdraw");
    }
}

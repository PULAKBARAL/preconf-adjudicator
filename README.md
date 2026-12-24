# preconf-adjudicator

Code and gas benchmark for the paper:

> **Countering Adversarial Sequencer Exploitation: An L1-Native Slashing Adjudicator for Cross-Rollup Pre-Confirmation Free Options**
>
> Pulak Baral, Aritra Chowdhury, Kaustav Saha, Leo S. F. Lin, Baisakhi Das

**Research code, not audited. Do not use with real funds.**

## What this code does

A rollup sequencer can promise a user "your swap is in slot *i*" and then leave the swap out.
This contract lets anyone prove the broken promise on Ethereum L1 and take the sequencer's bond.
The proof has three parts: the sequencer's signature, a KZG opening showing that the blob slot is empty or holds something else, and a Merkle proof that the swap is missing from the index.
The Python script runs the full process on a private local chain and measures the gas.

This repository covers **Path B** of the paper only (the equivocation / non-membership path). Path A (the timeout path) is not implemented here.

## Folder structure

```text
preconf-adjudicator/
├── src/
│   ├── PathB.sol          the adjudicator contract
│   └── Helpers.sol        test-only contracts that attack the payout step
├── results/               measured output: receipts, calldata, gas per opcode
│   ├── summary.json       all cases together, with tool versions
│   ├── empty.json         slot 193 is empty
│   ├── different.json     slot 73 holds a different transaction
│   └── insurer*.json      three insurers that do not accept the payment
├── bench.py               builds, runs, checks and measures everything
├── setup.py               downloads the exact tool versions
├── requirements.txt       Python packages with exact versions
├── foundry.toml           compiler settings
├── CITATION.cff           citation data for GitHub
├── .zenodo.json           record data for Zenodo
└── LICENSE                MIT
```

## How to run it

You need 64-bit Python 3.11 to 3.14, an internet connection for the first step, and 64-bit Windows or x86-64 Linux. Open a terminal in this folder.

**Windows (PowerShell)**

```powershell
python setup.py
python bench.py
```

**Linux**

```bash
python3 setup.py
python3 bench.py
```

`setup.py` downloads the tools once, checks their checksums, and installs the Python packages. It puts everything in `pathb-tools-171` inside your system temp folder, not in this repository. To use another folder, set the environment variable `PATHB_TOOLS` before running both scripts.

`bench.py` starts a local Anvil chain, sends the transactions, checks the results and stops the chain. It never connects to a public network. It **overwrites the files in `results/`**. The gas numbers stay the same on every run, but block times, block hashes and transaction hashes change. Do not run Python with `-O`, because that switches the checks off.

On other systems, put `forge`, `anvil` and `solc` (same versions) and a `lib/` folder made with `python3 -m pip install --target lib -r requirements.txt` in one folder, set `PATHB_TOOLS` to it, and run `bench.py`. This route has not been tested.

## Tool versions

| Tool | Version |
|---|---|
| Foundry (forge, anvil) | 1.7.1 |
| Solidity compiler (solc) | 0.8.24 |
| EVM version | Cancun |
| Optimizer | on, 200 runs, via IR, no metadata hash |
| ckzg | 2.1.8 |
| eth-account | 0.14.0 |

The other Python packages are listed in `requirements.txt`.

## Expected results

`bench.py` prints one line per case. The first number after the name is the gas used.

| Case | Printed name | Gas used |
|---|---|---:|
| Empty slot 193 | `empty` | 159,266 |
| Different transaction in slot 73 | `different` | 159,662 |
| Insurer refuses the payment | `insurerReverter` | 183,036 |
| Insurer tries to burn all gas | `insurerGasBurner` | 185,209 |
| Insurer is a smart-contract wallet | `insurerWallet` | 185,209 |
| The wallet collects its share later | `wallet pull` | 54,084 |

SHA-256 of the compiled creation bytecode, also in `results/summary.json`:
`84c6b2183e7af44fd2844265b507b5fa838d259367984aff408d56385efe22ba`

If your numbers differ, first compare your tool versions with the table above.

## Gas report

The runs use a real type-3 blob transaction and real KZG openings. Deploying the contract and posting the blob are separate transactions and are not part of the challenger's cost. All figures are gas units unless stated.

| Component | Empty slot 193 | Different digest at slot 73 |
|---|---:|---:|
| Transaction base | 21,000 | 21,000 |
| Calldata (1,124 bytes) | 14,828 | 15,224 |
| Signature recovery including STATICCALL | 3,100 | 3,100 |
| KZG point evaluation including STATICCALL | 50,100 | 50,100 |
| Four cold SLOADs, one warm SLOAD and one SSTORE | 28,500 | 28,500 |
| Three net value CALLs | 25,400 | 25,400 |
| Slashed event (LOG3) | 2,012 | 2,012 |
| Other execution including tree, hashing, slot derivation, ABI and checks | 14,326 | 14,326 |
| **Receipt gasUsed** | **159,266** | **159,662** |
| **Winning challenger break-even (gwei)** | **627.88** | **626.32** |

- Execution costs 123,438 gas in both cases. The difference between the two totals is calldata only: 263 and 230 zero bytes, charged at 4 gas each instead of 16.
- The KZG precompile itself costs 50,000 gas. The other 100 gas is the call to it.
- The three transfers cost 9,300, 6,800 and 9,300 gas net.
- The Merkle check is counted inside "Other execution". It was not measured on its own.

**Break-even.** With ETH at USD 3,000, a USD 3,000 bond (1 ETH) and a 10% bounty, the winning challenger receives USD 300. The break-even gas price in gwei is 100,000,000 divided by the gas used. At 650 gwei the two cases cost USD 310.57 and USD 311.34, which is more than the reward. This leaves out monitoring costs, failed transactions and the risk that someone else takes the bounty. These examples do not show a worst case or a probability of enforcement.

### Insurer that does not accept payment

Each case uses the empty slot, with the insurer set to a test contract from `src/Helpers.sol`. In every case the slash succeeds. The victim gets 0.8 ETH, the challenger gets 0.1 ETH, and the insurer's 0.1 ETH is recorded in `owed`.

| Insurer contract | Behaviour | Slash gasUsed | Break-even (gwei) |
|---|---|---:|---:|
| Reverter | refuses every payment | 183,036 | 546.34 |
| GasBurner | tries to burn all gas | 185,209 | 539.93 |
| Wallet | needs more than 2,300 gas to receive | 185,209 | 539.93 |

The extra cost is one new storage slot and one `Credited` event. A recipient that burns gas can use only the 2,300-gas stipend. The wallet later collects its 0.1 ETH through `withdraw()` for 54,084 gas, paid by the wallet's caller and not by the challenger.

**Two comparisons that this repository cannot reproduce.** They used contract variants that are not included here. An earlier version that failed when a recipient refused payment used 2,862 gas less. A version that only records payments and never sends them used 197,443 and 197,839 gas.

### What the benchmark assumes

- Chain ID 31337, epoch 17, one 1 ETH bond per contract, and 256 blocks after posting to submit a slash.
- In the two normal cases the bond is split 80% / 10% / 10% between victim, challenger and insurer, all ordinary accounts that already hold ETH.
- The first 128 blob entries hold fixed nonzero values. The rest are zero.
- The Merkle tree is synthetic: depth 20, 256 filled buckets, indexed by the low 20 bits of the swap digest.
- Other calldata, recipients, balances or storage layouts will change the gas.

Each case also checks that the contract **rejects** a wrong slot, a matching digest, a bad commitment, a bad opening, a wrong Merkle path and a second slash. The insurer cases also check that an account with nothing owed cannot withdraw.

## Security notes

### The payout fix

An earlier version paid the victim, the challenger and the insurer directly and required every payment to succeed. The sequencer chooses the insurer address. It could therefore choose a contract that refuses payment, and then no slash could ever succeed.

This version **pushes with credit**. It sends each payment with only the 2,300-gas stipend. If a payment fails, the amount is recorded in `owed`, and the recipient collects it later with `withdraw()`. The slash succeeds either way. `withdraw()` sets the balance to zero before sending, so calling it again from inside the payment (reentrancy) gains nothing.

### Known limits

- **Bounty front-running.** The bounty goes to whoever sends the slash transaction. Someone who sees a pending slash, including the sequencer, can copy it and take the 10% bounty. The bond is still slashed.
- **The sequencer chooses the insurer.** If the sequencer controls that address, it gets 10% of the bond back. A real deployment needs an insurer address set by the protocol.
- **The index root is trusted.** The sequencer posts the root and the contract does not check it against the rollup state. A real system must do that.
- **Bucket collisions.** Only an empty bucket proves that a swap is missing. If another swap falls in the same bucket, a valid absence proof may be impossible.
- **One bond, one slash.** Each contract holds one bond and pays one victim.
- **No bond release.** The contract has no way to return the bond to an honest sequencer.
- **Path B only.** There is no timeout path if the sequencer never posts, and no check for two conflicting signatures.

### Test keys

`bench.py` uses four private keys: the numbers 1, 2, 3 and 4. They are **public test keys, not secrets**. Never send real funds to their addresses.

## How to cite

Please cite the archived version:

> P. Baral, A. Chowdhury, K. Saha, L. S. F. Lin, B. Das. *preconf-adjudicator: Path B Slashing Adjudicator and Gas Benchmark*, version 1.0. Zenodo, 2026. https://doi.org/10.5281/zenodo.25586029

```bibtex
@misc{baral2026adjudicator,
  author       = {Baral, Pulak and Chowdhury, Aritra and Saha, Kaustav and Lin, Leo S. F. and Das, Baisakhi},
  title        = {{preconf-adjudicator}: {Path B} Slashing Adjudicator and Gas Benchmark},
  howpublished = {Zenodo, version 1.0},
  year         = {2026},
  doi          = {10.5281/zenodo.25586029}
}
```

## Licence

MIT. See [LICENSE](LICENSE).

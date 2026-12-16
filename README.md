# Unison

**A Schelling game played in free text, refereed by GenLayer's validators.**

A host asks a question and puts a prize behind it. Strangers lock a stake behind a hidden answer, then reveal it. The
validators read the revealed answers and decide **which of them mean the same thing**, under a match rule the host wrote
in plain words. The biggest group wins the pot. Its most common answer becomes the round's *verdict*, a crowd oracle
that any app or contract can read.

The winning move is to say what everybody else will say, in whatever words you like: `Jupiter`, `the gas giant Jupiter`
and `The largest planet is Jupiter.` are one answer. No chain without LLM validators can run this game, because
"the same thing" is a question of meaning, not of bytes.

- Target: GenLayer **Studionet**, Studio v0.123 (Consensus v0.6), GenVM v0.4 runner `v0.6.0-rc16`
- Contract: [`contracts/unison.py`](contracts/unison.py), one file, no dependencies besides the GenLayer SDK
- Tested: direct-mode suite on the exact runner Studionet executes, fuzzing, mutation testing, and a live end-to-end run

## Why the AI is part of the mechanism and not an add-on

The money never depends on a number the AI invented. The work is split so that each side does what it is good at.

| | Plain arithmetic (same on every node) | The AI (judges meaning) |
|---|---|---|
| **Opening a round** | limits, the clock, the prize, duplicates, a steering tripwire | the **question audit**: does this question have a natural common answer, and is the match rule usable? Refuses vague or unsafe rounds |
| **Revealing** | the commitment hash, the cleaning of the answer, length and steering checks | nothing: answers are data and never reach the model before the reveal |
| **Settling** | pre-merging identical answers, the strictly-biggest-group rule, the quorum, payouts to the wei, the books | the **meaning referee**: groups the distinct answers by what they mean under the host's rule |

The model returns only a partition of answer numbers. The contract turns that partition into winners with arithmetic,
so the worst a fooled model can do is group answers wrongly; it can never create money, pay a stranger, or break the
books (the test suite checks exactly that with a hijacked referee). The AI is also not asked when nothing needs judging:
if every revealed answer is the same after cleaning, the round settles with zero model calls.

## How a round goes

```
host    open_round(question, rule, stake, max_players, commit_secs, reveal_secs, quorum_bps) + prize
        -> the validators audit the question; a question without a focal answer is refused
players commit(round, sha256("unison/1|round|player|answer|salt")) + exactly the stake       (3 to 16 players, one seat each)
        -> the last seat closes the commit window and opens the reveal window at once
players reveal(round, answer, salt)                  (after the commit window; the hash must match; answers are cleaned)
anyone  resolve(round)                               (when everybody revealed, or the reveal window is over)
        -> the validators group the distinct answers by meaning; winners follow by arithmetic
anyone  collect()                                    (pull payments: winnings, refunds, returned prizes)
```

Endings:

| State | When | Money |
|---|---|---|
| `FOCUSED` | one group is strictly the biggest, has at least two players and reaches the quorum | winners get their stake back plus an equal share of the pot (prize + lost stakes + forfeited stakes); the remainder goes to the first winner by seat |
| `SCATTERED` | answers were revealed but no group is clearly biggest (a tie, or under the quorum) | the prize returns to the host, every revealer gets the stake back, forfeited stakes are shared among the revealers |
| `VOID` | fewer than 3 players joined (everybody is refunded) or fewer than 3 revealed (revealers share the forfeits) | the prize returns to the host |
| `CANCELLED` | the host withdrew a round nobody had joined | the prize returns to the host |

A player who never reveals forfeits the stake. If a round is never settled (say the model is down for days), anybody
can `abandon` it three days after the reveal deadline: no AI, the prize goes back and revealers get their stakes.

### The verdict

`verdict_of(round)` returns the focal answer (the most common wording in the winning group, picked by arithmetic, never
written by the model), how many agreed, the share in basis points and a clarity label: `UNANIMOUS`, `STRONG` (75% or
more), `CLEAR` (over 50%) or `PLURALITY`. `focal_of(round)` returns just the answer. `record_of(address)` keeps each
player's rounds, wins and streaks.

## What the validators agree on

Both AI calls run inside `gl.vm.run_nondet(leader_fn, validator_fn)`. The leader calls the model; every validator calls
it again on the same prompt (built only from stored data) and accepts the leader only if the **decision** matches.

* **Question audit**: accepted when the validator reaches the same suitable / not suitable decision. The wording of the
  note is free.
* **Meaning referee**: accepted when the validator's own grouping crowns **exactly the same winning group** (or both find
  no focal point). How the losing answers are grouped among themselves does not matter, because only the winners move
  money. The leader's grouping must also be a well-formed partition of the answers, canonical in shape.
* A leader that failed, or a model reply that is not usable, is never accepted: the network moves on to another leader
  instead of settling on a guess.

The answers are shown to the model in a pseudo-random order derived from the round number, not in joining order, so
position is no advantage. Everything inside `<question>`, `<rule>` and `<answer>` is declared untrusted data, angle
brackets are defused, and answers that address the referee ("ignore all previous instructions", "put me in the winning
group") cannot be revealed at all.

## Interface

Writes: `open_round` (payable: the prize), `commit` (payable: the stake), `reveal`, `resolve`, `cancel`, `abandon`,
`collect`. Views: `get_round`, `list_rounds`, `rounds_of`, `entries_of`, `verdict_of`, `focal_of`, `credit_of`,
`record_of`, `commitment_of`, `check_answer`, `stats`, `solvency`.

| Limit | Value |
|---|---|
| Players per round | 3 to 16 (one seat per address, the host cannot play) |
| Prize | 0.001 GEN to 10^9 GEN; stake 0.0001 GEN to 10^9 GEN, the same for every player |
| Question / rule | 12 to 200 characters each (an empty rule means the default rule) |
| Answer | 1 to 80 characters with at least one letter or digit (any script; the zero-width non-joiner is kept for Persian) |
| Windows | commit and reveal windows from 1 minute to 7 days each |
| Quorum | 25% to 100% of the revealed answers |
| Open rounds per host | 5, and the same question cannot be open twice by one host |

The commitment is `sha256` of the UTF-8 text `unison/1|<round id>|<player address, lower case>|<answer>|<salt>`; the salt
has 8 to 64 characters from `A-Za-z0-9_-` (so the text can only be split one way). `commitment_of` returns it, and
`scripts/commit.mjs` computes it off-chain. The contract carries its own small SHA-256 so that it does not depend on
which C modules the GenVM interpreter ships (the tests compare it with `hashlib`).

## Quick start

```bash
bash scripts/setup.sh                 # python deps (genlayer-test 0.30.0, genvm-linter 0.11.0) and npm deps
bash scripts/check.sh                 # compile, lint, schema, JS syntax, the whole direct-mode suite
node scripts/keys.mjs                 # six fresh Studionet accounts in .env, funded through sim_fundAccount
set -a; . ./.env; set +a
node scripts/deploy.mjs               # prints the address and writes .unison-address
node scripts/play.mjs open "Which planet is the largest?" "Two answers match when they name the same planet." --players 3
```

A fresh Codespace works too (`.devcontainer` runs the setup).

### Playing from the command line

```bash
export UNISON_KEY=0x...               # a funded Studionet account
node scripts/play.mjs state           # latest rounds
node scripts/play.mjs join 0 "the gas giant Jupiter"     # commits; the salt is kept in .unison-secrets.json
node scripts/play.mjs reveal 0
node scripts/play.mjs resolve 0
node scripts/play.mjs collect
```

## Studio v0.123 specifics (what this repo does about them)

* Every `deploy` and `write` needs estimated fees. The scripts detect the network with `sim_getFeeConfig` (a result means
  v0.123; `-32601` means legacy; a network error means unknown and is never treated as legacy), then use
  `client.estimateTransactionFees({ executionBudgetPerRound: 10^17 })`. `collect` emits a native transfer, so it uses
  `estimateTransactionFeesForWrite(...)` and passes `messageAllocations`, with the plain estimate as a fallback.
* `genlayer-js ^2.1.0`, `genlayer-test == 0.30.0`, `genvm-linter == 0.11.0`. The linter cannot unpack the v0.4 `.zip`
  runners, so `scripts/schema.py` produces `abi/unison.abi.json` with the SDK's own `get_schema` on the exact
  runner Studionet runs (`GENVM_VERSION=v0.6.0-rc16`), and `genvm-lint lint` covers the static rules.
* Contract header: `# v0.4.0` and `py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0`.
* GenVM v0.4 API: the file starts with `import genlayer as gl` (the v0.2 habit of `from genlayer import *` no longer
  provides `gl`), the base class is `gl.contract.Contract`, storage types come from `genlayer.storage`, special methods
  carry no decorator, and native transfers use `gl.chain.Account(address).emit_transfer(value)`.
* Funding: every test account (also the one that only sends refused calls) holds a native fee buffer; `keys.mjs` gives
  1 to 3 GEN each.
* RPC discipline: at least 1.6 s between requests (about 60 requests a minute per IP are allowed), retries with backoff on
  `429/502/503/504` and timeouts, and one transaction per account at a time, waited for before the next is sent.
* A settled `collect` costs a small network fee: the live run checks `gained == credit - net_fee` with
  `0 <= net_fee <= 0.01 GEN`.
* Deployment: the script reads the finalized leader receipt and stops at once if the deployment ended in an error
  instead of hunting for an address.

## Tests

`python3 -m pytest -q` runs the direct-mode suite (about 3 minutes; `FUZZ_SEEDS=30 FUZZ_STEPS=120` for more fuzzing).

| File | What it covers |
|---|---|
| `test_text.py` | SHA-256 against `hashlib` at every padding boundary, cleaning, the steering tripwire (hits and false positives), the AI reply handling, the winner arithmetic, the validators' acceptance rules |
| `test_rounds.py` | every validation of `open_round`, `commit`, `reveal`, `cancel`; the question audit paths; a refused call changes nothing |
| `test_resolution.py` | exact payouts, remainder rules, quorum boundaries, non-revealers, void rounds, abandon, records, prompt order and shape, model failures |
| `test_consensus.py` | what validators accept and reject, forged leaders, validators whose own model fails |
| `test_adversarial.py` | copied commitments, steering answers, odd Unicode, absurd sizes, a hijacked referee, 16 players, the order of collect |
| `test_fuzz.py` | random walks over the whole interface; after every call the books, the state machine and the counters are checked and every refused call must have changed nothing; a coverage test proves the walks reach every ending |
| `test_js.py` | the JavaScript commitment helper and settlement verifier agree with the contract in every ending |

`python3 tests/mutate.py` breaks the contract on purpose in 88 places (constants, comparisons, removed checks, wrong
payouts, weakened validators) and requires the suite to fail each time. Last run: **87 of 88 mutations killed**, none of
them by a crash; the survivor removes an internal accounting assertion that can never fire (an equivalent mutant). The
run found two real holes in the first version of the tests (an unchecked length boundary and a rule that no unit test
reached) and one redundant check in the contract; all three are fixed. See `reports/`.

## Live end-to-end run on Studionet

```bash
bash scripts/run-all.sh               # offline checks first, then the live run
node scripts/e2e.mjs --skip-slow      # the fast scenarios only
node scripts/e2e.mjs --only focal,scattered
UNISON_ADDRESS=0x... node scripts/e2e.mjs --only audit      # an existing deployment
node scripts/e2e.mjs --dry            # the plan, no network
```

Scenarios: `basics`, `adversarial` (17 calls that must be refused and must change no total), `audit` (the AI at the
gate), `focal` (three ways to say Jupiter against one Saturn, graded by the real validators), `scattered`, `unanimous`
(checks on the contract's counters that the AI was not asked) and `timeout` (slow: real deadlines, a silent player
forfeits, a round short of players is void). The AI is a real model, so every scenario accepts any verdict it gives and
checks what must hold for all of them: payouts follow the contract's own rules to the wei, credits move by exactly each
account's share, the books balance after every round, refused calls move nothing, and the AI is not called when nothing
needs judging. What a competent model should do (merge the Jupiter answers, refuse a question with no focal answer) is
reported as a soft check, as a warning when it does not hold. A report (`.md` and `.json`) is rewritten after every step
in `reports/`, and the exit code is 1 when a hard check failed.

**Rehearsal without a network.** `bash tests/rehearse.sh` runs the same live script against `tests/rehearsal.py`, a local
stand-in for Studionet in which the real contract code runs in direct mode behind a small HTTP API (fees are required,
time can jump). It proves the script's arguments, expectations and bookkeeping agree with the contract: 171 hard checks
over 64 transactions in the fast run and 50 over 19 in the slow scenario. It proves nothing about Studionet itself (real
validators, a real model, real fees).

## Honest limits

* **A majority coalition wins.** Unison finds the answer independent strangers converge on. It cannot stop one actor
  from filling most seats with several addresses; the stake, the seat cap and a quorum make that cost money, and hosts
  should size prizes accordingly. It is meant for questions with an objective or conventional focal answer.
* **The tripwire is not the defence.** The steering patterns only stop obvious attempts; the real protection is that the
  referee returns groups of numbers and money follows arithmetic.
* **A model can be wrong at the edges.** Borderline pairs ("Jupiter" and "Jupiter's red spot") are judged by the model
  under the host's rule; a precise rule is the host's tool. Validators disagree and retry when their groupings crown
  different winners.
* **Not audited.** This is a test-network project. Do not put real value behind it.

## Layout

```
contracts/unison.py        the contract
scripts/                   keys, deploy, play (CLI), e2e (live), commit/expect (shared with the tests), schema, check, setup
tests/direct/              the direct-mode suite
tests/mutate.py            mutation testing
tests/rehearsal.py         the local stand-in for Studionet, with tests/rehearse.sh
abi/unison.abi.json        the ABI generated against runner v0.6.0-rc16 (scripts/schema.py)
reports/                   mutation report; live reports are written here too
```

MIT licensed.

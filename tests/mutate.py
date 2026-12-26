"""Mutation check: breaks contracts/unison.py on purpose, one place at a time, and requires the suite to fail each time.

    python3 tests/mutate.py                 run every mutation (about 4 at a time)
    python3 tests/mutate.py --only 3,17     run selected mutations by number
    python3 tests/mutate.py --jobs 2        change the number of parallel workers
    python3 tests/mutate.py --budget 270    stop starting new mutations after 270 s; run again to continue where it
                                            stopped (results are kept in reports/mutation-state.json)
    python3 tests/mutate.py --fresh         forget earlier results

It works on copies of the project, so the contract itself is never touched. A mutation that survives means a hole in
the tests (or a line of the contract that does nothing). Output: reports/mutation-<time>.md"""

import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "contracts" / "unison.py").read_text()

# (label, old text, new text). `old` has to occur in the contract; only its first occurrence is changed.
MUTATIONS = [
    # constants
    ("MIN_PLAYERS 3 -> 2", "MIN_PLAYERS = 3", "MIN_PLAYERS = 2"),
    ("MIN_PLAYERS 3 -> 4", "MIN_PLAYERS = 3", "MIN_PLAYERS = 4"),
    ("MAX_PLAYERS 16 -> 17", "MAX_PLAYERS = 16", "MAX_PLAYERS = 17"),
    ("MAX_ANSWER 80 -> 81", "MAX_ANSWER = 80", "MAX_ANSWER = 81"),
    ("MIN_STAKE lower", "MIN_STAKE = 10**14", "MIN_STAKE = 10**13"),
    ("MIN_PRIZE lower", "MIN_PRIZE = 10**15", "MIN_PRIZE = 10**14"),
    ("MIN_WINDOW 60 -> 30", "MIN_WINDOW, MAX_WINDOW = 60,", "MIN_WINDOW, MAX_WINDOW = 30,"),
    ("MAX_WINDOW larger", "7 * 86400  # commit window and reveal window", "8 * 86400  # commit window and reveal window"),
    ("MIN_QUORUM lower", "MIN_QUORUM, MAX_QUORUM = 2_500,", "MIN_QUORUM, MAX_QUORUM = 2_000,"),
    ("MAX_OPEN 5 -> 6", "MAX_OPEN = 5", "MAX_OPEN = 6"),
    ("ABANDON_GRACE shorter", "ABANDON_GRACE = 3 * 86400", "ABANDON_GRACE = 2 * 86400"),
    ("MIN_QUESTION 12 -> 10", "MIN_QUESTION, MAX_QUESTION = 12,", "MIN_QUESTION, MAX_QUESTION = 10,"),
    # winner arithmetic
    ("winner: a group of one may win", "top < 2 or", "top < 1 or"),
    ("winner: ties allowed", "weights.count(top) != 1 or", "weights.count(top) < 0 or"),
    ("winner: quorum strict", "top * BPS < quorum_bps * total", "top * BPS <= quorum_bps * total"),
    ("winner: quorum ignored", "or top * BPS < quorum_bps * total", "or False"),
    ("winner: quorum against all players not revealed", "top * BPS < quorum_bps * total", "top * BPS < quorum_bps * (total + 1)"),
    ("clarity: UNANIMOUS threshold", "if share_bps >= BPS:", "if share_bps > BPS:"),
    ("clarity: STRONG threshold", "share_bps >= 7_500", "share_bps >= 7_000"),
    # timing
    ('commit window inclusive', 'elif now >= int(r.commit_end):\n                problem = "The commit window is closed."', 'elif now > int(r.commit_end):\n                problem = "The commit window is closed."'),
    ("reveal before the commit window ends", "if now < int(r.commit_end):\n            raise gl.vm.UserError(\"The commit window is still open.\")\n        if now >= int(r.reveal_end):",
     "if now < int(r.commit_end) - 60:\n            raise gl.vm.UserError(\"The commit window is still open.\")\n        if now >= int(r.reveal_end):"),
    ("reveal window inclusive", "if now >= int(r.reveal_end):\n            raise gl.vm.UserError(\"The reveal window is closed.\")",
     "if now > int(r.reveal_end):\n            raise gl.vm.UserError(\"The reveal window is closed.\")"),
    ("resolve ignores the reveal deadline", "if n_commits >= MIN_PLAYERS and n_reveals < n_commits and now < int(r.reveal_end):",
     "if False:"),
    ("resolve waits for the deadline even when all revealed", "if n_commits >= MIN_PLAYERS and n_reveals < n_commits and now < int(r.reveal_end):",
     "if n_commits >= MIN_PLAYERS and now < int(r.reveal_end):"),
    ("resolve before the commit window ends", "        if now < int(r.commit_end):\n            raise gl.vm.UserError(\"The commit window is still open.\")\n        n_commits, n_reveals",
     "        n_commits, n_reveals"),
    ("full round keeps the old reveal deadline", "            r.reveal_end = u64(now + int(r.reveal_secs))\n        return seat", "            pass\n        return seat"),
    ("full round does not close the commit window", "            r.commit_end = u64(now)\n            r.reveal_end", "            r.reveal_end"),
    ("abandon grace ignored", "if now < int(r.reveal_end) + ABANDON_GRACE:", "if now < int(r.reveal_end):"),
    # commit checks
    ('host may play', 'elif who == r.host:', 'elif False:'),
    ("stake may be bigger", "if int(gl.message.value) != int(r.stake):", "if int(gl.message.value) < int(r.stake):"),
    ("stake may be smaller", "if int(gl.message.value) != int(r.stake):", "if int(gl.message.value) > int(r.stake):"),
    ('full rounds take more players', 'elif int(r.n_commits) >= int(r.max_players):', 'elif False:'),
    ("commitment format unchecked", "if not isinstance(commitment, str) or _HEX64.match(commitment) is None:", "if not isinstance(commitment, str):"),
    ('seat uniqueness unchecked', 'elif int(self.seats.get(seat_key, 0)) != 0:', 'elif False:'),
    # reveal checks
    ("reveal hash unchecked", "if _commitment(round_id, who.as_hex.lower(), answer, salt) != str(e.commitment):", "if False:"),
    ("commitment ignores the round", "return _sha256_hex(f\"unison/1|{round_id}|{player_hex}|{answer}|{salt}\")", "return _sha256_hex(f\"unison/1|{player_hex}|{answer}|{salt}\")"),
    ("commitment ignores the player", "return _sha256_hex(f\"unison/1|{round_id}|{player_hex}|{answer}|{salt}\")", "return _sha256_hex(f\"unison/1|{round_id}|{answer}|{salt}\")"),
    ("salt format unchecked", "or _SALT.match(salt) is None:", "or False:"),
    ("double reveal allowed", "if bool(e.revealed):\n            raise gl.vm.UserError(\"You already revealed.\")", "if False:\n            raise gl.vm.UserError(\"x\")"),
    ("reveal with fewer than three players", "if int(r.n_commits) < MIN_PLAYERS:\n            raise gl.vm.UserError(\"Fewer than three players joined; this round cannot be revealed.\")", "if False:\n            raise gl.vm.UserError(\"x\")"),
    ("steering answers allowed", "if _steers(text):\n            raise gl.vm.UserError(\"An answer may not try to steer the referee.\")", "if False:\n            raise gl.vm.UserError(\"x\")"),
    ("empty answers allowed", "if not text or _WORD.search(text) is None:", "if False:"),
    ("long answers allowed", "if len(text) > MAX_ANSWER:", "if len(text) > 10 * MAX_ANSWER:"),
    ('answers stored without cleaning', 'e.answer = text\n        r.n_reveals', 'e.answer = answer\n        r.n_reveals'),
    ('forms merged by a lossy normalisation (the reported bug)', 'text = str(r.entries[seat].answer)', 'text = " ".join(__import__("re").sub(r"[^\\w]+", " ", str(r.entries[seat].answer).casefold()).split())'),
    ("reveal counter not kept", "r.n_reveals = u32(int(r.n_reveals) + 1)\n\n    @gl.public.write\n    def resolve", "pass\n\n    @gl.public.write\n    def resolve"),
    # open_round checks
    ("question steering allowed", "if _steers(question) or _steers(rule):", "if False:"),
    ("rule steering allowed", "if _steers(question) or _steers(rule):", "if _steers(question):"),
    ("open limit unchecked", "if int(self.open_n.get(key, 0)) >= MAX_OPEN:", "if False:"),
    ("duplicate question allowed", "if int(self.topics.get(topic, 0)) != 0:", "if False:"),
    ("audit rejection ignored", "        if not audit[\"ok\"]:", "        if False:"),
    ("prize limit unchecked", "if prize < MIN_PRIZE or prize > MAX_AMOUNT:", "if prize > MAX_AMOUNT:"),
    ("default rule dropped", "rule = _clean(rule) or DEFAULT_RULE", "rule = _clean(rule)"),
    # cancel / roles
    ("anybody may cancel", "if gl.message.sender_address != r.host:\n            raise gl.vm.UserError(\"Only the host can cancel a round.\")", "if False:\n            raise gl.vm.UserError(\"x\")"),
    ("cancel after players joined", "if int(r.n_commits) != 0:\n            raise gl.vm.UserError(\"Players have joined; the round has to run its course.\")", "if False:\n            raise gl.vm.UserError(\"x\")"),
    ('finished rounds accept calls', 'if int(r.status) != OPEN:\n            raise gl.vm.UserError(ROUND_OVER)', 'if False:\n            raise gl.vm.UserError(ROUND_OVER)'),
    # money
    ("dust to the last winner", "amt = stake + share + (dust if k == 0 else 0)\n            self._credit(e.player, amt)\n            e.won = True",
     "amt = stake + share + (dust if k == len(win_seats) - 1 else 0)\n            self._credit(e.player, amt)\n            e.won = True"),
    ("dust lost", "amt = stake + share + (dust if k == 0 else 0)\n            self._credit(e.player, amt)\n            e.won = True", "amt = stake + share\n            self._credit(e.player, amt)\n            e.won = True"),
    ("pot without the prize", "pot = int(r.prize) + losers * stake", "pot = losers * stake"),
    ("pot without the losers' stakes", "pot = int(r.prize) + losers * stake", "pot = int(r.prize)"),
    ("winners do not get their stake back", "amt = stake + share + (dust if k == 0 else 0)\n            self._credit(e.player, amt)\n            e.won = True", "amt = share + (dust if k == 0 else 0)\n            self._credit(e.player, amt)\n            e.won = True"),
    ("non-revealers do not lose their stake", "losers = n - len(win_seats)", "losers = total - len(win_seats)"),
    ("scatter: prize not returned", "        given = int(r.prize)\n        self._credit(r.host, int(r.prize))\n        for k, seat in enumerate(seats):", "        given = int(r.prize)\n        for k, seat in enumerate(seats):"),
    ("scatter: stakes not returned", "            amt = stake + share + (dust if k == 0 else 0)\n            self._credit(r.entries[seat].player, amt)\n            r.entries[seat].payout = u256(amt)\n            given += amt\n        if given != total:\n            raise gl.vm.UserError(\"Internal accounting error.\")\n        r.forfeited = u256(forfeits)\n        r.share_bps",
     "            amt = share + (dust if k == 0 else 0)\n            self._credit(r.entries[seat].player, amt)\n            r.entries[seat].payout = u256(amt)\n            given += amt\n        if given != total:\n            raise gl.vm.UserError(\"Internal accounting error.\")\n        r.forfeited = u256(forfeits)\n        r.share_bps"),
    ("void: prize not returned", "        given = 0\n        self._credit(r.host, int(r.prize))\n        given += int(r.prize)", "        given = 0\n        given += int(r.prize)"),
    ("void: refund_all pays nothing", "            for e in r.entries:\n                self._credit(e.player, stake)", "            for e in r.entries:\n                self._credit(e.player, 0)"),
    ("void: forfeits kept by nobody", "                self._credit(r.host, forfeits)\n                given += forfeits", "                given += forfeits"),
    ("locked not released on close", "        self.locked = u256(int(self.locked) - total)\n        r.status = u8(status)", "        r.status = u8(status)"),
    ("deposits not booked at open", "        self.deposited = u256(int(self.deposited) + prize)\n        self.locked = u256(int(self.locked) + prize)\n        return rid", "        self.locked = u256(int(self.locked) + prize)\n        return rid"),
    ("stake not locked at commit", "        self.deposited = u256(int(self.deposited) + stake)\n        self.locked = u256(int(self.locked) + stake)", "        self.deposited = u256(int(self.deposited) + stake)"),
    ("collect does not clear the credit", "        self.credits[key] = u256(0)\n        self.owed = u256(int(self.owed) - amount)", "        self.owed = u256(int(self.owed) - amount)"),
    ("collect does not book the payment", "        self.paid = u256(int(self.paid) + amount)\n        _send(who, amount)", "        _send(who, amount)"),
    ("credit not added to owed", "        self.owed = u256(int(self.owed) + amount)\n\n    def _close", "        pass\n\n    def _close"),
    # the AI
    ("referee called even when answers are identical", "        if len(forms) == 1:  # nothing to judge", "        if False:  # nothing to judge"),
    ("validator ignores the decision", "return _winner(theirs[\"groups\"], counts, total, quorum_bps) == _winner(mine[\"groups\"], counts, total, quorum_bps)", "return True"),
    ("validator takes any leader", "    if not isinstance(theirs, dict) or not _is_partition(theirs.get(\"groups\"), m):\n        return False", "    if not isinstance(theirs, dict):\n        return False"),
    ("validator accepts a failed leader (referee)", "        if not isinstance(leaders_res, gl.vm.Return):\n            return False\n        mine = _referee_once(prompt, m)", "        mine = _referee_once(prompt, m)\n        if not isinstance(leaders_res, gl.vm.Return):\n            return True"),
    ("audit validator ignores the decision", "    if not isinstance(theirs.get(\"ok\"), bool) or theirs[\"ok\"] != mine[\"ok\"]:\n        return False", "    if not isinstance(theirs.get(\"ok\"), bool):\n        return False"),
    ("partition drops the first-mention rule", "if 1 <= n <= m and n not in seen:", "if 1 <= n <= m:"),
    ("partition forgets missing answers", "    for i in range(m):\n        if i + 1 not in seen:\n            groups.append([i])", "    pass"),
    ('answers shown in join order', 'forms.sort(key=lambda f: _sha256_hex(f"{round_id}|{f[\'text\']}"))', 'pass'),
    ("verdict is the earliest answer, not the most common", "best = max(win, key=lambda i: (len(forms[i][\"seats\"]), -forms[i][\"seats\"][0]))", "best = min(win, key=lambda i: forms[i][\"seats\"][0])"),
    ("share counts all players", "r.share_bps = u32(len(win_seats) * BPS // total)", "r.share_bps = u32(len(win_seats) * BPS // n)"),
    # records, books keeping
    ("losers keep their streak", "            else:\n                self.run[key] = u32(0)", "            else:\n                pass"),
    ("best streak not kept", "                if streak > int(self.best_run.get(key, 0)):\n                    self.best_run[key] = u32(streak)", "                pass"),
    ('question stays blocked after the round', '        self.topics[f"{host}:{_sha256_hex(_topic(str(r.question)))[:24]}"] = u32(0)', '        pass'),
    ("open count not released", "        self.open_n[host] = u32(max(0, int(self.open_n.get(host, 0)) - 1))", "        pass"),
    ("accounting check removed (focused)", "        if given != total_locked:\n            raise gl.vm.UserError(\"Internal accounting error.\")", "        pass"),
    # scoring forms, the referee's inputs and refused payable calls
    ('forms merged regardless of case', 'text = str(r.entries[seat].answer)', 'text = str(r.entries[seat].answer).casefold()'),
    ('angle brackets collapse into parentheses', 'out.replace("<", "\\uff1c").replace(">", "\\uff1e")', 'out.replace("<", "(").replace(">", ")")'),
    ('topic drops the signs', 'return question.casefold().rstrip(_END_MARKS)', 'return " ".join(__import__("re").sub(r"[^\\w]+", " ", question.casefold()).split())'),
    ('audit kind back in the referee prompt', 'res = _referee(str(r.question), str(r.rule), [', 'res = _referee(str(r.question), str(r.rule) + str(r.kind), ['),
    ('unusable referee rows accepted', '    if not seen:  # rows', '    if False:  # rows'),
    ('payable refusal raises (value stranded)', '        if value == 0:\n            raise gl.vm.UserError(reason)', '        if True:\n            raise gl.vm.UserError(reason)'),
    ('refund not booked as deposited', '        self.deposited = u256(int(self.deposited) + value)\n        self._credit(who, value)', '        self._credit(who, value)'),
    ('refused value not credited', '        self._credit(who, value)\n        self.refused[key] = reason', '        self.refused[key] = reason'),
    ('refusal not counted', 'self.n_refused[key] = u32(int(self.n_refused.get(key, 0)) + 1)', 'pass'),
    ('commit to a finished round', 'if int(r.status) != OPEN:\n                problem = ROUND_OVER', 'if False:\n                problem = ROUND_OVER'),
    ('tripwire: no word boundary', 'r"|\\b(?:ai|llm|language model|assistant|referee|judge)[,:]', 'r"|(?:ai|llm|language model|assistant|referee|judge)[,:]'),
    ('audit validator ignores the verdict', '    if theirs.get("verdict") != mine["verdict"]:\n        return False\n', ''),
    ('the leader\'s grouping is stored', 'shown_groups = ([win] if win else []) + [[i] for i in rest]', 'shown_groups = groups'),
    ('entry ranks follow the leader', 'shown_groups = ([win] if win else []) + [[i] for i in rest]\n', 'shown_groups = ([win] if win else []) + [[i] for i in rest]\n        for pos, g in enumerate(groups):\n            for i in g:\n                for seat in forms[i]["seats"]:\n                    r.entries[seat].group = u32(pos + 1)\n'),
    ("the leader's note is stored without a verdict", 'self._scatter(r, now, by, SCATTERED_NOTE)', 'self._scatter(r, now, by, note or SCATTERED_NOTE)'),
]


def run_one(idx: int, label: str, old: str, new: str):
    if SRC.count(old) < 1:
        return idx, label, "BROKEN", f"the text to change was not found: {old[:60]!r}", 0.0
    work = Path(tempfile.mkdtemp(prefix=f"mut{idx}-"))
    try:
        for name in ("tests", "pytest.ini", "requirements.txt"):
            src = ROOT / name
            if src.is_dir():
                shutil.copytree(src, work / name, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
            else:
                shutil.copy(src, work / name)
        (work / "contracts").mkdir()
        (work / "contracts" / "unison.py").write_text(SRC.replace(old, new, 1))
        env = dict(os.environ, FUZZ_SEEDS="8", FUZZ_STEPS="80", PYTHONDONTWRITEBYTECODE="1", GENVM_VERSION=os.environ.get("GENVM_VERSION", "v0.6.0-rc16"))
        started = time.time()
        res = subprocess.run(
            [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider"]
            + [f"tests/direct/test_{n}.py" for n in ("scoring", "rounds", "resolution", "consensus", "adversarial", "text", "fuzz")],
            cwd=work, env=env, capture_output=True, text=True, timeout=900,
        )
        took = time.time() - started
        out = res.stdout + res.stderr
        failed = [ln for ln in out.splitlines() if ln.startswith("FAILED")]
        killed = res.returncode != 0
        crash = any(k in out for k in ("SyntaxError", "IndentationError", "errors during collection", "ERROR collecting"))
        why = failed[0][7:130] if failed else ""
        # a mutant that makes the code crash instead of misbehave is killed by luck, not by an assertion
        if killed and (crash or any(k in why for k in ("NameError", "UnboundLocalError", "AttributeError", "TypeError"))):
            return idx, label, "CRASH", why or "collection error", took
        return idx, label, "killed" if killed else "SURVIVED", why, took
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    argv = sys.argv[1:]
    jobs = int(argv[argv.index("--jobs") + 1]) if "--jobs" in argv else 4
    budget = float(argv[argv.index("--budget") + 1]) if "--budget" in argv else None
    only = None
    if "--only" in argv:
        only = {int(x) for x in argv[argv.index("--only") + 1].split(",")}
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    state_file = out / "mutation-state.json"
    state = {}
    if state_file.exists() and "--fresh" not in argv:
        state = {int(k): v for k, v in json.loads(state_file.read_text()).items()}
    todo = [(i, *m) for i, m in enumerate(MUTATIONS, 1) if (only is None or i in only) and (only is not None or i not in state)]
    print(f"{len(todo)} mutations to run ({len(state)} already done), {jobs} at a time", flush=True)
    started = time.time()
    with cf.ThreadPoolExecutor(max_workers=jobs) as pool:
        pending = list(todo)
        running = {}
        while pending or running:
            while pending and len(running) < jobs and (budget is None or time.time() - started < budget):
                m = pending.pop(0)
                running[pool.submit(run_one, *m)] = m
            if not running:
                break
            done, _ = cf.wait(list(running), return_when=cf.FIRST_COMPLETED)
            for fut in done:
                running.pop(fut)
                idx, label, status, why, took = fut.result()
                state[idx] = [label, status, why, took]
                state_file.write_text(json.dumps(state))
                print(f"  [{idx:>3}] {status:<8} {label}  ({took:.0f}s) {why if status != 'killed' else ''}", flush=True)
            if budget is not None and time.time() - started >= budget:
                pending = []
    left = [i for i in range(1, len(MUTATIONS) + 1) if i not in state]
    if left:
        print(f"\n{len(left)} mutations left; run the command again to continue.")
        sys.exit(2)
    rows = sorted((i, *state[i]) for i in state)
    survived = [r for r in rows if r[2] in ("SURVIVED", "BROKEN")]
    crashed = [r for r in rows if r[2] == "CRASH"]
    stamp = time.strftime("%Y-%m-%dT%H-%M-%S", time.gmtime())
    lines = [f"# Mutation check {stamp}", "", f"{len(rows) - len(survived)} of {len(rows)} mutations killed ({len(crashed)} of them by a crash rather than a failed assertion).", ""]
    for idx, label, status, why, took in rows:
        lines.append(f"- {status:<8} #{idx} {label}" + (f" -- {why}" if why else ""))
    (out / f"mutation-{stamp}.md").write_text("\n".join(lines) + "\n")
    print(f"\n{len(rows) - len(survived)} of {len(rows)} killed, {len(crashed)} of them by a crash. Report: reports/mutation-{stamp}.md")
    sys.exit(1 if survived else 0)


if __name__ == "__main__":
    main()

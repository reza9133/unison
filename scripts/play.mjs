// Play Unison from the command line on Studionet.
//
//   node scripts/play.mjs state                      list the latest rounds (no key needed)
//   node scripts/play.mjs state 3                    one round with its seats
//   UNISON_KEY=0x.. node scripts/play.mjs open "Which planet is the largest?" "Two answers match when they name the same planet." --prize 0.02 --stake 0.005 --players 4
//   UNISON_KEY=0x.. node scripts/play.mjs join 3 "the gas giant Jupiter"     commits to an answer (a salt is made and kept in .unison-secrets.json)
//   UNISON_KEY=0x.. node scripts/play.mjs reveal 3
//   UNISON_KEY=0x.. node scripts/play.mjs resolve 3
//   UNISON_KEY=0x.. node scripts/play.mjs cancel 3 | collect
//
// The contract comes from UNISON_ADDRESS or the file .unison-address (written by deploy.mjs). `open` takes
// --prize and --stake in GEN, --players (3 to 16), --commit and --reveal in seconds, --quorum in basis points.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { commitmentOf, newSalt } from "./commit.mjs";
import { actor, decide, detectFeePath, fmt, loadSdk, outcome, quoteFees, retrying } from "./lib.mjs";

const [cmd, ...rest] = process.argv.slice(2);
const positional = rest.filter((a, i) => !a.startsWith("--") && !(i > 0 && rest[i - 1].startsWith("--")));
const opt = (name, fallback) => {
  const i = rest.indexOf(`--${name}`);
  return i >= 0 ? rest[i + 1] : fallback;
};
const gen = (text) => {
  const [whole, frac = ""] = String(text).split(".");
  return BigInt(whole) * 10n ** 18n + BigInt((frac + "0".repeat(18)).slice(0, 18));
};
const fail = (m) => {
  console.error(m);
  process.exit(1);
};

const addrFile = new URL("../.unison-address", import.meta.url);
const ADDRESS = process.env.UNISON_ADDRESS || (existsSync(addrFile) ? readFileSync(addrFile, "utf8").trim() : "");
if (!/^0x[0-9a-fA-F]{40}$/.test(ADDRESS)) fail("Set UNISON_ADDRESS (or run deploy.mjs first).");
const secretsFile = new URL("../.unison-secrets.json", import.meta.url);
const secrets = existsSync(secretsFile) ? JSON.parse(readFileSync(secretsFile, "utf8")) : {};

const { sdk, studionet, RPC } = await loadSdk();
const reader = sdk.createClient({ chain: studionet });
const read = async (fn, args = []) => JSON.parse(String(await retrying(() => reader.readContract({ address: ADDRESS, functionName: fn, args }), { label: fn })));

async function me() {
  const key = process.env.UNISON_KEY;
  if (!/^0x[0-9a-fA-F]{64}$/.test(key ?? "")) fail("Set UNISON_KEY to a private key (0x...) of an account funded on Studionet.");
  return actor(sdk, studionet, "you", key);
}
async function send(who, fn, args, { value = 0n, transfers = false, accepted } = {}) {
  const told = () => read("refusal_of", [who.address]);
  const before = accepted ? (await told()).count : 0;
  const call = { address: ADDRESS, functionName: fn, args, ...(value ? { value } : {}) };
  const fees = await quoteFees(await detectFeePath(RPC), who, call, { transfers });
  const hash = await retrying(() => who.client.writeContract(fees ? { ...call, fees } : call), { label: fn, tries: 3 });
  console.log(`sent ${fn}: ${hash}`);
  const out = outcome(await decide(who.client, hash));
  // a refused payable call does not fail: the contract credits the value back and records why
  if (out.ok && accepted) {
    for (let i = 0; i < 10; i++) {
      const now = await told();
      if (now.count > before) {
        console.log(`refused: ${now.reason}\nThe ${fmt(value)} you sent is credited back to you; run: node scripts/play.mjs collect`);
        process.exitCode = 1;
        return;
      }
      if (await accepted()) break;
    }
  }
  console.log(out.ok ? `done (${out.status})` : `refused or failed: ${out.status} ${out.detail ?? ""}`);
  process.exitCode = out.ok ? 0 : 1;
}

const show = (r) => {
  console.log(`#${r.id} ${r.state}${r.clarity ? ` (${r.clarity})` : ""}  ${r.question}`);
  console.log(`   rule: ${r.rule}`);
  console.log(`   prize ${fmt(r.prize)}, stake ${fmt(r.stake)}, ${r.players}/${r.max_players} players, ${r.revealed} revealed, quorum ${r.quorum_bps / 100}%`);
  if (r.state === "OPEN") console.log(`   commits until ${new Date(r.commit_end * 1000).toISOString()}, reveals until ${new Date(r.reveal_end * 1000).toISOString()}`);
  if (r.focal) console.log(`   verdict: "${r.focal}" (${r.agree} of ${r.revealed} agreed)`);
  if (r.note) console.log(`   note: ${r.note}`);
};

switch (cmd) {
  case "state": {
    if (positional[0] !== undefined) {
      show(await read("get_round", [Number(positional[0])]));
      for (const s of await read("entries_of", [Number(positional[0])])) console.log(`   seat ${s.seat} ${s.player} ${s.revealed ? `"${s.answer}"${s.won ? " WON" : ""}` : "(hidden)"}${BigInt(s.payout) ? ` credited ${fmt(s.payout)}` : ""}`);
    } else {
      for (const r of (await read("list_rounds", [0, 10])).reverse()) show(r);
      console.log(await read("stats"));
    }
    break;
  }
  case "open": {
    const [question, rule = ""] = positional;
    if (!question) fail('usage: open "<question>" "<match rule>" [--prize 0.02 --stake 0.005 --players 4 --commit 600 --reveal 600 --quorum 5000]');
    const who = await me();
    const rounds = async () => (await read("stats")).rounds;
    const had = await rounds();
    await send(who, "open_round", [question, rule, gen(opt("stake", "0.005")), Number(opt("players", "4")), Number(opt("commit", "600")), Number(opt("reveal", "600")), Number(opt("quorum", "5000"))], { value: gen(opt("prize", "0.02")), accepted: async () => (await rounds()) > had });
    break;
  }
  case "join": {
    const who = await me();
    const id = Number(positional[0]);
    const answer = positional[1];
    if (!answer) fail('usage: join <round id> "<answer>"');
    const round = await read("get_round", [id]);
    // an answer that cannot be revealed would cost the stake, so ask the contract first
    const usable = await read("check_answer", [answer]);
    if (!usable.ok) fail(`This answer could never be revealed: ${usable.reason}`);
    const salt = newSalt();
    const commitment = commitmentOf(id, who.address, answer, salt);
    // keep every salt ever made for this seat: overwriting one with that of a later, refused commit would lose the stake
    const key = `${id}:${who.address.toLowerCase()}`;
    secrets[key] = [...[secrets[key] ?? []].flat(), { answer, salt }];
    writeFileSync(secretsFile, JSON.stringify(secrets, null, 2));
    const seated = async () => (await read("entries_of", [id])).some((s) => s.commitment === commitment);
    await send(who, "commit", [id, commitment], { value: BigInt(round.stake), accepted: seated });
    break;
  }
  case "reveal": {
    const who = await me();
    const id = Number(positional[0]);
    const saved = [secrets[`${id}:${who.address.toLowerCase()}`] ?? []].flat();
    const seats = await read("entries_of", [id]);
    const mine = saved.find((x) => seats.some((s) => s.commitment === commitmentOf(id, who.address, x.answer, x.salt)));
    if (!mine) fail("No saved answer matches your seat in this round (.unison-secrets.json).");
    await send(who, "reveal", [id, mine.answer, mine.salt]);
    break;
  }
  case "resolve":
  case "cancel":
  case "abandon":
    await send(await me(), cmd, [Number(positional[0])]);
    break;
  case "collect":
    await send(await me(), "collect", [], { transfers: true });
    break;
  default:
    console.log(readFileSync(new URL(import.meta.url), "utf8").split("\n").slice(0, 13).join("\n"));
}

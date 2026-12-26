// Shared plumbing for the live scripts: the SDK, the network clock, paced and retried RPC calls, Studio v0.123 fees.
import { outcome } from "./receipt.mjs";

export const GEN = 10n ** 18n;
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const replacer = (_k, v) => (typeof v === "bigint" ? v.toString() : v);
export const same = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();
export const fmt = (w) => {
  w = BigInt(w);
  const s = (w < 0n ? -w : w).toString().padStart(19, "0");
  const frac = s.slice(-18).replace(/0+$/, "");
  return `${w < 0n ? "-" : ""}${s.slice(0, -18)}${frac ? "." + frac : ""} GEN`;
};

// Studionet allows about 60 requests a minute per IP and wants strict nonce order, so every request is spaced out and
// transient failures are retried with a growing pause.
export const REHEARSAL = process.env.UNISON_REHEARSAL || "";
export const MIN_RPC_GAP_MS = REHEARSAL ? 0 : 1600;
let lastRequestAt = 0;
export async function pace() {
  const wait = lastRequestAt + MIN_RPC_GAP_MS - Date.now();
  lastRequestAt = Math.max(Date.now(), lastRequestAt + (wait > 0 ? MIN_RPC_GAP_MS : 0));
  if (wait > 0) await sleep(wait);
}
const TRANSIENT = /429|502|503|504|timeout|timed out|ETIMEDOUT|ECONNRESET|ECONNREFUSED|EAI_AGAIN|fetch failed|socket hang up|rate limit|Too Many Requests|Bad Gateway|Service Unavailable|Gateway Time-?out/i;
export async function retrying(fn, { tries = 6, base = 3000, label = "request" } = {}) {
  for (let attempt = 1; ; attempt++) {
    await pace();
    try {
      return await fn();
    } catch (err) {
      const text = `${err?.shortMessage ?? ""} ${err?.message ?? err} ${err?.cause?.message ?? ""} ${err?.details ?? ""}`;
      if (attempt >= tries || !TRANSIENT.test(text)) throw err;
      const pause = base * 2 ** (attempt - 1);
      console.log(`  (${label}: transient error, retrying in ${Math.round(pause / 1000)}s: ${text.trim().slice(0, 90)})`);
      await sleep(pause);
    }
  }
}

export async function loadSdk() {
  if (REHEARSAL) return (await import("./rehearsal.mjs")).fakeSdk(REHEARSAL); // offline rehearsal against tests/rehearsal.py
  const sdk = await import("genlayer-js");
  const { studionet } = await import("genlayer-js/chains");
  const RPC = studionet?.rpcUrls?.default?.http?.[0];
  if (!RPC) throw new Error("The studionet chain definition has no RPC url.");
  return { sdk, studionet, RPC };
}

export async function rpc(RPC, method, params = [], { tries = 6 } = {}) {
  return retrying(
    async () => {
      const res = await fetch(RPC, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }) });
      const text = await res.text();
      if (!res.ok && !text.startsWith("{")) throw new Error(`${method}: HTTP ${res.status}`);
      let body;
      try {
        body = JSON.parse(text);
      } catch {
        throw new Error(`${method}: HTTP ${res.status} (not JSON)`);
      }
      if (body.error) {
        const err = new Error(`${method}: ${body.error.message ?? JSON.stringify(body.error)}`);
        err.rpcCode = body.error.code;
        throw err;
      }
      return { result: body.result, date: res.headers.get("date") };
    },
    { label: method, tries },
  );
}

/** Studio v0.123 (Consensus v0.6) answers sim_getFeeConfig and requires fees on deploy and write transactions.
 *  A -32601 error means the legacy v0.121; a network error means "unknown" (never treated as legacy). */
export async function detectFeePath(RPC) {
  try {
    const { result } = await rpc(RPC, "sim_getFeeConfig", [], { tries: 3 });
    return result !== undefined && result !== null ? "v0.6" : "unknown";
  } catch (err) {
    if (err?.rpcCode === -32601 || /method not found/i.test(String(err?.message))) return "legacy";
    return "unknown";
  }
}

export const EXECUTION_BUDGET = 100000000000000000n; // 0.1 GEN per consensus round, unused fees are refunded

const toFees = (e) => ({
  distribution: e.distribution,
  ...(e.messageAllocations?.length ? { messageAllocations: e.messageAllocations } : {}),
  feeValue: e.feeValue,
});

/** Fees for one transaction. `transfers` marks calls that send native value (collect): their message allocations
 *  come from simulating the call; when that fails (or for calls that are expected to be refused) the plain estimate
 *  with an explicit execution budget is used. Returns undefined on the legacy path. */
export async function quoteFees(feePath, actor, call, { transfers = false } = {}) {
  if (feePath === "legacy") return undefined;
  const client = actor.client;
  if (transfers && typeof client.estimateTransactionFeesForWrite === "function") {
    try {
      const est = await retrying(() => client.estimateTransactionFeesForWrite({ account: actor.account, address: call.address, functionName: call.functionName, args: call.args ?? [], value: call.value ?? 0n }), { label: "estimate fees for write", tries: 3 });
      if (est?.distribution) return toFees(est);
    } catch {
      /* fall back to the plain estimate */
    }
  }
  const est = await retrying(() => client.estimateTransactionFees({ executionBudgetPerRound: EXECUTION_BUDGET }), { label: "estimate fees" });
  return toFees(est);
}

export async function decide(client, hash, { retries = 400, interval = 5000 } = {}) {
  const opts = { hash, retries, interval };
  return typeof client.waitForDecision === "function" ? client.waitForDecision(opts) : client.waitForTransactionReceipt({ ...opts, status: "ACCEPTED" });
}

export function actor(sdk, studionet, name, key) {
  const account = sdk.createAccount(key);
  return { name, key, account, address: account.address, client: sdk.createClient({ chain: studionet, account }) };
}

export { outcome };

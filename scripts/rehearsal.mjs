// A stand-in for genlayer-js that talks to tests/rehearsal.py (UNISON_REHEARSAL=http://127.0.0.1:4777).
// It only exists so that the live scripts can be rehearsed offline against the real contract code.
import { createHash } from "node:crypto";

const enc = (v) => JSON.parse(JSON.stringify(v, (_k, x) => (typeof x === "bigint" ? { $bigint: x.toString() } : x)));

export function fakeSdk(url) {
  const post = async (path, body) => {
    const res = await fetch(url + path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(enc(body)) });
    const out = await res.json();
    if (!res.ok || out.error) {
      const err = new Error(typeof out.error === "string" ? out.error : out.error?.message ?? `HTTP ${res.status}`);
      throw err;
    }
    return out;
  };
  const createAccount = (key) => ({ key, address: "0x" + createHash("sha256").update(String(key)).digest("hex").slice(0, 40) });
  const createClient = ({ account } = {}) => ({
    async readContract({ address, functionName, args = [] }) {
      void address;
      return (await post("/call", { op: "read", from: account?.address, fn: functionName, args })).result;
    },
    async writeContract({ functionName, args = [], value = 0n, fees }) {
      return (await post("/call", { op: "write", from: account.address, fn: functionName, args, value, fees: fees ?? null })).hash;
    },
    async deployContract({ fees }) {
      if (!fees) throw new Error("FeeValueMustBeNonZero (the rehearsal requires fees like Studio v0.123)");
      return (await post("/call", { op: "deploy", from: account.address })).hash;
    },
    async waitForDecision({ hash }) {
      return (await post("/call", { op: "receipt", hash })).receipt;
    },
    async waitForTransactionReceipt({ hash }) {
      return (await post("/call", { op: "receipt", hash })).receipt;
    },
    async estimateTransactionFees() {
      return { distribution: { rehearsal: true }, feeValue: 1n };
    },
    async estimateTransactionFeesForWrite() {
      return { distribution: { rehearsal: true }, feeValue: 1n, messageAllocations: [] };
    },
  });
  const studionet = { rpcUrls: { default: { http: [url + "/rpc"] } } };
  return { sdk: { createAccount, createClient }, studionet, RPC: url + "/rpc" };
}

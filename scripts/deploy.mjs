// Deploys contracts/unison.py to Studionet and prints the address.
// Usage: HOST_KEY=0x... node scripts/deploy.mjs      (the address is also written to .unison-address)
import { readFileSync, writeFileSync } from "node:fs";
import { actor, decide, detectFeePath, loadSdk, outcome, quoteFees, retrying } from "./lib.mjs";

export async function deploy(key = process.env.DEPLOY_KEY ?? process.env.HOST_KEY) {
  if (!/^0x[0-9a-fA-F]{64}$/.test(key ?? "")) {
    throw new Error("Set DEPLOY_KEY (or HOST_KEY) to the private key (0x...) of an account funded on Studionet.");
  }
  const { sdk, studionet, RPC } = await loadSdk();
  const who = actor(sdk, studionet, "deployer", key);
  const feePath = await detectFeePath(RPC);
  console.log(`Studio fee path: ${feePath === "v0.6" ? "v0.123 (fees required)" : feePath}`);
  const code = new Uint8Array(readFileSync(new URL("../contracts/unison.py", import.meta.url)));
  console.log(`Deploying from ${who.address} ...`);
  const fees = await quoteFees(feePath, who, {});
  const hash = await retrying(() => who.client.deployContract({ code, args: [], ...(fees ? { fees } : {}) }), { label: "deploy", tries: 3 });
  const receipt = await decide(who.client, hash);
  const out = outcome(receipt);
  // a deployment that finished with an error never has a usable address: stop here instead of looking for one
  if (out.known && !out.ok) throw new Error(`Deployment was decided as ${out.status}. ${out.detail ?? ""}`);
  if (!out.known) console.log(`note: the receipt has no readable result (${out.status}); continuing to look for the contract address.`);
  const address = receipt?.txDataDecoded?.contractAddress ?? receipt?.data?.contract_address ?? receipt?.recipient ?? receipt?.to_address;
  if (!address) throw new Error(`Deployed, but the address is not in the receipt. Look up transaction ${hash} in the explorer.`);
  return { address, hash };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  try {
    const { address, hash } = await deploy();
    writeFileSync(new URL("../.unison-address", import.meta.url), address + "\n");
    console.log(`Contract: ${address}\nTransaction: ${hash}`);
    console.log("Use it with:  UNISON_ADDRESS=" + address);
  } catch (err) {
    console.error(String(err?.message ?? err));
    process.exit(1);
  }
}

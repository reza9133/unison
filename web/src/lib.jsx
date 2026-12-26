import {createClient} from "genlayer-js";
import {studionet} from "genlayer-js/chains";
import {outcome} from "./receipt.mjs";
export const chain=studionet,C="0xB43FFdcB7E869815c0094CDddCaD64a86bCC5E56",EXP="https://explorer-studio.genlayer.com",GEN=10n**18n;
export const fmt=w=>{w=BigInt(w);const f=(w%GEN).toString().padStart(18,"0").replace(/0+$/,"");return `${w/GEN}${f?"."+f:""} GEN`};
export const wei=v=>{if(!/^\d+(\.\d{0,18})?$/.test(v))throw Error("Enter a GEN amount such as 0.01");const[a,b=""]=v.split(".");return BigInt(a)*GEN+BigInt(b.padEnd(18,"0"))};
export const sha=async s=>[...new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(s)))].map(b=>b.toString(16).padStart(2,"0")).join("");
const reader=createClient({chain});
export const read=async(functionName,args=[])=>window.__DEMO?window.__DEMO.read(functionName,args):reader.readContract({address:C,functionName,args});
export const json=async(f,a)=>JSON.parse(await read(f,a));
export async function write({account,provider,ensureChain},notify,functionName,args=[],value=0n){
 if(!account)throw Error("Connect your wallet first.");await ensureChain();
 const before=value>0n?(await json("refusal_of",[account])).count:0;
 notify("Confirm in your wallet…",true);
 if(window.__DEMO)await window.__DEMO.write(functionName,args,value);else{
  const client=createClient({chain,account,provider}),call={address:C,functionName,args,value};let fees,e;
  try{if(functionName==="collect")try{e=await client.estimateTransactionFeesForWrite({...call,account})}catch{}
   if(!e?.distribution)e=await client.estimateTransactionFees({executionBudgetPerRound:GEN/10n});
   fees={distribution:e.distribution,feeValue:e.feeValue,...(e.messageAllocations?.length&&{messageAllocations:e.messageAllocations})}}catch(x){console.warn("No fee quote",x)}
  const hash=await client.writeContract(fees?{...call,fees}:call);
  notify(<>Validators are deciding. <a href={`${EXP}/tx/${hash}`} target="_blank" rel="noreferrer">View transaction</a></>,true);
  const wait={hash,interval:5000,retries:400};
  const r=outcome(await(client.waitForDecision?client.waitForDecision(wait):client.waitForTransactionReceipt({...wait,status:"ACCEPTED"})));
  if(!r.ok)throw Error(r.known?"The contract rejected this call.":"Result unreadable; check the explorer.")}
 if(value>0n){const a=await json("refusal_of",[account]);if(a.count>before)throw Error(a.reason+" Your GEN was credited back; collect it on My account.")}
 notify("Done. The contract accepted it.")}

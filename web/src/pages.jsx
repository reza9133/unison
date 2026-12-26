import {useEffect,useRef,useState} from "react";
import {Link,useNavigate,useParams} from "react-router-dom";
import {useApp} from "./app-context.jsx";
import {C,fmt,json,read,sha,wei} from "./lib.jsx";
import docs from "./docs.html?raw";

function useLoad(fn,deps){const[s,set]=useState({});useEffect(()=>{let live=true;fn().then(data=>live&&set({data}),error=>live&&set({error}));return()=>{live=false}},deps);return s}
const Wait=({error})=>error?<p>Could not read the contract: {error.message} <button onClick={()=>location.reload()}>Try again</button></p>:<p><i className="spin"/>Reading the contract…</p>;
function useNow(){const[n,set]=useState(Date.now()/1000);useEffect(()=>{const t=setInterval(()=>set(Date.now()/1000),1000);return()=>clearInterval(t)},[]);return n}
const left=(t,now)=>{const s=Math.max(0,Math.floor(t-now));return s?`${Math.floor(s/3600)}h ${Math.floor(s%3600/60)}m ${s%60}s`:"closed"};

function Voices(){const ref=useRef();useEffect(()=>{const cv=ref.current,x=cv.getContext("2d"),calm=matchMedia("(prefers-reduced-motion:reduce)").matches;let t=0,id;const draw=()=>{const w=cv.width=cv.clientWidth,h=cv.height=240;for(let i=0;i<9;i++){x.beginPath();x.strokeStyle=i===4?"#1f6f6b":"#a67c1b66";x.lineWidth=i===4?3:1;for(let p=0;p<=w;p+=6){const k=(1-p/w)**2;x.lineTo(p,h/2+k*(i-4)*24+Math.sin(p/40-t+i*k*2)*(6+18*k))}x.stroke()}t+=.04;if(!calm)id=requestAnimationFrame(draw)};draw();return()=>cancelAnimationFrame(id)},[]);return <canvas ref={ref} aria-hidden="true"/>}

export const Home=()=><><h1>Say what everyone else will say.</h1><p>Answer in your own words. GenLayer validators decide which answers mean the same thing, and the biggest group wins.</p><Link className="btn" to="/play">Play a round</Link> <Link className="btn" to="/host">Host a round</Link><Voices/><div className="grid">{[["Commit","Lock a stake behind a hidden answer."],["Reveal","Show it once joining closes."],["Resolve","Validators group by meaning; the contract pays."]].map(([h,p])=><div className="sheet" key={h}><h3>{h}</h3>{p}</div>)}</div></>;

export function Rounds(){const{version}=useApp(),{data,error}=useLoad(()=>json("list_rounds",[0,50]),[version]);
 return <><h1>Rounds</h1>{!data?<Wait error={error}/>:data.length?data.map(r=><Link className="row" key={r.id} to={`/play/${r.id}`}><h3>{r.question}</h3><span className="tag">{r.state}</span> Prize {fmt(r.prize)}, stake {fmt(r.stake)}, {r.players}/{r.max_players} players</Link>):<p>No rounds yet. <Link to="/host">Open the first one.</Link></p>}</>}

export function Round(){const n=Number(useParams().id),{conn,run,busy,version,notify}=useApp(),now=useNow();
 const{data,error}=useLoad(()=>Promise.all([json("get_round",[n]),json("entries_of",[n])]),[n,version]);
 if(!data)return <Wait error={error}/>;
 const[r,es]=data,me=conn?.account.toLowerCase(),mine=es.find(e=>e.player.toLowerCase()===me),host=r.host.toLowerCase()===me,open=r.status===0,key=`unison:${C}:${n}:${me}`;
 let saved={};try{saved=JSON.parse(localStorage.getItem(key))||{}}catch{}
 const commit=async e=>{e.preventDefault();const answer=new FormData(e.target).get("answer");if(!answer.trim())return notify("Write an answer first.");if(!me)return notify("Connect your wallet first.");const salt=crypto.randomUUID().replaceAll("-","");localStorage.setItem(key,JSON.stringify({answer,salt}));await run("commit",[n,await sha(`unison/1|${n}|${me}|${answer}|${salt}`)],BigInt(r.stake))};
 const reveal=e=>{e.preventDefault();const f=new FormData(e.target);run("reveal",[n,f.get("answer"),f.get("salt")])};
 const act=(name,label)=><button disabled={busy} onClick={()=>run(name,[n])}>{label}</button>;
 return <><p><Link to="/play">All rounds</Link></p><h2>{r.question}</h2><div className="sheet"><span className="tag">{r.state}</span><p><b>Match rule:</b> {r.rule}</p><p>Prize {fmt(r.prize)}. Stake {fmt(r.stake)}. Quorum {r.quorum_bps/100}%.</p>
 {open?<p>Commit: <b>{left(r.commit_end,now)}</b>. Reveal: <b>{left(r.reveal_end,now)}</b>.</p>:<><h3>{r.focal?`Verdict: ${r.focal} (${r.clarity})`:r.note}</h3>{r.groups.map((g,i)=><p key={i}>{g.players} × {g.answers.join(", ")}</p>)}</>}</div>
 {open&&<div className="sheet">
 {now<r.commit_end&&!mine&&!host&&r.players<r.max_players&&<form onSubmit={commit}><h3>Join this round</h3><label>Your hidden answer<input name="answer" id="ans" maxLength="80"/></label><p>Your answer and salt are saved in this browser. Reveal from the same browser.</p><button id="commit" disabled={busy}>Lock {fmt(r.stake)} and commit</button></form>}
 {r.players>=3&&now>=r.commit_end&&now<r.reveal_end&&mine&&!mine.revealed&&<form onSubmit={reveal} key={me}><h3>Reveal</h3><label>Answer<input name="answer" defaultValue={saved.answer}/></label><label>Salt<input name="salt" defaultValue={saved.salt}/></label><button disabled={busy}>Reveal my answer</button></form>}
 {now>=r.commit_end&&(r.players<3||r.revealed===r.players||now>=r.reveal_end)&&act("resolve","Resolve round")}
 {host&&!r.players&&act("cancel","Cancel round")}
 {now>=r.reveal_end+259200&&act("abandon","Abandon round")}</div>}
 <h3>Seats</h3><table><thead><tr><th>Player</th><th>Answer</th><th>Payout</th></tr></thead><tbody>{es.map(e=><tr key={e.seat}><td>{e.player.slice(0,10)}…</td><td>{e.revealed?e.answer:"hidden"}</td><td>{fmt(e.payout)}</td></tr>)}</tbody></table></>}

export function Host(){const{run,busy,notify}=useApp(),go=useNavigate();
 const submit=async e=>{e.preventDefault();const f=Object.fromEntries(new FormData(e.target));try{if(await run("open_round",[f.q,f.rule,wei(f.stake),+f.max,f.cm*60,f.rv*60,f.qr*100],wei(f.prize)))go("/play")}catch(x){notify(x.message)}};
 return <><h1>Host a round</h1><form className="sheet" onSubmit={submit}><label>Question<input name="q" id="q" maxLength="200" required/></label><label>Match rule (empty uses the default)<textarea name="rule" maxLength="200"/></label><div className="grid">{[["prize","Prize (GEN)","0.01"],["stake","Stake (GEN)","0.001"],["max","Max players (3–16)","8"],["cm","Commit window (minutes)","30"],["rv","Reveal window (minutes)","30"],["qr","Quorum (%)","50"]].map(([k,l,v])=><label key={k}>{l}<input name={k} defaultValue={v} required/></label>)}</div><button disabled={busy}>Fund and open round</button></form></>}

export function Account(){const{conn,run,busy,version}=useApp(),a=conn?.account;
 const{data,error}=useLoad(()=>Promise.all([json("stats"),json("solvency"),a?read("credit_of",[a]):null,a?json("record_of",[a]):null]),[a,version]);
 if(!data)return <Wait error={error}/>;const[s,b,c,p]=data;
 return <><h1>My account</h1>{p?<div className="sheet"><h2>{fmt(c)}</h2><p>ready to collect</p><button disabled={busy||c==="0"} onClick={()=>run("collect")}>Collect</button><p>Played {p.played}, agreed {p.agreed}, streak {p.streak}, best {p.best_streak}.</p></div>:<p>Connect your wallet to see your balance and record.</p>}<div className="sheet"><h3>Contract books {b.balanced?"(balanced)":"(check)"}</h3><p>{s.rounds} rounds: {s.focused} focused, {s.scattered} scattered, {s.void} void.</p><p>Deposited {fmt(b.deposited)}. Paid {fmt(b.paid)}. Locked {fmt(b.locked)}.</p></div></>}

export const Docs=()=><div dangerouslySetInnerHTML={{__html:docs}}/>;

export function Demo(){const ref=useRef(),[src,set]=useState();
 useEffect(()=>{let url;fetch("/assets/demo.mp4").then(r=>{if(!r.ok)throw 0;return r.blob()}).then(b=>set(url=URL.createObjectURL(b))).catch(()=>set("/assets/demo.mp4"));return()=>url&&URL.revokeObjectURL(url)},[]);
 return <><h1>Watch a round</h1><p>Recorded on this site with a simulated wallet and sample data.</p><video ref={ref} src={src} controls playsInline/><p>{[[0,"Home"],[5,"Connect"],[10,"Rounds"],[15,"Commit"],[21,"Host"],[27,"Account"],[32,"Docs"]].map(([s,n])=><button className="alt" key={s} onClick={()=>{ref.current.currentTime=s;ref.current.play()}}>{n}</button>)}</p></>}

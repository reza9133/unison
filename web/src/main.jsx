import {createRoot} from "react-dom/client";
import {useRef} from "react";
import {BrowserRouter,NavLink,Routes,Route} from "react-router-dom";
import {AppProvider,useApp} from "./app-context.jsx";
import {chain,C,EXP} from "./lib.jsx";
import {Home,Rounds,Round,Host,Account,Docs,Demo} from "./pages.jsx";
import "./style.css";
function Wallet(){const{wallets,conn,connect,disconnect}=useApp(),d=useRef();
 if(conn)return <div><span className="tag">{conn.info.name} {conn.account.slice(0,6)}…{conn.account.slice(-4)}</span> <button className="alt" onClick={disconnect}>Disconnect</button></div>;
 return <div><button id="on" onClick={()=>d.current.showModal()}>Connect wallet</button><dialog ref={d}><h3>Choose a wallet</h3>{wallets.length?wallets.map(w=><button key={w.info.rdns} data-r={w.info.rdns} onClick={()=>{d.current.close();connect(w)}}>{w.info.name}</button>):<p>No EIP-6963 wallet found. Install MetaMask or Rabby, then reload.</p>}<button className="alt" onClick={()=>d.current.close()}>Close</button></dialog></div>}
function App(){const{conn,switchNet}=useApp();return <>
 {conn&&conn.chainId!==chain.id&&<div id="net">Your wallet is on another network. <button onClick={switchNet}>Switch to {chain.name}</button></div>}
 <header><b><img src="/assets/logo.svg" width="42" alt=""/>Unison</b><nav>{[["/","Home"],["/play","Rounds"],["/host","Host"],["/me","My account"],["/docs","Docs"],["/demo","Demo"]].map(([to,l])=><NavLink key={to} to={to} end={to==="/"}>{l}</NavLink>)}</nav><Wallet/></header>
 <main><Routes><Route path="/" element={<Home/>}/><Route path="/play" element={<Rounds/>}/><Route path="/play/:id" element={<Round/>}/><Route path="/host" element={<Host/>}/><Route path="/me" element={<Account/>}/><Route path="/docs" element={<Docs/>}/><Route path="/demo" element={<Demo/>}/><Route path="*" element={<Home/>}/></Routes></main>
 <footer><span>Built on</span><img src="/assets/genlayer.svg" alt="GenLayer"/><a href="https://github.com/reza9133/union">GitHub</a><a href="https://x.com/amirhp771">X @amirhp771</a><a href={`${EXP}/address/${C}`}>Contract <small>{C}</small></a></footer></>}
createRoot(document.getElementById("root")).render(<BrowserRouter><AppProvider><App/></AppProvider></BrowserRouter>);

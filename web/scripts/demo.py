import json,time,subprocess,glob,shutil
from playwright.sync_api import sync_playwright
A="0x1111111111111111111111111111111111111111"
MOCK="""(()=>{const A='%s',now=Math.floor(Date.now()/1000),r={id:0,host:'0x2222222222222222222222222222222222222222',question:'What is the largest planet in our solar system?',rule:'Same planet counts as the same answer.',prize:'10000000000000000',stake:'1000000000000000',quorum_bps:5000,max_players:8,players:2,revealed:0,status:0,state:'OPEN',commit_end:now+1800,reveal_end:now+3600,groups:[]};
window.__DEMO={read:async f=>f==='list_rounds'?JSON.stringify([r]):f==='get_round'?JSON.stringify(r):f==='entries_of'?'[]':f==='credit_of'?'12000000000000000':f==='record_of'?'{"played":3,"agreed":2,"streak":1,"best_streak":2}':f==='stats'?'{"rounds":1,"focused":0,"scattered":0,"void":0}':f==='solvency'?'{"balanced":true,"deposited":"12000000000000000","paid":"0","locked":"12000000000000000"}':'{"count":0,"reason":""}',write:async()=>new Promise(s=>setTimeout(s,1500))};
const p={request:async({method})=>method.includes('ccounts')?[A]:method==='eth_chainId'?'0xf22f':null,on(){},removeListener(){}};
addEventListener('eip6963:requestProvider',()=>dispatchEvent(new CustomEvent('eip6963:announceProvider',{detail:{info:{name:'Demo wallet',rdns:'demo'},provider:p}})))})()"""%A
srv=subprocess.Popen(["npx","vite","preview","--port","8765","--strictPort"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);time.sleep(4)
errors=[];shutil.rmtree("/tmp/v",ignore_errors=True)
with sync_playwright() as p:
  b=p.chromium.launch();c=b.new_context(viewport={"width":1280,"height":720},record_video_dir="/tmp/v",record_video_size={"width":1280,"height":720});c.add_init_script(MOCK)
  g=c.new_page();g.on("pageerror",lambda e:errors.append(str(e)));t0=time.time()
  def at(s):g.wait_for_timeout(max(0,(s-(time.time()-t0))*1000))
  def go(u,text):
    path="/" if u=="index.html" else "/"+u[:-5]
    if g.url=="about:blank": g.goto("http://localhost:8765"+path)
    else: g.click(f'nav a[href="{path}"]')
    cap(text)
  def cap(text):
    g.evaluate("""t=>{document.getElementById('cap')?.remove();const d=document.createElement('div');d.id='cap';d.textContent=t+' (simulated wallet and data)';d.style.cssText='position:fixed;bottom:0;left:0;right:0;background:#14213d;color:#fff;text-align:center;padding:14px;font-size:22px;z-index:99';document.body.append(d)}""",text)
  go("index.html","Unison: players converge on one answer");at(3);g.screenshot(path="/tmp/home.png");at(5)
  g.click("#on");g.wait_for_timeout(1800);g.click("[data-r=demo]");at(10)
  go("play.html","Choose a round");at(14)
  g.click(".row");cap("Commit a hidden answer");at(17);g.fill("#ans","Jupiter");at(18);g.click("#commit");at(21)
  go("host.html","Host: write a question and fund the prize");g.fill("#q","Name a primary colour of light.");at(25);g.mouse.wheel(0,500);at(27)
  go("me.html","Collect winnings and check your record");g.screenshot(path="/tmp/me.png");at(32)
  go("docs.html","Read the documentation");at(34);g.mouse.wheel(0,700);at(38)
  c.close();b.close()
srv.terminate()
subprocess.run(["ffmpeg","-y","-loglevel","error","-i",glob.glob("/tmp/v/*.webm")[0],"-c:v","libx264","-pix_fmt","yuv420p","-r","25","-g","25","-movflags","+faststart","public/assets/demo.mp4"],check=True)
print("errors:",errors)

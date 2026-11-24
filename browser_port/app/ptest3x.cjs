const { chromium } = require('playwright'); const http=require('http'),fs=require('fs'),path=require('path');
const D='/mnt/user-data/uploads/Project management - Fullcast/DBX csv/';
const dbx=D+'FY28 Fullcast_ Custom Field Prep [Prev -Dummy Data Load]  - DBX_17Nov.csv';
const seg=process.argv[2], biFile=D+process.argv[3], iter=process.argv[4], refLock=process.argv[5];
const srv=http.createServer((q,r)=>{const f=path.join('dist',q.url==='/'?'index.html':q.url.split('?')[0]);try{const b=fs.readFileSync(f);r.setHeader('content-type',f.endsWith('.js')?'text/javascript':'text/html; charset=utf-8');r.end(b)}catch(e){r.statusCode=404;r.end()}}).listen(8098,async()=>{
 const br=await chromium.launch(); const pg=await br.newPage({viewport:{width:1280,height:900}});
 await pg.addInitScript(()=>{window.__saved={};window.claude={use:async(n)=>n==='downloads'?{save:async({filename,data})=>{window.__saved[filename]=typeof data==='string'?data:Array.from(data).length+' bytes'}}:null}});
 pg.on('pageerror',e=>console.log('PAGEERR',e.message));
 await pg.goto('http://localhost:8098/'); await pg.waitForFunction(()=>document.querySelectorAll('#seg option').length>0);
 await pg.selectOption('#seg',seg); await pg.setInputFiles('#dbx',dbx); await pg.setInputFiles('#bi',biFile); await pg.fill('#iter',iter); await pg.fill('#f-eb','MM_PVT_NA_US_2001'); await pg.screenshot({path:'/tmp/shot_top.png'});
 const t0=Date.now(); await pg.click('#run');
 await pg.waitForFunction(()=>!document.querySelector('#run').disabled,null,{timeout:200000}).catch(()=>{}); await pg.waitForTimeout(500);
 const gate=!(await pg.$eval('#gate',e=>e.hidden)); console.log('gate shown:',gate,'| msg:',(await pg.textContent('#msg')).slice(0,160));
 const shown=!(await pg.$eval('#results',e=>e.hidden)); console.log('ms',Date.now()-t0,'results shown',shown);
 if(shown){ await pg.click('text=Download lock CSV'); await pg.waitForTimeout(500); const s=await pg.evaluate(()=>window.__saved); const k=Object.keys(s)[0]; console.log('saved',k,s[k].length,'chars');
  const ref=fs.readFileSync(refLock,'utf8'); console.log('lock CSV vs Python ref:', s[k]===ref?'IDENTICAL':'DIFFERENT (browser '+s[k].length+' vs ref '+ref.length+')'); if(s[k]!==ref){fs.writeFileSync('/tmp/browser_lock.csv',s[k]);} }
 console.log('STATUS',await pg.textContent('#f-status')); for (const [tab,name] of [['Run details','rd']]) { await pg.click('text='+tab); await pg.waitForTimeout(500); await pg.screenshot({path:'/tmp/shot_'+name+'.png',fullPage:true}); console.log('RD',(await pg.textContent('body')).match(/Changes[^]{0,200}/)[0]); }
 await br.close(); srv.close();});

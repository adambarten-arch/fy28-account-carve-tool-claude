const { chromium } = require('playwright'); const http=require('http'),fs=require('fs'),path=require('path');
const D='/mnt/user-data/uploads/Project management - Fullcast/DBX csv/';
const dbx=D+'FY28 Fullcast_ Custom Field Prep [Prev -Dummy Data Load]  - DBX_17Nov.csv', bi=D+'FY28 Fullcast_ Custom Field Prep [Prev -Dummy Data Load]  - Book Index_3Nov.csv';
const srv=http.createServer((q,r)=>{const f=path.join('dist',q.url==='/'?'index.html':q.url.split('?')[0]);try{const b=fs.readFileSync(f);r.setHeader('content-type',f.endsWith('.js')?'text/javascript':'text/html');r.end(b)}catch(e){r.statusCode=404;r.end()}}).listen(8099,async()=>{
 const br=await chromium.launch(); const pg=await br.newPage({viewport:{width:1280,height:900}}); const blobs={};
 await pg.exposeFunction('__store',(id,b64)=>{blobs[id]=Buffer.from(b64,'base64')});
 await pg.route('**/_blob/*',r=>{const id=r.request().url().split('/_blob/')[1];r.fulfill({status:blobs[id]?200:404,body:blobs[id]||''})});
 await pg.addInitScript(()=>{ const rows={}; const subs=[]; const notify=()=>subs.forEach(f=>f()); let n=0;
  const db={doc:(p)=>({get:async()=>({exists:p in rows,data:()=>rows[p]}),set:async(d)=>{rows[p]=d;notify()},delete:async()=>{delete rows[p];notify()}}),
   collection:(c)=>({add:async(d)=>{const id='r'+(++n);rows[c+'/'+id]=d;notify();return {id}},where:(f,o,v)=>({onSnapshot:(cb)=>{const fire=()=>cb({docs:Object.entries(rows).filter(([k,x])=>k.startsWith(c+'/')&&x[f]===v).map(([k,x])=>({id:k.split('/')[1],data:()=>x}))});subs.push(fire);fire();return()=>{}}})})};
  const assets={upload:async(blob,o)=>{const id='a'+(++n);const u=new Uint8Array(await blob.arrayBuffer());let s='';for(let i=0;i<u.length;i+=30000)s+=String.fromCharCode.apply(null,u.subarray(i,i+30000));await window.__store(id,btoa(s));window.__up={type:o&&o.type,size:u.length};return{id,url:'/_blob/'+id,sizeBytes:u.length,contentType:'application/zip'}},delete:async(id)=>({deleted:true}),list:async()=>({assets:[],usage:{files:2,bytes:8400000,maxFiles:500,maxBytes:100000000}})};
  const user={isOwner:()=>true,me:async()=>({id:'u1'})}; window.claude={use:async(k)=>k==='db'?db:k==='assets'?assets:k==='user'?user:null}; window.confirm=()=>true; window.__rows=rows;});
 pg.on('pageerror',e=>console.log('PAGEERR',e.message));
 await pg.goto('http://localhost:8099/'); await pg.waitForFunction(()=>document.querySelectorAll('#seg option').length>0);
 await pg.selectOption('#seg','mm_us'); await pg.setInputFiles('#dbx',dbx); await pg.setInputFiles('#bi',bi); await pg.fill('#iter','savetest');
 await pg.click('#run'); await pg.waitForFunction(()=>document.querySelector('#save-status')&&/Saved|Could not|not saved|not available/.test(document.querySelector('#save-status').textContent),null,{timeout:200000});
 console.log('SAVE:',await pg.textContent('#save-status'),'| upload',JSON.stringify(await pg.evaluate(()=>window.__up)));
 console.log('rows',JSON.stringify(await pg.evaluate(()=>Object.values(window.__rows).map(r=>({name:r.name,books:r.books,hard:r.hard,soft:r.soft,bytes:r.bytes})))));
 const kp1=await pg.$$eval('.kpi',e=>e.map(x=>x.textContent).join('|'));
 // reset: reload view by choosing option and opening
 await pg.evaluate(()=>{document.querySelector('#results').hidden=true}); 
 const opts=await pg.$$eval('#past option',o=>o.map(x=>x.textContent)); console.log('OPTS',JSON.stringify(opts));
 await pg.selectOption('#past',{index:1}); await pg.waitForTimeout(6000);
 console.log('MSG',await pg.textContent('#msg')); const kp2=await pg.$$eval('.kpi',e=>e.map(x=>x.textContent).join('|')); console.log('KPI same:',kp1===kp2,kp2);
 await pg.click('text=Download lock CSV').catch(()=>{});
 await pg.selectOption('#past',{index:1}); console.log('delete visible',await pg.isVisible('#past-del')); await pg.click('#past-del'); await pg.waitForTimeout(500); console.log('after delete',JSON.stringify(await pg.$$eval('#past option',o=>o.map(x=>x.textContent))));
 console.log('USAGE',await pg.textContent('#usage')); return br.close().then(()=>srv.close());
 await pg.setInputFiles('#past-zip','/tmp/pyrun.zip'); await pg.waitForTimeout(8000); console.log('IMPORT MSG',await pg.textContent('#msg'),'|',await pg.textContent('#past-status')); console.log('IMPORT KPI',await pg.$$eval('.kpi',e=>e.map(x=>x.textContent).join('|'))); console.log('TITLE',await pg.textContent('#h-res')); await pg.click('text=FY27 movement'); await pg.screenshot({path:'/tmp/imp.png',fullPage:false});
 await br.close(); srv.close();});

const { chromium } = require('playwright'); const http=require('http'),fs=require('fs'),path=require('path');
const D='/mnt/user-data/uploads/Project management - Fullcast/DBX csv/';
const dbx=D+'FY28 Fullcast_ Custom Field Prep [Prev -Dummy Data Load]  - DBX_17Nov.csv', bi=D+'Master_ FY28 Account Carve - Book Mapping_ Detail_17Nov.csv';
const seg=process.argv[2]||'ent_ca', allow=process.argv[3]==='allow';
const srv=http.createServer((q,r)=>{const f=path.join('dist',q.url==='/'?'index.html':q.url.split('?')[0]);try{const b=fs.readFileSync(f);r.setHeader('content-type',f.endsWith('.js')?'text/javascript':'text/html; charset=utf-8');r.end(b)}catch(e){r.statusCode=404;r.end()}}).listen(8099,async()=>{
 const br=await chromium.launch(); const pg=await br.newPage({viewport:{width:1280,height:900}}); pg.on('pageerror',e=>console.log('PAGEERR',e.message)); pg.on('console',m=>{if(m.type()==='error')console.log('CONSOLE',m.text())});
 await pg.goto('http://localhost:8099/'); await pg.waitForFunction(()=>document.querySelectorAll('#seg option').length>0);
 console.log('segments',await pg.$$eval('#seg option',o=>o.map(x=>x.value).join(',')));
 await pg.selectOption('#seg',seg); await pg.setInputFiles('#dbx',dbx); await pg.setInputFiles('#bi',bi);
 const t0=Date.now(); await pg.click('#run');
 await pg.waitForFunction(()=>!document.querySelector('#run').disabled,null,{timeout:120000}).catch(()=>{});
 await pg.waitForTimeout(500);
 console.log('msg:',(await pg.textContent('#msg')).slice(0,200),'| gate hidden:',await pg.$eval('#gate',e=>e.hidden));
 if(!(await pg.$eval('#gate',e=>e.hidden))){console.log('gate:',(await pg.textContent('#gate')).slice(0,400)); if(allow){await pg.click('#gate button.primary'); await pg.waitForFunction(()=>!document.querySelector('#results').hidden,null,{timeout:120000});}}
 console.log('ms',Date.now()-t0,'results shown',!(await pg.$eval('#results',e=>e.hidden)));
 if(!(await pg.$eval('#results',e=>e.hidden))){console.log((await pg.textContent('.kpis')));
  for(const t of await pg.$$('.tabs button')){await t.click(); const n=await pg.$$eval('#results table tbody tr',r=>r.length); console.log(await t.textContent(),'rows',n);}
  await pg.screenshot({path:'/tmp/shot_'+seg+'.png',fullPage:false});}
 await br.close(); srv.close();});

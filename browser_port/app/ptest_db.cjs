const { chromium } = require('playwright'); const http=require('http'),fs=require('fs'),path=require('path');
const D='/mnt/user-data/uploads/Project management - Fullcast/DBX csv/';
const MOCK=`(() => { const store = new Map(); const subs = [];
 const colOf = (p) => p.split('/').slice(0,-1).join('/');
 const snapDoc = (id, data) => ({ id, exists: !!data, data: () => data ? JSON.parse(JSON.stringify(data)) : undefined, metadata:{fromCache:false} });
 const docsIn = (c) => [...store.entries()].filter(([p]) => colOf(p) === c).map(([p, d]) => snapDoc(p.split('/').pop(), d));
 const notify = () => subs.forEach((s) => s());
 const query = (c, f) => ({ where(k, op, v) { return query(c, [...f, [k, v]]); }, async get() { const docs = docsIn(c).filter((d) => f.every(([k, v]) => d.data()[k] === v)); return { docs, size: docs.length, empty: !docs.length }; },
   onSnapshot(next) { const run = () => { const docs = docsIn(c); next({ docs, size: docs.length, empty: !docs.length, docChanges: () => [] }); }; subs.push(run); setTimeout(run, 10); return () => {}; }, doc: (id) => dref(c + '/' + id) });
 const dref = (p) => ({ id: p.split('/').pop(), path: p, async get() { return snapDoc(p.split('/').pop(), store.get(p)); }, async set(d) { const j = JSON.stringify(d); window.__sizes = window.__sizes || {}; window.__sizes[p] = j.length; store.set(p, JSON.parse(j)); notify(); }, async delete() { store.delete(p); notify(); } });
 window.__store = store;
 window.claude = { use: async (n) => { if (n === 'db') return { doc: dref, collection: (c) => query(c, []) }; if (n === 'user') return { can: () => true, canEdit: () => true, isOwner: () => true, id: async () => 'u_test', profiles: async (ids) => Object.fromEntries(ids.map((i) => [i, { name: 'Test User' }])) }; if (n === 'downloads') return { save: async () => {} }; return null; } }; })();`;
const srv=http.createServer((q,r)=>{const f=path.join('mapdist',q.url==='/'?'index.html':q.url.split('?')[0]);try{const b=fs.readFileSync(f);r.setHeader('content-type',f.endsWith('.js')?'text/javascript':'text/html; charset=utf-8');r.end(b)}catch(e){r.statusCode=404;r.end()}}).listen(8095,async()=>{
 const br=await chromium.launch(); const pg=await br.newPage({viewport:{width:1280,height:1000}}); pg.on('pageerror',e=>console.log('PAGEERR',e.message)); pg.on('console',m=>{if(m.type()==='error'&&!/ERR_TUNNEL/.test(m.text()))console.log('CONSOLE',m.text())});
 await pg.addInitScript(MOCK);
 await pg.goto('http://localhost:8095/'); await pg.waitForFunction(()=>document.querySelectorAll('#rules li').length>0);
 await pg.setInputFiles('#dbx',D+'FY28 Fullcast_ Custom Field Prep [Prev -Dummy Data Load]  - DBX_17Nov.csv'); await pg.setInputFiles('#bi',D+'Master_ FY28 Account Carve - Book Mapping_ Detail_17Nov.csv');
 await pg.waitForSelector('#types input'); await pg.click('#run'); await pg.waitForFunction(()=>!document.querySelector('#res').hidden,null,{timeout:150000});
 await pg.fill('#runNote','first test run'); await pg.screenshot({path:'/tmp/db_a.png'});
 await pg.click('text=/Save run \\(/'); await pg.waitForSelector('text=/Saved: /'); console.log('sizes',JSON.stringify(await pg.evaluate(()=>window.__sizes)));
 // second run, saved again -> iteration 2
 await pg.click('#mt-intake'); await pg.click('#run'); await pg.waitForFunction(()=>document.querySelector('#msg').textContent.includes('complete'),null,{timeout:150000}); await pg.waitForTimeout(500);
 await pg.fill('#runNote','second run'); await pg.click('text=/Save run \\(/'); await pg.waitForSelector('text=/Saved: /');
 console.log('keys',await pg.evaluate(()=>[...window.__store.keys()].filter(k=>k.startsWith('runindex')).join(',')));
 await pg.screenshot({path:'/tmp/db_b.png',fullPage:true});
 // open saved iteration 1 for COR US
 await pg.click('#res .tabs button:nth-child(2)'); await pg.selectOption('#it-cor_us', {index:2}); await pg.waitForTimeout(500); await pg.screenshot({path:'/tmp/db_c.png',fullPage:true});
 console.log('opt',await pg.$$eval('#it-cor_us option',o=>o.map(x=>x.textContent)));
 const dump = await pg.evaluate(()=>JSON.stringify([...window.__store.entries()]));
 const pg2=await br.newPage({viewport:{width:1280,height:1000}}); pg2.on('pageerror',e=>console.log('PAGEERR2',e.message)); await pg2.addInitScript(MOCK+';'+`for (const [k,v] of ${dump}) window.__store.set(k,v);`);
 await pg2.goto('http://localhost:8095/'); await pg2.waitForFunction(()=>document.querySelectorAll('#rules li').length>0); await pg2.click('#mt-analysis'); await pg2.waitForSelector('text=Saved iterations'); console.log('tables',await pg2.$$eval('#res table tbody tr',r=>r.length));
 await pg2.click('#res table tbody tr:first-child button'); await pg2.waitForSelector('text=Recommended moves'); console.log('opened', await pg2.$eval('#res .kpis',e=>e.textContent.slice(0,80))); await pg2.screenshot({path:'/tmp/db_d.png'});
 await br.close(); srv.close();});

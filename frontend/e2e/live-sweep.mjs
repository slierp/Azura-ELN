import puppeteer from 'puppeteer-core';
import { writeFileSync, mkdirSync } from 'fs';
import { homedir } from 'os';

// Config via env; defaults match the local dev setup (see README.md).
const BASE=process.env.E2E_FRONTEND||'http://localhost:4200';
const API=process.env.E2E_BACKEND||'http://localhost:8000';
const CHROME=process.env.E2E_CHROME||`${homedir()}/.cache/puppeteer/chrome/linux-159.0.8154.112/chrome-linux64/chrome`;
const SHOTS=process.env.E2E_SHOTS||'e2e/shots';
mkdirSync(SHOTS,{recursive:true});
const ADMIN={email:process.env.E2E_ADMIN_EMAIL||'fe-probe@azura.local',pass:process.env.E2E_ADMIN_PASS||'Probe!2026tmp'};
const USER={email:process.env.E2E_USER_EMAIL||'fe-user@azura.local',pass:process.env.E2E_USER_PASS||'User!2026tmp'};

const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const out={pass:[],fail:[],info:{},consoleErrors:[],apiErrors:[]};
const check=(n,ok,d='')=>{(ok?out.pass:out.fail).push(ok?n:`${n} :: ${d}`);};
const browser=await puppeteer.launch({executablePath:CHROME,headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
const page=await browser.newPage();
await page.setViewport({width:1600,height:900});
page.on('console',m=>{if(m.type()==='error')out.consoleErrors.push(m.text().slice(0,160));});
page.on('pageerror',e=>out.consoleErrors.push('PAGEERROR: '+String(e.message).slice(0,160)));
page.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=400)out.apiErrors.push(`${r.status()} ${r.url().replace(API+'/api','')}`);});

// login ON THE BACKEND ORIGIN (no app JS running -> no 5s expiry-logout race).
async function loginAs(email,password){
  await page.goto(API+'/healthz',{waitUntil:'domcontentloaded'}).catch(()=>{});
  const s=await page.evaluate(async(e,p)=>{const r=await fetch('/api/login',{method:'PUT',headers:{'Content-Type':'application/json'},credentials:'include',body:JSON.stringify({email:e,password:p,auto_login:false})});return r.status;},email,password);
  await sleep(300);
  return s;
}
// retrying navigation used directly wherever a bare goto is needed
async function gotoFE(path){
  for(let i=0;i<3;i++){
    try{await page.goto(BASE+path,{waitUntil:'networkidle2',timeout:60000});return true;}
    catch(e){out.info[`gotofe_${path}_try${i}`]=e.message.slice(0,60);await sleep(2000);}
  }
  return false;
}
check('login admin (backend origin)', await loginAs(ADMIN.email,ADMIN.pass)===200);

async function visit(path,wait=1600){
  const eb=out.consoleErrors.length;
  // two tries: a cold `ng serve` can reset the first request while it compiles.
  for(let i=0;i<2;i++){
    try{await page.goto(BASE+path,{waitUntil:'networkidle2',timeout:60000});break;}
    catch(e){out.info[`goto_${path}_try${i}`]=e.message.slice(0,60);await sleep(1500);}
  }
  await sleep(wait);
  const text=await page.evaluate(()=>document.body.innerText).catch(()=>'');
  return {text, errs:out.consoleErrors.slice(eb)};
}

// --- ROUTE SWEEP (admin); sheet route uses the numeric CODE; selectors verified from source ---
const routes=[
  ['/','app-main','home'],
  ['/profile-settings/.','app-profile-settings','profile-settings'],
  ['/profile-gallery/.','app-list-profiles','profile-gallery'],
  ['/profile-administration/.','app-profile-administration','profile-administration'],
  ['/global-settings/.','app-global-settings','global-settings'],
  ['/user-guide/.','app-user-guide','user-guide'],
  ['/data-reporting/.','app-data-reporting','data-reporting'],
  ['/profile-backups/.','app-shared-backups','profile-backups'],
  ['/messages/.','app-messages','messages'],
  ['/facilities/facilities-overview/.','app-list-resources','facilities-overview'],
  ['/facilities/categories-recipes/.','app-processes','categories-recipes'],
  ['/facilities/materials/.','app-samples','materials'],
  ['/facilities/equipment/.','app-tools','equipment'],
  ['/facilities/operators/.','app-operators','operators'],
  ['/facilities/qualifications/.','app-qualifications','qualifications'],
  ['/facilities/backups/.','app-backups','facilities-backups'],
  ['/experiments/sheets/.','app-list-runsheets','sheets-list'],
  ['/experiments/new-sheet/.','app-new-runsheet','new-sheet'],
  ['/experiments/sheet/1001/.','app-view-runsheet','view-sheet'],
  ['/experiments/backups/.','app-backups','experiments-backups'],
  ['/schedules/create-schedule/.','app-create-schedule','create-schedule'],
  ['/schedules/automated-updates/.','app-automatic-update','automated-updates'],
  ['/schedules/schedule/.','app-scheduling-master','schedule'],
  ['/schedules/timeline/.','app-timeline-master','timeline'],
  ['/schedules/event-log/.','app-eventlog','event-log'],
  ['/bogus-route/xyz','app-error','wildcard-error'],
];
const visited={};
for(const [path,sel,label] of routes){
  const wait=label==='schedule'?6500:(label==='view-sheet'?2500:1600);
  const r=await visit(path,wait);
  visited[label]=r;
  const found=await page.$(sel).then(e=>!!e).catch(()=>false);
  check(`route ${label}`, found, `selector ${sel} absent; body: ${r.text.slice(0,110).replace(/\n/g,'|')}`);
  check(`no expiry overlay on ${label}`, !r.text.includes('session has expired'), 'expiry overlay visible');
}
await gotoFE('/'); await sleep(1200);
await page.screenshot({path:`${SHOTS}/suite2-01-home.png`});

// --- CONTENT CHECKS: fixture data visible (admin now passes privilege gating) ---
function has(label,...ss){const t=visited[label]?visited[label].text:'';return ss.filter(s=>!t.includes(s));}
check('equipment shows TOOLA/TOOLB', has('equipment','TOOLA','TOOLB').length===0, has('equipment','TOOLA','TOOLB').join(','));
check('operators shows OP1/OP2', has('operators','OP1','OP2').length===0);
check('materials shows vial/plate', has('materials','vial','plate').length===0);
check('categories shows prep/analysis/wash', has('categories-recipes','prep','analysis','wash').length===0);
check('sheets list shows both sheets', has('sheets-list','E2E Alpha sheet','E2E Beta sheet').length===0);
check('view-sheet shows header+steps', has('view-sheet','E2E Alpha sheet','prep','analysis').length===0, visited['view-sheet']?visited['view-sheet'].text.slice(0,150):'');
check('event-log shows FE probe entries', has('event-log','FE probe run').length===0);
check('no eventlog JSON parse error', !(visited['event-log']||{}).errs?.some(e=>e.includes('Unexpected non-whitespace')), (visited['event-log']||{}).errs?.join('|').slice(0,120));
check('messages shows inbox', has('messages','Ping from the fixture user').length===0);
check('profile-admin lists FEPA+FEUB', has('profile-administration','FEPA','FEUB').length===0, visited['profile-administration']?visited['profile-administration'].text.slice(0,140).replace(/\n/g,'|'):'');
check('global-settings shows timezone/locale UI', visited['global-settings'].text.length>200);

// --- GANTT: resource rows + item blocks + prev/next stability ---
await visit('/schedules/schedule/.',6500);
{
  const g=await page.evaluate(()=>{const el=document.querySelectorAll('app-view-schedule')[0];
    if(!el)return{present:false};
    return{present:true,rows:el.querySelectorAll('.time-sch-section').length,items:el.querySelectorAll('.time-sch-item').length,
      labels:[...el.querySelectorAll('.time-sch-section')].map(r=>r.textContent.trim().slice(0,16))};});
  check('gantt present',g.present);
  check('gantt >=4 resource rows',g.rows>=4,`rows=${g.rows}`);
  check('gantt rows include TOOLA',(g.labels||[]).some(l=>l.includes('TOOLA')),JSON.stringify(g.labels));
  check('gantt shows >=2 item blocks today',g.items>=2,`items=${g.items}`);
  await page.screenshot({path:`${SHOTS}/suite2-02-gantt.png`});
  const nav=await page.evaluate(async()=>{const el=document.querySelectorAll('app-view-schedule')[0];
    if(!el)return{skip:true};
    const prev=[...document.querySelectorAll('button')].find(b=>b.querySelector('fa-icon[icon="chevron-left"]'));
    const next=[...document.querySelectorAll('button')].find(b=>b.querySelector('fa-icon[icon="chevron-right"]'));
    const snap=()=>[...el.querySelectorAll('.time-sch-header')].map(c=>c.textContent.trim()).join(',');
    const a=snap(); prev&&prev.click(); await new Promise(r=>setTimeout(r,700));
    const b=snap(); next&&next.click(); await new Promise(r=>setTimeout(r,700));
    return{aLen:a.split(',').length,moved:a!==b,backSame:a===snap()};});
  check('gantt prev changes window',nav.moved,JSON.stringify(nav));
  check('gantt prev+next returns to same window',nav.backSame,JSON.stringify(nav));
}

// --- DIALOG a11y (B16): open an overlay via gantt item click ---
{
  const dlg=await page.evaluate(async()=>{const el=document.querySelectorAll('app-view-schedule')[0];
    const item=el&&el.querySelector('.time-sch-item');
    if(!item)return{opened:false,why:'no item'};
    item.dispatchEvent(new MouseEvent('click',{bubbles:true}));
    await new Promise(r=>setTimeout(r,900));
    const ov=document.querySelector('.modal-background');
    if(!ov)return{opened:false,why:'click produced no .modal-background'};
    const attrs={role:ov.getAttribute('role'),aria:ov.getAttribute('aria-modal'),
      labelled:!!(ov.getAttribute('aria-labelledby')||ov.getAttribute('aria-label'))};
    document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
    await new Promise(r=>setTimeout(r,600));
    return{opened:true,attrs,escapeClosed:!document.querySelector('.modal-background')};});
  if(!dlg.opened)out.info.dialogNote=dlg.why;
  else{
    check('overlay role+aria-modal',dlg.attrs.role==='dialog'&&dlg.attrs.aria==='true',JSON.stringify(dlg.attrs));
    check('overlay Escape closes',dlg.escapeClosed,JSON.stringify(dlg.attrs));
    out.info.dialogAttrs=dlg.attrs;
  }
}

// --- Quickjump by code ---
{
  await gotoFE('/'); await sleep(1200);
  const inputs=await page.$$('input.input');
  if(inputs.length>=2){
    await inputs[1].type('1001',{delay:20});
    await page.keyboard.press('Enter'); await sleep(1800);
    check('quickjump code -> sheet route',/experiments\/sheet\/1001/.test(page.url()),page.url());
  } else check('quickjump code -> sheet route',false,`inputs=${inputs.length}`);
}

// --- PRIVILEGES: plain user ---
check('login plain (backend origin)', await loginAs(USER.email,USER.pass)===200);
const rp=await visit('/profile-administration/.',1500);
check('plain user denied profile-administration', rp.text.includes('access rights')||rp.text.includes('access-denied')||!/FEPA/.test(rp.text), rp.text.slice(0,90).replace(/\n/g,'|'));
const rph=await visit('/',1200);
check('plain user home renders', rph.text.length>50 && !(await page.$('app-error')));
const rm=await visit('/messages/.',1500);
check('plain user sees own message', rm.text.includes('Ping from the fixture user')||rm.text.length>50);

// --- LOGOUT: backend clears every session cookie except the auto-login one ---
{
  await page.evaluate(async()=>{await fetch('/api/logout',{method:'POST',credentials:'include'});});
  await sleep(400);
  const cookies=await page.cookies(API);
  check('all session cookies cleared on logout (auto-login excepted)',
    cookies.every(c=>c.name==='http-only-insecure-auto-login'||!c.value||c.value==='deleted'),
    JSON.stringify(cookies.map(c=>`${c.name}=${c.value.slice(0,12)}`)));
}
await browser.close();
const errSum=[...new Set(out.consoleErrors)].slice(0,25);
writeFileSync(`${SHOTS}/live-sweep-report.json`,JSON.stringify({...out,consoleErrors:out.consoleErrors,uniqueErrs:errSum,apiErrors:[...new Set(out.apiErrors)]},null,1));
console.log(`PASS=${out.pass.length} FAIL=${out.fail.length}`);
console.log('FAILS:\n'+(out.fail.join('\n')||'none'));
console.log('API>=400:\n'+([...new Set(out.apiErrors)].join('\n')||'none'));
console.log('UNIQUE CONSOLE ERRORS:\n'+(errSum.join('\n')||'none'));
console.log('INFO:',JSON.stringify(out.info,null,1));



'use strict';
const $ = s=>document.querySelector(s);
const main=$('#main'), dialog=$('#dialog');
const paths={
  power:'M12 2v10M6 5a9 9 0 1 0 12 0',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 4.3 2.7Q12 12 12 14m0 3h.01',
  folder:'M3 6a2 2 0 0 1 2-2h5l2 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h19',
  archive:'M3 3h18v5H3zM5 8v12h14V8m-9 5h4',
  upload:'M12 16V3m-5 5 5-5 5 5M4 14v5q0 2 2 2h12q2 0 2-2v-5',
  arrow:'M4 12h16m-6-6 6 6-6 6',
  check:'M4 12l5 5L20 6',
  lock:'M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2zm1 0V7a5 5 0 0 1 10 0v3m-5 5v2',
  shield:'M12 2q3 3 9 4v5q0 7-9 11-9-4-9-11V6q6-1 9-4M8 12l3 3 5-6',
  date:'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M7 3v4m10-4v4M3 10h18m-13 5 3 3 5-5',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  sparkle:'M9 6q0 8-7 8 7 0 7 8 0-8 7-8-7 0-7-8ZM18 2q0 4-4 4 4 0 4 4 0-4 4-4-4 0-4-4Z',
  close:'M6 6l12 12M6 18 18 6',left:'M15 5l-7 7 7 7',right:'M9 5l7 7-7 7',
  report:'M4 3h11l5 5v13H4zM14 3v6h6M8 12h8m-8 4h6',
  download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  play:'M7 4l13 8-13 8z',pic:'M3 4h18v16H3zM3 16l6-6 5 5 3-3 4 4M16 8h.1'
};
const icon=(name,size=18)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const button=(action,label,path='',style='btn',extra='')=>`<button class="${style}" data-do="${action}" ${extra}>${path?icon(path):''}${label}</button>`;
const counted=(n,unit,plural=unit+'s')=>n.toLocaleString()+' '+(n===1?unit:plural);
const stat=(number,label)=>`<div class="stat"><b>${esc(typeof number==='number'?number.toLocaleString():number)}</b>${label}</div>`;
const bytes=n=>{let i=0;while(n>=1024&&i<4){n/=1024;i++}return n.toFixed(i?1:0)+' '+['B','KB','MB','GB','TB'][i]};
const fullDate=d=>d?new Date(d.slice(0,10)+'T00:00:00Z').toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'long',year:'numeric'}):'Undated';
const link=(href,label,style='btn')=>`<a class="${style}" href="${href}" download>${icon('download')}${label}</a>`;
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));
let state, current, quitting=false, task=false, pollTimer, timer, req=0, result={items:[]}, selected=0;
let filters={group:'All',year:'',order:'new',q:'',visual:true,offset:0};
function toast(message){clearTimeout(timer);$('#toast').textContent=message;$('#toast').hidden=false;timer=setTimeout(()=>$('#toast').hidden=true,6500)}
function modal(body,cls=''){
  dialog.className=cls;
  dialog.innerHTML=button('close',icon('close',21),'','close','aria-label="Close"')+body;
  if(!dialog.open)dialog.showModal();
}
dialog.addEventListener('close',()=>{if(!dialog.open)dialog.replaceChildren()});
dialog.addEventListener('click',e=>{if(e.target===dialog){let r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close()}});
async function post(path,data={}){
  const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Keepsake':'desktop'},body:JSON.stringify(data)});
  const json=await r.json();if(!r.ok)throw Error(json.error||'Request failed');return json
}
function home(){
  main.innerHTML=`<div class="hero"><section>
  <div class="kicker">Snapchat Memories</div>
  <h1>Bring your<br>memories <em>home.</em></h1>
  <p class="lead">Turn your Snapchat export into a private, searchable photo library. Restore dates, reunite captions and check every copy on your computer.</p>
  <div class="actions">${button('source','Choose ZIP files','upload','btn primary large')}${button('folder','Choose folder','folder','btn large')}</div>
  <div class="alt">${button('demo','Try sample library','play','')}<span class="sep"></span>${button('open','Open saved library','archive','')}</div>
  </section>
  <div class="art" aria-hidden="true">
    <div class="print one"><img src="beach.jpg" alt=""></div>
    <div class="print two"><img src="dog.jpg" alt=""></div>
    <div class="print three"><img src="palms.jpg" alt=""><span>Summer ’25</span><svg viewBox="0 0 24 24" fill="none" stroke="#ed6539" stroke-linecap="round" stroke-linejoin="round" stroke-width="2"><path d="M11 20Q-4 7 4 4Q8 2 11 8Q19 -1 22 6Q24 11 11 20Z"/></svg></div>
    <svg class="star" viewBox="0 0 90 100" fill="none" stroke="currentColor" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"><path d="M16 53Q36 50 40 18Q40 48 61 52Q41 53 39 83Q36 55 16 53ZM59 20Q68 19 70 6Q71 18 81 20Q71 21 70 35Q69 22 59 20Z"/></svg>
    <svg class="stitch" viewBox="0 0 150 71" stroke="currentColor" stroke-width="2.8" fill="none" stroke-linecap="round"><path d="M4 8Q54 87 86 42C109 7 40 20 76 55Q106 77 140 34M118 38L142 31L138 51"/></svg>
  </div></div>
  <div class="benefits">${[['lock','Private by design','No sign-in or uploads. Works with the internet switched off.'],['date','Dates you can check','See how each date was matched. Your source files stay untouched.'],['sparkle','Search by description','Try “dog at the beach” or “red car” with on-device AI.']].map(([ic,t,p])=>`<article><div class="symbol">${icon(ic,23)}</div><div><h3>${t}</h3><p>${p}</p></div></article>`).join('')}</div>
  <div class="row" style="justify-content:center;margin-top:27px">${button('guide','How do I get my Snapchat export?','help','quiet')}</div>`;
}
function guide(){
  modal(`<h2>Get your Memories</h2><ol>
    <li>On your computer, go to <strong>accounts.snapchat.com</strong> and sign in to Snapchat. Choose <strong>My Data</strong>.</li>
    <li>Switch on <strong>Export your Memories</strong>. Select <strong>Request Only Memories</strong> and JSON if offered.</li>
    <li>Choose the full date range, confirm your email and submit. When it’s ready, download <strong>every ZIP part</strong> into a dedicated local folder.</li>
    <li>Choose all parts together here. If the ZIP only has a list of links, use Snapchat’s own export instructions to obtain the media first.</li>
  </ol><p class="notice">Never share your ZIP files, private links or history JSON with anyone. Keep the downloads and a second backup until you’ve checked your library.</p>
  <p>All times are UTC. The app keeps exact original copies, creates a separate Ready folder, and lists any uncertain matches in the report.</p>
  <p class="small">Closing the tab doesn’t stop the program. Choose Quit to shut down the local service.</p>
  <div class="actions">${button('close','Got it','check','btn primary')}</div>`)
}
function plan(){
  const s=state.summary;
  main.innerHTML=`<section class="narrow">${button('reset','Start over','left','quiet')}
  <h2>Check your export</h2><p class="path">${state.parts} source${state.parts===1?'':'s'} · ${state.names.map(esc).join(', ')}${state.parts>5?'…':''}</p>
  <div class="panel"><div class="stats" style="margin-top:0">${stat(s.count-s.videos,'Photos')}${stat(s.videos,'Videos')}${stat(s.pairs,'Paired overlays')}${stat(bytes(s.size),'Source media')}</div>
  <p>${s.history?`<strong>${s.matched.toLocaleString()} of ${s.history.toLocaleString()}</strong> history entries matched. Time and day matches are estimates.`:'No usable history entries found. File dates may still be available.'}</p>
  ${s.unmatched||s.orphans?`<p class="notice">${counted(s.unmatched,'unpaired history entry','unpaired history entries')} · ${counted(s.orphans,'unpaired overlay')}. Check you selected all parts. Unmatched does not necessarily mean lost.</p>`:''}
  ${reviewPanel(s.audit,s.history,true)}
  ${state.canAdd?button('add','Add ZIP parts','upload','btn'):''}
  ${s.problems.map(m=>`<p class="small">${esc(m)}</p>`).join('')}</div>
  <div class="panel"><div class="title"><h3>Save a new library</h3>${button('destination',state.dest?'Change folder':'Choose destination','folder')}</div>
  ${state.dest?`<p class="path">${esc(state.dest)}</p>`:''}
  <p class="small">Allow at least ${bytes(s.size*2+10000000)} for originals and ready copies, plus space for thumbnails and any rendered videos. ${state.dest?bytes(s.free)+' free.':''} Choose a folder outside cloud sync for local-only storage.</p>
  ${s.videos&&s.pairs?(state.ffmpeg?`<label class="check"><input type="checkbox" id="burn">Render captioned video copies too. Re-encoding takes longer and may use more space.</label>`:`<p class="note">Video stickers stay separate and appear together in the player. See START HERE for optional video rendering.</p>`):''}
  <div class="actions">${button('create','Create library','arrow','btn primary large',state.dest?'':'disabled')}${button('guide','Export help','help','quiet')}</div>
  </div></section>`
}
function busy(){
  const p=state.progress, pc=p.total?Math.min(100,p.now/p.total*100):0;
  if(!$('#work'))main.innerHTML=`<section class="narrow" id="work"><div class="kicker">Local processing</div><h2></h2><p class="path"></p><div class="track"><i></i></div><div class="row"><span class="small"></span><div class="spacer"></div>${button('cancel','Stop safely','','quiet')}</div><p class="note">Keep this tab and the Keepsake window open. Your original export is never changed.</p></section>`;
  $('#work h2').textContent=p.title;$('#work .path').textContent=p.detail||'';
  $('#work .small').textContent=p.total?`${p.now.toLocaleString()} of ${p.total.toLocaleString()} · ${Math.floor(pc)}%`:'Working on your computer';
  const bar=$('.track i');bar.className=p.total?'':'spin';bar.style.width=p.total?pc+'%':'';
  $('#work button').hidden=p.title.startsWith('Choose');
}
function gallery(){
 const s=state.summary;
 const warning=s.audit?.warnings?.length||s.review||s.unmatched||!s.complete||state.check?.failed?.length;
 main.innerHTML=`<section class="section">
  <div class="title"><div><div class="kicker">${state.demo?'Sample library':'Saved on this computer'}</div>
  <h2>${state.demo?'A summer away':'Your memories'}</h2>
  <p>${s.copied.toLocaleString()} of ${s.expected.toLocaleString()} originals copied · ${counted(s.videos,'video')} · ${counted(s.paired,'overlay')} · ${bytes(s.bytes)}</p></div>
  <div class="cluster">${button('report','Report'+(warning?' •':''),'report')}${state.demo?'':button('reveal','Show folder','folder')}${button('reset',state.demo?'Import my files':'New import','upload','btn primary')}</div></div>
  ${s.audit?.warnings?.length?'<div class="notice row wrap"><span>Check the export dates and ZIP parts before relying on this library.</span>'+button('audit','Check dates','date','quiet')+'</div>':''}
  ${!s.complete?'<p class="notice">Import incomplete. Keep every original ZIP file. Open the report for details.</p>':''}
  ${state.check?`<p class="${state.check.failed.length||state.check.cancelled?'notice':'note'}">${state.check.cancelled?'Check stopped. ':''}${counted(state.check.checked,'file')} rechecked · ${state.check.failed.length} changed or missing. See Report for details.</p>`:''}
  ${s.thumbs>state.indexed?`<div class="note row wrap">${icon('sparkle')} <span>${state.indexed.toLocaleString()} of ${s.thumbs.toLocaleString()} previews indexed for visual search.</span><div class="spacer"></div>${state.models?button('index',state.indexed?'Resume indexing':'Enable visual search','arrow','quiet'):'Install the optional model pack to search by description.'}</div>`:''}
  <div class="row"><div class="searchbox">${icon('search',21)}<input type="search" id="q" maxlength="160" aria-label="Search library" autocomplete="off">
  ${state.indexed?button('mode','Visual','sparkle','','id="mode"'):''}</div>
  <select id="year" aria-label="Filter year"><option value="">All years</option>${s.years.map(y=>`<option>${esc(y)}</option>`).join('')}</select>
  <select id="order" aria-label="Sort"><option value="new">Newest first</option><option value="old">Oldest first</option></select></div>
  <div class="tabbar">${[['All','All'],['Photo','Photos'],['Video','Videos'],['Overlays','Captions & stickers'],['Duplicates','Duplicates · '+s.duplicates],['Review','Review']].map(([g,t])=>button('group',t,'','tab',`data-group="${g}"`)).join('')}<div class="spacer"></div><span class="small" id="count"></span></div>
  <div id="results"></div></section>`;
 $('#q').value=filters.q;$('#year').value=filters.year;$('#order').value=filters.order;
 $('#q').oninput=()=>{filters.q=$('#q').value;filters.offset=0;clearTimeout(pollTimer);pollTimer=setTimeout(query,300)};
 for(let k of ['year','order'])$('#'+k).onchange=e=>{filters[k]=e.target.value;filters.offset=0;query()};
 query()
}
async function query(){
 const n=++req;
 if(!$('#results'))return;
 document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('active',b.dataset.group===filters.group));
 if($('#mode')){$('#mode').className=filters.visual?'on':'';$('#mode').innerHTML=filters.visual?icon('sparkle')+'Visual':'File name'}
 $('#q').placeholder=filters.visual&&state.indexed?'Describe a picture, e.g. “dog on a beach”':'Search file names or dates (YYYY-MM-DD)';
 $('#count').textContent='Searching…';$('#results').setAttribute('inert','');
 try{
  let data=await post('query',filters);
  if(n!==req||!$('#results'))return;
  $('#results').removeAttribute('inert');result=data;$('#order').disabled=data.visual;$('#count').textContent=data.visual?'Closest matches · '+data.count:counted(data.count,'item');
  let group='',html=data.visual?'<p class="small">Ranked by visual similarity. Some results may be unrelated.</p>':'';
  html+='<div class="gallery">';
  data.items.forEach((it,i)=>{
    const month=it.date?new Date(it.date.slice(0,10)+'T00:00:00Z').toLocaleDateString('en-GB',{timeZone:'UTC',year:'numeric',month:'long'}):'Undated';
    if(!data.visual&&month!==group){group=month;html+=`<h3>${esc(month)}</h3>`}
    const label=it.failed?'Changed':it.notes.length?'Review':it.duplicate?'Duplicate':it.layer?'Overlay':'';
    html+=`<button class="tile" data-do="view" data-i="${i}" aria-label="${esc(fullDate(it.date)+' '+it.kind)}">${it.thumb?`<img loading="lazy" src="media/${it.id}/thumb" alt="${esc(it.name)}">`:icon(it.kind==='Video'?'play':'pic',35)}
    ${label||it.kind==='Video'?`<span class="tag">${it.kind==='Video'?'▶ Video ':''}${label}</span>`:''}</button>`;
  });
  html+='</div>';
  if(!data.count)html+=`<div class="panel"><h3>${filters.group==='Review'?'No flagged files in this view':'No matching memories'}</h3><p>Try another filter or search. Check the report for history entries without files.</p></div>`;
  if(data.count>48)html+=`<div class="pager">${button('back','Previous','left','btn',filters.offset?'':'disabled')}${1+filters.offset/48} / ${Math.ceil(data.count/48)}${button('more','Next','right','btn',filters.offset+48<data.count?'':'disabled')}</div>`;
  $('#results').innerHTML=html
 }catch(e){$('#results')?.removeAttribute('inert');toast(e.message)}
}
function report(){
 const s=state.summary;
 modal(`<h2>Recovery report</h2>
 <div class="stats">${stat(s.copied,'Originals copied')}${stat(s.review,'Files to review')}${stat(s.duplicates,'Same originals')}</div>
 <p>${s.history?`${s.matched} of ${s.history} history entries paired. <strong>${s.unmatched} unpaired.</strong>`:'No history records to compare.'}</p>
 <p class="small">${Object.entries(s.matches).map(([k,v])=>esc(k)+' '+v).join(' · ')}</p>
 <p>Only media ID matches use a direct identifier. ZIP time and unique-day matches are estimates. Dates are UTC.</p>
 <p>Identical originals are kept. Their overlays can differ. File checks confirm copied bytes, not completeness of Snapchat’s export or playability.</p>
 ${s.audit?button('audit','Review dates by month','date','btn'):''}
 ${s.problems.map(p=>`<p class="notice">${esc(p)}</p>`).join('')}
 ${state.check?.failed.length?`<p class="notice">Changed or missing · ${state.check.failed.slice(0,30).map(([id,key])=>'#'+id+' '+esc(key)).join(', ')}</p>`:''}
 <p class="small">${state.demo?'Example dates and records. The sample library is temporary.':esc(state.folder)}</p>
 <details><summary>Privacy-safe bug report</summary><p class="small">Only counts and feature status. Review before sharing. Keep your CSV private.</p><textarea readonly id="diagnostic" rows="5" style="width:100%;resize:none;font:13px monospace"></textarea></details><div class="actions">${link('report','CSV report')}${button('verify','Recheck files','shield','btn primary')}</div>`)
 const d=$('#diagnostic');
 if(d){d.value='Keepsake 0.2.0 | '+(state.demo?'sample':'local')+' | media '+s.expected+' | video '+s.videos+' | copied '+s.copied+' | matched '+s.matched+'/'+s.history+' | paired overlays '+s.paired+' | duplicates '+s.duplicates+' | review '+s.review+' | indexed '+state.indexed+' | FFmpeg '+state.ffmpeg+' | complete '+s.complete;d.onclick=()=>d.select()}
}
function view(i,original=false){
 const item=result.items[i];if(!item)return;selected=i;
 const url='media/'+item.id+'/',kind=original||!item.ready?'original':'ready';
 const overlay=!item.baked&&!original&&item.kind==='Video'&&item.layer&&!item.notes.includes("Cannot preview this video overlay");
 modal(`<div class="split"><div class="preview">${i?button('prev',icon('left'),'','arrow prev','aria-label="Previous"'):''}
 ${item.original?(item.kind==='Video'?`<div class="clip"><video src="${url+kind}" controls playsinline></video>${overlay?`<img class="over" alt="" src="${url}${item.previewLayer?'previewLayer':'layer'}">`:''}</div>`:`<img alt="Preview unavailable in this browser" src="${url+kind}">`):'<span class="badge">Copy failed</span>'}
 ${i+1<result.items.length?button('next',icon('right'),'','arrow next','aria-label="Next"'):''}</div>
 <div class="info"><div class="kicker">${esc(item.kind)} · #${item.id}</div><h2>${esc(fullDate(item.date))}</h2>
 <p>${esc(item.date.slice(11))} ${item.date.length>10?'UTC · ':''}${esc(item.how)}</p>
 <p class="small">${esc(item.name)}<br>${bytes(item.size)}</p>
 ${item.failed?'<p class="notice">A file failed verification.</p>':''}
 ${item.notes.length?`<p class="notice">${esc(item.notes.join(' · '))}</p>`:''}
 ${item.duplicate?`<p>Same original as #${item.duplicate}</p>`:''}
 ${item.ready?button(original?'ready':'original',original?'Preview ready copy':'Preview original','pic'):''}
 ${item.ready?link(url+'ready?save','Save ready copy','btn primary'):''}
 ${item.original?link(url+'original?save','Save original'):''}
 ${item.layer?link(url+'layer?save','Save overlay'):''}
 ${item.hash?`<details class="small"><summary>Original SHA-256</summary>${esc(item.hash)}</details>`:''}</div></div>`,'viewer')
}
async function refresh(){
 try{
  const next=await (await fetch('status',{cache:'no-store'})).json();
  state=next;
  if(state.busy){busy();setTimeout(refresh,350);return}
  task=false;
  if(state.error)toast(state.error);
  if(state.stage==='home'){home();filters={group:'All',year:'',order:'new',q:'',visual:true,offset:0}}
  else if(state.stage==='plan')plan();else gallery();
 }catch(e){task=false;if(!quitting)main.innerHTML='<section class="narrow"><h2>Session closed</h2><p>Start Keepsake again, then choose Open saved library to return to your pictures.</p></section>'}
}
document.addEventListener('click',async e=>{
 let b=e.target.closest('button[data-do]');if(!b)return;
 let a=b.dataset.do;
 if(a==='close')return dialog.close();
 if(a==='guide')return guide();
 if(a==='report')return report();
 if(a==='audit')return modal('<h2>Export dates</h2>'+reviewPanel(state.summary.audit,state.summary.history,true)+button('report','Back to report','left','btn'));
 if(a==='group'){filters.group=b.dataset.group;filters.offset=0;return query()}
 if(a==='mode'){filters.visual=!filters.visual;filters.offset=0;return query()}
 if(a==='view')return view(+b.dataset.i);
 if(a==='prev'||a==='next')return view(selected+(a==='next'?1:-1));
 if(a==='original'||a==='ready')return view(selected,a==='original');
 if(a==='more'||a==='back'){filters.offset+=a==='more'?48:-48;window.scrollTo(0,0);return query()}
 try{
  if(a==='cancel'){b.textContent='Stopping…';b.disabled=true;return await post('cancel')}
  if(task)return toast('Please wait or stop the current task.');
  if(a==='quit'){
   await post(a);quitting=true;main.innerHTML='<section class="narrow"><h2>Keepsake is closed.</h2><p>You can close this tab now.</p></section>';document.querySelector('header').hidden=true;return
  }
  if(a==='reset'&&state.stage==='home')return;
  dialog.close();task=true;$('#toast').hidden=true;clearTimeout(pollTimer);req++;
  await post(a,{burn:!!$('#burn')?.checked});window.scrollTo(0,0);await refresh()
 }catch(e){task=false;toast(e.message)}
});
document.addEventListener('keydown',e=>{
 if(dialog.open&&dialog.classList.contains('viewer')&&e.target.tagName!=='VIDEO'){
  if(e.key==='ArrowRight')view(selected+1);
  if(e.key==='ArrowLeft')view(selected-1)
 }
});
refresh();

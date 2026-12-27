'use strict';
// Render only derived counts. Never put a user's file name into an HTML attribute.
function reviewPanel(a, history, expanded=false){
 if(!a || !a.months?.length) return '';
 const months=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
 const years=new Map();
 let initial=null;
 const alerts=a.warnings.map(w=>'<p class="notice">'+esc(w)+'</p>').join('');
 for(const b of a.months){
   if(!/^\d{4}-\d{2}$/.test(b.month)) continue;
   const y=b.month.slice(0,4);
   if(!years.has(y))years.set(y,new Map());
   years.get(y).set(Number(b.month.slice(5))-1,b);
   if(!initial||(!b.media&&b.listed&&initial.media)||((!initial.unmatched&&initial.media)&&b.unmatched))initial=b;
 }
 const describe=b=>b.month+' · '+(history?b.listed.toLocaleString()+' listed, ':'')+b.media.toLocaleString()+' media, '+b.paired.toLocaleString()+' with overlays'+(history&&!a.countsOnly?' · '+b.unmatched.toLocaleString()+' unmatched rows':'');
 let grid='<div class="year-grid"><span></span>'+months.map(m=>'<span>'+m+'</span>').join('');
 for(const [y,row] of years){
   grid+='<b>'+y+'</b>';
   months.forEach((m,i)=>{
     const b=row.get(i);
     if(!b){grid+='<i></i>';return}
     const label=esc(describe(b));
     const kind=history && b.listed && !b.media?'gap':history && (b.unmatched||b.listed!==b.media)?'mixed':'found';
     grid+='<button type="button" class="'+kind+'" title="'+label+'" aria-label="'+label+'" aria-pressed="'+(b===initial)+'"></button>'
   })
 }
 grid+='</div>';
 const dates=a.countsOnly?'':[[a.direct,'Direct ID'],[a.estimated,'Estimated time'],[a.day,'Day only'],[a.unknown,'Undated']].map(([n,t])=>'<span><b>'+esc(Number(n).toLocaleString())+'</b> '+t+'</span>').join('');
 return alerts+'<details class="audit" '+(expanded?'open':'')+'><summary>Check dates by month</summary><div class="date-count">'+dates+'</div>'+
   (initial?'<div class="month-scroll">'+grid+'</div><div class="legend"><span>Media found</span>'+(history?'<span>Counts or matches differ</span><span>History only</span>':'')+'</div><p class="readout" aria-live="polite">'+esc(describe(initial))+'</p>':'')+
   '<p class="small">'+(a.countsOnly?'File months come from names. History months use UTC. Counts alone cannot confirm that every file is present or readable.':('UTC months from linked dates or filenames. '+(history?'Counts can match even if a file is missing. An unmatched row can also mean a repeated timestamp or a deleted item.':'There is no usable history to compare with.')))+' Keep the ZIPs and your independent backup.</p></details>';
}
document.addEventListener('click',e=>{
 const cell=e.target.closest('.year-grid button');if(!cell)return;
 const panel=cell.closest('.audit');
 panel.querySelectorAll('[aria-pressed=true]').forEach(b=>b.setAttribute('aria-pressed','false'));
 cell.setAttribute('aria-pressed','true');
 panel.querySelector('.readout').textContent=cell.getAttribute('aria-label')
});

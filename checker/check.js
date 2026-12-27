'use strict';
const $=id=>document.getElementById(id);
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const n=x=>x.toLocaleString();
let picked=[], busy=false, epoch=0;
function choose(add){
 $('files').value='';$('files').dataset.add=String(add);$('files').click();
}
function reset(){
 epoch++;picked=[];$('result').replaceChildren();$('result').hidden=true;
 $('home').hidden=false;$('status').textContent='';$('files').value='';scrollTo(0,0)
}
$('pick').onclick=()=>choose(false);
$('files').onchange=()=>scan([...$('files').files],$('files').dataset.add==='true');
$('help').onclick=()=>{$('privacy').open=true;$('privacy').scrollIntoView()};
$('toggle').onclick=()=>{
 $('caption').hidden=!$('caption').hidden;
 $('toggle').textContent=$('caption').hidden?'Show caption':'See original';
};
document.addEventListener('dragover',e=>{e.preventDefault();document.body.classList.add('drag')});
document.addEventListener('dragleave',()=>document.body.classList.remove('drag'));
document.addEventListener('drop',e=>{
 e.preventDefault();document.body.classList.remove('drag');
 if(!busy)scan([...e.dataTransfer.files],picked.length>0);
});
function partWarnings(files){
 const groups=new Map(),warnings=[];
 for(const f of files){
   const m=/^mydata~(\d+)(?:-(\d{1,5}))?(?:\s*\(\d+\))?\.zip$/i.exec(f.name);
   if(!m)continue;
   if(!groups.has(m[1]))groups.set(m[1],new Set());
   const set=groups.get(m[1]),part=Number(m[2]||1);
   if(set.has(part)) warnings.push('A ZIP part number appears twice. Avoid counting duplicate downloads.');
   set.add(part);
 }
 if(groups.size>1)warnings.push('These ZIPs appear to come from different requests. Check one export at a time.');
 for(const set of groups.values()){
   let last=0;const gaps=[];
   for(const id of [...set].sort((a,b)=>a-b)){
     if(id>last+1)gaps.push(id===last+2?last+1:(last+1)+'–'+(id-1));
     last=id
   }
   if(gaps.length)warnings.unshift(('ZIP part'+(gaps.length===1&&typeof gaps[0]==='number'?' ':'s '))+gaps.slice(0,10).join(', ')+' may be missing. Compare the numbers with Snapchat’s download page.');
 }
 return [...new Set(warnings)];
}
async function scan(incoming,add){
 if(busy||!incoming.length)return;
 const operation=++epoch;
 busy=true;$('home').hidden=true;$('result').hidden=true;
 try{
   const files=add?[...picked]:[];
   for(const f of incoming){
     requireZip(/\.zip$/i.test(f.name),'Choose the ZIP files themselves, all from one export.');
     if(!files.some(x=>x.name===f.name&&x.lastModified===f.lastModified&&x.size===f.size))files.push(f)
   }
   const buckets=new Map(), mains=new Map(),layers=new Map(),pairs=[];
   const warnings=partWarnings(files);
   let photos=0,videos=0,overlays=0,paired=0,history=0,lists=0,seen=0,skipped=0,locked=0;
   function bucket(date){
     const m=/^(\d{4}-(?:0[1-9]|1[0-2]))-\d\d/.exec(date);
     const month=m?m[1]:'Undated';
     if(!buckets.has(month))buckets.set(month,{month,media:0,listed:0,paired:0});
     return buckets.get(month);
   }
   for(const [i,f] of files.entries()){
     $('status').textContent='Reading ZIP '+(i+1)+' of '+files.length+'…';
     const entries=await directory(f);
     seen+=entries.length;
     requireZip(seen<=400000,'More than 400,000 entries. Try a shorter date range.');
     for(const e of entries){
       if(/^memories(?:_history)?\.json$/i.test(e.name)){
         requireZip(++lists<=4,'Too many history files. Choose ZIPs from just one request.');
         const data=JSON.parse(new TextDecoder().decode(await readEntry(e,128*MiB)));
         const rows=Array.isArray(data)?data:data?.['Saved Media'];
         requireZip(Array.isArray(rows)&&rows.length+history<=400000,'Unsupported or oversized Memories history.');
         for(const row of rows){bucket(String(row?.Date||'')).listed++;history++}
         continue;
       }
       const match=/^(.+)\.(jpeg|jpg|png|gif|webp|avif|heic|heif|mp4|mov|m4v|webm|3gp|mkv)$/i.exec(e.name);
       if(!match)continue;
       if(e.locked)locked++;
       if(!e.len){skipped++;continue}
       const isVideo=/^(mp4|mov|m4v|webm|3gp|mkv)$/i.test(match[2]);
       const isLayer=!isVideo&&/[-_](overlay|sticker|caption)([-_]\d+)?$/i.test(match[1]);
       const key=match[1].toLowerCase().replace(/[-_](overlay|sticker|caption|main)([-_]\d+)?$/,'');
       const map=isLayer?layers:mains;
       // Reject ambiguous pairings and retain the counts of all copies.
       map.set(key,map.has(key)?null:{e,isVideo});
       if(isLayer){overlays++;continue}
       bucket(e.name).media++; if(isVideo)videos++;else photos++;
     }
   }
   for(const [key,layer] of layers){
     const main=mains.get(key);
     if(!key||!main||!layer)continue;
     paired++;bucket(main.e.name).paired++;
     if(!main.isVideo)pairs.push([main.e,layer.e]);
   }
   if(!photos&&!videos)warnings.push('No supported media found. A history list alone is not a backup. Get the actual media ZIPs from Snapchat.');
   if(!history)warnings.push('No usable Memories history. Add the first ZIP with JSON to compare counts.');
   if(lists>1)warnings.push('Multiple history files found. Counts may overlap.');
   if(skipped)warnings.push(n(skipped)+' empty files excluded.');
   if(locked)warnings.push(n(locked)+' encrypted items counted by name only.');
   const months=[...buckets.values()].sort((a,b)=>a.month.localeCompare(b.month));
   const holes=months.filter(m=>m.listed && !m.media && m.month!=='Undated').length;
   if(holes)warnings.push(n(holes)+(holes===1?' listed month has':' listed months have')+' no media with matching filename dates. Check your date range and ZIPs.');
   if(!months.length)months.push({month:'Undated',media:0,listed:0,paired:0});
   if(operation!==epoch)return;
   picked=files;show({months,warnings,history,photos,videos,overlays,paired,pairs});
 }catch(error){
   $('home').hidden=!!picked.length;$('result').hidden=!picked.length;
   $('status').textContent=(error instanceof SyntaxError?'The history JSON is unreadable.':error.message||'Unable to read this export.')+
      (picked.length?' The previous report is still shown.':'');
 }finally{busy=false}
}
async function preview(entries,demo){
 const run=++epoch,canvas=$('preview'),message=$('previewNote'),toggle=$('flip');
 let images=[];
 try{
   toggle.hidden=true;canvas.hidden=true;message.textContent='Reading the pair…';
   if(!demo)for(const entry of entries){
     const bytes=await readEntry(entry,32*MiB);
     const mime=bytes[0]===255?'image/jpeg':bytes[0]===137?'image/png':bytes[0]===82?'image/webp':'';
     requireZip(mime,'Unsupported image. Try the desktop library.');
     const image=await createImageBitmap(new Blob([bytes],{type:mime}));
     images.push(image);
     requireZip(image.width*image.height<=65000000,'Image too large to preview.');
   }
   if(run!==epoch)return;
   const base=demo?document.querySelector('#example img'):images[0];
   if(demo)await base.decode();
   const w=base.naturalWidth||base.width,h=base.naturalHeight||base.height;
   const ratio=Math.min(1,1300/Math.max(w,h));
   canvas.width=Math.max(1,Math.round(w*ratio));canvas.height=Math.max(1,Math.round(h*ratio));
   const c=canvas.getContext('2d',{willReadFrequently:true}),W=canvas.width,H=canvas.height;
   c.clearRect(0,0,W,H);c.drawImage(base,0,0,W,H);
   const plain=c.getImageData(0,0,W,H);
   if(demo){
     c.fillStyle='#0009';c.fillRect(0,H*.63,W,H*.15);
     c.font='500 '+Math.round(H*.065)+'px sans-serif';c.textAlign='center';c.fillStyle='white';c.fillText('One last sunset',W/2,H*.73);
   }else{
     c.clearRect(0,0,W,H);c.drawImage(images[1],0,0,W,H);
     const alpha=c.getImageData(0,0,W,H).data;
     requireZip(alpha.some((v,i)=>i%4===3&&v!==255),'This layer is opaque. Check it separately.');
     c.putImageData(plain,0,0);c.drawImage(images[1],0,0,W,H);
   }
   const combined=c.getImageData(0,0,W,H);
   let overlay=true;
   toggle.textContent='See original';toggle.hidden=false;canvas.hidden=false;
   toggle.onclick=()=>{overlay=!overlay;c.putImageData(overlay?combined:plain,0,0);toggle.textContent=overlay?'See original':'Show caption'};
   message.textContent='Local preview only. Use Keepsake Desktop to save full-size copies.';
 }catch(error){message.textContent='Cannot preview this pair. Try another photo or the desktop app.'}
 finally{images.forEach(image=>image.close())}
}
function show({months,warnings,history,photos,videos,overlays,paired,pairs},demo=false){
 $('home').hidden=true;$('result').hidden=false;$('status').textContent='';
 const count=photos+videos;
 $('result').innerHTML='<div class="row wrap"><button class="quiet" id="start">← Start over</button><div class="spacer"></div>'+
   (demo?'<span class="badge">Sample · invented dates</span>':'<button class="btn" id="add">Add ZIP parts</button>')+
   '</div><h2>'+n(count)+' media files found</h2><p>'+n(photos)+' photos · '+n(videos)+' videos · '+n(paired)+' of '+n(overlays)+' overlays paired by name</p>'+
   '<section class="panel"><h3>'+n(history)+' entries in the history</h3>'+
   reviewPanel({months,warnings,countsOnly:true},history,true)+'</section>'+
   (pairs.length?'<section class="panel"><div class="row wrap"><h3>Caption preview</h3><span class="spacer"></span><button class="btn" id="previewOne">Preview a pair</button><button id="flip" class="btn" hidden></button></div><canvas id="preview" hidden></canvas><p class="small" id="previewNote">Only the selected pair is opened for preview.</p></section>':'')+
   '<p class="note">Keep the ZIPs. This checks the inventory only. Open the desktop app to copy originals, restore dates, merge overlays and recheck the saved files.</p>';
 $('start').onclick=reset;
 if(!demo)$('add').onclick=()=>choose(true);
 if(pairs.length){
   let i=0;
   $('previewOne').onclick=async()=>{
     const btn=$('previewOne');btn.disabled=true;
     await preview(pairs[i],demo);
     i=(i+1)%pairs.length;btn.textContent='Next pair';btn.disabled=false;btn.hidden=pairs.length===1;
   }
 }
 scrollTo(0,0)
}
$('demo').onclick=()=>{
 const months=[];
 for(let i=0;i<36;i++){
   const month=(2023+Math.floor(i/12))+'-'+String(i%12+1).padStart(2,'0');
   const listed=4+(i*17)%91,media=i>=14&&i<=16?0:listed-(i===19?2:0);
   months.push({month,listed,media,paired:Math.floor(media/3)})
 }
 const total=k=>months.reduce((s,row)=>s+row[k],0);
 show({months,history:total('listed'),photos:total('media')-129,videos:129,paired:total('paired'),overlays:total('paired')+2,
       warnings:['ZIP part 2 may be missing. In this example, March to May 2024 have history entries but no media files.'],pairs:[[]]},true)
};

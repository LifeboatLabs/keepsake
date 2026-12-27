'use strict';
// Read the central directory and only the members requested for inspection.
// Support regular single-disk ZIP and ZIP64, including local data descriptors.
const MiB=1024*1024;
function requireZip(value,message='This ZIP appears incomplete. Download this part again.'){
 if(!value)throw Error(message);
}
async function region(file, at, length){
 requireZip(Number.isSafeInteger(at)&&at>=0&&length>=0&&at+length<=file.size);
 return new DataView(await file.slice(at,at+length).arrayBuffer());
}
function wide(view,at){
 const v=Number(view.getBigUint64(at,true));
 requireZip(Number.isSafeInteger(v));return v;
}
async function directory(file){
 const tailStart=Math.max(0,file.size-65557), end=await region(file,tailStart,file.size-tailStart);
 let i=end.byteLength-22;
 while(i>=0&&(end.getUint32(i,true)!==0x06054b50||i+22+end.getUint16(i+20,true)!==end.byteLength))i--;
 requireZip(i>=0,'Could not find a ZIP directory. Choose a complete export ZIP.');
 requireZip(end.getUint32(i+4,true)===0,'Split-volume archives are unsupported. Select independent ZIPs.');
 let count=end.getUint16(i+10,true), size=end.getUint32(i+12,true), pos=end.getUint32(i+16,true);
 if(count===65535||size===0xffffffff||pos===0xffffffff){
   const ptr=await region(file,tailStart+i-20,20);
   if(ptr.getUint32(0,true)===0x07064b50){
     requireZip(ptr.getUint32(16,true)===1);
     const header=await region(file,wide(ptr,8),56);
     requireZip(header.getUint32(0,true)===0x06064b50&&wide(header,16)===0);
     count=wide(header,32);size=wide(header,40);pos=wide(header,48);
   }
 }
 requireZip(count<=400000&&size<=96*MiB,'This directory is too large for a browser check. Try a shorter date range.');
 requireZip(pos+size<=tailStart+i);
 const listing=await region(file,pos,size), decoder=new TextDecoder();
 const entries=[];
 let p=0;
 for(let j=0;j<count;j++){
   requireZip(p+46<=size && listing.getUint32(p,true)===0x02014b50);
   const u16=n=>listing.getUint16(p+n,true), u32=n=>listing.getUint32(p+n,true);
   const start=p+46, endName=start+u16(28),endExtra=endName+u16(30),next=endExtra+u16(32);
   requireZip(next<=size && next-p<=200000);
   let len=u32(24), compressed=u32(20), offset=u32(42);
   if([offset,len,compressed].includes(0xffffffff)){
     let found=false;
     for(let e=endName;e+4<=endExtra;){
       const nextExtra=e+4+listing.getUint16(e+2,true);
       requireZip(nextExtra<=endExtra);
       if(listing.getUint16(e,true)===1){
         let a=e+4;
         function read(){a+=8;requireZip(a<=nextExtra);return wide(listing,a-8)}
         if(len===0xffffffff)len=read();
         if(compressed===0xffffffff)compressed=read();
         if(offset===0xffffffff)offset=read();
         found=true;break;
       }
       e=nextExtra;
     }
     requireZip(found);
   }
   const path=decoder.decode(new Uint8Array(listing.buffer,start,u16(28))).replaceAll('\\','/');
   if(!path.endsWith('/') && !path.startsWith('/') && !path.split('/').some(x=>x.startsWith('.')) &&
      !/(^|\/)(chat|stories|chat_media|__macosx|bitmoji|profile)\//i.test(path)&& (u32(38)>>>28)!==10){
     requireZip(offset+30+compressed<=pos);
     entries.push({file,name:path.split('/').pop(),offset,len,compressed,crc:u32(16),method:u16(10),locked:u16(8)&1});
   }
   p=next;
 }
 return entries;
}
const crcTable=Uint32Array.from({length:256},(_,i)=>{
 for(let j=0;j<8;j++)i=(i>>>1)^((i&1)?0xedb88320:0);
 return i;
});
async function readEntry(e,limit){
 requireZip(!e.locked && [0,8].includes(e.method),'Encrypted or unsupported ZIP member.');
 requireZip(e.len<=limit && e.compressed<=limit+MiB,'This file is too large to preview in a browser.');
 const h=await region(e.file,e.offset,30);
 requireZip(h.getUint32(0,true)===0x04034b50&&h.getUint16(8,true)===e.method);
 const start=e.offset+30+h.getUint16(26,true)+h.getUint16(28,true);
 requireZip(start+e.compressed<=e.file.size);
 let stream=e.file.slice(start,start+e.compressed).stream();
 if(e.method===8)stream=stream.pipeThrough(new DecompressionStream('deflate-raw'));
 const reader=stream.getReader(),data=new Uint8Array(e.len);
 let crc=0xffffffff,offset=0;
 try{
   for(;;){
     const {done,value}=await reader.read();
     if(done)break;
     requireZip(offset+value.length<=e.len);
     data.set(value,offset);offset+=value.length;
     for(let i=0;i<value.length;i++)crc=(crc>>>8)^crcTable[(crc^value[i])&255];
   }
 }finally{await reader.cancel().catch(()=>{})}
 requireZip(offset===e.len && ((crc^0xffffffff)>>>0)===e.crc,'A file failed its ZIP checksum. Try another download.');
 return data;
}

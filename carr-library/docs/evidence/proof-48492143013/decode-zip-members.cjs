function extractCustodyMemberFromVerifiedZip(dec,name,h,inflateBounded,z){
 const u16=p=>z[p]|z[p+1]<<8,u32=p=>(z[p]|z[p+1]<<8|z[p+2]<<16|z[p+3]<<24)>>>0;
 let eoc=-1;for(let p=z.length-22;p>=Math.max(0,z.length-65557);p--)if(u32(p)===0x06054b50&&p+22+u16(p+20)===z.length){eoc=p;break;}
 if(eoc<0||u16(eoc+4)||u16(eoc+6)||u16(eoc+8)!==u16(eoc+10)||u16(eoc+10)>4096)throw Error("ZIP EOCD");
 const n=u16(eoc+10),cdsize=u32(eoc+12),cdpos=u32(eoc+16);
 if(cdpos+cdsize!==eoc)throw Error("ZIP central bounds");
 let p=cdpos,found=null;const names=new Set();
 for(let i=0;i<n;i++){
  if(p+46>eoc||u32(p)!==0x02014b50)throw Error("ZIP central");
  const flags=u16(p+8),method=u16(p+10),crc=u32(p+16),compressed=u32(p+20),bytes=u32(p+24),nl=u16(p+28),el=u16(p+30),cl=u16(p+32),off=u32(p+42),end=p+46+nl+el+cl;
  if(end>eoc||flags&1||!([0,8].includes(method))||bytes>8388608)throw Error("ZIP member type or size");
  const nm=h.decodeUtf8(z.subarray(p+46,p+46+nl));
  if(names.has(nm))throw Error("duplicate ZIP member");names.add(nm);
  if(nm===name){
   if(found||off+30>cdpos||u32(off)!==0x04034b50||u16(off+6)!==flags||u16(off+8)!==method)throw Error("ZIP local");
   const lnl=u16(off+26),lel=u16(off+28),data=off+30+lnl+lel;
   if(data+compressed>cdpos||h.decodeUtf8(z.subarray(off+30,off+30+lnl))!==nm)throw Error("ZIP local bounds/name");
   if(!(flags&8)&&(u32(off+14)!==crc||u32(off+18)!==compressed||u32(off+22)!==bytes))throw Error("ZIP local sizes");
   const pin=dec.intake.inspection.files.find(x=>x.name===name);if(!pin||pin.directory||pin.bytes!==bytes||pin.crc32!==crc.toString(16).padStart(8,"0"))throw Error("custody inventory");
   const body=method===0?z.slice(data,data+compressed):inflateBounded(z.slice(data,data+compressed),bytes);
   const actualCRC=h.crc32(body);
   if(body.length!==bytes||actualCRC!==pin.crc32||h.sha256Bytes(body)!==pin.sha256)throw Error("expanded member integrity");
   found={path:name,bytes,sha256:pin.sha256,crc32:pin.crc32,text:h.decodeUtf8(body)};
  }
  p=end;
 }
 if(p!==eoc||!found)throw Error("ZIP missing or trailing central");
 return found;
}
function extractAllCustodyMembers(dec,h,inflateBounded) {
 const z=new Uint8Array(h.decode64(dec.original_zip.base64));
 if(z.length!==dec.original_zip.bytes||h.sha256Bytes(z)!==dec.original_zip.sha256)throw Error("ZIP identity");
 const original=dec.intake.inspection.files.filter(x=>!x.directory);
 const all=original.map(pin=>extractCustodyMemberFromVerifiedZip(dec,pin.name,h,inflateBounded,z));
 if(all.length!==dec.intake.inspection.members||all.reduce((n,x)=>n+x.bytes,0)!==dec.intake.inspection.uncompressed_bytes)throw Error("full member inventory mismatch");
 const mapping=new Map(all.map(x=>[x.path,x]));
 for(const selected of dec.members) {
  const body=mapping.get(selected.path);
  if(!body||body.sha256!==selected.sha256||body.bytes!==selected.bytes||body.crc32!==selected.crc32||body.text!==selected.text)throw Error("selected original mismatch");
 }
 return all;
}

if(typeof module!=='undefined')module.exports={extractAllCustodyMembers,extractCustodyMemberFromVerifiedZip};

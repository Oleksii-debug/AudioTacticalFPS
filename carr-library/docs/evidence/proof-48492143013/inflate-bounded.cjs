// Exact transient RFC1951 DEFLATE helper used by /root/p7_ordinary_finish to independently expand all 18 members of native artifact 16370187368.
// Caller first verifies whole-ZIP size/SHA, local/central headers, method, and expected member size <= 8 MiB; caller checks each returned byte count/SHA-256/CRC32 and aggregate <= 32 MiB.
// This is an intake helper, not product code, a model/evaluator, or a replacement for the inherited ZIP path/type/CRC checks.
// Native validation: 40,675-byte ZIP SHA256 04155f806015ddcc39769142ad072e0a8584000235da2341a4b8756ae83e03dd; 18/18 members, 575,442 total expanded bytes, all hashes/CRCs exact.
function inflateBounded(input, expected) {
 let p=0, buffer=0, held=0, q=0;
 const out=new Uint8Array(expected);
 function bits(n){while(held<n){if(p>=input.length)throw new Error("deflate truncated");buffer|=input[p++]<<held;held+=8;}const v=buffer&((1<<n)-1);buffer>>>=n;held-=n;return v;}
 function tree(lengths){
  const counts=new Uint16Array(16),next=new Uint16Array(16),tables=Array.from({length:16},()=>new Map());
  let max=0;for(const n of lengths){if(n<0||n>15)throw new Error("huffman length");if(n){counts[n]++;max=Math.max(max,n);}}
  let code=0;for(let n=1;n<=15;n++){code=(code+counts[n-1])<<1;next[n]=code;if(code+counts[n]>(1<<n))throw new Error("oversubscribed huffman");}
  for(let s=0;s<lengths.length;s++){let n=lengths[s];if(!n)continue;let c=next[n]++,r=0;for(let i=0;i<n;i++){r=(r<<1)|(c&1);c>>>=1;}tables[n].set(r,s);}
  return {tables,max};
 }
 function symbol(t){let code=0;for(let n=1;n<=t.max;n++){code|=bits(1)<<(n-1);if(t.tables[n].has(code))return t.tables[n].get(code);}throw new Error("invalid huffman code");}
 const lb=[3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258];
 const le=[0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0];
 const db=[1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,257,385,513,769,1025,1537,2049,3073,4097,6145,8193,12289,16385,24577];
 const de=[0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13];
 let final=0;
 while(!final){
  final=bits(1);const kind=bits(2);
  if(kind===0){
   buffer=0;held=0;
   const length=bits(16),inverse=bits(16);
   if((length^inverse)!==65535||q+length>expected)throw new Error("stored bound");
   for(let i=0;i<length;i++)out[q++]=bits(8);
   continue;
  }
  let lit,dist;
  if(kind===1){lit=tree(Array.from({length:288},(_,i)=>i<144?8:i<256?9:i<280?7:8));dist=tree(Array(32).fill(5));}
  else if(kind===2){
   const nl=257+bits(5),nd=1+bits(5),nc=4+bits(4),cl=Array(19).fill(0);
   const order=[16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15];
   for(let i=0;i<nc;i++)cl[order[i]]=bits(3);
   const ct=tree(cl),lens=[];
   while(lens.length<nl+nd){const v=symbol(ct);if(v<16)lens.push(v);else{
    let count,value;if(v===16){if(!lens.length)throw new Error("repeat no previous");count=3+bits(2);value=lens[lens.length-1];}
    else if(v===17){count=3+bits(3);value=0;}else if(v===18){count=11+bits(7);value=0;}else throw new Error("bad code length");
    if(lens.length+count>nl+nd)throw new Error("repeat bound");while(count--)lens.push(value);
   }}
   if(!lens[256])throw new Error("no deflate end");
   lit=tree(lens.slice(0,nl));dist=tree(lens.slice(nl));
  }else throw new Error("reserved block");
  while(true){
   const v=symbol(lit);if(v<256){if(q>=expected)throw new Error("literal bound");out[q++]=v;}
   else if(v===256)break;
   else{
    if(v>285)throw new Error("invalid length");
    const len=lb[v-257]+bits(le[v-257]),ds=symbol(dist);
    if(ds>=30)throw new Error("invalid distance");
    const distance=db[ds]+bits(de[ds]);
    if(distance>q||q+len>expected)throw new Error("copy bound");
    for(let i=0;i<len;i++){out[q]=out[q-distance];q++;}
   }
  }
 }
 if(q!==expected||p!==input.length)throw new Error("deflate final size");
 return out;
}
if (typeof module !== 'undefined') module.exports = { inflateBounded };

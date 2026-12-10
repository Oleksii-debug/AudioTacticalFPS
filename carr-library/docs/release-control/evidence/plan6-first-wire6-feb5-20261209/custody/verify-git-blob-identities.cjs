function sha1Bytes(input) {
 const b=Array.from(input),bits=b.length*8;b.push(128);while(b.length%64!==56)b.push(0);
 for(const v of [Math.floor(bits/4294967296),bits>>>0])for(let k=3;k>=0;k--)b.push((v>>>(8*k))&255);
 let h0=0x67452301,h1=0xefcdab89,h2=0x98badcfe,h3=0x10325476,h4=0xc3d2e1f0;
 const rol=(x,n)=>(x<<n)|(x>>>(32-n));
 for(let offset=0;offset<b.length;offset+=64){
  const w=new Array(80);
  for(let i=0;i<16;i++)w[i]=((b[offset+4*i]<<24)|(b[offset+4*i+1]<<16)|(b[offset+4*i+2]<<8)|b[offset+4*i+3])>>>0;
  for(let i=16;i<80;i++)w[i]=rol(w[i-3]^w[i-8]^w[i-14]^w[i-16],1)>>>0;
  let a=h0,c=h1,d=h2,e=h3,f=h4;
  for(let i=0;i<80;i++){
   const choice=i<20?((c&d)|((~c)&e)):i<40?(c^d^e):i<60?((c&d)|(c&e)|(d&e)):(c^d^e);
   const k=i<20?0x5a827999:i<40?0x6ed9eba1:i<60?0x8f1bbcdc:0xca62c1d6;
   const temp=(rol(a,5)+choice+f+k+w[i])>>>0;f=e;e=d;d=rol(c,30)>>>0;c=a;a=temp;
  }
  h0=(h0+a)>>>0;h1=(h1+c)>>>0;h2=(h2+d)>>>0;h3=(h3+e)>>>0;h4=(h4+f)>>>0;
 }
 return [h0,h1,h2,h3,h4].map(x=>x.toString(16).padStart(8,"0")).join("");
}
function gitBlobIdentity(bytes) {return sha1Bytes(utf8Bytes("blob "+bytes.length+"\0").concat(Array.from(bytes)));}

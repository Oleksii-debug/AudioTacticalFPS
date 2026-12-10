
function decodeP8DevelopmentOriginalRole(log, rootFrozen, pin, relaySource, relayRun, expectedMembers) {
  const frozen={...rootFrozen,artifact:pin};
  need(utf8Bytes(log).length <= 8*1024*1024, "relay log bound");
  const frames=[], streams=[];
  let current=null;
  for (const [i,line] of log.split(/\r?\n/).entries()) {
    const m=/^(?:\d{4}-\d\d-\d\dT[0-9:.]+Z )?P8_DEVELOPMENT_RECEIPT_V1_(START|CHUNK|END|ERROR) (\{.*\})$/.exec(line);
    if(!m)continue;
    need(m[1]!=="ERROR","relay error frame");
    const value=strictJSON(m[2]);
    need(rootFrozen.artifacts.some(x=>x.id===value.artifact_id),"fixed artifact frame allowlist");
    if(value.artifact_id!==pin.id)continue;
    frames.push({kind:m[1],value,line:i+1});
    if(m[1]==="START"){
      need(current===null,"nested stream");
      need(value.schema==="res11-p8-development-receipt-payload/1"&&value.encoding==="base64","stream schema");
      need(["zip","metadata","member"].includes(value.kind)&&value.role===pin.role&&value.stream_id===pin.role+":"+value.kind+":"+value.path,"stream identity");
      need(value.artifact_id===frozen.artifact.id&&value.original_run===frozen.run.id&&value.original_attempt===1&&value.original_source===frozen.run.source,"original stream binding");
      need(Number.isSafeInteger(value.bytes)&&value.bytes>=0&&value.bytes<=8*1024*1024&&Number.isSafeInteger(value.chunks)&&value.chunks>=0&&value.chunks<=2048,"stream bounds");
      need(value.chunks===Math.ceil(4*Math.ceil(value.bytes/3)/16384),"stream expected chunks");
      need(/^[0-9a-f]{64}$/.test(value.sha256)&&!streams.some(s=>s.stream_id===value.stream_id),"stream digest/unique");
      current={meta:value,chunks:[]};
    } else if(m[1]==="CHUNK") {
      need(current!==null&&value.stream_id===current.meta.stream_id&&value.artifact_id===frozen.artifact.id,"chunk binding");
      need(value.index===current.chunks.length&&typeof value.base64==="string"&&value.base64.length<=16384,"chunk sequence/bound");
      current.chunks.push(value.base64);
    } else {
      need(current!==null&&same(value,current.meta)&&current.chunks.length===value.chunks,"stream end binding");
      const bytes=decode64(current.chunks.join(""));
      need(bytes.length===value.bytes&&sha256Bytes(bytes)===value.sha256,"decoded stream digest");
      streams.push({...value,bytes_array:Array.from(bytes),crc32:crc32(bytes)});
      current=null;
    }
  }
  need(current===null&&streams.length>=2,"complete streams");
  const zipStreams=streams.filter(s=>s.kind==="zip"),metaStreams=streams.filter(s=>s.kind==="metadata");
  need(zipStreams.length===1&&metaStreams.length===1,"one zip and summary");
  const zip=zipStreams[0],meta=metaStreams[0];
  need(zip.path==="original.zip"&&zip.bytes===frozen.artifact.bytes&&zip.sha256===frozen.artifact.sha256,"frozen zip identity");
  need(meta.path==="receipt-summary.json","summary path");
  const summary=strictJSON(decodeUtf8(new Uint8Array(meta.bytes_array)));
  need(summary.schema==="res11-p8-development-original-receipt/1"&&summary.status==="PASS"&&summary.scope==="ORIGINAL_ARTIFACT_TRANSPORT_ONLY","summary status");
  need(same(summary.original,rootFrozen)&&same(summary.artifact,pin)&&summary.role===pin.role&&summary.relay_source===relaySource&&String(summary.relay_run)===String(relayRun)&&summary.relay_attempt===1,"summary origin");
  need(summary.reader_sha256==="d1b3729be7f870c505ac2b5374e2c1e642c0c551321a48e93ada1a16a8e78e9d","unchanged reader");
  need(summary.artifact_fetches===1&&summary.artifact_fetches_total_limit===3&&summary.automatic_retry===false&&summary.model_calls===0&&summary.evaluation_calls===0&&summary.product_source_executed===false&&summary.original_outputs_replaced===false&&summary.original_conclusion==="success","transport-only");
  need(summary.zip.bytes===zip.bytes&&summary.zip.sha256===zip.sha256,"summary zip");
  const b=new Uint8Array(zip.bytes_array),view=new DataView(b.buffer);
  const u16=p=>view.getUint16(p,true),u32=p=>view.getUint32(p,true);
  let eocd=-1;
  for(let p=b.length-22;p>=Math.max(0,b.length-65557);p--)if(u32(p)===0x06054b50&&p+22+u16(p+20)===b.length){eocd=p;break;}
  need(eocd>=0&&u16(eocd+4)===0&&u16(eocd+6)===0,"zip EOCD/single disk");
  const count=u16(eocd+10),centralBytes=u32(eocd+12),centralStart=u32(eocd+16);
  need(count===expectedMembers&&count===u16(eocd+8)&&count<=4096&&centralStart+centralBytes===eocd,"zip central extent/count");
  const rows=[],names=new Set(),ranges=[];
  let p=centralStart,total=0;
  for(let i=0;i<count;i++){
    need(p+46<=eocd&&u32(p)===0x02014b50,"central header");
    const flags=u16(p+8),method=u16(p+10),crc=u32(p+16).toString(16).padStart(8,"0"),compressed=u32(p+20),bytes=u32(p+24),nl=u16(p+28),el=u16(p+30),cl=u16(p+32),local=u32(p+42);
    need(u16(p+34)===0&&(flags&1)===0&&[0,8].includes(method)&&bytes<=8*1024*1024,"member type/size");
    need(p+46+nl+el+cl<=eocd&&nl>0,"member name extent");
    const name=decodeUtf8(b.subarray(p+46,p+46+nl));
    need(!names.has(name)&&!name.startsWith("/")&&!name.includes("\\")&&!name.includes("\0")&&!/^[A-Za-z]:/.test(name)&&!name.split("/").includes(".."),"member path");
    names.add(name);
    need(local+30<=centralStart&&u32(local)===0x04034b50&&u16(local+6)===flags&&u16(local+8)===method,"local header binding");
    const lnl=u16(local+26),lel=u16(local+28),dataStart=local+30+lnl+lel,dataEnd=dataStart+compressed;
    need(local+30+lnl<=centralStart&&decodeUtf8(b.subarray(local+30,local+30+lnl))===name&&dataEnd<=centralStart,"local filename/data extent");
    if(!(flags&8))need(u32(local+14).toString(16).padStart(8,"0")===crc&&u32(local+18)===compressed&&u32(local+22)===bytes,"local sizes/CRC");
    ranges.push([local,dataEnd]);
    const compressedData=b.subarray(dataStart,dataEnd);
    const data=method===0?compressedData:inflateBounded(compressedData,bytes);
    need(data.length===bytes&&crc32(data)===crc,"member original CRC");
    total+=bytes;need(total<=32*1024*1024,"total uncompressed bound");
    const digest=sha256Bytes(data),directory=name.endsWith("/");
    const inv=summary.inventory.files.filter(x=>x.name===name);
    need(inv.length===1&&inv[0].bytes===bytes&&inv[0].crc32===crc&&inv[0].sha256===digest&&inv[0].directory===directory,"relay/member independent match");
    let original_text=null;try{original_text=decodeUtf8(data);}catch(_){}
    rows.push({path:name,bytes,sha256:digest,crc32:crc,method,compressed_bytes:compressed,directory,original_text,bytes_array:Array.from(data)});
    p+=46+nl+el+cl;
  }
  need(p===eocd&&summary.inventory.members===count&&summary.inventory.files.length===count&&summary.inventory.uncompressed_bytes===total,"complete original member inventory");
  ranges.sort((a,b)=>a[0]-b[0]);for(let i=1;i<ranges.length;i++)need(ranges[i-1][1]<=ranges[i][0],"nonoverlapping local data");
  const selected=streams.filter(s=>s.kind==="member");
  need(same(selected.map(s=>s.path).sort(),summary.selected_members.slice().sort()),"selected inventory");
  for(const stream of selected){const row=rows.find(x=>x.path===stream.path);need(row&&!row.directory&&row.bytes===stream.bytes&&row.sha256===stream.sha256&&row.crc32===stream.crc32,"selected raw/member match");}
  return {frames,streams,summary,members:rows,verified:{zip_bytes:zip.bytes,sha256:zip.sha256,members:count,total_uncompressed_bytes:total,all_crc32_and_sha256_match:true,all_selected_member_streams_match:true,zip_local_and_central_names_match:true}};
}

function decodeP8DevelopmentOriginalRelay(log, frozen, relaySource, relayRun) {
  need(frozen.artifacts.length===3,"three original artifacts");
  const roles=["ubuntu-source","windows-development","windows-source"];
  need(same(frozen.artifacts.map(x=>x.role),roles),"exact three original roles");
  const expected={"ubuntu-source":5,"windows-development":36,"windows-source":5};
  const result=frozen.artifacts.map(pin=>({role:pin.role,...decodeP8DevelopmentOriginalRole(log,frozen,pin,relaySource,relayRun,expected[pin.role])}));
  for(const role of result){
    need(role.summary.selected_members.length===0&&role.summary.selected_members_absent.length===0,"no selected member streams");
    need(role.streams.length===2&&role.streams[0].kind==="zip"&&role.streams[1].kind==="metadata","exact ordered ZIP and metadata streams");
  }
  need(result.reduce((s,r)=>s+r.verified.total_uncompressed_bytes,0)<=32*1024*1024,"combined uncompressed bound");
  need(result.reduce((s,r)=>s+r.streams.length,0)===6,"exact six streams");
  return result;
}

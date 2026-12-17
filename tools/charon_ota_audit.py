#!/usr/bin/env python3
"""Read-only stock OTA audit. Images stay on the ephemeral runner."""
import hashlib, importlib.machinery, importlib.util, json, os, pathlib, re, struct, subprocess, sys, zipfile
from urllib.parse import urlsplit
import httpx
from payload_dumper.source import ByteSource, ZipMemberSource, _ByteSourceFile
from payload_dumper.core import parse_payload, validate_operations, extract_partition, partition_op_types
P=pathlib.Path
MAX_REQUEST=64*1024*1024
MAX_TOTAL=1024*1024*1024
MAX_IMAGE=256*1024*1024
PARTS=("boot","init_boot","vendor_boot","dtbo","vbmeta","vbmeta_system","vbmeta_vendor")
def need(ok,msg):
    if not ok: raise ValueError(msg)
def official(url):
    u=urlsplit(url)
    host=(u.hostname or "").lower()
    need(u.scheme=="https" and not u.username and not u.password and u.port in (None,443) and any(host==d or host.endswith("."+d) for d in ("allawntech.com","allawnos.com","allawnfs.com","allawnos.net")), "Not a supported OEM HTTPS host")
    return url
class StrictRange(ByteSource):
    def __init__(self,url):
        self.url=official(url)
        self.client=httpx.Client(timeout=90,follow_redirects=False,headers={"Accept-Encoding":"identity","User-Agent":"android-payload-dumper"},trust_env=False)
        self.total=0
        self.length=None
        self.read_at(0,1)
    def size(self):return self.length
    def close(self):self.client.close()
    def read_at(self,offset,length):
        if not length:return b""
        need(0<=offset and 0<length<=MAX_REQUEST and self.total+length<=MAX_TOTAL,"Range/budget exceeded")
        need(self.length is None or offset+length<=self.length,"Range outside file")
        end=offset+length-1
        with self.client.stream("GET",self.url,headers={"Range":f"bytes={offset}-{end}"}) as r:
            need(r.status_code==206,"OEM CDN did not honor Range (HTTP "+str(r.status_code)+")")
            m=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",r.headers.get("Content-Range",""))
            need(m and int(m[1])==offset and int(m[2])==end,"Bad Content-Range")
            size=int(m[3])
            need(size>0 and (self.length is None or self.length==size),"Object size changed")
            self.length=size
            need(r.headers.get("content-encoding","identity")=="identity","Unexpected transport encoding")
            data=bytearray()
            for chunk in r.iter_raw():
                need(len(data)+len(chunk)<=length,"Oversized range")
                data.extend(chunk)
            need(len(data)==length,"Truncated range")
        self.total+=length
        return bytes(data)
def layout(part,bs):
    need(bs==4096,"Unsupported block size")
    info=part.new_partition_info
    need(0<info.size<=MAX_IMAGE and len(info.hash)==32,"Missing size/hash or image too large")
    next_block=0
    for op in part.operations:
        for ext in op.dst_extents:
            need(ext.start_block==next_block and ext.num_blocks>0,"Non-sequential or overlapping destination extents")
            next_block+=ext.num_blocks
        need(next_block*bs<=info.size,"Destination outside image")
        if op.data_length:need(len(op.data_sha256_hash)==32 and op.data_length<=MAX_REQUEST,"Missing operation hash or oversized operation")
    need(next_block*bs==info.size,"Incomplete partition extent coverage")
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def image_info(p):
    with p.open("rb") as f:h=f.read(4096)
    d={"bytes":p.stat().st_size,"sha256":sha(p),"magic":h[:8].hex()}
    if h.startswith(b"ANDROID!") and len(h)>=48:
        v=struct.unpack_from("<I",h,40)[0]
        d["header_version"]=v
        if v in (3,4):
            k,r,osver,hs=struct.unpack_from("<4I",h,8)
            d.update(kernel_bytes=k,ramdisk_bytes=r,os_version_field=osver,header_bytes=hs)
            need(hs in (1580,1584),"Unexpected GKI header size")
            need(4096+((k+4095)//4096)*4096+((r+4095)//4096)*4096<=d["bytes"],"Boot extents outside image")
            if k:
                with p.open("rb") as f:
                    f.seek(4096);kernel=f.read(k)
                m=re.search(rb"Linux version ([ -~]{1,180})",kernel)
                d["kernel_version_string"]=m[1].decode("ascii") if m else None
                d["kernel_sha256"]=hashlib.sha256(kernel).hexdigest()
    elif h.startswith(b"VNDRBOOT"):
        v,page=struct.unpack_from("<II",h,8)
        d.update(header_version=v,page_size=page,vendor_ramdisk_bytes=struct.unpack_from("<I",h,24)[0])
    return d
def run():
    version=os.environ["OTA_VERSION"].strip()
    need(re.fullmatch(r"\d+\.\d+\.\d+\.\d+",version),"Invalid ColorOS version")
    exact=f"PJZ110_{version}(CN01)"
    url=os.environ.get("OTA_URL","").strip()
    if not url:
        s=P("ota-catalog/models/一加13/latest-update.txt").read_text()
        need("版本名称: "+exact in s,"Pinned catalog has no exact requested version; supply official public OTA URL")
        url=re.search(r"ROM 下载链接:\s*(https://\S+)",s)[1]
    official(url)
    loader=importlib.machinery.SourceFileLoader("oplus_resolver","ota-resolver/oplus-ota")
    spec=importlib.util.spec_from_loader(loader.name,loader);mod=importlib.util.module_from_spec(spec);loader.exec_module(mod)
    resolved=official(mod.Source(url).direct())
    parent=StrictRange(resolved)
    report=P("ota-report"); images=P("ota-images"); images.mkdir()
    try:
        with zipfile.ZipFile(_ByteSourceFile(parent)) as z:
            entry=z.getinfo("META-INF/com/android/metadata")
            need(entry.file_size<=65536,"Oversized OTA metadata")
            raw=z.read(entry).decode("utf8")
        md=dict(l.split("=",1) for l in raw.splitlines() if "=" in l)
        need(md.get("version_name")==exact or md.get("post-build-incremental","").startswith("PJZ110") and exact in raw,"OTA version/model mismatch")
        need(not md.get("pre-build-incremental"),"Incremental OTA not supported")
        src=ZipMemberSource(parent)
        # Limit the untrusted payload manifest before invoking the donor parser.
        hdr=src.read_at(0,24)
        need(hdr[:4]==b"CrAU" and 0<int.from_bytes(hdr[12:20],"big")<=16*1024*1024,"Bad payload manifest")
        payload=parse_payload(src); manifest=payload.manifest
        parts={p.partition_name:p for p in manifest.partitions}
        need({"boot","init_boot","vendor_boot","dtbo","vbmeta"}<=parts.keys(),"Required partition missing")
        need(manifest.minor_version==0,"Not full OTA")
        selected=[parts[n] for n in PARTS if n in parts]
        validate_operations(selected)
        for part in selected:
            layout(part,manifest.block_size)
        result={"device":"PJZ110","version":exact,"source_host":urlsplit(resolved).hostname,"ota_size":parent.size(),"ota_metadata":{k:md[k] for k in ("ota_version","version_name","pre-device","post-build","security_patch","post-security-patch-level") if k in md},"partitions":{}}
        for part in selected:
            p=P(extract_partition(src,payload.data_offset,part,str(images)))
            need(p.stat().st_size==part.new_partition_info.size and sha(p)==part.new_partition_info.hash.hex(),"Final image mismatch")
            info=image_info(p); info["operations"]=partition_op_types(part)
            # info_image is read-only. No key trust or signature authenticity claim.
            avb=subprocess.run([sys.executable,"avbtool.py","info_image","--image",str(p)],capture_output=True,text=True)
            if avb.returncode==0:
                (report/(part.partition_name+".avb.txt")).write_text(avb.stdout)
                info["avb_info"]=True
            else:info["avb_info"]=False
            result["partitions"][part.partition_name]=info
            print(part.partition_name,info["bytes"],"SHA256 verified",flush=True)
        result["range_bytes"]=parent.total
        (report/"audit.json").write_text(json.dumps(result,indent=2)+"\n")
        print("OTA_AUDIT_OK",exact,"bytes fetched",parent.total)
    finally:parent.close()
if __name__=="__main__":
    try:run()
    except Exception as e:
        # Never emit temporary signed CDN URLs or query credentials.
        msg=re.sub(r"https?://\S+","[REDACTED_URL]",str(e))
        print(type(e).__name__+": "+msg[:500],file=sys.stderr)
        sys.exit(1)

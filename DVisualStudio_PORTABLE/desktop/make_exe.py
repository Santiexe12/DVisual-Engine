"""Reproducible PE32+ Windows GUI stub (GNU as/objcopy). No third-party embedded EXE."""
import base64,struct,subprocess,sys,tempfile
from pathlib import Path
def align(n,a):return (n+a-1)//a*a
def icon_resources(ico, rva, display_name="D’Visual Studio"):
    """Build standard RT_ICON (3) and RT_GROUP_ICON (14) trees, lang neutral."""
    raw=Path(ico).read_bytes()
    reserved,typ,n=struct.unpack_from("<HHH",raw)
    assert reserved==0 and typ==1 and 0<n<=64
    entries=[];group=bytearray(struct.pack("<HHH",0,1,n))
    for i in range(n):
        w,h,c,r,planes,bpp,size,offset=struct.unpack_from("<BBBBHHII",raw,6+16*i)
        assert offset+size<=len(raw) and offset>=6+16*n
        entries.append(raw[offset:offset+size])
        group.extend(struct.pack("<BBBBHHIH",w,h,c,r,planes,bpp,size,i+1))
    buf=bytearray()
    def reserve(n):
        pos=len(buf);buf.extend(b"\0"*n);return pos
    def table(ids):
        pos=reserve(16+8*len(ids))
        struct.pack_into("<IIHHHH",buf,pos,0,0,0,0,0,len(ids))
        for idx,key in enumerate(ids):struct.pack_into("<I",buf,pos+16+8*idx,key)
        return pos
    def target(t,i,o,branch):
        struct.pack_into("<I",buf,t+20+8*i,o|(0x80000000 if branch else 0))
    # RT_STRING id 101 is the indirect name referenced by Windows taskbar.
    sid=101
    strings=b"".join(struct.pack("<H", len(display_name.encode("utf-16le"))//2)+display_name.encode("utf-16le")
                     if i==sid%16 else b"\0\0" for i in range(16))
    root=table([3,6,14])
    icons=table(list(range(1,n+1)));names=table([sid//16+1]);groups=table([1])
    target(root,0,icons,True);target(root,1,names,True);target(root,2,groups,True)
    leaves=[]
    for t,items in [(icons,entries),(names,[strings]),(groups,[bytes(group)])]:
        for i,data in enumerate(items):
            lang=table([0]);target(t,i,lang,True)
            leaf=reserve(16);target(lang,0,leaf,False);leaves.append((leaf,data))
    for leaf,data in leaves:
        buf.extend(b"\0"*((-len(buf))%4))
        offset=len(buf);buf.extend(data)
        struct.pack_into("<IIII",buf,leaf,rva+offset,len(data),0,0)
    return bytes(buf)

def build(script,out,ico=None):
    params='"powershell.exe" -NoLogo -NoProfile -STA -EncodedCommand '+base64.b64encode(Path(script).read_text().encode("utf-16le")).decode()
    def wide(label,s):return label+":\n .byte "+",".join(str(x) for x in (s+"\0").encode("utf-16le"))+"\n"
    funcs={"KERNEL32.dll":["GetModuleFileNameW","GetSystemDirectoryW","CreateProcessW","WaitForSingleObject","GetExitCodeProcess","CloseHandle","ExitProcess"],"USER32.dll":["MessageBoxW"]}
    asm=r'''
.text
.global start
start:
 sub $88,%rsp
 xor %ecx,%ecx
 lea exe_path(%rip),%rdx
 mov $4096,%r8d
 call *iat_GetModuleFileNameW(%rip)
 test %eax,%eax
 jz fail
 cmp $4096,%eax
 jae fail
 lea exe_path(%rip),%rdx
 lea (%rdx,%rax,2),%r10
scan:
 cmp %rdx,%r10
 jbe fail
 sub $2,%r10
 cmpw $92,(%r10)
 jne scan
 movw $0,2(%r10)
 lea system_path(%rip),%rcx
 mov $4096,%edx
 call *iat_GetSystemDirectoryW(%rip)
 test %eax,%eax
 jz fail
 cmp $4000,%eax
 jae fail
 lea system_path(%rip),%rdx
 lea (%rdx,%rax,2),%rdx
 lea suffix(%rip),%r10
copy:
 movw (%r10),%ax
 movw %ax,(%rdx)
 add $2,%r10
 add $2,%rdx
 test %ax,%ax
 jnz copy
 # Start PowerShell without a console; explicit diagnostic BAT stays available.
 lea system_path(%rip),%rcx
 lea params(%rip),%rdx
 xor %r8d,%r8d
 xor %r9d,%r9d
 movq $0,32(%rsp)
 movq $0x08000000,40(%rsp)
 movq $0,48(%rsp)
 lea exe_path(%rip),%rax
 mov %rax,56(%rsp)
 lea startup_info(%rip),%rax
 mov %rax,64(%rsp)
 lea process_info(%rip),%rax
 mov %rax,72(%rsp)
 call *iat_CreateProcessW(%rip)
 test %eax,%eax
 jz fail
 mov process_info+8(%rip),%rcx
 call *iat_CloseHandle(%rip)
 mov process_info(%rip),%rcx
 mov $-1,%edx
 call *iat_WaitForSingleObject(%rip)
 test %eax,%eax
 jnz close_fail
 mov process_info(%rip),%rcx
 lea child_exit(%rip),%rdx
 call *iat_GetExitCodeProcess(%rip)
 test %eax,%eax
 jz close_fail
 mov process_info(%rip),%rcx
 call *iat_CloseHandle(%rip)
 cmpl $0,child_exit(%rip)
 jne fail
 xor %ecx,%ecx
 call *iat_ExitProcess(%rip)
close_fail:
 mov process_info(%rip),%rcx
 call *iat_CloseHandle(%rip)
fail:
 xor %ecx,%ecx
 lea err(%rip),%rdx
 lea title(%rip),%r8
 mov $16,%r9d
 call *iat_MessageBoxW(%rip)
 mov $1,%ecx
 call *iat_ExitProcess(%rip)
 int3
 .org 4096
data_start:
'''
    asm+=wide("suffix",r"\WindowsPowerShell\v1.0\powershell.exe")+wide("params",params)+wide("err","No se pudo iniciar DVisual Studio. Consulta %LOCALAPPDATA%\\DVisualDesktop\\logs o abre el modo de diagnostico.")+wide("title","DVisual Studio")
    asm+=".balign 8\nimports:\n"
    for i,d in enumerate(funcs):
        asm+=f".long ilt{i}-start+4096,0,0,dll{i}-start+4096,iat{i}-start+4096\n"
    asm+=".zero 20\nimports_end:\n.balign 8\n"
    for i,(d,fs) in enumerate(funcs.items()):
        asm+=f"ilt{i}:\n"+''.join(f".quad hint_{f}-start+4096\n" for f in fs)+".quad 0\n"
    asm+="iat_start:\n"
    for i,(d,fs) in enumerate(funcs.items()):
        asm+=f"iat{i}:\n"+''.join(f"iat_{f}: .quad hint_{f}-start+4096\n" for f in fs)+".quad 0\n"
    asm+="iat_end:\n"
    for i,(d,fs) in enumerate(funcs.items()):
        asm+=f'dll{i}: .asciz "{d}"\n'
        for f in fs:asm+=f'.balign 2\nhint_{f}: .short 0\n.asciz "{f}"\n'
    asm+=".balign 8\nstartup_info: .long 104\n.zero 56\n.long 0\n.short 0\n.zero 38\nprocess_info: .zero 24\nchild_exit: .long 0\n.balign 8\nexe_path: .zero 8192\nsystem_path: .zero 8192\n"
    with tempfile.TemporaryDirectory() as t:
        p=Path(t);(p/"s.s").write_text(asm)
        subprocess.run(["as","--64",p/"s.s","-o",p/"s.o"],check=True)
        subprocess.run(["objcopy","-O","binary","-j",".text",p/"s.o",p/"s.bin"],check=True)
        sym={l.split()[-1]:int(l.split()[0],16) for l in subprocess.check_output(["nm",p/"s.o"],text=True).splitlines() if len(l.split())==3}
        data=(p/"s.bin").read_bytes()
    assert sym["data_start"]==4096
    # PE headers: separate RX code and RW data; position-independent, no fixed address references.
    text=data[:4096];rw=data[4096:];hdr=512
    rva=align(8192+len(rw),4096)
    resource=icon_resources(ico,rva) if ico else b""
    image_size=align(rva+len(resource),4096)
    coff=struct.pack("<HHIIIHH",0x8664,3 if resource else 2,0,0,0,240,0x22)
    opt=struct.pack("<HBBIIIIIQIIHHHHHHIIIIHHQQQQII",0x20b,1,0,len(text),align(len(rw),512)+align(len(resource),512),0,4096,4096,0x140000000,4096,512,6,0,0,0,6,0,0,image_size,hdr,0,2,0x100,1048576,4096,1048576,4096,0,16)
    dd=[(0,0)]*16;dd[1]=(4096+sym["imports"],sym["imports_end"]-sym["imports"]);dd[12]=(4096+sym["iat_start"],sym["iat_end"]-sym["iat_start"])
    if resource:dd[2]=(rva,len(resource))
    opt+=b"".join(struct.pack("<II",*x) for x in dd);assert len(opt)==240
    sec=lambda n,sz,va,ptr,flags:struct.pack("<8sIIIIIIHHI",n,sz,va,align(sz,512),ptr,0,0,0,0,flags)
    dos=bytearray(128);dos[:2]=b"MZ";struct.pack_into("<I",dos,60,128)
    headers=bytes(dos)+b"PE\0\0"+coff+opt+sec(b".text",len(text),4096,hdr,0x60000020)+sec(b".data",len(rw),8192,hdr+len(text),0xc0000040)
    if resource:headers+=sec(b".rsrc",len(resource),rva,hdr+len(text)+align(len(rw),512),0x40000040)
    assert len(headers)<=hdr
    Path(out).write_bytes(headers.ljust(hdr,b"\0")+text+rw.ljust(align(len(rw),512),b"\0")+resource.ljust(align(len(resource),512),b"\0"))
if __name__=="__main__":build(*sys.argv[1:])

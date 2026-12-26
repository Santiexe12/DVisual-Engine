/* Execute the x64 launcher machine code on Linux with mock Windows API imports.
   Tests launcher logic and the Win64 calling convention, not Windows itself. */
#define _GNU_SOURCE
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <uchar.h>
#include <setjmp.h>
#include <sys/mman.h>
#define API __attribute__((ms_abi))
typedef const char16_t* str;
static jmp_buf done;
static int exit_code, scenario, calls, message, closed;
static str exe, cwd;
static size_t length(str s) {size_t n=0;while(s[n])n++;return n;}
static int same(str a,str b){size_t n=length(a);return n==length(b)&&!memcmp(a,b,(n+1)*2);}
static uint32_t u32(const void *p){uint32_t x;memcpy(&x,p,4);return x;}
static uint16_t u16(const void *p){uint16_t x;memcpy(&x,p,2);return x;}
static API uint32_t module(void *unused,char16_t *dest,uint32_t cap){
    assert(!unused&&cap==4096);
    if(scenario==1)return 0;
    memcpy(dest,exe,(length(exe)+1)*2);
    return length(exe);
}
static API uint32_t systemdir(char16_t *dest,uint32_t cap){
    assert(cap==4096);str value=u"C:\\Windows\\System32";
    memcpy(dest,value,(length(value)+1)*2);return length(value);
}
static API int create(str app,char16_t *cmd,void *a,void *b,int inherit,uint32_t flags,void *env,str dir,void *si,uint64_t *pi){
    assert(same(app,u"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"));
    assert(same(dir,cwd) && !a && !b && !inherit && !env && flags==0x08000000u);
    str start=u"\"powershell.exe\" -NoLogo -NoProfile -STA -EncodedCommand ";
    assert(!memcmp(cmd,start,length(start)*2)&&length(cmd)>length(start)&&length(cmd)<32767);
    assert(u32(si)==104&&u32((char*)si+60)==0&&u16((char*)si+64)==0);
    calls++;
    if(scenario==2)return 0;
    pi[0]=0x101;pi[1]=0x102;return 1;
}
static API uint32_t waitfor(void *handle,uint32_t ms){
    assert((uintptr_t)handle==0x101&&ms==0xffffffffu);return scenario==3?0xffffffffu:0;
}
static API int status(void *handle,uint32_t *code){
    assert((uintptr_t)handle==0x101);
    if(scenario==4)return 0;
    *code=scenario==5?1:0;return 1;
}
static API int closehandle(void *handle){
    assert((uintptr_t)handle==0x101||(uintptr_t)handle==0x102);closed++;return 1;
}
static API int msg(void*a,str content,str title,uint32_t flags){
    assert(!a&&length(content)&&same(title,u"DVisual Engine")&&flags==16);
    message++;return 1;
}
static API void finish(int code){exit_code=code;longjmp(done,1);}
static void *resolve(const char *name){
#define F(n,f) if(!strcmp(name,n))return (void*)f
    F("GetModuleFileNameW",module);F("GetSystemDirectoryW",systemdir);F("CreateProcessW",create);
    F("WaitForSingleObject",waitfor);F("GetExitCodeProcess",status);F("CloseHandle",closehandle);
    F("ExitProcess",finish);F("MessageBoxW",msg);
#undef F
    fprintf(stderr,"Unexpected import %s\n",name);abort();
}
int main(int argc,char **argv){
    assert(argc==2);
    FILE *f=fopen(argv[1],"rb");assert(f);
    fseek(f,0,SEEK_END);size_t size=ftell(f);rewind(f);
    unsigned char *raw=malloc(size);assert(fread(raw,1,size,f)==size);fclose(f);
    unsigned char *pe=raw+u32(raw+60),*opt=pe+24,*sec=opt+u16(pe+20);
    assert(!memcmp(pe,"PE\0\0",4)&&u16(pe+4)==0x8664);
    uint32_t image_size=u32(opt+56);
    for(scenario=0;scenario<=6;scenario++){
        unsigned char *image=mmap(NULL,image_size,PROT_READ|PROT_WRITE|PROT_EXEC,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
        assert(image!=MAP_FAILED);memcpy(image,raw,u32(opt+60));
        for(int i=0;i<u16(pe+6);i++){
            unsigned char *s=sec+40*i;
            memcpy(image+u32(s+12),raw+u32(s+20),u32(s+16));
        }
        unsigned char *descriptor=image+u32(opt+120);
        for(;u32(descriptor);descriptor+=20){
            uint64_t *ilt=(uint64_t*)(image+u32(descriptor)),*iat=(uint64_t*)(image+u32(descriptor+16));
            for(;*ilt;ilt++,iat++)*iat=(uintptr_t)resolve((char*)image+*ilt+2);
        }
        exe=scenario==6?u"C:\\DVisualEngine_Setup.exe":u"C:\\Users\\José\\DVisual Engine\\DVisualEngine_Setup.exe";
        cwd=scenario==6?u"C:\\":u"C:\\Users\\José\\DVisual Engine\\";
        calls=message=closed=0;
        if(!setjmp(done)){
            void (API *entry)(void)=(void*)(image+u32(opt+16));entry();abort();
        }
        int good=scenario==0||scenario==6;
        assert(exit_code==(good?0:1)&&message==(good?0:1));
        assert(calls==(scenario==1?0:1));
        assert(closed==(scenario==1||scenario==2?0:2));
        printf("Native scenario %d: PASS\n",scenario);
        munmap(image,image_size);
    }
    free(raw);
}

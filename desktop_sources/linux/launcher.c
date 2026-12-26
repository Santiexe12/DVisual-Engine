/* Linux desktop entry: relocate using /proc/self/exe, run the private interpreter,
 * log failures and display a native graphical error. No shell or system Python. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>
#include <pwd.h>

static int join(char *dst, size_t n, const char *a, const char *b) {
    int r=snprintf(dst,n,"%s/%s",a,b);
    return r>=0 && (size_t)r<n ? 0 : -1;
}
static int mkdirs(const char *path) {
    char p[PATH_MAX]; if(strlen(path)>=sizeof p || path[0]!='/')return -1;
    strcpy(p,path);
    for(char *s=p+1;*s;s++)if(*s=='/'){*s=0;if(mkdir(p,0700)&&errno!=EEXIST)return -1;*s='/';}
    return mkdir(p,0700)==0 || errno==EEXIST ? 0:-1;
}
static int english(void) {
    const char *v=getenv("DV_LANGUAGE");
    if(v && (!strcmp(v,"en")||!strcmp(v,"es")))return !strcmp(v,"en");
    const char *xdg=getenv("XDG_DATA_HOME"), *home=getenv("HOME");
    char p[PATH_MAX], base[PATH_MAX], lang[16]={0};
    if(!xdg||xdg[0]!='/'){
        if(!home||home[0]!='/'||join(base,sizeof base,home,".local/share"))return 0;
        xdg=base;
    }
    if(join(p,sizeof p,xdg,"DVisualDesktop/language.txt"))return 0;
    FILE *fp=fopen(p,"r");if(!fp)return 0;
    int ok=fgets(lang,sizeof lang,fp)!=NULL;fclose(fp);
    lang[strcspn(lang,"\r\n")]=0;
    return ok&&!strcmp(lang,"en");
}
#define DV(es,en) (english()?(en):(es))
static void alert(const char *message) {
    fprintf(stderr,"%s\n",message);
    if(!getenv("DISPLAY")&&!getenv("WAYLAND_DISPLAY"))return;
    pid_t p=fork();
    if(p==0){
        execl("/usr/bin/zenity","zenity","--error","--title=DVisual Engine","--no-wrap","--text",message,(char*)0);
        _exit(127);
    }
    if(p>0){int s;while(waitpid(p,&s,0)<0&&errno==EINTR){}}
}
int main(int argc,char **argv) {
    char root[PATH_MAX],py[PATH_MAX],entry[PATH_MAX],data[PATH_MAX],logs[PATH_MAX],logfile[PATH_MAX],msg[PATH_MAX+200];
    ssize_t n=readlink("/proc/self/exe",root,sizeof root-1);
    if(n<=0 || n>=(ssize_t)sizeof root-1){alert(DV("No se pudo localizar DVisual Engine.","Could not locate DVisual Engine."));return 1;}
    root[n]=0;char *slash=strrchr(root,'/');if(!slash)return 1;*slash=0;
    const char *home=getenv("HOME"), *xdg=getenv("XDG_DATA_HOME");
    if(!home || home[0]!='/'){struct passwd *pw=getpwuid(getuid());home=pw?pw->pw_dir:NULL;}
    if(xdg&&xdg[0]=='/'){if(strlen(xdg)>=sizeof data)return 1;strcpy(data,xdg);}
    else if(!home || home[0]!='/' || join(data,sizeof data,home,".local/share")){alert(DV("No se pudo localizar la carpeta de datos del usuario.","Could not locate the user data folder."));return 1;}
    if(join(logs,sizeof logs,data,"DVisualDesktop/logs")||mkdirs(logs)||join(logfile,sizeof logfile,logs,"linux-launcher.log")){
        alert(DV("No se puede crear la carpeta de registros de DVisual Engine.","Could not create the DVisual Engine logs folder."));return 1;}
    if(join(py,sizeof py,root,"runtime/bin/python3.11")||join(entry,sizeof entry,root,"desktop/linux_entry.py")){
        alert(DV("Ruta de instalación demasiado larga.","Installation path too long."));return 1;}
    if(access(py,X_OK)||access(entry,R_OK)){alert(DV("Faltan archivos del entorno privado. Reinstala el paquete DVisual Engine con el gestor de aplicaciones.","Private environment files are missing. Reinstall the DVisual Engine package using the application manager."));return 1;}
    const char *bad[]={"PYTHONHOME","PYTHONPATH","PYTHONSTARTUP","PYTHONUSERBASE","QT_PLUGIN_PATH","QT_QPA_PLATFORM_PLUGIN_PATH","TCL_LIBRARY","TK_LIBRARY",NULL};
    for(const char **k=bad;*k;k++)unsetenv(*k);
    setenv("LOCALAPPDATA",data,1);setenv("XDG_DATA_HOME",data,1);
    setenv("PYTHONDONTWRITEBYTECODE","1",1);setenv("PYTHONNOUSERSITE","1",1);setenv("PYTHONUTF8","1",1);
    char *path=NULL;
    if(asprintf(&path,"%s/runtime/media/bin:%s/runtime/bin:%s",root,root,getenv("PATH")?getenv("PATH"):"/usr/local/bin:/usr/bin:/bin")<0)return 1;
    setenv("PATH",path,1);free(path);
    int check=argc>1&&!strcmp(argv[1],"--check");
    struct stat st; if(!lstat(logfile,&st)&&S_ISREG(st.st_mode)&&st.st_size>2*1024*1024){
        char old[PATH_MAX];if(join(old,sizeof old,logs,"linux-launcher.previous.log")==0)rename(logfile,old);
    }
    int fd=open(logfile,O_WRONLY|O_CREAT|O_APPEND|O_NOFOLLOW|O_CLOEXEC,0600);
    if(fd<0){alert(DV("No se pudo abrir el registro de DVisual Engine.","Could not open the DVisual Engine log."));return 1;}
    char **args=calloc((size_t)argc+5,sizeof(char*));if(!args){close(fd);return 1;}
    args[0]=py;args[1]="-I";args[2]="-B";args[3]=entry;
    for(int i=1;i<argc;i++)args[i+3]=argv[i];
    pid_t p=fork();
    if(p==0){
        if(!check){dup2(fd,STDOUT_FILENO);dup2(fd,STDERR_FILENO);int in=open("/dev/null",O_RDONLY);if(in>=0){dup2(in,STDIN_FILENO);close(in);}}
        close(fd);
        if(chdir(root))_exit(126);
        execv(py,args);perror(DV("No se pudo iniciar el intérprete privado","Could not start private interpreter"));_exit(127);
    }
    free(args);close(fd);
    if(p<0){alert(DV("No se pudo crear el proceso DVisual Engine.","Could not create the DVisual Engine process."));return 1;}
    int status;pid_t w;do{w=waitpid(p,&status,0);}while(w<0&&errno==EINTR);
    int code=w<0?1:WIFEXITED(status)?WEXITSTATUS(status):WIFSIGNALED(status)?128+WTERMSIG(status):1;
    if(code&&!check){snprintf(msg,sizeof msg,DV("DVisual Engine terminó con un error (%d). Revisa el registro:\n%s\n\nUsa DVisual Engine (modo clásico) desde el menú de aplicaciones o reinstala el paquete.","DVisual Engine exited with an error (%d). Check the log:\n%s\n\nUse DVisual Engine (classic mode) from the application menu or reinstall the package."),code,logfile);alert(msg);}
    return code;
}

// SDL3 platform provider for the MNCS C11 realization. No application rules.
// Link the generated program as a separate translation unit.
#include <SDL3/SDL.h>
#include <SDL3_image/SDL_image.h>
#include <SDL3_ttf/SDL_ttf.h>
#include <sndfile.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <unistd.h>
#include <time.h>
#include <errno.h>
#include "layout.h"

extern void mncs_engine_platform_surface__live__delta(int64_t,int32_t*,int64_t*,uint64_t);
extern void mncs_engine_platform_surface__frame__delay(int64_t,int32_t*,int64_t*,uint64_t);
extern void mncs_engine_platform_surface__held__key(int32_t,int32_t*,int64_t*,uint64_t);
extern unsigned char mncs_arena[];
extern uint64_t mncs_bump;
extern void mncs_desktop_app__utc__date(int64_t,int32_t*,int64_t*,uint64_t);
#ifdef MNCS_LIVE_DATE
extern void mncs_desktop_app__valid__date(int64_t,int32_t*,int64_t*,uint64_t);
#endif
extern void mncs_desktop_app__boot(int64_t,int64_t,int64_t,int32_t*,int64_t*,uint64_t);
extern void mncs_desktop_app__checkpoint(uint64_t,int32_t*,int64_t*,uint64_t);
extern void mncs_desktop_app__input(uint64_t,double,double,double,int32_t,int32_t,int32_t,int32_t,int32_t*,int64_t*,uint64_t);
extern void mncs_desktop_app__draw(uint64_t,int32_t,int32_t*,int64_t*,uint64_t);
#ifdef MNCS_WINDOW_FLAGS
extern void mncs_desktop_app__window__flags(uint64_t,int32_t,int32_t*,int64_t*,uint64_t);
#endif
extern void mncs_desktop_app__inspect(uint64_t,int32_t,int32_t*,int64_t*,uint64_t);

#ifdef MNCS_PROFILE
#if defined(MNCS_CHECKPOINT_WORDS) || defined(MNCS_PREVIOUS_WORDS)
#error Select either the application profile callback or fixed checkpoint sizes
#endif
extern void mncs_desktop_app__profile__words(int64_t,int32_t,int32_t*,int64_t*,uint64_t);
#define MNCS_CHECKPOINT_WORDS 128
#else
#ifndef MNCS_CHECKPOINT_WORDS
#define MNCS_CHECKPOINT_WORDS 1
#endif
#ifndef MNCS_PREVIOUS_WORDS
#define MNCS_PREVIOUS_WORDS 1
#endif
#if MNCS_PREVIOUS_WORDS < 1 || MNCS_PREVIOUS_WORDS > MNCS_CHECKPOINT_WORDS
#error Invalid previous checkpoint size
#endif
#if MNCS_CHECKPOINT_WORDS < 1 || MNCS_CHECKPOINT_WORDS > 128
#error Invalid checkpoint size
#endif
#endif
#if MNCS_CHECKPOINT_WORDS > 1 || defined(MNCS_DATED_WORD)
extern void mncs_desktop_app__restore__word(uint64_t,int32_t,int64_t,int32_t*,int64_t*,uint64_t);
extern void mncs_desktop_app__save__word(uint64_t,int32_t,int32_t*,int64_t*,uint64_t);
#endif
typedef struct { int64_t words[MNCS_CHECKPOINT_WORDS]; } Checkpoint;

static void fail(const char *msg) {
    fprintf(stderr,"surface: %s (%s)\n",msg,SDL_GetError());
    exit(1);
}
static void check(int32_t status) {
    if(status) {fprintf(stderr,"MNCS runtime status %d\n",status);exit(1);}
}
// Copy only the immutable record tree reachable from the new root.
// Slots are eight bytes, even for i32. Offset zero is valid.
static unsigned char live[1024*1024];
static size_t cursor;
static uint64_t capture(uint64_t src,int type,unsigned depth) {
    const int *fields=layout[type];
    size_t size=8u*fields[0],dst=cursor;
    if(depth>64 || src>mncs_bump || size>mncs_bump-src || size>sizeof live-cursor)
        fail("invalid or oversized frame");
    memcpy(live+dst,mncs_arena+src,size);
    cursor+=size;
    for(int i=0;i<fields[0];i++) if(fields[i+1]>=0) {
        uint64_t child;
        memcpy(&child,live+dst+8*i,8);
        child=capture(child,fields[i+1],depth+1);
        memcpy(live+dst+8*i,&child,8);
    }
    return dst;
}
static void commit(int32_t status,int64_t root) {
    check(status);
    cursor=0;
    capture(root,ROOT_TYPE,0);
    memcpy(mncs_arena,live,cursor);
    mncs_bump=cursor;
}

enum { N=2048 };
static SDL_Renderer *renderer;
static TTF_Font *font;
static char *resources[N];
static SDL_Texture *textures[N];
enum { VOICES=8 };
static SDL_AudioStream *streams[N][VOICES];
static int last_voice[N];
extern void mncs_engine_platform_surface__playback(int32_t,int32_t,int64_t,int32_t,int32_t,
                                                   int32_t,int32_t,int32_t*,int64_t*,uint64_t);
extern void mncs_engine_platform_surface__volume(int64_t,int32_t*,int64_t*,uint64_t);
extern void mncs_engine_platform_surface__onset(int64_t,int32_t,int32_t,int64_t,int32_t*,int64_t*,uint64_t);
static bool sound,suspended;
// Loops own a stream per channel, independent of single-shot resources.
enum { CHANNELS=16 };
static int playing[CHANNELS];
static SDL_AudioStream *loops[CHANNELS];
#ifdef MNCS_SPATIAL_AUDIO
extern void mncs_engine_platform_surface__silence(int32_t*,int64_t*,uint64_t);
extern void mncs_engine_platform_surface__stereo(uint64_t,double,double,double,double,double,
                                                 int32_t*,int64_t*,uint64_t);
static uint64_t stereo_frame(int32_t status,int64_t frame) {
    check(status);
    if(frame<0 || (uint64_t)frame>mncs_bump || STEREO_FRAME_BYTES>mncs_bump-frame)
        fail("stereo frame address");
    return (uint64_t)frame;
}
#endif
static void transport_stream(SDL_AudioStream **slot,bool pause,bool discard) {
    if(!*slot)return;
    if(discard) {
        SDL_DestroyAudioStream(*slot);
        *slot=NULL;
    } else if(!(pause?SDL_PauseAudioStreamDevice(*slot):SDL_ResumeAudioStreamDevice(*slot))) {
        fail("audio transport");
    }
}
extern void mncs_engine_platform_surface__release__ratio(double,int32_t*,int64_t*,uint64_t);
// One logical device per SDL_OpenAudioDeviceStream. Only the callback
// advances phase. Detach it synchronously before recycling the slot.
enum { TAILS=32, INTERVALS=1024 };
typedef struct {
    SDL_AudioStream *stream;
    SDL_AtomicInt done;
    double phase;
    int ms;
    float gain[INTERVALS+1];
} Tail;
static Tail tails[TAILS];
static void SDLCALL fade_tail(void *data,const SDL_AudioSpec *spec,float *buffer,int bytes) {
    Tail *t=data;
    int frames=bytes/(sizeof(float)*spec->channels);
    double step=1000.0*INTERVALS/((double)t->ms*spec->freq);
    for(int i=0;i<frames;i++) {
        if(t->phase>=INTERVALS) {
            memset(buffer+i*spec->channels,0,(frames-i)*spec->channels*sizeof(float));
            SDL_SetAtomicInt(&t->done,1);
            return;
        }
        int k=(int)t->phase;
        float scale=t->gain[k]+(t->gain[k+1]-t->gain[k])*(float)(t->phase-k);
        for(int j=0;j<spec->channels;j++)buffer[i*spec->channels+j]*=scale;
        t->phase+=step;
    }
}
static void close_tail(Tail *t) {
    if(!SDL_SetAudioPostmixCallback(SDL_GetAudioStreamDevice(t->stream),NULL,NULL))fail("detach release");
    SDL_DestroyAudioStream(t->stream);
    t->stream=NULL;
}
static void retire(SDL_AudioStream **slot,int ms) {
    if(!*slot || ms<=0 || SDL_GetAudioStreamQueued(*slot)<=0)return;
    for(int i=0;i<TAILS;i++) {
        Tail *t=&tails[i];
        if(t->stream && SDL_GetAtomicInt(&t->done))close_tail(t);
        if(t->stream)continue;
        int32_t status;
        int64_t bits;
        double ratio;
        mncs_engine_platform_surface__release__ratio(SDL_GetAudioStreamGain(*slot),&status,&bits,0);
        check(status);
        memcpy(&ratio,&bits,sizeof ratio);
        double scale=1.0;
        for(int j=0;j<=INTERVALS;j++,scale*=ratio)t->gain[j]=(float)scale;
        t->ms=ms;
        t->phase=0;
        SDL_SetAtomicInt(&t->done,0);
        t->stream=*slot;
        if(!SDL_SetAudioPostmixCallback(SDL_GetAudioStreamDevice(*slot),fade_tail,t))fail("attach release");
        *slot=NULL;
        return;
    }
}
static void transport(int64_t mode) {
    if(mode<0 || mode>2)fail("audio transport mode");
    bool pause=mode==1;
    if(!sound)return;
    for(int i=0;i<TAILS;i++) {
        Tail *t=&tails[i];
        if(!t->stream)continue;
        if(SDL_GetAtomicInt(&t->done) || (mode==2 && suspended))close_tail(t);
        else if(pause!=suspended)transport_stream(&t->stream,pause,false);
    }
    if(pause==suspended)return;
    for(int i=1;i<CHANNELS;i++) {
        transport_stream(&loops[i],pause,mode==2);
        if(mode==2)playing[i]=0;
    }
    for(int i=0;i<N;i++) {
        for(int j=0;j<VOICES;j++)transport_stream(&streams[i][j],pause,mode==2);
        if(mode==2)last_voice[i]=0;
    }
    suspended=pause;
}
static void play(int id,int channel,int64_t value,int limit,int attack,int release,int rate,double left,double right,double b0,double a1) {
    if(!sound || suspended)return;
    if(channel<0 || channel>=CHANNELS || value<0 || value>1000001)fail("audio command");
    int32_t status;
    int64_t action;
    double level;
    mncs_engine_platform_surface__volume(value,&status,&action,0);
    check(status);
    memcpy(&level,&action,sizeof level);
    float gain=(float)level;
    int queued=loops[channel]?SDL_GetAudioStreamQueued(loops[channel]):0;
    if(queued<0)fail("loop queue");
    mncs_engine_platform_surface__playback(channel,id,value,limit,last_voice[id],
                                           playing[channel],queued,&status,&action,0);
    check(status);
    if(!action)return;
    SDL_AudioStream **slot;
    if(!channel) {
        if(action<8 || action>=8+VOICES)fail("voice index");
        slot=&streams[id][action-8];
        last_voice[id]=(int)action-7;
    } else {
        slot=&loops[channel];
        if(action==1 || action==4) {
            if(*slot)SDL_DestroyAudioStream(*slot);
            *slot=NULL;
            playing[channel]=0;
            if(action==1)return;
        } else if(action==2) {
            if(!*slot || !SDL_SetAudioStreamGain(*slot,gain))fail("loop gain");
            return;
        } else if(action!=3)fail("loop operation");
    }
    SF_INFO info={0};
    SNDFILE *f=sf_open(resources[id],SFM_READ,&info);
    if(!f || info.channels<1 || info.channels>2 || info.frames<1 || info.frames>48000*180)
        fail("invalid audio resource");
    if(rate && (channel || info.channels!=1 || info.samplerate!=rate))fail("spatial source format");
    SDL_AudioSpec spec={SDL_AUDIO_F32,rate?2:info.channels,info.samplerate};
    if(!channel)retire(slot,release);
    if(*slot && !channel) {
        SDL_AudioSpec previous;
        if(!SDL_GetAudioStreamFormat(*slot,&previous,NULL))fail("voice format");
        if(previous.channels!=spec.channels || previous.freq!=spec.freq) {
            SDL_DestroyAudioStream(*slot);
            *slot=NULL;
        }
    }
    if(!*slot)*slot=SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK,&spec,NULL,NULL);
    if(!*slot || !SDL_SetAudioStreamGain(*slot,gain))fail("open audio");
    if(channel)playing[channel]=id;
    else if(!SDL_ClearAudioStream(*slot))fail("clear voice");
    int64_t position=0;
    float block[8192];
    sf_count_t frames;
#ifdef MNCS_SPATIAL_AUDIO
    uint64_t frame=0;
    if(rate) {
        mncs_bump=cursor;
        mncs_engine_platform_surface__silence(&status,&action,0);
        frame=stereo_frame(status,action);
    }
    float mono[4096];
#else
    if(rate)fail("spatial audio not linked");
#endif
    while((frames=sf_readf_float(f,
#ifdef MNCS_SPATIAL_AUDIO
                               rate?mono:block,
#else
                               block,
#endif
                               4096))>0) {
#ifdef MNCS_SPATIAL_AUDIO
        if(rate) {
            for(int i=0;i<frames;i++) {
                mncs_engine_platform_surface__stereo(frame,mono[i],left,right,b0,a1,&status,&action,0);
                frame=stereo_frame(status,action);
                double pair[2];
                memcpy(pair,mncs_arena+frame,sizeof pair);
                block[2*i]=(float)pair[0];
                block[2*i+1]=(float)pair[1];
            }
            // Retain just the final flat MNCS value for the next decoder block.
            memmove(mncs_arena+cursor,mncs_arena+frame,STEREO_FRAME_BYTES);
            frame=cursor;
            mncs_bump=cursor+STEREO_FRAME_BYTES;
        }
#endif
        for(int i=0;attack && i<frames;i++) {
            mncs_engine_platform_surface__onset(value,attack,spec.freq,position++,&status,&action,0);
            check(status);
            double scale;
            memcpy(&scale,&action,sizeof scale);
            if(scale==1.0){attack=0;break;}
            for(int j=0;j<spec.channels;j++)block[i*spec.channels+j]*=(float)scale;
        }
        if(!SDL_PutAudioStreamData(*slot,block,(int)frames*spec.channels*sizeof(float)))fail("queue audio");
    }
    sf_close(f);
    if(!channel)SDL_FlushAudioStream(*slot);
    if(!SDL_ResumeAudioStreamDevice(*slot))fail("resume audio");
}
typedef union {double d; int64_t i; int32_t n;} Slot;
static bool dispatch(int64_t address,bool *running) {
    Slot p[12];
    if(address<0 || (uint64_t)address>mncs_bump || sizeof p>mncs_bump-address)fail("paint address");
    memcpy(p,mncs_arena+address,sizeof p);
    int kind=p[2].n,id=p[3].n;
    uint32_t c=p[0].i;
    SDL_Color ink={c>>24,c>>16,c>>8,c};
    SDL_FRect dst={p[10].d,p[11].d,p[9].d,p[1].d};
    if(kind==0)return false;
    if(kind==1)return true;
    if(kind==8){transport(p[8].i);return true;}
    if(kind==7){*running=false;return false;}
    if((kind==3||kind==4||kind==6)&&(id<1||id>=N||!resources[id]))fail("unbound resource");
    if(kind==2) {
        SDL_SetRenderDrawColor(renderer,ink.r,ink.g,ink.b,ink.a);
        if(!SDL_RenderFillRect(renderer,&dst))fail("fill");
    } else if(kind==3) {
        if(!textures[id]) {
            textures[id]=IMG_LoadTexture(renderer,resources[id]);
            if(!textures[id])fail(resources[id]);
            SDL_SetTextureScaleMode(textures[id],SDL_SCALEMODE_NEAREST);
        }
        SDL_FRect src={p[6].n,p[7].n,fabs((double)p[5].n),p[4].n};
        SDL_FPoint pivot={dst.w*0.5f,dst.h};
        if(!SDL_SetTextureAlphaMod(textures[id],ink.a))fail("texture opacity");
        if(!SDL_RenderTextureRotated(renderer,textures[id],src.w?&src:NULL,&dst,p[8].i/1000.0,&pivot,
                                     p[5].n<0?SDL_FLIP_HORIZONTAL:SDL_FLIP_NONE))fail("texture");
    } else if(kind==4||kind==5) {
        char digits[32];
        snprintf(digits,sizeof digits,"%" PRId64,p[8].i);
        if(!TTF_SetFontSize(font,dst.h))fail("text size");
        SDL_Surface *s=TTF_RenderText_Blended(font,kind==4?resources[id]:digits,0,ink);
        if(!s)fail("glyphs");
        SDL_Texture *t=SDL_CreateTextureFromSurface(renderer,s);
        if(dst.w>0)dst.x+=(dst.w-s->w)/2;
        dst.w=s->w;dst.h=s->h;
        if(!t||!SDL_RenderTexture(renderer,t,NULL,&dst))fail("text");
        SDL_DestroyTexture(t);SDL_DestroySurface(s);
    } else if(kind==6)play(id,p[6].n,p[8].i,p[5].n,p[4].n,p[0].n,p[7].n,p[10].d,p[11].d,p[9].d,p[1].d);
    else fail("unsupported primitive");
    return true;
}
static void snapshot(const char *path) {
    SDL_Surface *s=SDL_RenderReadPixels(renderer,NULL);
    if(!s||!SDL_SaveBMP(s,path))fail("snapshot");
    SDL_DestroySurface(s);
}
// The application chooses its storage width and accepted legacy lengths.
// A negative query distinguishes a missing file from an empty one.
static int profile_words(int64_t bytes,bool dated) {
#ifdef MNCS_PROFILE
    int32_t status;
    int64_t words;
    mncs_desktop_app__profile__words(bytes,dated,&status,&words,0);
    check(status);
    if(words<1 || words>MNCS_CHECKPOINT_WORDS || (dated && words!=1) ||
       bytes>words*(int64_t)sizeof(int64_t))fail("invalid checkpoint length");
    return (int)words;
#else
    int words=dated?1:MNCS_CHECKPOINT_WORDS;
    if(bytes!=-1 && bytes!=8 && bytes!=words*8 && (dated || bytes!=MNCS_PREVIOUS_WORDS*8))
        fail("invalid checkpoint length");
    return words;
#endif
}
static Checkpoint read_checkpoint(const char *path,bool single) {
    Checkpoint data={0};
    if(!path)return data;
    FILE *file=fopen(path,"rb");
    if(!file){if(errno!=ENOENT)fail("read checkpoint");return data;}
    size_t n=fread(data.words,1,sizeof data.words,file);
    bool valid=fgetc(file)==EOF && !ferror(file);
    fclose(file);
    if(!valid || profile_words((int64_t)n,single)!=profile_words(-1,single))fail("invalid checkpoint length");
    return data;
}
static void write_checkpoint(const char *path,const int64_t *words,size_t bytes) {
    char temp[4096];
    if(snprintf(temp,sizeof temp,"%s.%ld.tmp",path,(long)getpid())>=(int)sizeof temp)fail("checkpoint path");
    FILE *file=fopen(temp,"wbx");
    if(!file)fail("open temporary checkpoint");
    bool ok=fwrite(words,bytes,1,file)==1;
    if(fclose(file)!=0 || !ok || rename(temp,path)!=0){remove(temp);fail("commit checkpoint");}
}
static int64_t utc_date(void) {
    int32_t status;
    int64_t date;
    mncs_desktop_app__utc__date((int64_t)time(NULL),&status,&date,0);
    check(status);
    if(!date)fail("read UTC date");
    return date;
}
#ifdef MNCS_DATED_WORD
static int64_t dated_checkpoint(char *path,size_t size,const char *storage,int64_t date) {
    if(!storage)return 0;
    int n=snprintf(path,size,"%s.%" PRId64,storage,date);
    if(n<0 || (size_t)n>=size)fail("dated path");
    return read_checkpoint(path,true).words[0];
}
#endif
#if defined(MNCS_LIVE_DATE) && !defined(MNCS_DATED_WORD)
#error "MNCS_LIVE_DATE requires MNCS_DATED_WORD"
#endif
int main(int argc,char **argv) {
    if(argc==1) {
        const char *base=SDL_GetBasePath();
        if(!base || chdir(base))fail("application directory");
    }
    if(argc!=1 && argc!=2 && argc!=4 && argc!=5){fprintf(stderr,"usage: %s resources [events output.bmp [scratch-directory]]\n",argv[0]);return 2;}
    bool replay=argc>=4;
    FILE *in=replay?fopen(argv[2],"r"):NULL;
    if(replay&&!in)fail("open events");
    FILE *list=fopen(argc==1?"resources.txt":argv[1],"r");
    char title[256],line[1024];int w,h;
    if(!list||fscanf(list,"%d %d %255[^\n]\n",&w,&h,title)!=3)fail("surface descriptor");
    while(fgets(line,sizeof line,list)) {
        int id,start=0;
        if(sscanf(line,"%d %n",&id,&start)!=1||id<1||id>=N||resources[id])fail("resource table");
        line[strcspn(line,"\r\n")]=0;
        resources[id]=SDL_strdup(line+start);
    }
    fclose(list);
    if(replay) {SDL_SetHint(SDL_HINT_VIDEO_DRIVER,"dummy");SDL_SetHint(SDL_HINT_AUDIO_DRIVER,"dummy");}
    if(!SDL_Init(SDL_INIT_VIDEO)||!TTF_Init())fail("initialize");
    sound=SDL_InitSubSystem(SDL_INIT_AUDIO);
    SDL_Window *window=SDL_CreateWindow(title,w,h,replay?SDL_WINDOW_HIDDEN:SDL_WINDOW_RESIZABLE);
    renderer=SDL_CreateRenderer(window,replay?"software":NULL);
    if(!window||!renderer)fail("create surface");
    SDL_SetRenderLogicalPresentation(renderer,w,h,SDL_LOGICAL_PRESENTATION_LETTERBOX);
    SDL_SetRenderDrawBlendMode(renderer,SDL_BLENDMODE_BLEND);
    const char *face=getenv("MNCS_FONT");
    font=TTF_OpenFont(face?face:"/usr/share/fonts/adwaita-sans-fonts/AdwaitaSans-Regular.ttf",20);
    if(!font)fail("font (set MNCS_FONT)");
    int32_t status;int64_t value;
    char path[4096];
    const char *storage=NULL;
    if(!replay) {
        char *base=SDL_GetPrefPath("MNCS",title);
        if(!base||snprintf(path,sizeof path,"%scheckpoint-v1.bin",base)>=(int)sizeof path)fail("preference path");
        SDL_free(base);
        storage=path;
    }
    if(argc==5) {
        if(!argv[4][0] || snprintf(path,sizeof path,"%s/replay-checkpoint.bin",argv[4])>=(int)sizeof path)fail("scratch directory");
        storage=path;
    }
    int64_t date=replay?20000101:utc_date();
    int width=profile_words(-1,false);
    size_t profile_bytes=(size_t)width*sizeof(int64_t);
    Checkpoint saved=read_checkpoint(storage,false);
    mncs_desktop_app__boot(replay?12345:(int64_t)SDL_GetPerformanceCounter(),date,saved.words[0],&status,&value,0);
    commit(status,value);
#if MNCS_CHECKPOINT_WORDS > 1
    for(int i=1;i<width;i++) {
        if(!saved.words[i])continue;
        mncs_desktop_app__restore__word(0,i,saved.words[i],&status,&value,0);
        commit(status,value);
    }
#endif
#ifdef MNCS_DATED_WORD
    char dated[4096];
    int64_t prior=dated_checkpoint(dated,sizeof dated,storage,date);
    if(prior) {
        mncs_desktop_app__restore__word(0,-1,prior,&status,&value,0);
        commit(status,value);
    }
#endif
#ifdef MNCS_LIVE_DATE
    int64_t observed=date;
#endif
    bool running=true;uint64_t before=SDL_GetTicks();float x=w/2,y=h/2;
    int frame=0;
    while(running) {
        int button=0,key=0,held=0,moved=0;uint64_t now=SDL_GetTicks();
        double delta;
        if(replay) {
            if(!fgets(line,sizeof line,in))break;
#ifdef MNCS_LIVE_DATE
            if(!strncmp(line,"@utc ",5)) {
                char trailing;
                if(sscanf(line+5,"%8" SCNd64 " %c",&observed,&trailing)!=1)fail("replay date");
                mncs_desktop_app__valid__date(observed,&status,&value,0);
                check(status);
                if(!value)fail("replay date");
                continue;
            }
#endif
            moved=1;
            char extra;
            int n=sscanf(line,"%lf %f %f %d %d %d %d %c",&delta,&x,&y,&button,&key,&held,&moved,&extra);
            if((n!=5 && n!=7) || !isfinite(delta)||delta<0||!isfinite(x)||!isfinite(y)||held<0||(moved!=0&&moved!=1))fail("event format");
        } else {
            mncs_engine_platform_surface__live__delta(now-before,&status,&value,0);
            check(status);
            delta=(double)value;
            before=now;
            SDL_Event e;
            while(SDL_PollEvent(&e)) {
                SDL_ConvertEventToRenderCoordinates(renderer,&e);
                if(e.type==SDL_EVENT_QUIT) running=false;
                if(e.type==SDL_EVENT_MOUSE_MOTION){moved=1;x=e.motion.x;y=e.motion.y;}
                if(e.type==SDL_EVENT_MOUSE_BUTTON_DOWN){moved=1;x=e.button.x;y=e.button.y;button=e.button.button;break;}
                if(e.type==SDL_EVENT_KEY_DOWN&&!e.key.repeat){key=e.key.scancode;break;}
            }
            int count=0;
            const bool *keys=SDL_GetKeyboardState(&count);
            for(int i=0;i<count;i++)if(keys[i]) {
                mncs_engine_platform_surface__held__key(i,&status,&value,0);
                check(status);
                held|=(int)value;
            }
        }
#ifdef MNCS_LIVE_DATE
        if(!replay)observed=utc_date();
        if(observed!=date) {
            // Only the application knows when its dated state can be replaced.
            mncs_bump=cursor;
            mncs_desktop_app__save__word(0,-2,&status,&value,0);
            check(status);
            if(value) {
                date=observed;
                prior=dated_checkpoint(dated,sizeof dated,storage,date);
                mncs_desktop_app__restore__word(0,-2,date,&status,&value,0);
                commit(status,value);
                mncs_desktop_app__restore__word(0,-1,prior,&status,&value,0);
                commit(status,value);
            }
        }
#endif
        mncs_desktop_app__input(0,delta,x,y,button,key,held,moved,&status,&value,0);
        commit(status,value);
#ifdef MNCS_WINDOW_FLAGS
        if(!replay) {
            mncs_desktop_app__window__flags(0,key,&status,&value,0);
            check(status);
            bool hide=(value&1)!=0;
            if(hide==SDL_CursorVisible() && !(hide?SDL_HideCursor():SDL_ShowCursor()))
                SDL_Log("cursor request failed: %s",SDL_GetError());
            if(value&2) {
                bool fullscreen=(SDL_GetWindowFlags(window)&SDL_WINDOW_FULLSCREEN)!=0;
                if(!SDL_SetWindowFullscreen(window,!fullscreen))
                    SDL_Log("fullscreen request failed: %s",SDL_GetError());
            }
        }
#endif
        mncs_desktop_app__checkpoint(0,&status,&value,0);
        check(status);
        if(storage) {
            Checkpoint current={0};
            current.words[0]=value;
#if MNCS_CHECKPOINT_WORDS > 1
            for(int i=1;i<width;i++) {
                mncs_bump=cursor;
                mncs_desktop_app__save__word(0,i,&status,&value,0);
                check(status);
                current.words[i]=value;
            }
#endif
            if(memcmp(current.words,saved.words,profile_bytes)) {
                write_checkpoint(storage,current.words,profile_bytes);
                saved=current;
            }
#ifdef MNCS_DATED_WORD
            mncs_bump=cursor;
            mncs_desktop_app__save__word(0,-1,&status,&value,0);
            check(status);
            if(value!=prior) {
                write_checkpoint(dated,&value,sizeof value);
                prior=value;
            }
#endif
        }
        SDL_SetRenderDrawColor(renderer,0,0,0,255);SDL_RenderClear(renderer);
        for(int i=0;i<4096;i++) {
            mncs_bump=cursor;
            mncs_desktop_app__draw(0,i,&status,&value,0);
            check(status);
            if(!dispatch(value,&running))break;
            if(i==4095)fail("display list did not end");
        }
        mncs_bump=cursor;
        if(replay) {
            printf("%d",frame);
            for(int i=0;i<8;i++) {
                mncs_desktop_app__inspect(0,i,&status,&value,0);check(status);
                printf(" %" PRId64,value);
            }
            printf(" %zu\n",cursor);
        }
        frame++;
        if(!replay) {
            SDL_RenderPresent(renderer);
            mncs_engine_platform_surface__frame__delay(SDL_GetTicks()-now,&status,&value,0);
            check(status);
            if(value>0)SDL_Delay((Uint32)value);
        }
    }
    if(replay){if(!frame)fail("empty replay");snapshot(argv[3]);fclose(in);}
    for(int i=0;i<TAILS;i++)if(tails[i].stream)close_tail(&tails[i]);
    for(int i=1;i<CHANNELS;i++)if(loops[i])SDL_DestroyAudioStream(loops[i]);
    for(int i=0;i<N;i++){
        if(textures[i])SDL_DestroyTexture(textures[i]);
        for(int j=0;j<VOICES;j++)if(streams[i][j])SDL_DestroyAudioStream(streams[i][j]);
        SDL_free(resources[i]);
    }
    TTF_CloseFont(font);SDL_DestroyRenderer(renderer);SDL_DestroyWindow(window);
    TTF_Quit();SDL_Quit();return 0;
}

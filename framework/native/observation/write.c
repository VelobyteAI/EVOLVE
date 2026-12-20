#define _POSIX_C_SOURCE 200809L
#include "probe.h"
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

int ring_enable(void);
void ring_disable(void);
int ring_pending(void);
int ring_next(ProbeEvent *);
uint64_t ring_tail(void);
uint64_t ring_head(void);
uint64_t ring_lost(void);

static pthread_t writer;
static atomic_int stopping, failed;
static _Atomic uint64_t flushed, rolled;
static const char *names[]={"steps","requests","router","probes"};
static FILE *streams[4];
static uint64_t sizes[4], limit;
static int folder=-1;

static int open_stream(int index,int rotate) {
    char name[64],old[80];
    snprintf(name,sizeof(name),"%s.jsonl",names[index]);
    if (rotate) {
        snprintf(old,sizeof(old),"%s.previous",name);
        int ok=fclose(streams[index]);
        streams[index]=NULL;
        if (ok || renameat(folder,name,folder,old)) return -1;
        atomic_fetch_add(&rolled,1);
    }
    int fd=openat(folder,name,O_WRONLY|O_CREAT|O_CLOEXEC|O_EXCL|O_NOFOLLOW,0600);
    if (fd<0) return -1;
    streams[index]=fdopen(fd,"w");
    if (!streams[index]) {
        close(fd);
        return -1;
    }
    sizes[index]=0;
    return 0;
}

static void close_all(void) {
    for (int i=0;i<4;i++) {
        if (streams[i] && fclose(streams[i])) atomic_store(&failed,1);
        streams[i]=NULL;
    }
    if (folder>=0) close(folder);
    folder=-1;
}

#define F "%" PRIu64
#define KEY(x) ",\"" #x "\":" F
#define START "{\"begin_ns\":" F KEY(end_ns) KEY(request) KEY(step) KEY(lane)
#define COMMON e->begin,e->end,e->request,e->step,e->lane

static int save(const ProbeEvent *e) {
    char buf[768];
    int i=e->kind>=1 && e->kind<=3 ? (int)e->kind-1 : 3;
    int n;
    if (i==0) {
        n=snprintf(buf,sizeof(buf),START KEY(plan_ns) KEY(dispatch_ns) KEY(call_ns)
            KEY(complete_ns) KEY(rows) "}\n",COMMON,e->x-e->begin,e->y-e->x,e->z-e->y,e->end-e->z,e->w);
    } else if (i==1) {
        n=snprintf(buf,sizeof(buf),START KEY(first_ns) KEY(input_count) KEY(output_count)
            KEY(reason) "}\n",COMMON,e->x,e->y,e->z,e->w);
    } else if (i==2) {
        n=snprintf(buf,sizeof(buf),START KEY(event) KEY(origin) KEY(epoch) KEY(plan) "}\n",
            COMMON,e->x,e->y,e->z,e->w);
    } else {
        n=snprintf(buf,sizeof(buf),START KEY(kind) KEY(value) KEY(clock) KEY(source) KEY(flags) "}\n",
            COMMON,e->kind,e->x,e->y,e->z,e->w);
    }
    if (n<=0 || (size_t)n>=sizeof(buf)) return -1;
    if (sizes[i]+n>limit && open_stream(i,1)) return -1;
    if (fwrite(buf,1,n,streams[i])!=(size_t)n) return -1;
    sizes[i]+=n;
    return 0;
}

static void *drain(void *unused) {
    (void)unused;
    struct timespec tick={.tv_nsec=2000000};
    for (;;) {
        ProbeEvent event;
        int n=0;
        while (n<8192 && ring_next(&event)) {
            if (!atomic_load(&failed) && save(&event)) atomic_store(&failed,1);
            n++;
        }
        if (n) {
            for (int i=0;i<4;i++) {
                if (streams[i] && fflush(streams[i])) atomic_store(&failed,1);
            }
            atomic_store(&flushed,ring_head());
        }
        if (atomic_load(&stopping) && !ring_pending()) break;
        if (n<8192) nanosleep(&tick,NULL);
    }
    return NULL;
}

int writer_start(int directory,uint64_t bytes) {
    if (folder>=0 || bytes<4096) return -1;
    folder=fcntl(directory,F_DUPFD_CLOEXEC,3);
    if (folder<0) return -1;
    limit=bytes;
    atomic_store(&failed,0);
    atomic_store(&rolled,0);
    atomic_store(&flushed,ring_head());
    atomic_store(&stopping,0);
    for (int i=0;i<4;i++) {
        if (open_stream(i,0)) { close_all(); return -1; }
    }
    if (!ring_enable()) { close_all(); return -1; }
    if (pthread_create(&writer,NULL,drain,NULL)) {
        ring_disable();
        close_all();
        return -1;
    }
    return 0;
}

void writer_stop(void) {
    if (folder<0) return;
    ring_disable();
    atomic_store(&stopping,1);
    pthread_join(writer,NULL);
    close_all();
}

void writer_status(uint64_t *s) {
    s[0]=ring_tail();
    s[1]=atomic_load(&flushed);
    s[2]=ring_lost();
    s[3]=atomic_load(&failed);
    s[4]=atomic_load(&rolled);
}

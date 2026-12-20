#define _POSIX_C_SOURCE 200809L
#include "probe.h"
#include <stdatomic.h>
#include <time.h>
#include <string.h>
#include <stdbool.h>

#define COUNT 65536
_Static_assert(ATOMIC_LLONG_LOCK_FREE == 2 && ATOMIC_LONG_LOCK_FREE == 2, "Requires atomic counters");
typedef struct {
    atomic_bool ready;
    ProbeEvent event;
} Slot;

static Slot slots[COUNT];
static _Alignas(64) _Atomic uint64_t reserve;
static _Alignas(64) _Atomic uint64_t read_pos;
static _Alignas(64) _Atomic uint64_t lost;
static atomic_bool active;
static atomic_uint writers;

static uint64_t clock_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000ull + t.tv_nsec;
}

static int emit(const ProbeEvent *event) {
    if (!event || !atomic_load(&active)) return 0;
    atomic_fetch_add(&writers, 1);
    if (!atomic_load(&active)) {
        atomic_fetch_sub(&writers, 1);
        return 0;
    }
    uint64_t pos = atomic_load_explicit(&reserve, memory_order_relaxed);
    for (;;) {
        uint64_t first = atomic_load_explicit(&read_pos, memory_order_acquire);
        if (pos < first) {
            pos = atomic_load(&reserve);
            continue;
        }
        if (pos - first >= COUNT) {
            atomic_fetch_add(&lost, 1);
            atomic_fetch_sub(&writers, 1);
            return 0;
        }
        if (atomic_compare_exchange_weak_explicit(&reserve, &pos, pos+1, memory_order_relaxed, memory_order_relaxed)) break;
    }
    Slot *slot=&slots[pos % COUNT];
    slot->event=*event;
    atomic_store_explicit(&slot->ready,true,memory_order_release);
    atomic_fetch_sub(&writers, 1);
    return 1;
}

const ProbeApi *evolve_probe_v1(void) {
    static const ProbeApi api={1,sizeof(ProbeApi),clock_ns,emit};
    return &api;
}

int ring_enable(void) {
    if (atomic_load(&active) || atomic_load(&writers) || atomic_load(&read_pos)!=atomic_load(&reserve)) return 0;
    atomic_store(&lost,0);
    atomic_store(&active,true);
    return 1;
}

void ring_disable(void) {
    atomic_store(&active,false);
}

int ring_pending(void) {
    return atomic_load(&writers) || atomic_load(&read_pos)!=atomic_load(&reserve);
}

int ring_next(ProbeEvent *out) {
    uint64_t i=atomic_load_explicit(&read_pos,memory_order_relaxed);
    Slot *slot=&slots[i % COUNT];
    if (!atomic_load_explicit(&slot->ready,memory_order_acquire)) return 0;
    *out=slot->event;
    atomic_store_explicit(&slot->ready,false,memory_order_release);
    atomic_store_explicit(&read_pos,i+1,memory_order_release);
    return 1;
}

uint64_t ring_lost(void) { return atomic_load(&lost); }
uint64_t ring_tail(void) { return atomic_load(&reserve); }
uint64_t ring_head(void) { return atomic_load(&read_pos); }

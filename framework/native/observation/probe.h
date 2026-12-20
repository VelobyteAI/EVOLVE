#ifndef EVOLVE_PROBE_H
#define EVOLVE_PROBE_H
#include <stdint.h>
#include <stddef.h>

typedef struct {
    uint64_t kind, begin, end, request, step, lane, x, y, z, w;
} ProbeEvent;

typedef struct {
    uint32_t abi;
    uint32_t size;
    uint64_t (*now)(void);
    int (*emit)(const ProbeEvent *);
} ProbeApi;

const ProbeApi *evolve_probe_v1(void);
#endif

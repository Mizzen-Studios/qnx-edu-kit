#ifndef EDU_F3_QUIESCENCE_H
#define EDU_F3_QUIESCENCE_H

#include <stdint.h>

enum { F3_STATUS = 0x20, F3_PENDING = 0x24, F3_ACK = 0x64,
       F3_DMA_CMD = 0x98, F3_BUSY = 1, F3_FACTORIAL_IRQ = 1 };

struct f3_sample { uint32_t status, dma, pending; };
typedef uint32_t (*f3_read)(void *, unsigned);
typedef void (*f3_ack)(void *, uint32_t);

static struct f3_sample f3_sample_device(void *ctx, f3_read read)
{
    return (struct f3_sample){read(ctx, F3_STATUS), read(ctx, F3_DMA_CMD),
                              read(ctx, F3_PENDING)};
}

/* Call only under exclusive PCI ownership, before starting work or an IST.
 * No waits, reset, DMA writes, or acknowledgement of unowned causes. */
static int f3_quiesce(void *ctx, f3_read read, f3_ack ack,
                      struct f3_sample *before, struct f3_sample *after)
{
    *before = f3_sample_device(ctx, read);
    *after = *before;
    if ((before->status & F3_BUSY) || (before->dma & F3_BUSY) ||
        (before->pending & ~(uint32_t)F3_FACTORIAL_IRQ))
        return 0;
    if (before->pending) ack(ctx, before->pending);
    *after = f3_sample_device(ctx, read);
    return !(after->status & F3_BUSY) && !(after->dma & F3_BUSY) && !after->pending;
}

#endif

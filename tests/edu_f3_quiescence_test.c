#include <assert.h>
#include "edu_f3_quiescence.h"

struct fake { uint32_t status, dma, pending; unsigned writes; int stuck; };
static uint32_t read_reg(void *p, unsigned off)
{
    struct fake *f = p;
    if (off == F3_STATUS) return f->status;
    if (off == F3_DMA_CMD) return f->dma;
    assert(off == F3_PENDING);
    return f->pending;
}
static void ack(void *p, uint32_t mask)
{
    struct fake *f = p;
    assert(mask == F3_FACTORIAL_IRQ);
    ++f->writes;
    if (!f->stuck) f->pending &= ~mask;
}

int main(void)
{
    struct f3_sample pre, post;
    struct fake f = {0};
    assert(f3_quiesce(&f, read_reg, ack, &pre, &post) && !f.writes);
    f.pending = 1;
    assert(f3_quiesce(&f, read_reg, ack, &pre, &post) && f.writes == 1);
    assert(pre.pending == 1 && !post.pending);
    struct fake blocked[] = {{1,0,1,0,0},{0,1,1,0,0},{0,0,0x101,0,0}};
    for (unsigned i = 0; i < sizeof blocked / sizeof *blocked; ++i) {
        assert(!f3_quiesce(&blocked[i], read_reg, ack, &pre, &post));
        assert(!blocked[i].writes);
    }
    f.pending = 1;
    f.stuck = 1;
    assert(!f3_quiesce(&f, read_reg, ack, &pre, &post));
    assert(f.writes == 2 && post.pending == 1);
}

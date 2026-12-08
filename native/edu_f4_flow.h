#ifndef EDU_F4_FLOW_H
#define EDU_F4_FLOW_H

#include <errno.h>

enum f4_step { F4_SEAL, F4_ATTACH, F4_DROP, F4_IO, F4_MAP,
               F4_DENIED_MAP, F4_OBSERVE };
typedef int (*f4_operation)(void *, enum f4_step, int);

/* The adapter returns zero or an observed error; never accept an arbitrary
 * startup failure as the teaching trap. Main owns cleanup even on failure. */
static int f4_run(f4_operation op, void *ctx, int wrong_order)
{
    if (op(ctx, F4_SEAL, wrong_order) != 0) return 2;
    int error = op(ctx, F4_ATTACH, wrong_order);
    if (wrong_order) return error == EPERM ? 0 : 2;
    if (error) return 2;
    if (op(ctx, F4_DROP, 0) || op(ctx, F4_IO, 0) ||
        op(ctx, F4_MAP, 0)) return 2;
    if (op(ctx, F4_DENIED_MAP, 0) != EPERM) return 2;
    return op(ctx, F4_OBSERVE, 0) ? 2 : 0;
}

#endif

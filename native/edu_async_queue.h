#ifndef EDU_ASYNC_QUEUE_H
#define EDU_ASYNC_QUEUE_H

#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define EDU_QUEUE_CAPACITY 8U

/* Dispatch-owned FIFO. The first slot counts toward capacity while hardware
 * owns it, even after cancellation. Only retirement releases that slot. */
struct edu_request {
    int rcvid;
    int pid, tid, scoid, coid;
    void *ocb;
    unsigned input;
    size_t bytes;
};

struct edu_queue {
    struct edu_request slots[EDU_QUEUE_CAPACITY];
    size_t count;
    int active;
};

static inline int edu_enqueue(struct edu_queue *q, struct edu_request req)
{
    if (q->count == EDU_QUEUE_CAPACITY) return EAGAIN;
    q->slots[q->count++] = req;
    return 0;
}

static inline struct edu_request *edu_begin(struct edu_queue *q)
{
    if (q->active || !q->count) return NULL;
    q->active = 1;
    return &q->slots[0];
}

static inline void edu_remove(struct edu_queue *q, size_t i)
{
    --q->count;
    memmove(q->slots + i, q->slots + i + 1, (q->count - i) * sizeof(q->slots[0]));
    q->slots[q->count] = (struct edu_request){0};
}

/* A canceled active request keeps its hardware reservation, never its OCB
 * or reply right. A queued request hasn't touched hardware and can vanish. */
static inline struct edu_request edu_cancel(struct edu_queue *q, size_t i)
{
    if (i >= q->count) return (struct edu_request){0};
    struct edu_request req = q->slots[i];
    if (i == 0 && q->active)
        q->slots[0] = (struct edu_request){0};
    else
        edu_remove(q, i);
    return req;
}

static inline struct edu_request edu_retire(struct edu_queue *q)
{
    if (!q->count) return (struct edu_request){0};
    struct edu_request req = q->slots[0];
    edu_remove(q, 0);
    q->active = 0;
    return req;
}

#endif

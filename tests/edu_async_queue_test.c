#include "../native/edu_async_queue.h"
#include <assert.h>

int main(void)
{
    struct edu_queue q = {0};
    int ocb;
    assert(!edu_begin(&q));
    assert(!edu_retire(&q).rcvid && !q.count);
    assert(!edu_cancel(&q, 0).rcvid && !q.count);
    for (int i = 1; i <= 8; ++i)
        assert(!edu_enqueue(&q, (struct edu_request){.rcvid=i, .ocb=&ocb}));
    assert(edu_enqueue(&q, (struct edu_request){.rcvid=9}) == EAGAIN);
    assert(edu_begin(&q)->rcvid == 1 && !edu_begin(&q));
    assert(edu_cancel(&q, 0).rcvid == 1);
    assert(q.count == 8 && q.active);
    assert(!q.slots[0].rcvid && !q.slots[0].ocb);
    assert(edu_cancel(&q, 3).rcvid == 4);
    assert(!edu_enqueue(&q, (struct edu_request){.rcvid=9}));
    assert(edu_enqueue(&q, (struct edu_request){.rcvid=10}) == EAGAIN);
    assert(!edu_retire(&q).rcvid);
    for (int i = 2; i <= 9; ++i) {
        if (i == 4) continue;
        assert(edu_begin(&q)->rcvid == i);
        assert(edu_retire(&q).rcvid == i);
    }
    assert(!q.count && !q.active && !edu_begin(&q));
    return 0;
}

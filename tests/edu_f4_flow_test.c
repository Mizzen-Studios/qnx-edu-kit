#include <assert.h>
#include <stddef.h>
#include "../native/edu_f4_flow.h"

struct scenario {
    int wrong;
    enum f4_step fault;
    int response;
    int seen;
};

static int observe(void *opaque, enum f4_step step, int wrong)
{
    struct scenario *s = opaque;
    assert((int)step == s->seen++);
    assert(wrong == s->wrong);
    if (step == s->fault) return s->response;
    return step == F4_DENIED_MAP ? EPERM : 0;
}

static void check(int wrong, enum f4_step fault, int response, int visits, int exit_code)
{
    struct scenario s = {wrong, fault, response, 0};
    assert(f4_run(observe, &s, wrong) == exit_code);
    assert(s.seen == visits);
}

int main(void)
{
    check(0, F4_DENIED_MAP, EPERM, 7, 0);
    for (int step = F4_SEAL; step <= F4_OBSERVE; ++step)
        check(0, (enum f4_step)step, EIO, step + 1, 2);
    check(0, F4_DENIED_MAP, 0, 6, 2);
    check(1, F4_ATTACH, EPERM, 2, 0);
    check(1, F4_ATTACH, EINVAL, 2, 2);
    check(1, F4_ATTACH, 0, 2, 2);
    check(1, F4_SEAL, EPERM, 1, 2);
    return 0;
}

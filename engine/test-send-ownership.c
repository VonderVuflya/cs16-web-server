#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>

typedef enum { NS_CLIENT, NS_SERVER } netsrc_t;
typedef struct __attribute__((packed)) {
    int32_t net_id;
    int32_t sequence_number;
    uint16_t packet_id;
} SPLITPACKET;

#define NET_HEADER_SPLITPACKET (-2)
#define Q_min(a, b) ((a) < (b) ? (a) : (b))

static struct { int sequence_number; } net;
static void *allocations[3];
static size_t allocation_attempts, fail_at, callback_calls, expected_count;
static const char data[2048] = "Xash transport ownership test";

static void *track_alloc(size_t size)
{
    assert(allocation_attempts < 3);
    size_t index = allocation_attempts++;
    if (allocation_attempts == fail_at)
        return NULL;
    allocations[index] = malloc(size);
    assert(allocations[index]);
    return allocations[index];
}

static void track_free(void *ptr)
{
    if (!ptr)
        return;
    for (size_t i = 0; i < allocation_attempts; ++i) {
        if (allocations[i] == ptr) {
            allocations[i] = NULL;
            free(ptr);
            return;
        }
    }
    assert(!"released a non-owning pointer");
}

static int g_sendto(netsrc_t sock, char **fragments, size_t *sizes, int count,
    int sequence_number, const struct sockaddr_storage *to, size_t tolen)
{
    ++callback_calls;
    assert((size_t)count == expected_count);
    if (count == 1) {
        assert(fragments[0] == data);
        assert(sizes[0] == 32);
    } else {
        assert(fragments[0] == allocations[0]);
        assert(fragments[1] > fragments[0]);
        assert(memcmp(fragments[0] + sizeof(SPLITPACKET), data,
            sizes[0] - sizeof(SPLITPACKET)) == 0);
    }
    return 0;
}

#define malloc track_alloc
#define free track_free
#include "net-send-under-test.inc"
#undef malloc
#undef free

static void check_send(size_t length, size_t count, size_t fail_allocation)
{
    allocation_attempts = callback_calls = 0;
    expected_count = count;
    fail_at = fail_allocation;

    assert(NET_SendLong(NS_SERVER, 0, data, length, 0, NULL, 0, 1024)
        == (fail_at ? 0 : (int)length));
    assert(callback_calls == (fail_at ? 0 : 1));
    for (size_t i = 0; i < allocation_attempts; ++i)
        assert(allocations[i] == NULL);
}

int main(void)
{
    check_send(32, 1, 0);
    check_send(sizeof(data), 3, 0);
    for (size_t allocation = 1; allocation <= 2; ++allocation)
        check_send(32, 1, allocation);
    for (size_t allocation = 1; allocation <= 3; ++allocation)
        check_send(sizeof(data), 3, allocation);
    return 0;
}

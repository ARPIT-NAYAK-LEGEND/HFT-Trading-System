#include "ring_buffer.hpp"
#include "types.hpp"
#include <gtest/gtest.h>
#include <thread>
#include <vector>

using namespace hft;

TEST(RingBufferTest, BasicPushPop) {
    RingBuffer<int, 8> rb;
    EXPECT_TRUE(rb.empty());
    EXPECT_EQ(rb.size(), 0);

    int val;
    EXPECT_FALSE(rb.pop(val));

    EXPECT_TRUE(rb.push(42));
    EXPECT_FALSE(rb.empty());
    EXPECT_EQ(rb.size(), 1);

    EXPECT_TRUE(rb.pop(val));
    EXPECT_EQ(val, 42);
    EXPECT_TRUE(rb.empty());
}

TEST(RingBufferTest, FullDetection) {
    RingBuffer<int, 4> rb;  // capacity = 3 (one slot reserved)
    EXPECT_TRUE(rb.push(1));
    EXPECT_TRUE(rb.push(2));
    EXPECT_TRUE(rb.push(3));
    EXPECT_TRUE(rb.full());
    EXPECT_FALSE(rb.push(4));  // Should fail — full
}

TEST(RingBufferTest, WrapAround) {
    RingBuffer<int, 4> rb;
    int val;

    rb.push(1); rb.push(2); rb.push(3);
    rb.pop(val); EXPECT_EQ(val, 1);
    rb.pop(val); EXPECT_EQ(val, 2);

    rb.push(4); rb.push(5);
    rb.pop(val); EXPECT_EQ(val, 3);
    rb.pop(val); EXPECT_EQ(val, 4);
    rb.pop(val); EXPECT_EQ(val, 5);
    EXPECT_TRUE(rb.empty());
}

TEST(RingBufferTest, Peek) {
    RingBuffer<int, 8> rb;
    int val;
    EXPECT_FALSE(rb.peek(val));

    rb.push(99);
    EXPECT_TRUE(rb.peek(val));
    EXPECT_EQ(val, 99);
    EXPECT_EQ(rb.size(), 1);  // Not consumed
}

TEST(RingBufferTest, BatchOperations) {
    RingBuffer<int, 16> rb;
    int input[] = {10, 20, 30, 40, 50};
    EXPECT_EQ(rb.push_batch(input, 5), 5u);
    EXPECT_EQ(rb.size(), 5u);

    int output[5] = {};
    EXPECT_EQ(rb.pop_batch(output, 5), 5u);
    EXPECT_EQ(output[0], 10);
    EXPECT_EQ(output[4], 50);
}

TEST(RingBufferTest, MarketUpdateType) {
    RingBuffer<MarketUpdate, 16> rb;
    MarketUpdate mu;
    mu.symbol = Symbol("BTCUSDT");
    mu.bids[0] = {price_from_double(50000.0), 100000000};
    mu.bid_count = 1;
    mu.sequence = 1;

    EXPECT_TRUE(rb.push(mu));

    MarketUpdate out;
    EXPECT_TRUE(rb.pop(out));
    EXPECT_EQ(out.sequence, 1u);
    EXPECT_EQ(out.bids[0].price, price_from_double(50000.0));
}

TEST(RingBufferTest, ConcurrentProducerConsumer) {
    RingBuffer<int, 1024> rb;
    constexpr int N = 10000;

    std::thread producer([&] {
        for (int i = 0; i < N; ++i) {
            while (!rb.push(i)) { /* spin */ }
        }
    });

    std::vector<int> received;
    received.reserve(N);

    std::thread consumer([&] {
        int val;
        while (static_cast<int>(received.size()) < N) {
            if (rb.pop(val)) received.push_back(val);
        }
    });

    producer.join();
    consumer.join();

    EXPECT_EQ(static_cast<int>(received.size()), N);
    for (int i = 0; i < N; ++i) {
        EXPECT_EQ(received[i], i) << "Mismatch at index " << i;
    }
}

TEST(RingBufferTest, Capacity) {
    RingBuffer<int, 64> rb;
    EXPECT_EQ(rb.capacity(), 63u);
}

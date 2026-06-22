#include "shm_ipc.hpp"
#include "types.hpp"
#include <gtest/gtest.h>
#include <thread>
#include <chrono>

using namespace hft;

TEST(ShmRingBufferTest, CreateAndClose) {
    ShmRingBuffer<int, 64> shm;
    EXPECT_TRUE(shm.create("/hft_test_create"));
    EXPECT_TRUE(shm.is_open());
    shm.close();
    EXPECT_FALSE(shm.is_open());
}

TEST(ShmRingBufferTest, WriteRead) {
    ShmRingBuffer<int, 64> producer;
    ASSERT_TRUE(producer.create("/hft_test_wr"));

    EXPECT_TRUE(producer.write(42));
    EXPECT_TRUE(producer.write(99));

    int val;
    EXPECT_TRUE(producer.read(val));
    EXPECT_EQ(val, 42);
    EXPECT_TRUE(producer.read(val));
    EXPECT_EQ(val, 99);
    EXPECT_FALSE(producer.read(val));  // Empty

    producer.close();
}

TEST(ShmRingBufferTest, MarketUpdateShm) {
    ShmRingBuffer<MarketUpdate, 128> shm;
    ASSERT_TRUE(shm.create("/hft_test_mu"));

    MarketUpdate mu;
    mu.symbol = Symbol("BTCUSDT");
    mu.bids[0] = {price_from_double(50000.0), 100000000};
    mu.bid_count = 1;
    mu.sequence = 123;

    EXPECT_TRUE(shm.write(mu));

    MarketUpdate out;
    EXPECT_TRUE(shm.read(out));
    EXPECT_EQ(out.sequence, 123u);
    EXPECT_EQ(out.bids[0].price, price_from_double(50000.0));

    shm.close();
}

TEST(ShmRingBufferTest, CrossThread) {
    constexpr int N = 1000;
    ShmRingBuffer<int, 2048> shm;
    ASSERT_TRUE(shm.create("/hft_test_cross"));

    std::thread writer([&] {
        for (int i = 0; i < N; ++i) {
            while (!shm.write(i)) { /* spin */ }
        }
    });

    std::vector<int> received;
    received.reserve(N);

    std::thread reader([&] {
        int val;
        while (static_cast<int>(received.size()) < N) {
            if (shm.read(val)) received.push_back(val);
        }
    });

    writer.join();
    reader.join();

    EXPECT_EQ(static_cast<int>(received.size()), N);
    for (int i = 0; i < N; ++i) {
        EXPECT_EQ(received[i], i);
    }

    shm.close();
}

TEST(ShmRingBufferTest, MoveSemantics) {
    ShmRingBuffer<int, 64> shm1;
    ASSERT_TRUE(shm1.create("/hft_test_move"));
    shm1.write(42);

    ShmRingBuffer<int, 64> shm2 = std::move(shm1);
    EXPECT_TRUE(shm2.is_open());
    EXPECT_FALSE(shm1.is_open());

    int val;
    EXPECT_TRUE(shm2.read(val));
    EXPECT_EQ(val, 42);

    shm2.close();
}

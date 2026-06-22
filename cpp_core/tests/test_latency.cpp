#include "latency_timer.hpp"
#include <gtest/gtest.h>
#include <thread>
#include <chrono>

using namespace hft;

TEST(LatencyTimerTest, Calibration) {
    auto& cal = TscCalibrator::instance();
    double ratio = cal.ticks_to_ns();
    // Should be a reasonable value (0.1 to 10 ns/tick for modern CPUs)
    EXPECT_GT(ratio, 0.0);
    EXPECT_LT(ratio, 100.0);
}

TEST(LatencyTimerTest, BasicMeasurement) {
    LatencyTimer timer;
    timer.mark();

    // Do some work
    volatile int sum = 0;
    for (int i = 0; i < 1000; ++i) sum += i;
    (void)sum;

    int64_t ns = timer.measure_ns();
    EXPECT_GT(ns, 0);
    EXPECT_LT(ns, 10'000'000);  // < 10ms for trivial work
}

TEST(LatencyTimerTest, ThreadLocal) {
    // Each thread should have its own timer
    int64_t main_ns = 0;
    int64_t thread_ns = 0;

    tl_timer.mark();
    std::this_thread::sleep_for(std::chrono::microseconds(100));
    main_ns = tl_timer.measure_ns();

    std::thread t([&] {
        tl_timer.mark();
        std::this_thread::sleep_for(std::chrono::microseconds(200));
        thread_ns = tl_timer.measure_ns();
    });
    t.join();

    EXPECT_GT(main_ns, 0);
    EXPECT_GT(thread_ns, 0);
    // Thread should have measured longer sleep
    EXPECT_GT(thread_ns, main_ns / 2);
}

TEST(LatencyHistogramTest, BasicRecording) {
    LatencyHistogram hist;

    for (int i = 1; i <= 100; ++i) {
        hist.record(i);
    }

    auto stats = hist.compute();
    EXPECT_EQ(stats.count, 100u);
    EXPECT_EQ(stats.min, 1);
    EXPECT_EQ(stats.max, 100);
    EXPECT_GE(stats.p50, 45);
    EXPECT_LE(stats.p50, 55);
    EXPECT_GE(stats.p99, 95);
}

TEST(LatencyHistogramTest, Reset) {
    LatencyHistogram hist;
    hist.record(42);
    hist.reset();

    auto stats = hist.compute();
    EXPECT_EQ(stats.count, 0u);
}

TEST(ScopedLatencyTest, AutoRecord) {
    LatencyHistogram hist;

    {
        ScopedLatency sl(hist);
        volatile int x = 0;
        for (int i = 0; i < 100; ++i) x += i;
        (void)x;
    }

    auto stats = hist.compute();
    EXPECT_EQ(stats.count, 1u);
    EXPECT_GT(stats.p50, 0);
}

TEST(TimestampTest, NowNs) {
    int64_t t1 = now_ns();
    int64_t t2 = now_ns();
    EXPECT_GE(t2, t1);
}

TEST(TimestampTest, EpochNs) {
    int64_t t = epoch_ns();
    // Should be after 2020-01-01 (1577836800 seconds)
    EXPECT_GT(t, 1577836800LL * 1'000'000'000LL);
}

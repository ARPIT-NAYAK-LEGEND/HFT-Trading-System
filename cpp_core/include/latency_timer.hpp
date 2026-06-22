#pragma once

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <numeric>
#include <vector>

namespace hft {

// ─── rdtsc Intrinsics ────────────────────────────────────────────
#if defined(__x86_64__) || defined(_M_X64)
    #define HFT_HAS_RDTSC 1
    #include <x86intrin.h>

    inline uint64_t rdtsc() noexcept {
        unsigned int aux;
        return __rdtscp(&aux);
    }
#else
    #define HFT_HAS_RDTSC 0
    inline uint64_t rdtsc() noexcept {
        struct timespec ts;
        clock_gettime(CLOCK_MONOTONIC, &ts);
        return static_cast<uint64_t>(ts.tv_sec) * 1'000'000'000ULL +
               static_cast<uint64_t>(ts.tv_nsec);
    }
#endif

// ─── TSC Calibration ─────────────────────────────────────────────
// Calibrate TSC ticks to nanoseconds at startup
class TscCalibrator {
public:
    static TscCalibrator& instance() noexcept {
        static TscCalibrator cal;
        return cal;
    }

    [[nodiscard]] double ticks_to_ns() const noexcept {
        return ticks_to_ns_;
    }

    [[nodiscard]] int64_t ticks_to_nanos(uint64_t ticks) const noexcept {
        return static_cast<int64_t>(static_cast<double>(ticks) * ticks_to_ns_);
    }

private:
    double ticks_to_ns_ = 1.0;

    TscCalibrator() noexcept {
#if HFT_HAS_RDTSC
        // Calibrate by measuring a known sleep
        constexpr int CALIBRATION_MS = 50;
        constexpr int CALIBRATION_ROUNDS = 3;
        double total_ratio = 0.0;

        for (int i = 0; i < CALIBRATION_ROUNDS; ++i) {
            auto wall_start = std::chrono::high_resolution_clock::now();
            uint64_t tsc_start = rdtsc();

            // Busy-wait for calibration (more accurate than sleep)
            auto target = wall_start + std::chrono::milliseconds(CALIBRATION_MS);
            while (std::chrono::high_resolution_clock::now() < target) {
                // spin
            }

            uint64_t tsc_end = rdtsc();
            auto wall_end = std::chrono::high_resolution_clock::now();

            auto wall_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
                wall_end - wall_start).count();
            uint64_t tsc_delta = tsc_end - tsc_start;

            if (tsc_delta > 0) {
                total_ratio += static_cast<double>(wall_ns) / static_cast<double>(tsc_delta);
            }
        }

        ticks_to_ns_ = total_ratio / CALIBRATION_ROUNDS;
#else
        ticks_to_ns_ = 1.0;  // clock_gettime already returns ns
#endif
    }
};

// ─── Histogram (lock-free, fixed-size) ───────────────────────────
class LatencyHistogram {
public:
    static constexpr size_t MAX_SAMPLES = 65536;  // Power of 2

    void record(int64_t ns) noexcept {
        size_t idx = count_.fetch_add(1, std::memory_order_relaxed) % MAX_SAMPLES;
        samples_[idx].store(ns, std::memory_order_relaxed);
    }

    struct Stats {
        int64_t p50  = 0;
        int64_t p90  = 0;
        int64_t p99  = 0;
        int64_t p999 = 0;
        int64_t max  = 0;
        int64_t min  = 0;
        int64_t mean = 0;
        size_t  count = 0;
    };

    [[nodiscard]] Stats compute() const {
        size_t n = std::min(count_.load(std::memory_order_relaxed), MAX_SAMPLES);
        if (n == 0) return {};

        std::vector<int64_t> sorted(n);
        for (size_t i = 0; i < n; ++i) {
            sorted[i] = samples_[i].load(std::memory_order_relaxed);
        }
        std::sort(sorted.begin(), sorted.end());

        Stats s;
        s.count = count_.load(std::memory_order_relaxed);
        s.min   = sorted[0];
        s.max   = sorted[n - 1];
        s.p50   = sorted[n * 50 / 100];
        s.p90   = sorted[n * 90 / 100];
        s.p99   = sorted[n * 99 / 100];
        s.p999  = sorted[std::min(n * 999 / 1000, n - 1)];
        s.mean  = std::accumulate(sorted.begin(), sorted.end(), int64_t{0}) /
                  static_cast<int64_t>(n);
        return s;
    }

    void reset() noexcept {
        count_.store(0, std::memory_order_relaxed);
    }

private:
    std::array<std::atomic<int64_t>, MAX_SAMPLES> samples_ = {};
    std::atomic<size_t> count_{0};
};

// ─── Scoped Timer ────────────────────────────────────────────────
// Thread-local latency measurement — mark() / measure_ns()
class LatencyTimer {
public:
    void mark() noexcept {
        start_ = rdtsc();
    }

    [[nodiscard]] int64_t measure_ns() const noexcept {
        uint64_t end = rdtsc();
        uint64_t delta = end - start_;
        return TscCalibrator::instance().ticks_to_nanos(delta);
    }

    // Mark + record into histogram
    void mark_and_record(LatencyHistogram& hist) noexcept {
        int64_t ns = measure_ns();
        hist.record(ns);
        start_ = rdtsc();  // Reset for next measurement
    }

    [[nodiscard]] int64_t measure_and_record(LatencyHistogram& hist) noexcept {
        int64_t ns = measure_ns();
        hist.record(ns);
        return ns;
    }

private:
    uint64_t start_ = 0;
};

// Thread-local timer for zero-contention timing
inline thread_local LatencyTimer tl_timer;

// ─── Scoped Measurement RAII ─────────────────────────────────────
class ScopedLatency {
public:
    explicit ScopedLatency(LatencyHistogram& hist) noexcept
        : hist_(hist), start_(rdtsc()) {}

    ~ScopedLatency() noexcept {
        uint64_t end = rdtsc();
        int64_t ns = TscCalibrator::instance().ticks_to_nanos(end - start_);
        hist_.record(ns);
    }

    // Non-copyable, non-movable
    ScopedLatency(const ScopedLatency&) = delete;
    ScopedLatency& operator=(const ScopedLatency&) = delete;

private:
    LatencyHistogram& hist_;
    uint64_t start_;
};

// ─── Current Timestamp ───────────────────────────────────────────
[[nodiscard]] inline int64_t now_ns() noexcept {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<int64_t>(ts.tv_sec) * 1'000'000'000LL +
           static_cast<int64_t>(ts.tv_nsec);
}

[[nodiscard]] inline int64_t epoch_ns() noexcept {
    struct timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    return static_cast<int64_t>(ts.tv_sec) * 1'000'000'000LL +
           static_cast<int64_t>(ts.tv_nsec);
}

}  // namespace hft

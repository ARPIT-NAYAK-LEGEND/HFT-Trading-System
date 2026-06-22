#pragma once

#include "latency_timer.hpp"
#include "orderbook.hpp"
#include "types.hpp"

#include <array>
#include <atomic>
#include <cstdint>
#include <cmath>

namespace hft {

/// Signal direction enumeration
enum class SignalDirection : int8_t {
    SELL   = -1,
    FLAT   =  0,
    BUY    =  1,
};

/// Signal output — POD struct for lock-free transport
struct alignas(64) Signal {
    SignalDirection direction = SignalDirection::FLAT;
    float           strength  = 0.0f;   ///< [0, 1] confidence
    float           ofi       = 0.0f;   ///< Order Flow Imbalance
    float           imbalance = 0.0f;   ///< BBO qty imbalance [-1, 1]
    float           microprice_dev = 0.0f; ///< Microprice deviation from mid (bps)
    Timestamp       timestamp = 0;
};

/// ─── Signal Generator ────────────────────────────────────────────────────
///
/// Computes sub-5µs trading signals from order book state:
///   1. Order Flow Imbalance (OFI) — delta bid/ask accumulation
///   2. BBO Queue Imbalance — instantaneous liquidity asymmetry
///   3. Microprice Deviation — volume-weighted mid vs geometric mid
///
/// All paths are branchless where possible. No heap allocation in hot path.
class SignalGenerator {
public:
    struct Config {
        float ofi_entry_threshold  = 0.6f;  ///< OFI |value| to trigger signal
        float imb_entry_threshold  = 0.7f;  ///< Imbalance |value| to trigger
        float micro_dev_bps        = 2.0f;  ///< Microprice deviation in bps
        size_t ofi_window          = 50;    ///< Rolling OFI window (ticks)
        float signal_decay         = 0.95f; ///< EMA decay for OFI accumulation
    };

    explicit SignalGenerator(Config cfg = {}) noexcept;

    // ─── Update ──────────────────────────────────────────────────
    /// Feed a new BBO snapshot. Updates internal state and returns current signal.
    [[nodiscard]] Signal update(const BBO& bbo) noexcept;

    /// Feed a full book update (uses top N levels for deeper OFI).
    [[nodiscard]] Signal update_book(const OrderBook& book) noexcept;

    // ─── Queries ─────────────────────────────────────────────────
    [[nodiscard]] Signal current_signal() const noexcept { return last_signal_; }
    [[nodiscard]] float  ofi_ema() const noexcept        { return ofi_ema_; }
    [[nodiscard]] float  imbalance() const noexcept      { return last_imbalance_; }

    // ─── Latency tracking ────────────────────────────────────────
    [[nodiscard]] LatencyHistogram& signal_latency() noexcept { return latency_hist_; }

    // ─── Reset ───────────────────────────────────────────────────
    void reset() noexcept;

private:
    /// Branchless BBO imbalance: (bid_qty - ask_qty) / (bid_qty + ask_qty)
    [[nodiscard]] static float compute_imbalance(const BBO& bbo) noexcept;

    /// Microprice deviation from mid in basis points
    [[nodiscard]] static float compute_micro_dev_bps(const BBO& bbo) noexcept;

    /// OFI delta: change in bid_qty (if price unchanged) minus change in ask_qty
    [[nodiscard]] float compute_ofi_delta(const BBO& bbo) noexcept;

    /// Combine sub-signals into final direction + strength
    [[nodiscard]] Signal combine_signals(
        float ofi_ema, float imbalance, float micro_dev) const noexcept;

    Config        cfg_;
    Signal        last_signal_;
    BBO           prev_bbo_;
    float         ofi_ema_       = 0.0f;
    float         last_imbalance_ = 0.0f;
    bool          initialized_   = false;
    LatencyHistogram latency_hist_;
};

}  // namespace hft

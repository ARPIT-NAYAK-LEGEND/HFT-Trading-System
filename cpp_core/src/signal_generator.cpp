#include "signal_generator.hpp"
#include <cmath>
#include <algorithm>

namespace hft {

SignalGenerator::SignalGenerator(Config cfg) noexcept
    : cfg_(cfg) {}

void SignalGenerator::reset() noexcept {
    last_signal_   = {};
    prev_bbo_      = {};
    ofi_ema_       = 0.0f;
    last_imbalance_ = 0.0f;
    initialized_   = false;
    latency_hist_.reset();
}

// ─── Hot-path update from BBO snapshot ───────────────────────────────────────
Signal SignalGenerator::update(const BBO& bbo) noexcept {
    ScopedLatency sl(latency_hist_);

    if (bbo.bid_price == 0 || bbo.ask_price == 0) {
        return last_signal_;
    }

    // Compute sub-signals
    const float imbalance  = compute_imbalance(bbo);
    const float micro_dev  = compute_micro_dev_bps(bbo);
    const float ofi_delta  = initialized_ ? compute_ofi_delta(bbo) : 0.0f;

    // Update OFI EMA (branchless: multiply by initialized flag)
    const float decay = cfg_.signal_decay;
    ofi_ema_ = ofi_ema_ * decay + ofi_delta * (1.0f - decay);
    last_imbalance_ = imbalance;

    prev_bbo_     = bbo;
    initialized_  = true;

    last_signal_ = combine_signals(ofi_ema_, imbalance, micro_dev);
    last_signal_.timestamp = bbo.timestamp;
    return last_signal_;
}

Signal SignalGenerator::update_book(const OrderBook& book) noexcept {
    return update(book.get_bbo());
}

// ─── Sub-signal computation (branchless) ─────────────────────────────────────

float SignalGenerator::compute_imbalance(const BBO& bbo) noexcept {
    const float bq = static_cast<float>(bbo.bid_qty);
    const float aq = static_cast<float>(bbo.ask_qty);
    const float total = bq + aq;
    // Avoid division by zero using conditional select (branchless via ternary)
    return (total > 0.0f) ? (bq - aq) / total : 0.0f;
}

float SignalGenerator::compute_micro_dev_bps(const BBO& bbo) noexcept {
    if (bbo.bid_qty == 0 && bbo.ask_qty == 0) return 0.0f;

    const float bid_p = static_cast<float>(bbo.bid_price);
    const float ask_p = static_cast<float>(bbo.ask_price);
    const float bid_q = static_cast<float>(bbo.bid_qty);
    const float ask_q = static_cast<float>(bbo.ask_qty);
    const float total_q = bid_q + ask_q;

    if (total_q <= 0.0f) return 0.0f;

    // Microprice = (bid_q * ask_p + ask_q * bid_p) / total_q
    const float microprice = (bid_q * ask_p + ask_q * bid_p) / total_q;
    const float mid        = (bid_p + ask_p) * 0.5f;

    if (mid <= 0.0f) return 0.0f;

    // Deviation in basis points
    return (microprice - mid) / mid * 10000.0f;
}

float SignalGenerator::compute_ofi_delta(const BBO& bbo) noexcept {
    // OFI = Δ bid_qty (when bid unchanged/up) - Δ ask_qty (when ask unchanged/down)
    // Simplified BBO-level OFI
    const float bid_delta = static_cast<float>(bbo.bid_qty - prev_bbo_.bid_qty);
    const float ask_delta = static_cast<float>(bbo.ask_qty - prev_bbo_.ask_qty);

    // Indicator functions (approximated branchlessly with clamped sign)
    // bid contribution: positive when bid price >= prev (pressure buying)
    const float bid_sign = (bbo.bid_price >= prev_bbo_.bid_price) ? 1.0f : -1.0f;
    // ask contribution: positive when ask price <= prev (pressure selling)
    const float ask_sign = (bbo.ask_price <= prev_bbo_.ask_price) ? 1.0f : -1.0f;

    float ofi = bid_sign * bid_delta - ask_sign * ask_delta;

    // Normalise by max of bid/ask qty to get [-1, 1]
    const float max_qty = static_cast<float>(
        std::max({bbo.bid_qty, bbo.ask_qty, prev_bbo_.bid_qty, prev_bbo_.ask_qty,
                  static_cast<Quantity>(1)})
    );
    return std::clamp(ofi / max_qty, -1.0f, 1.0f);
}

Signal SignalGenerator::combine_signals(
    float ofi_ema, float imbalance, float micro_dev) const noexcept
{
    Signal s;
    s.ofi       = ofi_ema;
    s.imbalance = imbalance;
    s.microprice_dev = micro_dev;

    // Weighted combination: OFI 50%, imbalance 30%, microprice 20%
    const float composite = ofi_ema * 0.50f + imbalance * 0.30f
                          + std::clamp(micro_dev / cfg_.micro_dev_bps, -1.0f, 1.0f) * 0.20f;

    // Threshold gate
    const float threshold = std::min(cfg_.ofi_entry_threshold,
                                     cfg_.imb_entry_threshold) * 0.8f;

    s.strength = std::abs(composite);

    if (composite > threshold) {
        s.direction = SignalDirection::BUY;
    } else if (composite < -threshold) {
        s.direction = SignalDirection::SELL;
    } else {
        s.direction = SignalDirection::FLAT;
        s.strength  = 0.0f;
    }

    return s;
}

}  // namespace hft

#pragma once

#include "latency_timer.hpp"
#include "types.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <vector>

namespace hft {

/// L2 Order Book with incremental updates, sequence gap detection,
/// binary-search insertion, and O(1) BBO access.
class OrderBook {
public:
    static constexpr size_t DEFAULT_DEPTH = 25;

    explicit OrderBook(size_t max_depth = DEFAULT_DEPTH) noexcept;

    // ─── Updates ─────────────────────────────────────────────────
    /// Apply a full depth snapshot
    void apply_snapshot(const MarketUpdate& update) noexcept;

    /// Apply an incremental L2 update. Returns false if sequence gap detected.
    [[nodiscard]] bool apply_update(const MarketUpdate& update) noexcept;

    /// Update a single bid level (qty=0 → remove)
    void update_bid(Price price, Quantity qty) noexcept;

    /// Update a single ask level (qty=0 → remove)
    void update_ask(Price price, Quantity qty) noexcept;

    /// Clear the entire book
    void clear() noexcept;

    // ─── Queries ─────────────────────────────────────────────────
    /// O(1) best bid/offer
    [[nodiscard]] const BBO& get_bbo() const noexcept { return bbo_; }

    /// Mid price (average of best bid/ask)
    [[nodiscard]] Price get_mid_price() const noexcept { return bbo_.mid_price(); }

    /// Spread in raw price units
    [[nodiscard]] Price get_spread() const noexcept { return bbo_.spread(); }

    /// Spread in basis points
    [[nodiscard]] double get_spread_bps() const noexcept { return bbo_.spread_bps(); }

    /// Get top N bid levels
    [[nodiscard]] const std::vector<PriceLevel>& get_bids() const noexcept { return bids_; }

    /// Get top N ask levels
    [[nodiscard]] const std::vector<PriceLevel>& get_asks() const noexcept { return asks_; }

    /// Get depth levels for ML features
    [[nodiscard]] std::vector<PriceLevel> get_depth(Side side, size_t n_levels) const noexcept;

    /// Weighted mid price (microprice)
    [[nodiscard]] double get_microprice() const noexcept;

    /// Volume-weighted average price for a given quantity
    [[nodiscard]] Price get_vwap(Side side, Quantity qty) const noexcept;

    // ─── State ───────────────────────────────────────────────────
    [[nodiscard]] uint64_t get_sequence() const noexcept { return last_sequence_; }
    [[nodiscard]] Timestamp get_timestamp() const noexcept { return last_timestamp_; }
    [[nodiscard]] bool has_gap() const noexcept { return gap_detected_; }
    [[nodiscard]] size_t bid_depth() const noexcept { return bids_.size(); }
    [[nodiscard]] size_t ask_depth() const noexcept { return asks_.size(); }

    // ─── Latency ─────────────────────────────────────────────────
    [[nodiscard]] LatencyHistogram& update_latency() noexcept { return update_hist_; }

private:
    void refresh_bbo() noexcept;

    /// Binary search insert into sorted vector (bids: descending, asks: ascending)
    static void insert_bid(std::vector<PriceLevel>& levels, Price price,
                           Quantity qty, size_t max_depth) noexcept;
    static void insert_ask(std::vector<PriceLevel>& levels, Price price,
                           Quantity qty, size_t max_depth) noexcept;

    std::vector<PriceLevel> bids_;
    std::vector<PriceLevel> asks_;
    BBO bbo_;
    size_t max_depth_;
    uint64_t last_sequence_ = 0;
    Timestamp last_timestamp_ = 0;
    bool gap_detected_ = false;
    bool has_snapshot_ = false;

    LatencyHistogram update_hist_;
};

}  // namespace hft

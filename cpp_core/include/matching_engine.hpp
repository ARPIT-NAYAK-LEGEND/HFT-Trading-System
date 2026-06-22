#pragma once

#include "latency_timer.hpp"
#include "orderbook.hpp"
#include "types.hpp"

#include <cstdint>
#include <deque>
#include <functional>
#include <unordered_map>
#include <vector>

namespace hft {

/// FIFO matching engine for paper trading / backtesting.
/// Supports limit orders, cancellation, self-trade prevention,
/// and maker/taker fee calculation.
class MatchingEngine {
public:
    // Fee rates in basis points (1 bp = 0.01%)
    struct FeeSchedule {
        double maker_rate_bps = 1.0;   // 0.01% maker
        double taker_rate_bps = 5.0;   // 0.05% taker
    };

    using FillCallback = std::function<void(const Fill&)>;

    MatchingEngine() noexcept;
    explicit MatchingEngine(FeeSchedule fees) noexcept;

    // ─── Order Management ────────────────────────────────────────
    /// Submit a new order. Returns fills (if any) immediately for market orders.
    std::vector<Fill> submit_order(Order& order) noexcept;

    /// Cancel an existing order. Returns true if found and cancelled.
    bool cancel_order(OrderId id) noexcept;

    /// Modify an existing order (cancel + replace). Returns fills if new order matches.
    std::vector<Fill> modify_order(OrderId id, Price new_price,
                                   Quantity new_qty) noexcept;

    // ─── Callbacks ───────────────────────────────────────────────
    void set_fill_callback(FillCallback cb) { fill_callback_ = std::move(cb); }

    // ─── Queries ─────────────────────────────────────────────────
    [[nodiscard]] const Order* get_order(OrderId id) const noexcept;
    [[nodiscard]] size_t open_order_count() const noexcept {
        size_t count = 0;
        for (const auto& kv : orders_) {
            if (kv.second.is_active()) ++count;
        }
        return count;
    }
    [[nodiscard]] const OrderBook& book() const noexcept { return book_; }
    [[nodiscard]] OrderBook& book() noexcept { return book_; }

    // ─── Latency ─────────────────────────────────────────────────
    [[nodiscard]] LatencyHistogram& match_latency() noexcept { return match_hist_; }

    // ─── State ───────────────────────────────────────────────────
    void set_fee_schedule(FeeSchedule fees) noexcept { fees_ = fees; }
    [[nodiscard]] OrderId next_order_id() noexcept { return ++next_id_; }

private:
    struct BookOrder {
        OrderId id;
        Quantity remaining_qty;
        Price price;
        Side side;
        Timestamp timestamp;
    };

    std::vector<Fill> match_order(Order& order) noexcept;
    int64_t calculate_fee(Price price, Quantity qty, bool is_maker) const noexcept;
    bool is_self_trade(const Order& incoming, const BookOrder& resting) const noexcept;

    OrderBook book_;
    FeeSchedule fees_;
    FillCallback fill_callback_;
    OrderId next_id_ = 0;

    // Resting orders by side
    std::deque<BookOrder> bid_orders_;
    std::deque<BookOrder> ask_orders_;

    // Order lookup
    std::unordered_map<OrderId, Order> orders_;

    LatencyHistogram match_hist_;
};

}  // namespace hft

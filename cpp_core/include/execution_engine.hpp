#pragma once

#include "latency_timer.hpp"
#include "matching_engine.hpp"
#include "types.hpp"

#include <cstdint>
#include <functional>
#include <unordered_map>
#include <vector>

namespace hft {

/// Execution engine: order lifecycle management with latency tracking.
/// Manages NEW → SENT → PARTIAL → FILLED → CANCELLED transitions.
class ExecutionEngine {
public:
    using FillCallback = std::function<void(const Fill&)>;
    using OrderCallback = std::function<void(const Order&)>;

    ExecutionEngine() noexcept;
    explicit ExecutionEngine(MatchingEngine& matcher) noexcept;

    /// Place a new order. Returns order ID.
    OrderId place_order(Order order) noexcept;

    /// Cancel an order by ID. Returns true if cancelled.
    bool cancel_order(OrderId id) noexcept;

    /// Modify an order (cancel + replace). Returns new order ID.
    OrderId modify_order(OrderId id, Price new_price, Quantity new_qty) noexcept;

    /// Process pending fills (call periodically)
    void process_fills() noexcept;

    // ─── Callbacks ───────────────────────────────────────────────
    void set_fill_callback(FillCallback cb) { fill_cb_ = std::move(cb); }
    void set_order_callback(OrderCallback cb) { order_cb_ = std::move(cb); }

    // ─── Queries ─────────────────────────────────────────────────
    [[nodiscard]] const Order* get_order(OrderId id) const noexcept;
    [[nodiscard]] size_t open_orders() const noexcept;
    [[nodiscard]] std::vector<Order> get_active_orders() const noexcept;

    // ─── Statistics ──────────────────────────────────────────────
    [[nodiscard]] uint64_t total_orders() const noexcept { return total_orders_; }
    [[nodiscard]] uint64_t total_fills() const noexcept { return total_fills_; }
    [[nodiscard]] uint64_t total_cancels() const noexcept { return total_cancels_; }

    // ─── Latency ─────────────────────────────────────────────────
    [[nodiscard]] LatencyHistogram& order_latency() noexcept { return order_hist_; }
    [[nodiscard]] LatencyHistogram& tick_to_order_latency() noexcept { return t2o_hist_; }

private:
    MatchingEngine* matcher_ = nullptr;
    std::unordered_map<OrderId, Order> orders_;
    FillCallback fill_cb_;
    OrderCallback order_cb_;

    uint64_t total_orders_ = 0;
    uint64_t total_fills_ = 0;
    uint64_t total_cancels_ = 0;

    LatencyHistogram order_hist_;
    LatencyHistogram t2o_hist_;
};

}  // namespace hft

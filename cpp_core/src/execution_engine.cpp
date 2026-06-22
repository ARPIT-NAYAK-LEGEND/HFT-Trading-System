#include "execution_engine.hpp"

namespace hft {

ExecutionEngine::ExecutionEngine() noexcept = default;

ExecutionEngine::ExecutionEngine(MatchingEngine& matcher) noexcept
    : matcher_(&matcher) {
    matcher_->set_fill_callback([this](const Fill& fill) {
        ++total_fills_;
        auto it = orders_.find(fill.order_id);
        if (it != orders_.end()) {
            it->second.filled_qty += fill.qty;
            if (it->second.remaining_qty() == 0)
                it->second.status = OrderStatus::FILLED;
            else
                it->second.status = OrderStatus::PARTIAL;
        }
        if (fill_cb_) fill_cb_(fill);
    });
}

OrderId ExecutionEngine::place_order(Order order) noexcept {
    ScopedLatency sl(order_hist_);

    ++total_orders_;
    if (matcher_) {
        matcher_->submit_order(order);
    } else {
        order.status = OrderStatus::SENT;
    }

    orders_[order.id] = order;
    if (order_cb_) order_cb_(order);
    return order.id;
}

bool ExecutionEngine::cancel_order(OrderId id) noexcept {
    auto it = orders_.find(id);
    if (it == orders_.end() || !it->second.is_active()) return false;

    bool result = false;
    if (matcher_) {
        result = matcher_->cancel_order(id);
    } else {
        result = true;
    }

    if (result) {
        it->second.status = OrderStatus::CANCELLED;
        ++total_cancels_;
        if (order_cb_) order_cb_(it->second);
    }
    return result;
}

OrderId ExecutionEngine::modify_order(OrderId id, Price new_price, Quantity new_qty) noexcept {
    ScopedLatency sl(order_hist_);

    auto it = orders_.find(id);
    if (it == orders_.end() || !it->second.is_active()) return 0;

    Order old_order = it->second;

    if (matcher_) {
        auto fills = matcher_->modify_order(id, new_price, new_qty);
        // The matcher creates a new order internally
        if (!fills.empty()) {
            // Find the new order ID from fills
            return fills[0].order_id;
        }
    }

    // Fallback: cancel + new
    cancel_order(id);

    Order new_order;
    new_order.symbol = old_order.symbol;
    new_order.side = old_order.side;
    new_order.type = old_order.type;
    new_order.price = new_price;
    new_order.qty = new_qty;
    new_order.timestamp = epoch_ns();

    return place_order(new_order);
}

void ExecutionEngine::process_fills() noexcept {
    // In simulation mode, fills are processed synchronously
    // In live mode, this would poll exchange API
}

const Order* ExecutionEngine::get_order(OrderId id) const noexcept {
    auto it = orders_.find(id);
    return it != orders_.end() ? &it->second : nullptr;
}

size_t ExecutionEngine::open_orders() const noexcept {
    size_t count = 0;
    for (const auto& [_, order] : orders_) {
        if (order.is_active()) ++count;
    }
    return count;
}

std::vector<Order> ExecutionEngine::get_active_orders() const noexcept {
    std::vector<Order> active;
    for (const auto& [_, order] : orders_) {
        if (order.is_active()) active.push_back(order);
    }
    return active;
}

}  // namespace hft

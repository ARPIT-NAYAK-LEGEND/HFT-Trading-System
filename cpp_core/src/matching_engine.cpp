#include "matching_engine.hpp"
#include <algorithm>
#include <cmath>

namespace hft {

MatchingEngine::MatchingEngine() noexcept = default;

MatchingEngine::MatchingEngine(FeeSchedule fees) noexcept
    : fees_(fees) {}

std::vector<Fill> MatchingEngine::submit_order(Order& order) noexcept {
    ScopedLatency sl(match_hist_);

    if (order.id == 0) order.id = next_order_id();
    order.status = OrderStatus::NEW;
    orders_[order.id] = order;

    auto fills = match_order(order);

    if (order.remaining_qty() > 0 && order.type == OrderType::LIMIT) {
        BookOrder bo{order.id, order.remaining_qty(), order.price, order.side, order.timestamp};
        if (order.side == Side::BID) {
            auto it = std::upper_bound(bid_orders_.begin(), bid_orders_.end(), bo,
                [](const BookOrder& a, const BookOrder& b) { return a.price > b.price; });
            bid_orders_.insert(it, bo);
            book_.update_bid(order.price, order.remaining_qty());
        } else {
            auto it = std::upper_bound(ask_orders_.begin(), ask_orders_.end(), bo,
                [](const BookOrder& a, const BookOrder& b) { return a.price < b.price; });
            ask_orders_.insert(it, bo);
            book_.update_ask(order.price, order.remaining_qty());
        }
        orders_[order.id].status = order.filled_qty > 0 ? OrderStatus::PARTIAL : OrderStatus::SENT;
    } else if (order.remaining_qty() == 0) {
        orders_[order.id].status = OrderStatus::FILLED;
    } else if (order.type == OrderType::LIMIT_IOC || order.type == OrderType::LIMIT_FOK) {
        orders_[order.id].status = order.filled_qty > 0 ? OrderStatus::FILLED : OrderStatus::CANCELLED;
    }

    return fills;
}

bool MatchingEngine::cancel_order(OrderId id) noexcept {
    auto it = orders_.find(id);
    if (it == orders_.end() || !it->second.is_active()) return false;
    auto& order = it->second;

    auto remove_from = [&](std::deque<BookOrder>& queue) {
        auto rit = std::find_if(queue.begin(), queue.end(),
            [id](const BookOrder& bo) { return bo.id == id; });
        if (rit != queue.end()) {
            Price p = rit->price;
            queue.erase(rit);
            Quantity total = 0;
            for (const auto& bo : queue) { if (bo.price == p) total += bo.remaining_qty; }
            if (order.side == Side::BID) book_.update_bid(p, total);
            else book_.update_ask(p, total);
        }
    };

    if (order.side == Side::BID) remove_from(bid_orders_);
    else remove_from(ask_orders_);

    order.status = OrderStatus::CANCELLED;
    return true;
}

std::vector<Fill> MatchingEngine::modify_order(OrderId id, Price new_price, Quantity new_qty) noexcept {
    auto it = orders_.find(id);
    if (it == orders_.end() || !it->second.is_active()) return {};
    Order old = it->second;
    cancel_order(id);

    Order nw;
    nw.id = next_order_id();
    nw.symbol = old.symbol;
    nw.side = old.side;
    nw.type = old.type;
    nw.price = new_price;
    nw.qty = new_qty;
    nw.timestamp = epoch_ns();
    return submit_order(nw);
}

const Order* MatchingEngine::get_order(OrderId id) const noexcept {
    auto it = orders_.find(id);
    return it != orders_.end() ? &it->second : nullptr;
}

std::vector<Fill> MatchingEngine::match_order(Order& order) noexcept {
    std::vector<Fill> fills;
    auto& contra = (order.side == Side::BID) ? ask_orders_ : bid_orders_;

    auto it = contra.begin();
    while (it != contra.end() && order.remaining_qty() > 0) {
        bool match = (order.type == OrderType::MARKET) ||
            (order.side == Side::BID ? order.price >= it->price : order.price <= it->price);
        if (!match) break;

        if (is_self_trade(order, *it)) { it = contra.erase(it); continue; }

        Quantity fill_qty = std::min(order.remaining_qty(), it->remaining_qty);
        Price fill_price = it->price;

        Fill tf{order.id, fill_price, fill_qty, calculate_fee(fill_price, fill_qty, false),
                order.side, false, epoch_ns()};
        fills.push_back(tf);
        if (fill_callback_) fill_callback_(tf);

        Fill mf{it->id, fill_price, fill_qty, calculate_fee(fill_price, fill_qty, true),
                order.side == Side::BID ? Side::ASK : Side::BID, true, tf.timestamp};
        if (fill_callback_) fill_callback_(mf);

        order.filled_qty += fill_qty;
        it->remaining_qty -= fill_qty;

        auto oit = orders_.find(it->id);
        if (oit != orders_.end()) {
            oit->second.filled_qty += fill_qty;
            oit->second.status = it->remaining_qty == 0 ? OrderStatus::FILLED : OrderStatus::PARTIAL;
        }

        Side rs = (order.side == Side::BID) ? Side::ASK : Side::BID;
        if (it->remaining_qty == 0) {
            Quantity rem = 0;
            for (const auto& bo : contra) { if (bo.price == fill_price && bo.id != it->id) rem += bo.remaining_qty; }
            if (rs == Side::BID) book_.update_bid(fill_price, rem);
            else book_.update_ask(fill_price, rem);
            it = contra.erase(it);
        } else {
            Quantity tot = 0;
            for (const auto& bo : contra) { if (bo.price == fill_price) tot += bo.remaining_qty; }
            if (rs == Side::BID) book_.update_bid(fill_price, tot);
            else book_.update_ask(fill_price, tot);
            ++it;
        }
    }

    if (order.type == OrderType::LIMIT_FOK && order.remaining_qty() > 0) {
        fills.clear();
        order.filled_qty = 0;
    }

    if (order.remaining_qty() == 0) order.status = OrderStatus::FILLED;
    else if (order.filled_qty > 0) order.status = OrderStatus::PARTIAL;
    return fills;
}

int64_t MatchingEngine::calculate_fee(Price price, Quantity qty, bool is_maker) const noexcept {
    double rate = is_maker ? fees_.maker_rate_bps : fees_.taker_rate_bps;
    return static_cast<int64_t>(static_cast<double>(price) * static_cast<double>(qty) * rate / 10000.0);
}

bool MatchingEngine::is_self_trade([[maybe_unused]] const Order& incoming,
                                    [[maybe_unused]] const BookOrder& resting) const noexcept {
    return false;
}

}  // namespace hft

#include "orderbook.hpp"
#include <algorithm>
#include <cmath>

namespace hft {

OrderBook::OrderBook(size_t max_depth) noexcept
    : max_depth_(max_depth) {
    bids_.reserve(max_depth);
    asks_.reserve(max_depth);
}

void OrderBook::apply_snapshot(const MarketUpdate& update) noexcept {
    ScopedLatency sl(update_hist_);

    bids_.clear();
    asks_.clear();

    for (uint32_t i = 0; i < update.bid_count && i < MarketUpdate::MAX_DEPTH; ++i) {
        if (update.bids[i].qty > 0) {
            bids_.push_back(update.bids[i]);
        }
    }
    for (uint32_t i = 0; i < update.ask_count && i < MarketUpdate::MAX_DEPTH; ++i) {
        if (update.asks[i].qty > 0) {
            asks_.push_back(update.asks[i]);
        }
    }

    // Ensure correct sort order: bids descending, asks ascending
    std::sort(bids_.begin(), bids_.end(),
              [](const PriceLevel& a, const PriceLevel& b) { return a.price > b.price; });
    std::sort(asks_.begin(), asks_.end(),
              [](const PriceLevel& a, const PriceLevel& b) { return a.price < b.price; });

    // Trim to max depth
    if (bids_.size() > max_depth_) bids_.resize(max_depth_);
    if (asks_.size() > max_depth_) asks_.resize(max_depth_);

    last_sequence_ = update.sequence;
    last_timestamp_ = update.timestamp;
    has_snapshot_ = true;
    gap_detected_ = false;

    refresh_bbo();
}

bool OrderBook::apply_update(const MarketUpdate& update) noexcept {
    ScopedLatency sl(update_hist_);

    // Sequence gap detection
    if (has_snapshot_ && update.sequence > 0 && last_sequence_ > 0) {
        if (update.sequence != last_sequence_ + 1 && update.sequence > last_sequence_) {
            gap_detected_ = true;
            // Still apply the update, but flag the gap
        }
    }

    // Apply bid updates
    for (uint32_t i = 0; i < update.bid_count && i < MarketUpdate::MAX_DEPTH; ++i) {
        const auto& level = update.bids[i];
        if (level.qty == 0) {
            // Remove level
            auto it = std::find_if(bids_.begin(), bids_.end(),
                [&](const PriceLevel& pl) { return pl.price == level.price; });
            if (it != bids_.end()) bids_.erase(it);
        } else {
            insert_bid(bids_, level.price, level.qty, max_depth_);
        }
    }

    // Apply ask updates
    for (uint32_t i = 0; i < update.ask_count && i < MarketUpdate::MAX_DEPTH; ++i) {
        const auto& level = update.asks[i];
        if (level.qty == 0) {
            auto it = std::find_if(asks_.begin(), asks_.end(),
                [&](const PriceLevel& pl) { return pl.price == level.price; });
            if (it != asks_.end()) asks_.erase(it);
        } else {
            insert_ask(asks_, level.price, level.qty, max_depth_);
        }
    }

    last_sequence_ = update.sequence;
    last_timestamp_ = update.timestamp;

    refresh_bbo();
    return !gap_detected_;
}

void OrderBook::update_bid(Price price, Quantity qty) noexcept {
    ScopedLatency sl(update_hist_);

    if (qty == 0) {
        auto it = std::find_if(bids_.begin(), bids_.end(),
            [&](const PriceLevel& pl) { return pl.price == price; });
        if (it != bids_.end()) bids_.erase(it);
    } else {
        insert_bid(bids_, price, qty, max_depth_);
    }

    refresh_bbo();
}

void OrderBook::update_ask(Price price, Quantity qty) noexcept {
    ScopedLatency sl(update_hist_);

    if (qty == 0) {
        auto it = std::find_if(asks_.begin(), asks_.end(),
            [&](const PriceLevel& pl) { return pl.price == price; });
        if (it != asks_.end()) asks_.erase(it);
    } else {
        insert_ask(asks_, price, qty, max_depth_);
    }

    refresh_bbo();
}

void OrderBook::clear() noexcept {
    bids_.clear();
    asks_.clear();
    bbo_ = {};
    last_sequence_ = 0;
    last_timestamp_ = 0;
    gap_detected_ = false;
    has_snapshot_ = false;
}

std::vector<PriceLevel> OrderBook::get_depth(Side side, size_t n_levels) const noexcept {
    const auto& levels = (side == Side::BID) ? bids_ : asks_;
    size_t count = std::min(n_levels, levels.size());
    return {levels.begin(), levels.begin() + static_cast<ptrdiff_t>(count)};
}

double OrderBook::get_microprice() const noexcept {
    if (bids_.empty() || asks_.empty()) return 0.0;

    double bid_p = price_to_double(bbo_.bid_price);
    double ask_p = price_to_double(bbo_.ask_price);
    double bid_q = static_cast<double>(bbo_.bid_qty);
    double ask_q = static_cast<double>(bbo_.ask_qty);

    double total = bid_q + ask_q;
    if (total == 0.0) return (bid_p + ask_p) / 2.0;

    // Microprice = (bid_qty * ask_price + ask_qty * bid_price) / (bid_qty + ask_qty)
    return (bid_q * ask_p + ask_q * bid_p) / total;
}

Price OrderBook::get_vwap(Side side, Quantity target_qty) const noexcept {
    const auto& levels = (side == Side::BID) ? bids_ : asks_;
    if (levels.empty() || target_qty <= 0) return 0;

    int64_t total_value = 0;
    Quantity remaining = target_qty;

    for (const auto& level : levels) {
        Quantity fill_qty = std::min(remaining, level.qty);
        total_value += level.price * fill_qty;
        remaining -= fill_qty;
        if (remaining <= 0) break;
    }

    Quantity filled = target_qty - remaining;
    if (filled <= 0) return 0;

    return total_value / filled;
}

void OrderBook::refresh_bbo() noexcept {
    if (!bids_.empty()) {
        bbo_.bid_price = bids_[0].price;
        bbo_.bid_qty = bids_[0].qty;
    } else {
        bbo_.bid_price = 0;
        bbo_.bid_qty = 0;
    }

    if (!asks_.empty()) {
        bbo_.ask_price = asks_[0].price;
        bbo_.ask_qty = asks_[0].qty;
    } else {
        bbo_.ask_price = 0;
        bbo_.ask_qty = 0;
    }

    bbo_.timestamp = last_timestamp_;
}

// Binary search insert for bids (descending order)
void OrderBook::insert_bid(std::vector<PriceLevel>& levels, Price price,
                           Quantity qty, size_t max_depth) noexcept {
    // Binary search for existing level or insertion point
    auto it = std::lower_bound(levels.begin(), levels.end(), price,
        [](const PriceLevel& pl, Price p) { return pl.price > p; });

    if (it != levels.end() && it->price == price) {
        // Update existing level
        it->qty = qty;
    } else {
        // Insert new level
        levels.insert(it, PriceLevel{price, qty});
        // Trim to max depth
        if (levels.size() > max_depth) {
            levels.resize(max_depth);
        }
    }
}

// Binary search insert for asks (ascending order)
void OrderBook::insert_ask(std::vector<PriceLevel>& levels, Price price,
                           Quantity qty, size_t max_depth) noexcept {
    auto it = std::lower_bound(levels.begin(), levels.end(), price,
        [](const PriceLevel& pl, Price p) { return pl.price < p; });

    if (it != levels.end() && it->price == price) {
        it->qty = qty;
    } else {
        levels.insert(it, PriceLevel{price, qty});
        if (levels.size() > max_depth) {
            levels.resize(max_depth);
        }
    }
}

}  // namespace hft

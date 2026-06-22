#pragma once

#include <array>
#include <cstdint>
#include <cstring>
#include <string>

namespace hft {

// ─── Fundamental Types ───────────────────────────────────────────
// Fixed-point price: 1e-8 scale (satoshi precision)
// e.g., 50000.12345678 BTC → 5000012345678
using Price    = int64_t;
using Quantity = int64_t;
using OrderId  = uint64_t;
using Timestamp = int64_t;  // nanoseconds since epoch

// Price scale factor: 1 unit = 1e-8
inline constexpr int64_t PRICE_SCALE = 100'000'000;

// Convert double price to fixed-point
[[nodiscard]] constexpr Price price_from_double(double p) noexcept {
    return static_cast<Price>(p * PRICE_SCALE);
}

// Convert fixed-point to double
[[nodiscard]] constexpr double price_to_double(Price p) noexcept {
    return static_cast<double>(p) / PRICE_SCALE;
}

// ─── Enums ───────────────────────────────────────────────────────
enum class Side : uint8_t {
    BID = 0,
    ASK = 1
};

enum class OrderType : uint8_t {
    LIMIT       = 0,
    MARKET      = 1,
    LIMIT_IOC   = 2,   // Immediate-or-cancel
    LIMIT_FOK   = 3    // Fill-or-kill
};

enum class OrderStatus : uint8_t {
    NEW         = 0,
    SENT        = 1,
    PARTIAL     = 2,
    FILLED      = 3,
    CANCELLED   = 4,
    REJECTED    = 5
};

// ─── Symbol ──────────────────────────────────────────────────────
// Fixed-size symbol for cache-friendly storage (no heap allocation)
struct alignas(16) Symbol {
    static constexpr size_t MAX_LEN = 15;  // + null terminator = 16 bytes
    char data[MAX_LEN + 1] = {};

    Symbol() noexcept = default;

    explicit Symbol(const char* s) noexcept {
        std::strncpy(data, s, MAX_LEN);
        data[MAX_LEN] = '\0';
    }

    explicit Symbol(const std::string& s) noexcept {
        std::strncpy(data, s.c_str(), MAX_LEN);
        data[MAX_LEN] = '\0';
    }

    [[nodiscard]] const char* c_str() const noexcept { return data; }
    [[nodiscard]] std::string str() const { return std::string(data); }

    bool operator==(const Symbol& o) const noexcept {
        return std::memcmp(data, o.data, MAX_LEN + 1) == 0;
    }

    bool operator!=(const Symbol& o) const noexcept {
        return !(*this == o);
    }
};

// ─── Price Level ─────────────────────────────────────────────────
struct PriceLevel {
    Price    price = 0;
    Quantity qty   = 0;
};

// ─── Market Update ───────────────────────────────────────────────
// Full depth update from exchange
struct alignas(64) MarketUpdate {
    static constexpr size_t MAX_DEPTH = 25;

    Symbol    symbol;
    Timestamp timestamp   = 0;
    uint64_t  sequence    = 0;
    uint32_t  bid_count   = 0;
    uint32_t  ask_count   = 0;

    std::array<PriceLevel, MAX_DEPTH> bids = {};
    std::array<PriceLevel, MAX_DEPTH> asks = {};
};

// ─── BBO (Best Bid/Offer) ────────────────────────────────────────
struct alignas(64) BBO {
    Price     bid_price = 0;
    Quantity  bid_qty   = 0;
    Price     ask_price = 0;
    Quantity  ask_qty   = 0;
    Timestamp timestamp = 0;

    [[nodiscard]] Price mid_price() const noexcept {
        return (bid_price + ask_price) / 2;
    }

    [[nodiscard]] Price spread() const noexcept {
        return ask_price - bid_price;
    }

    [[nodiscard]] double spread_bps() const noexcept {
        if (mid_price() == 0) return 0.0;
        return static_cast<double>(spread()) / static_cast<double>(mid_price()) * 10000.0;
    }
};

// ─── Order ───────────────────────────────────────────────────────
struct alignas(64) Order {
    OrderId     id        = 0;
    Symbol      symbol;
    Side        side      = Side::BID;
    OrderType   type      = OrderType::LIMIT;
    OrderStatus status    = OrderStatus::NEW;
    Price       price     = 0;
    Quantity    qty       = 0;
    Quantity    filled_qty = 0;
    Timestamp   timestamp = 0;

    [[nodiscard]] Quantity remaining_qty() const noexcept {
        return qty - filled_qty;
    }

    [[nodiscard]] bool is_active() const noexcept {
        return status == OrderStatus::NEW ||
               status == OrderStatus::SENT ||
               status == OrderStatus::PARTIAL;
    }
};

// ─── Fill ────────────────────────────────────────────────────────
struct alignas(64) Fill {
    OrderId   order_id   = 0;
    Price     price      = 0;
    Quantity  qty        = 0;
    int64_t   fee        = 0;  // Fixed-point fee (same scale as Price)
    Side      side       = Side::BID;
    bool      is_maker   = false;
    Timestamp timestamp  = 0;
};

// ─── Trade ───────────────────────────────────────────────────────
struct alignas(64) Trade {
    Price     price     = 0;
    Quantity  qty       = 0;
    Side      aggressor = Side::BID;
    Timestamp timestamp = 0;
};

}  // namespace hft

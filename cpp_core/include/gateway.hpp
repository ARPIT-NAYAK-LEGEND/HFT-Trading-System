#pragma once

#include "ring_buffer.hpp"
#include "types.hpp"

#include <atomic>
#include <cstdint>
#include <functional>
#include <string>
#include <thread>

namespace hft {

/// Abstract gateway base class for exchange connectivity.
/// Subclasses implement exchange-specific WebSocket parsing.
class Gateway {
public:
    using UpdateCallback = std::function<void(const MarketUpdate&)>;

    virtual ~Gateway() noexcept = default;

    /// Connect to the exchange WebSocket
    virtual bool connect(const std::string& url) = 0;

    /// Disconnect gracefully
    virtual void disconnect() = 0;

    /// Subscribe to symbols
    virtual void subscribe(const std::vector<std::string>& symbols) = 0;

    /// Start the read loop (blocking or threaded)
    virtual void run() = 0;

    /// Stop the read loop
    virtual void stop() noexcept { running_.store(false, std::memory_order_release); }

    /// Check if connected
    [[nodiscard]] bool is_running() const noexcept {
        return running_.load(std::memory_order_acquire);
    }

    /// Set callback for market updates
    void set_update_callback(UpdateCallback cb) { update_cb_ = std::move(cb); }

    /// Get sequence tracking info
    [[nodiscard]] uint64_t last_sequence() const noexcept {
        return last_sequence_.load(std::memory_order_relaxed);
    }

    [[nodiscard]] uint64_t gap_count() const noexcept {
        return gap_count_.load(std::memory_order_relaxed);
    }

    [[nodiscard]] uint64_t message_count() const noexcept {
        return msg_count_.load(std::memory_order_relaxed);
    }

protected:
    /// Called by subclass when a message is parsed
    virtual void on_message(const MarketUpdate& update) {
        msg_count_.fetch_add(1, std::memory_order_relaxed);

        // Sequence gap detection
        uint64_t expected = last_sequence_.load(std::memory_order_relaxed) + 1;
        if (update.sequence > 0 && expected > 1 && update.sequence != expected) {
            gap_count_.fetch_add(1, std::memory_order_relaxed);
        }
        last_sequence_.store(update.sequence, std::memory_order_relaxed);

        if (update_cb_) update_cb_(update);
    }

    virtual void on_connect() {}
    virtual void on_disconnect() {}

    std::atomic<bool> running_{false};
    UpdateCallback update_cb_;
    std::atomic<uint64_t> last_sequence_{0};
    std::atomic<uint64_t> gap_count_{0};
    std::atomic<uint64_t> msg_count_{0};
};

/// Binance WebSocket gateway.
/// Parses bookTicker and depth@100ms streams.
/// Uses Boost.Beast for WebSocket (stub when Boost not available).
class BinanceGateway : public Gateway {
public:
    BinanceGateway() noexcept = default;
    ~BinanceGateway() noexcept override;

    bool connect(const std::string& url) override;
    void disconnect() override;
    void subscribe(const std::vector<std::string>& symbols) override;
    void run() override;

    /// Set ring buffer for zero-copy writing
    template <size_t N>
    void set_ring_buffer(RingBuffer<MarketUpdate, N>* rb) {
        // Store as generic write function
        ring_write_ = [rb](const MarketUpdate& u) -> bool {
            return rb->push(u);
        };
    }

    /// Reconnection config
    void set_max_reconnect_attempts(int n) noexcept { max_reconnects_ = n; }
    void set_reconnect_delay_ms(int ms) noexcept { base_delay_ms_ = ms; }

private:
    /// Parse a JSON message from Binance
    void parse_book_ticker(const std::string& json, MarketUpdate& out) noexcept;
    void parse_depth_update(const std::string& json, MarketUpdate& out) noexcept;

    /// Reconnect with exponential backoff
    void reconnect() noexcept;

    std::string url_;
    std::vector<std::string> symbols_;
    std::function<bool(const MarketUpdate&)> ring_write_;
    int max_reconnects_ = 10;
    int base_delay_ms_ = 100;
    int reconnect_count_ = 0;
    std::thread ws_thread_;
};

}  // namespace hft

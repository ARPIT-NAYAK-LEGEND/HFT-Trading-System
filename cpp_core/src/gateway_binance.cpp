#include "gateway.hpp"
#include "latency_timer.hpp"

#include <algorithm>
#include <chrono>
#include <cstring>
#include <thread>

// Boost.Beast WebSocket (optional — compiles without it)
#if __has_include(<boost/beast.hpp>)
    #define HFT_HAS_BOOST_BEAST 1
    #include <boost/asio/connect.hpp>
    #include <boost/asio/ip/tcp.hpp>
    #include <boost/asio/ssl.hpp>
    #include <boost/beast/core.hpp>
    #include <boost/beast/ssl.hpp>
    #include <boost/beast/websocket.hpp>
    #include <boost/beast/websocket/ssl.hpp>

    namespace beast = boost::beast;
    namespace websocket = beast::websocket;
    namespace net = boost::asio;
    namespace ssl = net::ssl;
    using tcp = net::ip::tcp;
#else
    #define HFT_HAS_BOOST_BEAST 0
#endif

namespace hft {

BinanceGateway::~BinanceGateway() noexcept {
    stop();
    if (ws_thread_.joinable()) ws_thread_.join();
}

bool BinanceGateway::connect(const std::string& url) {
    url_ = url;
    reconnect_count_ = 0;

#if HFT_HAS_BOOST_BEAST
    // Connection will be established in run()
    return true;
#else
    // Without Boost.Beast, we can't actually connect
    // This allows the code to compile for testing
    return true;
#endif
}

void BinanceGateway::disconnect() {
    stop();
}

void BinanceGateway::subscribe(const std::vector<std::string>& symbols) {
    symbols_ = symbols;
}

void BinanceGateway::run() {
    running_.store(true, std::memory_order_release);

#if HFT_HAS_BOOST_BEAST
    while (running_.load(std::memory_order_acquire)) {
        try {
            // Parse URL components
            std::string host = "stream.binance.com";
            std::string port = "9443";

            net::io_context ioc;
            ssl::context ctx{ssl::context::tlsv12_client};
            ctx.set_default_verify_paths();

            tcp::resolver resolver{ioc};
            websocket::stream<beast::ssl_stream<tcp::socket>> ws{ioc, ctx};

            auto const results = resolver.resolve(host, port);
            auto ep = net::connect(beast::get_lowest_layer(ws), results);

            // SSL handshake
            if (!SSL_set_tlsext_host_name(ws.next_layer().native_handle(), host.c_str())) {
                throw beast::system_error(
                    beast::error_code(static_cast<int>(::ERR_get_error()),
                    net::error::get_ssl_category()));
            }
            ws.next_layer().handshake(ssl::stream_base::client);

            // Build stream path
            std::string path = "/ws/";
            for (size_t i = 0; i < symbols_.size(); ++i) {
                std::string sym = symbols_[i];
                std::transform(sym.begin(), sym.end(), sym.begin(), ::tolower);
                if (i > 0) path += "/";
                path += sym + "@bookTicker/" + sym + "@depth@100ms";
            }

            ws.handshake(host + ":" + std::to_string(ep.port()), path);
            on_connect();
            reconnect_count_ = 0;

            // Read loop
            beast::flat_buffer buffer;
            while (running_.load(std::memory_order_acquire)) {
                buffer.clear();
                ws.read(buffer);

                std::string msg = beast::buffers_to_string(buffer.data());
                MarketUpdate update;

                // Determine message type and parse
                if (msg.find("\"u\"") != std::string::npos &&
                    msg.find("\"b\"") != std::string::npos) {
                    // bookTicker format
                    parse_book_ticker(msg, update);
                } else if (msg.find("\"bids\"") != std::string::npos) {
                    // depth update format
                    parse_depth_update(msg, update);
                } else {
                    continue;
                }

                update.timestamp = epoch_ns();
                on_message(update);

                // Write to ring buffer (never block)
                if (ring_write_) ring_write_(update);
            }

            ws.close(websocket::close_code::normal);

        } catch (const std::exception&) {
            on_disconnect();
            if (running_.load(std::memory_order_acquire)) {
                reconnect();
            }
        }
    }
#else
    // Stub: no Boost.Beast available
    // In test mode, just spin until stopped
    while (running_.load(std::memory_order_acquire)) {
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
#endif
}

void BinanceGateway::parse_book_ticker(const std::string& json,
                                        MarketUpdate& out) noexcept {
    // Lightweight JSON parsing for bookTicker
    // Format: {"u":123,"s":"BTCUSDT","b":"50000.00","B":"1.5","a":"50001.00","A":"0.8"}
    auto extract = [&](const char* key) -> std::string {
        auto pos = json.find(key);
        if (pos == std::string::npos) return "";
        pos = json.find(':', pos) + 1;
        // Skip whitespace and quotes
        while (pos < json.size() && (json[pos] == ' ' || json[pos] == '"')) ++pos;
        size_t end = pos;
        while (end < json.size() && json[end] != '"' && json[end] != ',' && json[end] != '}') ++end;
        return json.substr(pos, end - pos);
    };

    auto symbol_str = extract("\"s\"");
    out.symbol = Symbol(symbol_str.c_str());

    auto bid_price_str = extract("\"b\"");
    auto bid_qty_str = extract("\"B\"");
    auto ask_price_str = extract("\"a\"");
    auto ask_qty_str = extract("\"A\"");
    auto seq_str = extract("\"u\"");

    if (!bid_price_str.empty()) {
        out.bids[0].price = price_from_double(std::stod(bid_price_str));
        out.bids[0].qty = static_cast<Quantity>(std::stod(bid_qty_str) * PRICE_SCALE);
        out.bid_count = 1;
    }
    if (!ask_price_str.empty()) {
        out.asks[0].price = price_from_double(std::stod(ask_price_str));
        out.asks[0].qty = static_cast<Quantity>(std::stod(ask_qty_str) * PRICE_SCALE);
        out.ask_count = 1;
    }
    if (!seq_str.empty()) {
        out.sequence = std::stoull(seq_str);
    }
}

void BinanceGateway::parse_depth_update(const std::string& json,
                                         MarketUpdate& out) noexcept {
    // Simplified depth parsing
    // Full implementation would use a proper JSON parser (simdjson/rapidjson)
    // For now, extract basic structure

    auto extract = [&](const char* key) -> std::string {
        auto pos = json.find(key);
        if (pos == std::string::npos) return "";
        pos = json.find(':', pos) + 1;
        while (pos < json.size() && (json[pos] == ' ' || json[pos] == '"')) ++pos;
        size_t end = pos;
        while (end < json.size() && json[end] != '"' && json[end] != ',' && json[end] != '}') ++end;
        return json.substr(pos, end - pos);
    };

    auto symbol_str = extract("\"s\"");
    if (!symbol_str.empty()) out.symbol = Symbol(symbol_str.c_str());

    auto seq_str = extract("\"U\"");
    if (!seq_str.empty()) out.sequence = std::stoull(seq_str);

    // In production: parse the "bids" and "asks" arrays properly
    // This is a stub that relies on bookTicker for BBO
}

void BinanceGateway::reconnect() noexcept {
    if (reconnect_count_ >= max_reconnects_) {
        running_.store(false, std::memory_order_release);
        return;
    }

    // Exponential backoff: base * 2^attempt, capped at 30s
    int delay = base_delay_ms_ * (1 << std::min(reconnect_count_, 8));
    delay = std::min(delay, 30000);
    ++reconnect_count_;

    std::this_thread::sleep_for(std::chrono::milliseconds(delay));
}

}  // namespace hft

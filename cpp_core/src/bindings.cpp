#include "execution_engine.hpp"
#include "latency_timer.hpp"
#include "matching_engine.hpp"
#include "orderbook.hpp"
#include "ring_buffer.hpp"
#include "signal_generator.hpp"
#include "types.hpp"

#ifdef HFT_USE_NANOBIND
#include <nanobind/nanobind.h>
#include <nanobind/stl/string.h>
#include <nanobind/stl/vector.h>

namespace nb = nanobind;

NB_MODULE(cppcore, m) {
    m.doc() = "HFT Trading System C++ Core — nanobind bindings";

    using namespace hft;

    // ─── Enums ───────────────────────────────────────────────────
    nb::enum_<Side>(m, "Side")
        .value("BID", Side::BID)
        .value("ASK", Side::ASK);

    nb::enum_<OrderType>(m, "OrderType")
        .value("LIMIT", OrderType::LIMIT)
        .value("MARKET", OrderType::MARKET)
        .value("LIMIT_IOC", OrderType::LIMIT_IOC)
        .value("LIMIT_FOK", OrderType::LIMIT_FOK);

    nb::enum_<OrderStatus>(m, "OrderStatus")
        .value("NEW", OrderStatus::NEW)
        .value("SENT", OrderStatus::SENT)
        .value("PARTIAL", OrderStatus::PARTIAL)
        .value("FILLED", OrderStatus::FILLED)
        .value("CANCELLED", OrderStatus::CANCELLED)
        .value("REJECTED", OrderStatus::REJECTED);

    // ─── Structs ─────────────────────────────────────────────────
    nb::class_<PriceLevel>(m, "PriceLevel")
        .def(nb::init<>())
        .def_rw("price", &PriceLevel::price)
        .def_rw("qty", &PriceLevel::qty);

    nb::class_<BBO>(m, "BBO")
        .def(nb::init<>())
        .def_ro("bid_price", &BBO::bid_price)
        .def_ro("bid_qty", &BBO::bid_qty)
        .def_ro("ask_price", &BBO::ask_price)
        .def_ro("ask_qty", &BBO::ask_qty)
        .def_ro("timestamp", &BBO::timestamp)
        .def("mid_price", &BBO::mid_price)
        .def("spread", &BBO::spread)
        .def("spread_bps", &BBO::spread_bps);

    nb::class_<Order>(m, "Order")
        .def(nb::init<>())
        .def_rw("id", &Order::id)
        .def_rw("side", &Order::side)
        .def_rw("type", &Order::type)
        .def_rw("status", &Order::status)
        .def_rw("price", &Order::price)
        .def_rw("qty", &Order::qty)
        .def_rw("filled_qty", &Order::filled_qty)
        .def_rw("timestamp", &Order::timestamp)
        .def("remaining_qty", &Order::remaining_qty)
        .def("is_active", &Order::is_active);

    nb::class_<Fill>(m, "Fill")
        .def(nb::init<>())
        .def_ro("order_id", &Fill::order_id)
        .def_ro("price", &Fill::price)
        .def_ro("qty", &Fill::qty)
        .def_ro("fee", &Fill::fee)
        .def_ro("side", &Fill::side)
        .def_ro("is_maker", &Fill::is_maker)
        .def_ro("timestamp", &Fill::timestamp);

    // ─── Latency ─────────────────────────────────────────────────
    nb::class_<LatencyHistogram::Stats>(m, "LatencyStats")
        .def_ro("p50", &LatencyHistogram::Stats::p50)
        .def_ro("p90", &LatencyHistogram::Stats::p90)
        .def_ro("p99", &LatencyHistogram::Stats::p99)
        .def_ro("p999", &LatencyHistogram::Stats::p999)
        .def_ro("max", &LatencyHistogram::Stats::max)
        .def_ro("min", &LatencyHistogram::Stats::min)
        .def_ro("mean", &LatencyHistogram::Stats::mean)
        .def_ro("count", &LatencyHistogram::Stats::count);

    nb::class_<LatencyHistogram>(m, "LatencyHistogram")
        .def("compute", &LatencyHistogram::compute)
        .def("reset", &LatencyHistogram::reset);

    // ─── Utility Functions ───────────────────────────────────────
    m.def("price_from_double", &price_from_double, "Convert double to fixed-point price");
    m.def("price_to_double", &price_to_double, "Convert fixed-point price to double");
    m.def("now_ns", &now_ns, "Current monotonic time in nanoseconds");
    m.def("epoch_ns", &epoch_ns, "Current epoch time in nanoseconds");

    // ─── OrderBook (GIL released on hot paths) ───────────────────
    nb::class_<OrderBook>(m, "OrderBook")
        .def(nb::init<size_t>(), nb::arg("max_depth") = 25)
        .def("update_bid", [](OrderBook& ob, int64_t p, int64_t q) {
            nb::gil_scoped_release release;
            ob.update_bid(p, q);
        })
        .def("update_ask", [](OrderBook& ob, int64_t p, int64_t q) {
            nb::gil_scoped_release release;
            ob.update_ask(p, q);
        })
        .def("get_bbo", &OrderBook::get_bbo, nb::rv_policy::reference)
        .def("get_mid_price", &OrderBook::get_mid_price)
        .def("get_spread", &OrderBook::get_spread)
        .def("get_spread_bps", &OrderBook::get_spread_bps)
        .def("get_microprice", &OrderBook::get_microprice)
        .def("get_vwap", &OrderBook::get_vwap)
        .def("get_depth", &OrderBook::get_depth)
        .def("bid_depth", &OrderBook::bid_depth)
        .def("ask_depth", &OrderBook::ask_depth)
        .def("clear", &OrderBook::clear)
        .def("update_latency", &OrderBook::update_latency, nb::rv_policy::reference);

    // ─── MatchingEngine (GIL released) ───────────────────────────
    nb::class_<MatchingEngine::FeeSchedule>(m, "FeeSchedule")
        .def(nb::init<>())
        .def_rw("maker_rate_bps", &MatchingEngine::FeeSchedule::maker_rate_bps)
        .def_rw("taker_rate_bps", &MatchingEngine::FeeSchedule::taker_rate_bps);

    nb::class_<MatchingEngine>(m, "MatchingEngine")
        .def(nb::init<MatchingEngine::FeeSchedule>(),
             nb::arg("fees") = MatchingEngine::FeeSchedule{})
        .def("submit_order", [](MatchingEngine& me, Order& o) {
            nb::gil_scoped_release release;
            return me.submit_order(o);
        })
        .def("cancel_order", [](MatchingEngine& me, uint64_t id) {
            nb::gil_scoped_release release;
            return me.cancel_order(id);
        })
        .def("modify_order", [](MatchingEngine& me, uint64_t id, int64_t p, int64_t q) {
            nb::gil_scoped_release release;
            return me.modify_order(id, p, q);
        })
        .def("get_order", &MatchingEngine::get_order, nb::rv_policy::reference)
        .def("open_order_count", &MatchingEngine::open_order_count)
        .def("book", static_cast<OrderBook& (MatchingEngine::*)()>(&MatchingEngine::book),
             nb::rv_policy::reference)
        .def("match_latency", &MatchingEngine::match_latency, nb::rv_policy::reference);

    // ─── ExecutionEngine ─────────────────────────────────────────
    nb::class_<ExecutionEngine>(m, "ExecutionEngine")
        .def(nb::init<>())
        .def(nb::init<MatchingEngine&>())
        .def("place_order", [](ExecutionEngine& ee, Order o) {
            nb::gil_scoped_release release;
            return ee.place_order(o);
        })
        .def("cancel_order", [](ExecutionEngine& ee, uint64_t id) {
            nb::gil_scoped_release release;
            return ee.cancel_order(id);
        })
        .def("modify_order", [](ExecutionEngine& ee, uint64_t id, int64_t p, int64_t q) {
            nb::gil_scoped_release release;
            return ee.modify_order(id, p, q);
        })
        .def("open_orders", &ExecutionEngine::open_orders)
        .def("total_orders", &ExecutionEngine::total_orders)
        .def("total_fills", &ExecutionEngine::total_fills)
        .def("total_cancels", &ExecutionEngine::total_cancels)
        .def("order_latency", &ExecutionEngine::order_latency, nb::rv_policy::reference);

    // ─── SignalGenerator ──────────────────────────────────────────
    nb::enum_<SignalDirection>(m, "SignalDirection")
        .value("SELL", SignalDirection::SELL)
        .value("FLAT", SignalDirection::FLAT)
        .value("BUY",  SignalDirection::BUY);

    nb::class_<SignalGenerator::Config>(m, "SignalConfig")
        .def(nb::init<>())
        .def_rw("ofi_entry_threshold",  &SignalGenerator::Config::ofi_entry_threshold)
        .def_rw("imb_entry_threshold",  &SignalGenerator::Config::imb_entry_threshold)
        .def_rw("micro_dev_bps",        &SignalGenerator::Config::micro_dev_bps)
        .def_rw("ofi_window",           &SignalGenerator::Config::ofi_window)
        .def_rw("signal_decay",         &SignalGenerator::Config::signal_decay);

    nb::class_<Signal>(m, "Signal")
        .def(nb::init<>())
        .def_ro("direction",       &Signal::direction)
        .def_ro("strength",        &Signal::strength)
        .def_ro("ofi",             &Signal::ofi)
        .def_ro("imbalance",       &Signal::imbalance)
        .def_ro("microprice_dev",  &Signal::microprice_dev)
        .def_ro("timestamp",       &Signal::timestamp);

    nb::class_<SignalGenerator>(m, "SignalGenerator")
        .def(nb::init<SignalGenerator::Config>(),
             nb::arg("config") = SignalGenerator::Config{})
        .def("update", [](SignalGenerator& sg, const BBO& bbo) {
            nb::gil_scoped_release release;
            return sg.update(bbo);
        })
        .def("update_book", [](SignalGenerator& sg, const OrderBook& book) {
            nb::gil_scoped_release release;
            return sg.update_book(book);
        })
        .def("current_signal",  &SignalGenerator::current_signal)
        .def("ofi_ema",         &SignalGenerator::ofi_ema)
        .def("imbalance",       &SignalGenerator::imbalance)
        .def("reset",           &SignalGenerator::reset)
        .def("signal_latency",  &SignalGenerator::signal_latency, nb::rv_policy::reference);
}

#endif  // HFT_USE_NANOBIND

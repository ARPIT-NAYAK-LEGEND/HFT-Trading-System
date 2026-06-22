#include "signal_generator.hpp"
#include "types.hpp"
#include <gtest/gtest.h>

using namespace hft;

// ─── Helper ──────────────────────────────────────────────────────────────────

static BBO make_bbo(double bid_p, int64_t bid_q, double ask_p, int64_t ask_q) {
    BBO b;
    b.bid_price = price_from_double(bid_p);
    b.bid_qty   = bid_q;
    b.ask_price = price_from_double(ask_p);
    b.ask_qty   = ask_q;
    b.timestamp = epoch_ns();
    return b;
}

// ─── Tests ────────────────────────────────────────────────────────────────────

TEST(SignalGeneratorTest, InitialSignalIsFlat) {
    SignalGenerator sg;
    BBO bbo = make_bbo(50000.0, 100, 50010.0, 100);
    Signal s = sg.update(bbo);
    // First tick — not yet initialized for OFI delta, expect flat
    EXPECT_EQ(s.direction, SignalDirection::FLAT);
}

TEST(SignalGeneratorTest, BalancedBookIsFlat) {
    SignalGenerator sg;
    BBO bbo = make_bbo(50000.0, 100, 50010.0, 100);
    sg.update(bbo);  // init
    Signal s = sg.update(bbo);  // no change
    EXPECT_EQ(s.direction, SignalDirection::FLAT);
    EXPECT_NEAR(s.imbalance, 0.0f, 0.01f);
}

TEST(SignalGeneratorTest, HeavyBidImbalanceBuysSignal) {
    SignalGenerator sg;
    BBO bbo1 = make_bbo(50000.0, 100, 50010.0, 100);
    sg.update(bbo1);

    // Large bid quantity → imbalance → BUY signal
    BBO bbo2 = make_bbo(50000.0, 1000, 50010.0, 10);
    Signal s = sg.update(bbo2);
    EXPECT_GT(s.imbalance, 0.5f);
    // After accumulation of BUY-side pressure, direction should be BUY
    for (int i = 0; i < 20; ++i) s = sg.update(bbo2);
    EXPECT_EQ(s.direction, SignalDirection::BUY);
}

TEST(SignalGeneratorTest, HeavyAskImbalanceSellSignal) {
    SignalGenerator sg;
    BBO bbo1 = make_bbo(50000.0, 100, 50010.0, 100);
    sg.update(bbo1);

    BBO bbo2 = make_bbo(50000.0, 10, 50010.0, 1000);
    Signal s = sg.update(bbo2);
    EXPECT_LT(s.imbalance, -0.5f);
    for (int i = 0; i < 20; ++i) s = sg.update(bbo2);
    EXPECT_EQ(s.direction, SignalDirection::SELL);
}

TEST(SignalGeneratorTest, MicropricePositiveDeviationBuySide) {
    SignalGenerator sg;
    // bid qty >> ask qty → microprice above mid → buy pressure
    BBO bbo = make_bbo(50000.0, 1000, 50100.0, 10);
    sg.update(bbo);
    Signal s2 = sg.update(bbo);
    EXPECT_GT(s2.microprice_dev, 0.0f);
}

TEST(SignalGeneratorTest, ResetClearsState) {
    SignalGenerator sg;
    BBO bbo = make_bbo(50000.0, 1000, 50010.0, 10);
    for (int i = 0; i < 30; ++i) sg.update(bbo);
    sg.reset();
    EXPECT_EQ(sg.current_signal().direction, SignalDirection::FLAT);
    EXPECT_NEAR(sg.ofi_ema(), 0.0f, 1e-6f);
}

TEST(SignalGeneratorTest, LatencyRecorded) {
    SignalGenerator sg;
    BBO bbo = make_bbo(50000.0, 100, 50010.0, 100);
    for (int i = 0; i < 100; ++i) sg.update(bbo);
    auto stats = sg.signal_latency().compute();
    EXPECT_GT(stats.count, 0u);
    EXPECT_GT(stats.p50, 0);
}

TEST(SignalGeneratorTest, ZeroBBOHandled) {
    SignalGenerator sg;
    BBO empty{};
    Signal s = sg.update(empty);
    EXPECT_EQ(s.direction, SignalDirection::FLAT);
    EXPECT_NEAR(s.strength, 0.0f, 1e-6f);
}

TEST(SignalGeneratorTest, StrengthInRange) {
    SignalGenerator sg;
    BBO bbo = make_bbo(50000.0, 100, 50010.0, 100);
    sg.update(bbo);
    BBO bbo2 = make_bbo(50000.0, 900, 50010.0, 100);
    for (int i = 0; i < 50; ++i) {
        Signal s = sg.update(bbo2);
        EXPECT_GE(s.strength, 0.0f);
        EXPECT_LE(s.strength, 1.1f);  // Small tolerance for composite
    }
}

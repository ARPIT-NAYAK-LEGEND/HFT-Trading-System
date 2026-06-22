#include "orderbook.hpp"
#include "types.hpp"
#include <gtest/gtest.h>
#include <cmath>

using namespace hft;

class OrderBookTest : public ::testing::Test {
protected:
    OrderBook book{10};

    void SetUp() override {
        // Set up a simple book: bids at 100, 99; asks at 101, 102
        book.update_bid(price_from_double(100.0), 1000);
        book.update_bid(price_from_double(99.0), 2000);
        book.update_ask(price_from_double(101.0), 1500);
        book.update_ask(price_from_double(102.0), 500);
    }
};

TEST_F(OrderBookTest, BBOAccess) {
    auto bbo = book.get_bbo();
    EXPECT_EQ(bbo.bid_price, price_from_double(100.0));
    EXPECT_EQ(bbo.bid_qty, 1000);
    EXPECT_EQ(bbo.ask_price, price_from_double(101.0));
    EXPECT_EQ(bbo.ask_qty, 1500);
}

TEST_F(OrderBookTest, MidPrice) {
    // Mid = (100 + 101) / 2 = 100.5
    Price mid = book.get_mid_price();
    double mid_d = price_to_double(mid);
    EXPECT_NEAR(mid_d, 100.5, 0.01);
}

TEST_F(OrderBookTest, Spread) {
    Price spread = book.get_spread();
    EXPECT_EQ(spread, price_from_double(1.0));
}

TEST_F(OrderBookTest, UpdateExistingLevel) {
    book.update_bid(price_from_double(100.0), 5000);
    EXPECT_EQ(book.get_bbo().bid_qty, 5000);
}

TEST_F(OrderBookTest, RemoveLevel) {
    book.update_bid(price_from_double(100.0), 0);
    // Next best bid should be 99
    EXPECT_EQ(book.get_bbo().bid_price, price_from_double(99.0));
}

TEST_F(OrderBookTest, InsertNewBestBid) {
    book.update_bid(price_from_double(100.5), 3000);
    EXPECT_EQ(book.get_bbo().bid_price, price_from_double(100.5));
    EXPECT_EQ(book.get_bbo().bid_qty, 3000);
}

TEST_F(OrderBookTest, InsertNewBestAsk) {
    book.update_ask(price_from_double(100.5), 800);
    EXPECT_EQ(book.get_bbo().ask_price, price_from_double(100.5));
    EXPECT_EQ(book.get_bbo().ask_qty, 800);
}

TEST_F(OrderBookTest, DepthQuery) {
    auto bids = book.get_depth(Side::BID, 5);
    EXPECT_EQ(bids.size(), 2u);
    EXPECT_EQ(bids[0].price, price_from_double(100.0));
    EXPECT_EQ(bids[1].price, price_from_double(99.0));
}

TEST_F(OrderBookTest, Microprice) {
    double mp = book.get_microprice();
    // microprice = (bid_qty * ask_price + ask_qty * bid_price) / (bid_qty + ask_qty)
    // = (1000 * 101 + 1500 * 100) / (1000 + 1500) = (101000 + 150000) / 2500 = 100.4
    EXPECT_NEAR(mp, 100.4, 0.01);
}

TEST_F(OrderBookTest, VWAP) {
    Price vwap = book.get_vwap(Side::ASK, 2000);
    // Fill 1500 at 101, 500 at 102 = (1500*101 + 500*102) / 2000 = 101.25
    double vwap_d = price_to_double(vwap);
    EXPECT_NEAR(vwap_d, 101.25, 0.01);
}

TEST_F(OrderBookTest, SequenceGapDetection) {
    MarketUpdate mu1;
    mu1.sequence = 10;
    mu1.bids[0] = {price_from_double(100.0), 1000};
    mu1.bid_count = 1;
    book.apply_snapshot(mu1);
    EXPECT_FALSE(book.has_gap());

    MarketUpdate mu2;
    mu2.sequence = 11;
    mu2.bid_count = 0;
    mu2.ask_count = 0;
    book.apply_update(mu2);
    EXPECT_FALSE(book.has_gap());

    MarketUpdate mu3;
    mu3.sequence = 15;  // Gap! Expected 12
    mu3.bid_count = 0;
    mu3.ask_count = 0;
    book.apply_update(mu3);
    EXPECT_TRUE(book.has_gap());
}

TEST_F(OrderBookTest, Clear) {
    book.clear();
    EXPECT_EQ(book.bid_depth(), 0u);
    EXPECT_EQ(book.ask_depth(), 0u);
    EXPECT_EQ(book.get_bbo().bid_price, 0);
}

TEST_F(OrderBookTest, Snapshot) {
    MarketUpdate mu;
    mu.symbol = Symbol("ETHUSDT");
    mu.sequence = 1;
    mu.timestamp = 12345;
    mu.bids[0] = {price_from_double(2000.0), 5000};
    mu.bids[1] = {price_from_double(1999.0), 3000};
    mu.bid_count = 2;
    mu.asks[0] = {price_from_double(2001.0), 4000};
    mu.ask_count = 1;

    book.apply_snapshot(mu);

    EXPECT_EQ(book.get_bbo().bid_price, price_from_double(2000.0));
    EXPECT_EQ(book.get_bbo().ask_price, price_from_double(2001.0));
    EXPECT_EQ(book.get_sequence(), 1u);
}

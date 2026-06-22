#include "matching_engine.hpp"
#include "types.hpp"
#include <gtest/gtest.h>

using namespace hft;

class MatchingTest : public ::testing::Test {
protected:
    MatchingEngine engine{MatchingEngine::FeeSchedule{1.0, 5.0}};
};

TEST_F(MatchingTest, LimitOrderResting) {
    Order bid;
    bid.side = Side::BID;
    bid.type = OrderType::LIMIT;
    bid.price = price_from_double(100.0);
    bid.qty = 1000;

    auto fills = engine.submit_order(bid);
    EXPECT_TRUE(fills.empty());
    EXPECT_EQ(engine.open_order_count(), 1u);
}

TEST_F(MatchingTest, LimitOrderMatch) {
    Order bid;
    bid.side = Side::BID;
    bid.type = OrderType::LIMIT;
    bid.price = price_from_double(100.0);
    bid.qty = 1000;
    engine.submit_order(bid);

    Order ask;
    ask.side = Side::ASK;
    ask.type = OrderType::LIMIT;
    ask.price = price_from_double(100.0);
    ask.qty = 1000;
    auto fills = engine.submit_order(ask);

    EXPECT_EQ(fills.size(), 1u);
    EXPECT_EQ(fills[0].qty, 1000);
    EXPECT_EQ(fills[0].price, price_from_double(100.0));
}

TEST_F(MatchingTest, PartialFill) {
    Order bid;
    bid.side = Side::BID;
    bid.type = OrderType::LIMIT;
    bid.price = price_from_double(100.0);
    bid.qty = 1000;
    engine.submit_order(bid);

    Order ask;
    ask.side = Side::ASK;
    ask.type = OrderType::LIMIT;
    ask.price = price_from_double(100.0);
    ask.qty = 500;
    auto fills = engine.submit_order(ask);

    EXPECT_EQ(fills.size(), 1u);
    EXPECT_EQ(fills[0].qty, 500);
    EXPECT_EQ(engine.open_order_count(), 1u);  // Bid partially resting
}

TEST_F(MatchingTest, CancelOrder) {
    Order bid;
    bid.side = Side::BID;
    bid.type = OrderType::LIMIT;
    bid.price = price_from_double(100.0);
    bid.qty = 1000;
    engine.submit_order(bid);

    EXPECT_TRUE(engine.cancel_order(bid.id));
    EXPECT_EQ(engine.open_order_count(), 0u);
    EXPECT_FALSE(engine.cancel_order(bid.id));  // Already cancelled
}

TEST_F(MatchingTest, ModifyOrder) {
    Order bid;
    bid.side = Side::BID;
    bid.type = OrderType::LIMIT;
    bid.price = price_from_double(100.0);
    bid.qty = 1000;
    engine.submit_order(bid);

    auto fills = engine.modify_order(bid.id, price_from_double(101.0), 2000);
    EXPECT_TRUE(fills.empty());  // No matching ask
    EXPECT_EQ(engine.open_order_count(), 1u);
}

TEST_F(MatchingTest, FeeCalculation) {
    Order bid;
    bid.side = Side::BID;
    bid.type = OrderType::LIMIT;
    bid.price = price_from_double(100.0);
    bid.qty = 1000;
    engine.submit_order(bid);

    Order ask;
    ask.side = Side::ASK;
    ask.type = OrderType::LIMIT;
    ask.price = price_from_double(100.0);
    ask.qty = 1000;
    auto fills = engine.submit_order(ask);

    EXPECT_EQ(fills.size(), 1u);
    EXPECT_FALSE(fills[0].is_maker);
    EXPECT_GT(fills[0].fee, 0);  // Taker fee should be positive
}

TEST_F(MatchingTest, PricePriority) {
    // Higher bid gets filled first
    Order bid1;
    bid1.side = Side::BID;
    bid1.type = OrderType::LIMIT;
    bid1.price = price_from_double(99.0);
    bid1.qty = 1000;
    engine.submit_order(bid1);

    Order bid2;
    bid2.side = Side::BID;
    bid2.type = OrderType::LIMIT;
    bid2.price = price_from_double(100.0);
    bid2.qty = 1000;
    engine.submit_order(bid2);

    Order ask;
    ask.side = Side::ASK;
    ask.type = OrderType::LIMIT;
    ask.price = price_from_double(99.0);
    ask.qty = 500;
    auto fills = engine.submit_order(ask);

    EXPECT_EQ(fills.size(), 1u);
    // Should match against the 100.0 bid (better price for seller)
    EXPECT_EQ(fills[0].price, price_from_double(100.0));
}

TEST_F(MatchingTest, MarketOrder) {
    Order bid;
    bid.side = Side::BID;
    bid.type = OrderType::LIMIT;
    bid.price = price_from_double(100.0);
    bid.qty = 1000;
    engine.submit_order(bid);

    Order market_ask;
    market_ask.side = Side::ASK;
    market_ask.type = OrderType::MARKET;
    market_ask.price = 0;
    market_ask.qty = 500;
    auto fills = engine.submit_order(market_ask);

    EXPECT_EQ(fills.size(), 1u);
    EXPECT_EQ(fills[0].qty, 500);
}

TEST_F(MatchingTest, FillCallback) {
    std::vector<Fill> collected;
    engine.set_fill_callback([&](const Fill& f) { collected.push_back(f); });

    Order bid;
    bid.side = Side::BID;
    bid.type = OrderType::LIMIT;
    bid.price = price_from_double(100.0);
    bid.qty = 1000;
    engine.submit_order(bid);

    Order ask;
    ask.side = Side::ASK;
    ask.type = OrderType::LIMIT;
    ask.price = price_from_double(100.0);
    ask.qty = 1000;
    engine.submit_order(ask);

    // Should have taker + maker fills
    EXPECT_EQ(collected.size(), 2u);
}

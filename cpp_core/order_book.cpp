#include "order_book.hpp"

OrderBook::OrderBook() : best_bid(0.0), best_ask(0.0) {}

void OrderBook::update_bid(double price) {
    if (price > best_bid)
        best_bid = price;
}

void OrderBook::update_ask(double price) {
    if (best_ask == 0.0 || price < best_ask)
        best_ask = price;
}

double OrderBook::mid_price() const {
    if (best_bid == 0.0 || best_ask == 0.0) return 0.0;
    return (best_bid + best_ask) / 2.0;
}

#pragma once

class OrderBook {
public:
    double best_bid;
    double best_ask;

    OrderBook();
    void update_bid(double price);
    void update_ask(double price);
    double mid_price() const;
};

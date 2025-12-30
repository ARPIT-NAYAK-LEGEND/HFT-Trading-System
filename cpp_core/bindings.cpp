#include <pybind11/pybind11.h>
#include "order_book.hpp"
#include "execution.hpp"

namespace py = pybind11;

PYBIND11_MODULE(cppcore, m) {
    py::class_<OrderBook>(m, "OrderBook")
        .def(py::init<>())
        .def("update_bid", &OrderBook::update_bid)
        .def("update_ask", &OrderBook::update_ask)
        .def("mid_price", &OrderBook::mid_price)
        .def_readwrite("best_bid", &OrderBook::best_bid)
        .def_readwrite("best_ask", &OrderBook::best_ask);

    py::class_<ExecutionEngine>(m, "ExecutionEngine")
        .def(py::init<>())
        .def("execute", &ExecutionEngine::execute);
}

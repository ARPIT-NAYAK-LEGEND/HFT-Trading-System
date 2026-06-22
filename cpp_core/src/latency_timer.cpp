#include "latency_timer.hpp"

namespace hft {

// Force calibration at startup by touching the singleton
namespace {
    [[maybe_unused]] const auto& calibrator_init = TscCalibrator::instance();
}

}  // namespace hft

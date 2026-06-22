cmake_minimum_required(VERSION 3.20)
project(HFTTradingSystem VERSION 2.0.0 LANGUAGES CXX)

# ─── C++20 Standard ───────────────────────────────────────────────
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

# ─── Compiler Flags ───────────────────────────────────────────────
set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -Wall -Wextra -Wpedantic -Wconversion -Wshadow")
set(CMAKE_CXX_FLAGS_RELEASE "-O3 -march=native -flto -DNDEBUG")
set(CMAKE_CXX_FLAGS_DEBUG "-g -O0 -fsanitize=address,undefined -fno-omit-frame-pointer")

if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

# ─── Options ──────────────────────────────────────────────────────
option(HFT_USE_HUGEPAGES "Enable huge pages support" OFF)
option(HFT_USE_CPU_PINNING "Enable CPU pinning" OFF)
option(HFT_BUILD_TESTS "Build unit tests" ON)
option(HFT_BUILD_BINDINGS "Build Python nanobind bindings" ON)

if(HFT_USE_HUGEPAGES)
    add_compile_definitions(HFT_USE_HUGEPAGES)
endif()

if(HFT_USE_CPU_PINNING)
    add_compile_definitions(HFT_USE_CPU_PINNING)
endif()

# ─── Find Dependencies ───────────────────────────────────────────
# Boost (headers only — for Beast WebSocket)
find_package(Boost 1.75 COMPONENTS headers QUIET)
if(NOT Boost_FOUND)
    # Try header-only detection
    find_path(Boost_INCLUDE_DIR boost/beast.hpp
        PATHS /usr/include /usr/local/include
    )
    if(Boost_INCLUDE_DIR)
        set(Boost_FOUND TRUE)
        message(STATUS "Found Boost headers at: ${Boost_INCLUDE_DIR}")
    else()
        message(WARNING "Boost not found — gateway_binance will not be built")
    endif()
endif()

# Threads
find_package(Threads REQUIRED)

# ─── Core Library ─────────────────────────────────────────────────
set(CPP_CORE_SOURCES
    cpp_core/src/latency_timer.cpp
    cpp_core/src/orderbook.cpp
    cpp_core/src/matching_engine.cpp
    cpp_core/src/execution_engine.cpp
    cpp_core/src/signal_generator.cpp
    cpp_core/src/shm_ipc.cpp
)

add_library(hft_core STATIC ${CPP_CORE_SOURCES})
target_include_directories(hft_core PUBLIC cpp_core/include)
target_link_libraries(hft_core PUBLIC Threads::Threads rt)
target_compile_features(hft_core PUBLIC cxx_std_20)

# Cache-line alignment for hot structs
target_compile_definitions(hft_core PUBLIC
    CACHE_LINE_SIZE=64
)

# ─── Gateway (requires Boost.Beast) ──────────────────────────────
if(Boost_FOUND)
    add_library(hft_gateway STATIC
        cpp_core/src/gateway_binance.cpp
    )
    target_include_directories(hft_gateway PUBLIC
        cpp_core/include
        ${Boost_INCLUDE_DIRS}
    )
    target_link_libraries(hft_gateway PUBLIC hft_core Threads::Threads)
    if(Boost_INCLUDE_DIR)
        target_include_directories(hft_gateway PUBLIC ${Boost_INCLUDE_DIR})
    endif()
endif()

# ─── Google Test ──────────────────────────────────────────────────
if(HFT_BUILD_TESTS)
    include(FetchContent)
    FetchContent_Declare(
        googletest
        GIT_REPOSITORY https://github.com/google/googletest.git
        GIT_TAG v1.14.0
    )
    set(gtest_force_shared_crt ON CACHE BOOL "" FORCE)
    FetchContent_MakeAvailable(googletest)

    enable_testing()

    # Test executables
    set(TEST_SOURCES
        cpp_core/tests/test_ring_buffer.cpp
        cpp_core/tests/test_orderbook.cpp
        cpp_core/tests/test_matching.cpp
        cpp_core/tests/test_latency.cpp
        cpp_core/tests/test_shm.cpp
        cpp_core/tests/test_signal_generator.cpp
    )

    foreach(test_source ${TEST_SOURCES})
        get_filename_component(test_name ${test_source} NAME_WE)
        add_executable(${test_name} ${test_source})
        target_link_libraries(${test_name} PRIVATE hft_core GTest::gtest_main)
        target_include_directories(${test_name} PRIVATE cpp_core/include)
        add_test(NAME ${test_name} COMMAND ${test_name})
    endforeach()
endif()

# ─── Nanobind Python Bindings ─────────────────────────────────────
if(HFT_BUILD_BINDINGS)
    find_package(Python 3.10 COMPONENTS Interpreter Development.Module QUIET)
    if(Python_FOUND)
        # Try to find nanobind
        execute_process(
            COMMAND ${Python_EXECUTABLE} -m nanobind --cmake_dir
            OUTPUT_VARIABLE nanobind_DIR
            OUTPUT_STRIP_TRAILING_WHITESPACE
            ERROR_QUIET
            RESULT_VARIABLE nanobind_RESULT
        )
        if(nanobind_RESULT EQUAL 0 AND EXISTS "${nanobind_DIR}")
            find_package(nanobind CONFIG PATHS ${nanobind_DIR})
            if(nanobind_FOUND)
                nanobind_add_module(cppcore cpp_core/src/bindings.cpp)
                target_link_libraries(cppcore PRIVATE hft_core)
                target_include_directories(cppcore PRIVATE cpp_core/include)
                message(STATUS "Nanobind bindings will be built")
            else()
                message(WARNING "nanobind found but CMake config failed — bindings skipped")
            endif()
        else()
            message(WARNING "nanobind not found — install with: pip install nanobind")
        endif()
    else()
        message(WARNING "Python not found — bindings will not be built")
    endif()
endif()

# ─── Install ──────────────────────────────────────────────────────
install(TARGETS hft_core ARCHIVE DESTINATION lib)
install(DIRECTORY cpp_core/include/ DESTINATION include/hft)

message(STATUS "")
message(STATUS "═══════════════════════════════════════════════════")
message(STATUS "  HFT Trading System v${PROJECT_VERSION}")
message(STATUS "  Build type:     ${CMAKE_BUILD_TYPE}")
message(STATUS "  C++ Standard:   ${CMAKE_CXX_STANDARD}")
message(STATUS "  Boost found:    ${Boost_FOUND}")
message(STATUS "  Tests:          ${HFT_BUILD_TESTS}")
message(STATUS "  Bindings:       ${HFT_BUILD_BINDINGS}")
message(STATUS "  Huge pages:     ${HFT_USE_HUGEPAGES}")
message(STATUS "  CPU pinning:    ${HFT_USE_CPU_PINNING}")
message(STATUS "═══════════════════════════════════════════════════")
message(STATUS "")

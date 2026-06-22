#pragma once

#include <array>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <new>
#include <type_traits>

namespace hft {

/// Fixed-size, pre-allocated object pool with lock-free atomic free-list.
/// Objects are cache-line aligned. No heap allocations after construction.
template <typename T, size_t N>
class ObjectPool {
    static_assert(N > 0, "Pool size must be > 0");

public:
    ObjectPool() noexcept {
        // Initialize free list: each slot points to the next
        for (size_t i = 0; i < N - 1; ++i) {
            nodes_[i].next.store(static_cast<uint32_t>(i + 1),
                                 std::memory_order_relaxed);
        }
        nodes_[N - 1].next.store(INVALID, std::memory_order_relaxed);
        free_head_.store(0, std::memory_order_release);
    }

    // Non-copyable, non-movable
    ObjectPool(const ObjectPool&) = delete;
    ObjectPool& operator=(const ObjectPool&) = delete;

    /// Acquire an object from the pool. Returns nullptr if exhausted.
    [[nodiscard]] T* acquire() noexcept {
        uint32_t head = free_head_.load(std::memory_order_acquire);
        while (head != INVALID) {
            uint32_t next = nodes_[head].next.load(std::memory_order_relaxed);
            if (free_head_.compare_exchange_weak(head, next,
                    std::memory_order_release, std::memory_order_acquire)) {
                return reinterpret_cast<T*>(&nodes_[head].storage);
            }
            // CAS failed → head was updated, retry
        }
        return nullptr;  // Pool exhausted
    }

    /// Release an object back to the pool.
    void release(T* ptr) noexcept {
        if (!ptr) return;

        // Find the node index from the pointer
        auto* byte_ptr = reinterpret_cast<char*>(ptr);
        auto* base_ptr = reinterpret_cast<char*>(&nodes_[0].storage);
        size_t offset = static_cast<size_t>(byte_ptr - base_ptr);
        size_t idx = offset / sizeof(Node);

        assert(idx < N && "Pointer does not belong to this pool");

        uint32_t head = free_head_.load(std::memory_order_relaxed);
        do {
            nodes_[idx].next.store(head, std::memory_order_relaxed);
        } while (!free_head_.compare_exchange_weak(head, static_cast<uint32_t>(idx),
                    std::memory_order_release, std::memory_order_relaxed));
    }

    /// Number of available objects (approximate)
    [[nodiscard]] size_t available() const noexcept {
        size_t count = 0;
        uint32_t idx = free_head_.load(std::memory_order_relaxed);
        while (idx != INVALID && count < N) {
            idx = nodes_[idx].next.load(std::memory_order_relaxed);
            ++count;
        }
        return count;
    }

    [[nodiscard]] constexpr size_t pool_size() const noexcept { return N; }

private:
    static constexpr uint32_t INVALID = UINT32_MAX;

    struct alignas(64) Node {
        std::atomic<uint32_t> next{INVALID};
        alignas(alignof(T)) std::byte storage[sizeof(T)];
    };

    std::array<Node, N> nodes_;
    alignas(64) std::atomic<uint32_t> free_head_{0};
};

}  // namespace hft

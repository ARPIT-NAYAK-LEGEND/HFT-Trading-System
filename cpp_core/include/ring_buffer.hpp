#pragma once

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <optional>
#include <type_traits>

namespace hft {

/// Lock-free Single-Producer Single-Consumer (SPSC) ring buffer.
/// Capacity must be a power of 2 (compile-time enforced).
/// Cache-line aligned head/tail to prevent false sharing.
template <typename T, size_t Capacity>
class RingBuffer {
    static_assert((Capacity & (Capacity - 1)) == 0,
                  "RingBuffer capacity must be a power of 2");
    static_assert(Capacity > 0, "RingBuffer capacity must be > 0");
    static_assert(std::is_trivially_copyable_v<T>,
                  "RingBuffer element type must be trivially copyable");

public:
    RingBuffer() noexcept = default;

    // Non-copyable, non-movable (shared between threads)
    RingBuffer(const RingBuffer&) = delete;
    RingBuffer& operator=(const RingBuffer&) = delete;

    /// Producer: push one element. Returns false if full.
    bool push(const T& item) noexcept {
        const size_t head = head_.load(std::memory_order_relaxed);
        const size_t next = (head + 1) & MASK;

        if (next == tail_.load(std::memory_order_acquire)) {
            return false;  // Full — never block
        }

        buffer_[head] = item;
        head_.store(next, std::memory_order_release);
        return true;
    }

    /// Consumer: pop one element. Returns false if empty.
    bool pop(T& item) noexcept {
        const size_t tail = tail_.load(std::memory_order_relaxed);

        if (tail == head_.load(std::memory_order_acquire)) {
            return false;  // Empty — never block
        }

        item = buffer_[tail];
        tail_.store((tail + 1) & MASK, std::memory_order_release);
        return true;
    }

    /// Consumer: peek without consuming
    [[nodiscard]] bool peek(T& item) const noexcept {
        const size_t tail = tail_.load(std::memory_order_relaxed);

        if (tail == head_.load(std::memory_order_acquire)) {
            return false;
        }

        item = buffer_[tail];
        return true;
    }

    /// Producer: batch push. Returns number of items pushed.
    size_t push_batch(const T* items, size_t count) noexcept {
        size_t pushed = 0;
        for (size_t i = 0; i < count; ++i) {
            if (!push(items[i])) break;
            ++pushed;
        }
        return pushed;
    }

    /// Consumer: batch pop. Returns number of items popped.
    size_t pop_batch(T* items, size_t max_count) noexcept {
        size_t popped = 0;
        for (size_t i = 0; i < max_count; ++i) {
            if (!pop(items[i])) break;
            ++popped;
        }
        return popped;
    }

    /// Current number of items (approximate — racy between threads)
    [[nodiscard]] size_t size() const noexcept {
        const size_t head = head_.load(std::memory_order_relaxed);
        const size_t tail = tail_.load(std::memory_order_relaxed);
        return (head - tail) & MASK;
    }

    [[nodiscard]] constexpr size_t capacity() const noexcept {
        return Capacity - 1;  // One slot reserved for full detection
    }

    [[nodiscard]] bool empty() const noexcept {
        return head_.load(std::memory_order_relaxed) ==
               tail_.load(std::memory_order_relaxed);
    }

    [[nodiscard]] bool full() const noexcept {
        const size_t head = head_.load(std::memory_order_relaxed);
        const size_t next = (head + 1) & MASK;
        return next == tail_.load(std::memory_order_relaxed);
    }

private:
    static constexpr size_t MASK = Capacity - 1;

    // Cache-line separated to prevent false sharing between producer/consumer
    alignas(64) std::atomic<size_t> head_{0};
    alignas(64) std::atomic<size_t> tail_{0};
    alignas(64) std::array<T, Capacity> buffer_{};
};

}  // namespace hft

#pragma once

#include "ring_buffer.hpp"

#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <fcntl.h>
#include <string>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

namespace hft {

/// POSIX shared memory IPC with template-based ring buffer.
/// Named regions for multi-process communication.
/// RAII cleanup on destruction.
template <typename T, size_t Capacity = 4096>
class ShmRingBuffer {
    static_assert((Capacity & (Capacity - 1)) == 0,
                  "SHM ring buffer capacity must be a power of 2");

public:
    ShmRingBuffer() noexcept = default;

    ~ShmRingBuffer() noexcept {
        close();
    }

    // Non-copyable
    ShmRingBuffer(const ShmRingBuffer&) = delete;
    ShmRingBuffer& operator=(const ShmRingBuffer&) = delete;

    // Movable
    ShmRingBuffer(ShmRingBuffer&& other) noexcept
        : name_(std::move(other.name_)), ptr_(other.ptr_),
          is_owner_(other.is_owner_), fd_(other.fd_) {
        other.ptr_ = nullptr;
        other.fd_ = -1;
        other.is_owner_ = false;
    }

    ShmRingBuffer& operator=(ShmRingBuffer&& other) noexcept {
        if (this != &other) {
            close();
            name_ = std::move(other.name_);
            ptr_ = other.ptr_;
            is_owner_ = other.is_owner_;
            fd_ = other.fd_;
            other.ptr_ = nullptr;
            other.fd_ = -1;
            other.is_owner_ = false;
        }
        return *this;
    }

    /// Create a new named SHM region (producer)
    [[nodiscard]] bool create(const std::string& name) noexcept {
        name_ = name;
        is_owner_ = true;

        // Remove any existing region
        shm_unlink(name.c_str());

        fd_ = shm_open(name.c_str(), O_CREAT | O_RDWR | O_EXCL, 0666);
        if (fd_ < 0) return false;

        size_t shm_size = sizeof(SharedRegion);
        if (ftruncate(fd_, static_cast<off_t>(shm_size)) != 0) {
            ::close(fd_);
            shm_unlink(name.c_str());
            fd_ = -1;
            return false;
        }

        void* addr = mmap(nullptr, shm_size, PROT_READ | PROT_WRITE,
                          MAP_SHARED, fd_, 0);
        if (addr == MAP_FAILED) {
            ::close(fd_);
            shm_unlink(name.c_str());
            fd_ = -1;
            return false;
        }

        // Placement-new the shared region
        ptr_ = new (addr) SharedRegion();
        return true;
    }

    /// Open an existing named SHM region (consumer)
    [[nodiscard]] bool open(const std::string& name) noexcept {
        name_ = name;
        is_owner_ = false;

        fd_ = shm_open(name.c_str(), O_RDWR, 0666);
        if (fd_ < 0) return false;

        size_t shm_size = sizeof(SharedRegion);
        void* addr = mmap(nullptr, shm_size, PROT_READ | PROT_WRITE,
                          MAP_SHARED, fd_, 0);
        if (addr == MAP_FAILED) {
            ::close(fd_);
            fd_ = -1;
            return false;
        }

        ptr_ = static_cast<SharedRegion*>(addr);
        return true;
    }

    /// Write an item to the SHM ring buffer
    [[nodiscard]] bool write(const T& item) noexcept {
        if (!ptr_) return false;
        return ptr_->buffer.push(item);
    }

    /// Read an item from the SHM ring buffer
    [[nodiscard]] bool read(T& item) noexcept {
        if (!ptr_) return false;
        return ptr_->buffer.pop(item);
    }

    /// Close and cleanup
    void close() noexcept {
        if (ptr_) {
            munmap(ptr_, sizeof(SharedRegion));
            ptr_ = nullptr;
        }
        if (fd_ >= 0) {
            ::close(fd_);
            fd_ = -1;
        }
        if (is_owner_ && !name_.empty()) {
            shm_unlink(name_.c_str());
            is_owner_ = false;
        }
    }

    [[nodiscard]] bool is_open() const noexcept { return ptr_ != nullptr; }
    [[nodiscard]] const std::string& name() const noexcept { return name_; }

    [[nodiscard]] size_t size() const noexcept {
        return ptr_ ? ptr_->buffer.size() : 0;
    }

    [[nodiscard]] bool empty() const noexcept {
        return ptr_ ? ptr_->buffer.empty() : true;
    }

private:
    struct SharedRegion {
        RingBuffer<T, Capacity> buffer;
    };

    std::string name_;
    SharedRegion* ptr_ = nullptr;
    bool is_owner_ = false;
    int fd_ = -1;
};

}  // namespace hft

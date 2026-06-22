# ─── Stage 1: Build ────────────────────────────────────────────────────────────
FROM ubuntu:22.04 AS builder

RUN apt-get update && apt-get install -y \
    build-essential \
    cmake \
    ninja-build \
    libboost-all-dev \
    git \
    python3 \
    python3-pip \
    python3-dev \
    && rm -rf /var/lib/apt/lists/*

# Install nanobind
RUN pip3 install nanobind

WORKDIR /build
COPY CMakeLists.txt .
COPY cpp_core/ cpp_core/

# Build Release + Python bindings
RUN cmake -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DHFT_BUILD_TESTS=ON \
    -DHFT_BUILD_BINDINGS=ON \
    -B /build/out \
    /build

RUN cmake --build /build/out --parallel $(nproc)

# ─── Stage 2: Test runner ──────────────────────────────────────────────────────
FROM builder AS tester
WORKDIR /build/out
RUN ctest --output-on-failure -V

# ─── Stage 3: Runtime (minimal) ───────────────────────────────────────────────
FROM ubuntu:22.04 AS runtime
RUN apt-get update && apt-get install -y \
    libstdc++6 \
    libboost-system1.74.0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=builder /build/out/cppcore*.so /app/

LABEL org.opencontainers.image.title="HFT C++ Core"
LABEL org.opencontainers.image.version="2.0.0"

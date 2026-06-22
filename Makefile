.PHONY: all build clean test test-cpp test-python lint format run backtest

# Build Variables
BUILD_DIR := build
CMAKE_FLAGS := -DCMAKE_BUILD_TYPE=Release

all: build test

build:
	@echo "Building C++ Core..."
	mkdir -p $(BUILD_DIR)
	cd $(BUILD_DIR) && cmake -G Ninja $(CMAKE_FLAGS) ..
	cd $(BUILD_DIR) && ninja

clean:
	@echo "Cleaning project..."
	rm -rf $(BUILD_DIR)
	rm -rf .pytest_cache/
	rm -rf __pycache__/
	find . -type d -name __pycache__ -exec rm -rf {} +
	rm -f *.so
	rm -rf data/ticks/* data/cache/*

test-cpp: build
	@echo "Running C++ Unit Tests..."
	cd $(BUILD_DIR) && ctest --output-on-failure

test-python:
	@echo "Running Python Unit Tests..."
	python3 -m pytest tests/ -v

test: test-cpp test-python

lint:
	@echo "Linting Python code..."
	flake8 python/ tests/
	mypy python/

format:
	@echo "Formatting Python code..."
	black python/ tests/

run: build
	@echo "Running Live Trading Engine..."
	python3 -m python.engine.main --config infra/configs/config.yaml

backtest:
	@echo "Running Backtest Engine..."
	./scripts/run_backtest.sh

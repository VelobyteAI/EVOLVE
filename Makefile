PYTHON ?= python3
BUILD ?= $(CURDIR)/build

.PHONY: demo install test native formal verify benchmark benchmark-store controller
demo:
	$(PYTHON) -m verified_serving demo --replicas 2 --migrate --drafter suffix

install:
	$(PYTHON) -m pip install .

test:
	$(PYTHON) -m unittest discover -v

native:
	$(MAKE) -C native/index BUILD="$(BUILD)" test

controller:
	BUILD="$(BUILD)" bash tools/build-controller.sh

formal:
	$(PYTHON) -m verified_serving check --formal --reference-test

verify: native formal
	VS_INDEX="$(BUILD)/libvs_index.so" VS_MATCHER_RUST="$(BUILD)/matcher-rust" $(PYTHON) -m unittest discover -v

benchmark: native
	VS_INDEX="$(BUILD)/libvs_index.so" VS_MATCHER_RUST="$(BUILD)/matcher-rust" $(PYTHON) -m benchmarks.index

benchmark-store:
	$(PYTHON) -m benchmarks.persistent

export PYTHONPATH := $(CURDIR)/framework:$(PYTHONPATH)
PYTHON ?= python3
BUILD ?= $(CURDIR)/build

.PHONY: lint demo install test native formal verify benchmark benchmark-store controller
lint:
	$(PYTHON) -m tools.lint

demo:
	$(PYTHON) -m evolve demo --replicas 2 --migrate --drafter suffix

install:
	$(PYTHON) -m pip install .

test:
	$(PYTHON) -m unittest discover -s framework -t framework -v

native:
	$(MAKE) -C framework/native/index BUILD="$(BUILD)" test

controller:
	BUILD="$(BUILD)" bash framework/tools/build-controller.sh

formal:
	$(PYTHON) -m evolve check --formal --reference-test

verify: lint native formal
	VS_INDEX="$(BUILD)/libvs_index.so" VS_MATCHER_RUST="$(BUILD)/matcher-rust" $(PYTHON) -m unittest discover -s framework -t framework -v

benchmark: native
	VS_INDEX="$(BUILD)/libvs_index.so" VS_MATCHER_RUST="$(BUILD)/matcher-rust" $(PYTHON) -m benchmarks.index

benchmark-store:
	$(PYTHON) -m benchmarks.persistent

BUILD ?= $(CURDIR)/build
export PYTHONPATH := $(CURDIR)/framework:$(BUILD)/recorder:$(PYTHONPATH)
PYTHON ?= python3

.PHONY: lint demo install test native formal verify benchmark benchmark-store controller recorder check-framework
lint:
	$(PYTHON) -m tools.lint

demo:
	$(PYTHON) -m evolve demo --replicas 2 --migrate --drafter suffix

install:
	$(PYTHON) -m pip install .

recorder:
	$(PYTHON) setup.py build_ext --build-lib="$(BUILD)/recorder" --build-temp="$(BUILD)/objects"

test: recorder
	$(PYTHON) -m unittest discover -s framework/tests -t framework -v

native:
	$(MAKE) -C framework/native/index BUILD="$(BUILD)" test

controller:
	BUILD="$(BUILD)" bash framework/tools/build-controller.sh

formal:
	$(PYTHON) -m evolve check --formal --reference-test

verify: lint
	$(MAKE) check-framework

check-framework: recorder native formal
	VS_INDEX="$(BUILD)/libvs_index.so" VS_MATCHER_RUST="$(BUILD)/matcher-rust" $(PYTHON) -m unittest discover -s framework/tests -t framework -v

benchmark: native
	VS_INDEX="$(BUILD)/libvs_index.so" VS_MATCHER_RUST="$(BUILD)/matcher-rust" $(PYTHON) -m benchmarks.index

benchmark-store:
	$(PYTHON) -m benchmarks.persistent

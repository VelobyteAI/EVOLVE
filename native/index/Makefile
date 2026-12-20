BUILD ?= ../../build
RUSTC ?= rustc

.PHONY: all test
all: $(BUILD)/libvs_index.so $(BUILD)/matcher-rust

$(BUILD)/matcher-rust: ../rattle/matcher/src/main.rs
	mkdir -p $(BUILD)
	$(RUSTC) --edition=2021 -C opt-level=3 -D warnings $< -o $@

$(BUILD)/libvs_index.so: lib.rs
	mkdir -p $(BUILD)
	$(RUSTC) --edition=2021 --crate-type cdylib -C opt-level=3 -D warnings $< -o $@

test: all
	$(RUSTC) --edition=2021 --test -D warnings lib.rs -o $(BUILD)/index-tests
	$(BUILD)/index-tests

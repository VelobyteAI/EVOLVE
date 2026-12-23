#!/usr/bin/env bash
printf "(log)\n" > evolve.config
./evolve -L framework/scenarios/repeated/library admit openers 2>&1 | tail -n 150

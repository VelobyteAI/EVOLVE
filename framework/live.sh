#!/usr/bin/env bash
printf "(log)\n" > evolve.config
file=framework/scenarios/repeated/library/wrapped/proofs/Invariants.antt
cp "$file" /tmp/first
for form in 'g ghosts = record { both_open-ghosts = λ _. record { meant = ghosts.meant } }' 'g = record { both_open-ghosts = λ _. record { meant = g.ghosts.meant } }' 'g = record { both_open-ghosts = λ _. record { meant = g.meant } }' 'g ghosts = record { both_open-ghosts = record { meant = ghosts.meant } }'; do
  sed "s/^through g ghosts = .*/through $form/" /tmp/first > "$file"
  echo "@@ $form"
  ./evolve -L framework/scenarios/repeated/library admit wrapped 2>&1 | tail -n 45
done

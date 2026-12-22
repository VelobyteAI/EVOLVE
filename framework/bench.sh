./evolve build >/dev/null || exit 1
for g in crowded fanned; do s=$(date +%s%N); timeout 40 ./evolve -L framework/scenarios/$g/library ask -p framework/scenarios/$g/problem offers > $TMPDIR/o; e=$?; echo "$g: exit $e, $(( ($(date +%s%N)-s)/1000000 )) ms, unfinished $(grep -c unfinished $TMPDIR/o)"; done
for g in facts tuning composed; do p=framework/scenarios/$g/problem; [ -f $p ] || continue; s=$(date +%s%N); for i in 1 2 3 4 5 6 7 8 9 10; do ./evolve ask -p $p offers > $TMPDIR/r 2>&1; done; echo "ordinary $g: $(( ($(date +%s%N)-s)/10000000 )) ms each"; done
./evolve -L framework/scenarios/fanned/library admit fans | tail -1

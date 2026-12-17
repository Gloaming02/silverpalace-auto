#!/bin/sh
# Stop the collector cleanly after run N: card.stop makes the next pilot.check() between runs raise F8.
N=$1; OUT=E:/piastech/silverpalace-auto/shop-research/research/live/batch1.out; STOP=/c/Users/huz/Documents/SilverPalace-Auto/card.stop
until grep -q "^RUN $N " $OUT; do sleep 0.5; done
touch $STOP
until grep -qE "^(STOPPED|DONE)" $OUT; do sleep 3; done
rm -f $STOP
echo stopped after run $N

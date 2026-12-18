#!/bin/bash
# freeport.sh PORT: stop whatever listens on 127.0.0.1:PORT (by PID from ss), wait until free
for i in 1 2 3 4 5 6 7 8 9 10; do
  P=$(ss -ltnp 2>/dev/null | grep ":$1 " | grep -o 'pid=[0-9]*' | head -n 1 | cut -d= -f2)
  [ -z "$P" ] && exit 0
  kill $P 2>/dev/null; sleep 0.5
done

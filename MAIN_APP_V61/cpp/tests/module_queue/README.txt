Offline test of ModuleServer's credit-bounded entry queue (2026-12-16). Private port 6402. Build + run from MAIN_APP_V61/cpp:
  g++ -std=c++17 -O2 -Isrc/common tests/module_queue/test_mq.cpp build/libmon_common.a -lpthread -o /tmp/test_mq && /tmp/test_mq
New code: ALL PASS (1 credit = old behaviour: 1 received / 19 dropped; 16 credits: 16 of 16, 0 gaps; 20 published: 16 + 4 dropped).
Control on the old one-slot module_server.cpp: FAIL (16 credits: 7 received, 9 dropped).

# DF - `make` builds everything, `make test` runs every software check (no hardware needed).
CXX      ?= g++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -Wpedantic -Werror
INC      := -Iinclude -Itests -Isrc
BUILD    := build

# MAIN_APP_V6 (2026-12-02): no UHD here. The DF radio is the main application's V6Radio (cpp/src/sched/v6_radio.cpp,
# through rx_channelize_v6); the standalone UHD DF programs (df_scheduler, df_radio_check, df_x310_radio) are in
# ../legacy_stock/ and are not built.

PKT_HDR   := include/df_packets.hpp
SCHED_SRC := src/df_scheduler.cpp
SCHED_HDR := src/df_scheduler.hpp src/df_config.hpp src/df_radio.hpp src/df_channel.hpp $(PKT_HDR)

all: $(BUILD)/test_packets $(BUILD)/df_samples $(BUILD)/df_decode $(BUILD)/df_scheduler_test $(BUILD)/gnss_df_req $(BUILD)/imsi_df_req

# stage 1: packets
$(BUILD)/test_packets: tests/test_packets.cpp tests/sample_set.hpp $(PKT_HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) $(INC) $< -o $@
$(BUILD)/df_samples: tools/df_samples.cpp tests/sample_set.hpp $(PKT_HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) $(INC) $< -o $@
$(BUILD)/df_decode: tools/df_decode.cpp $(PKT_HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) $(INC) $< -o $@

# 2026-12-15: GNSS jamming / spoofing DF requests -> df_gate (src 1), bearings back to the GNSS window
$(BUILD)/gnss_df_req: gnss_df_req/main.cpp $(PKT_HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) $(INC) $< -o $@

# 2026-12-15: IMSI module alerts (JSON lines) -> df_gate (src 7)
$(BUILD)/imsi_df_req: imsi_df_req/main.cpp $(PKT_HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) $(INC) $< -o $@

# stage 2: scheduler test bench (test-pattern radio, tests only)
$(BUILD)/df_scheduler_test: tests/df_scheduler_test.cpp $(SCHED_SRC) $(SCHED_HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) $(INC) tests/df_scheduler_test.cpp $(SCHED_SRC) -o $@ -pthread

$(BUILD):
	mkdir -p $@

test: all
	@echo "=== C++ packet tests";          ./$(BUILD)/test_packets
	@echo "=== Python packet tests";       python3 -m unittest discover -s python/tests -p 'test_df_packets.py' -v
	@echo "=== C++ -> Python cross-check"; rm -rf $(BUILD)/xc && mkdir -p $(BUILD)/xc/cpp $(BUILD)/xc/py
	@./$(BUILD)/df_samples $(BUILD)/xc/cpp
	@python3 python/tests/crosscheck.py $(BUILD)/xc/cpp $(BUILD)/xc/py
	@echo "=== Python -> C++ decode";      ./$(BUILD)/df_decode $(BUILD)/xc/py/*.bin > $(BUILD)/xc/py_decoded.txt && echo "C++ decoded all Python-written packets: ok"
	@echo "=== Freq Scheduler end-to-end (test-pattern radio)"; python3 -m unittest discover -s python/tests -p 'test_scheduler_e2e.py' -v

clean:
	rm -rf $(BUILD)

.PHONY: all test clean

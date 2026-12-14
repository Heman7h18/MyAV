# TEST ONLY: synthetic IQ / synthetic radio / stub scheduler. Nothing here is linked into the product
# (mon_scheduler / mon_supervisor / mon_dashboard). Reference numbers in golden/ come from the Python originals.
set(GOLDEN "${CMAKE_CURRENT_SOURCE_DIR}/golden")
add_executable(test_plan_golden test_plan_golden.cpp)
target_link_libraries(test_plan_golden PRIVATE mon_common)
target_compile_definitions(test_plan_golden PRIVATE GOLDEN_DIR="${GOLDEN}")
add_executable(test_pipeline test_pipeline.cpp)
target_link_libraries(test_pipeline PRIVATE mon_common)
add_executable(test_stub_scheduler test_stub_scheduler.cpp)
add_executable(test_supervisor test_supervisor.cpp)
add_executable(write_signals write_signals.cpp)
add_test(NAME plan_matches_python COMMAND test_plan_golden)
add_test(NAME pipeline_end_to_end COMMAND test_pipeline)
add_test(NAME supervisor_restarts COMMAND test_supervisor $<TARGET_FILE:mon_supervisor> $<TARGET_FILE:test_stub_scheduler>)

# DF integration (2026-11-25): mon_scheduler's own code on a TEST RADIO (tests only; never part of the product)
add_executable(mon_scheduler_testradio df/test_radio_main.cpp)
target_link_libraries(mon_scheduler_testradio PRIVATE mon_app mon_common)

# MAIN_APP_V6 (2026-12-02): DF lane alignment of V6Radio (no time / frame index in the v6 IQ)
add_executable(test_v6_align v6/test_v6_align.cpp)
target_include_directories(test_v6_align PRIVATE ${CMAKE_SOURCE_DIR}/src/sched)
target_link_libraries(test_v6_align PRIVATE mon_common)
add_test(NAME v6_df_alignment COMMAND test_v6_align)

# HARDWARE TOOL (MAIN_APP_V6): V6Radio's DF path on the real USRP through rx_channelize_v6 --mainapp (core stopped)
add_executable(df_probe v6/df_probe.cpp ${CMAKE_SOURCE_DIR}/src/sched/v6_radio.cpp)
target_include_directories(df_probe PRIVATE ${CMAKE_SOURCE_DIR}/src/sched "${ZMQ_INC}")
target_link_libraries(df_probe PRIVATE mon_common "${ZMQ_LIB}")
# MAIN_APP_V61 (2026-12-14): the v6.1 DF capture lined up by frame index, against fake_rx_channelize_v61.py
add_executable(df_ix_probe v6/df_ix_probe.cpp ${CMAKE_SOURCE_DIR}/src/sched/v6_radio.cpp)
target_include_directories(df_ix_probe PRIVATE ${CMAKE_SOURCE_DIR}/src/sched "${ZMQ_INC}")
target_link_libraries(df_ix_probe PRIVATE mon_common "${ZMQ_LIB}")

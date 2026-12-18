# CMake generated Testfile for 
# Source directory: /home/avgarde-imsi-2/MAIN_APP_V6/cpp/tests
# Build directory: /home/avgarde-imsi-2/MAIN_APP_V6/cpp/build/tests
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test(plan_matches_python "/home/avgarde-imsi-2/MAIN_APP_V6/cpp/build/tests/test_plan_golden")
set_tests_properties(plan_matches_python PROPERTIES  _BACKTRACE_TRIPLES "/home/avgarde-imsi-2/MAIN_APP_V6/cpp/tests/CMakeLists.txt;12;add_test;/home/avgarde-imsi-2/MAIN_APP_V6/cpp/tests/CMakeLists.txt;0;")
add_test(pipeline_end_to_end "/home/avgarde-imsi-2/MAIN_APP_V6/cpp/build/tests/test_pipeline")
set_tests_properties(pipeline_end_to_end PROPERTIES  _BACKTRACE_TRIPLES "/home/avgarde-imsi-2/MAIN_APP_V6/cpp/tests/CMakeLists.txt;13;add_test;/home/avgarde-imsi-2/MAIN_APP_V6/cpp/tests/CMakeLists.txt;0;")
add_test(supervisor_restarts "/home/avgarde-imsi-2/MAIN_APP_V6/cpp/build/tests/test_supervisor" "/home/avgarde-imsi-2/MAIN_APP_V6/cpp/build/mon_supervisor" "/home/avgarde-imsi-2/MAIN_APP_V6/cpp/build/tests/test_stub_scheduler")
set_tests_properties(supervisor_restarts PROPERTIES  _BACKTRACE_TRIPLES "/home/avgarde-imsi-2/MAIN_APP_V6/cpp/tests/CMakeLists.txt;14;add_test;/home/avgarde-imsi-2/MAIN_APP_V6/cpp/tests/CMakeLists.txt;0;")
add_test(v6_df_alignment "/home/avgarde-imsi-2/MAIN_APP_V6/cpp/build/tests/test_v6_align")
set_tests_properties(v6_df_alignment PROPERTIES  _BACKTRACE_TRIPLES "/home/avgarde-imsi-2/MAIN_APP_V6/cpp/tests/CMakeLists.txt;24;add_test;/home/avgarde-imsi-2/MAIN_APP_V6/cpp/tests/CMakeLists.txt;0;")

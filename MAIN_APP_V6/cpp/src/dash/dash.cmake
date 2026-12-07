# Qt dashboard target (owned by the dashboard author). Included from ../../CMakeLists.txt.
set(MON_DASH_DIR "${CMAKE_CURRENT_LIST_DIR}")
find_package(Qt5 COMPONENTS Widgets Network REQUIRED)
set(CMAKE_AUTOMOC ON)
add_executable(mon_dashboard ${MON_DASH_DIR}/main.cpp ${MON_DASH_DIR}/dashboard.cpp ${MON_DASH_DIR}/dashboard.h
               ${MON_DASH_DIR}/df_panel.cpp ${MON_DASH_DIR}/df_panel.h)
target_include_directories(mon_dashboard PRIVATE ${MON_DASH_DIR}/../common)   # protocol.hpp only (ports); no link to mon_common
target_include_directories(mon_dashboard PRIVATE ${MON_DASH_DIR}/../../../DF/include)   # DF packet format (header only) for the DF panel
target_link_libraries(mon_dashboard PRIVATE Qt5::Widgets Qt5::Network)

# TEST ONLY: synthetic feed producer for the dashboard (never part of the product; plain C++ + POSIX sockets)
add_executable(dash_feed_fixture ${MON_DASH_DIR}/fixture/feed_fixture.cpp)
target_include_directories(dash_feed_fixture PRIVATE ${MON_DASH_DIR}/../common)
find_package(Threads REQUIRED)
target_link_libraries(dash_feed_fixture PRIVATE Threads::Threads)

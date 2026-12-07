// Minimal POSIX TCP helpers shared by the module buffer server, the dashboard feed and the reference module.
#pragma once
#include <cstddef>
#include <string>

namespace mon {
int tcp_listen_local(int port);                         // 127.0.0.1:port, SO_REUSEADDR; -1 on error
int tcp_connect_local(const std::string& host, int port);   // -1 on error
bool send_all(int fd, const void* p, size_t n);         // MSG_NOSIGNAL; false on error/closed
bool recv_all(int fd, void* p, size_t n);               // false on error/closed
void close_fd(int fd);
}  // namespace mon

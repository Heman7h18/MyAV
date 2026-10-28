// zmq_msgsize_test.cpp -- ZMQ PUB->SUB loopback throughput vs message size, high-water mark and I/O threads (2 publishers
// at 640 MB/s each = 2 chains at 40 MS/s). Evidence for v5::msg_floats_for (v5_emit.hpp). Local only, 2026-10-28.
// g++ -O2 -std=c++14 zmq_msgsize_test.cpp -o zt -I$R/include -L$R/lib -lzmq -lpthread -Wl,-rpath,$R/lib && ./zt 5824 32 1 && ./zt 46592 32 1
#include <zmq.h>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <vector>
int main(int c, char** v){ size_t msg=atol(v[1]); int hwm=atoi(v[2]), io=atoi(v[3]); double rate=640e6; // bytes/s per pub
 void* ctx=zmq_ctx_new(); zmq_ctx_set(ctx, ZMQ_IO_THREADS, io);
 std::atomic<bool> run{true}; std::atomic<unsigned long long> rx{0}, tx{0};
 std::vector<std::thread> th;
 for(int k=0;k<2;k++){ int port=48100+k;
  th.emplace_back([&,port]{ void* s=zmq_socket(ctx,ZMQ_SUB); char a[64]; sprintf(a,"tcp://127.0.0.1:%d",port); int to=100; zmq_setsockopt(s,ZMQ_RCVTIMEO,&to,4);
    zmq_setsockopt(s,ZMQ_RCVHWM,&hwm,4); zmq_setsockopt(s,ZMQ_SUBSCRIBE,"",0); zmq_connect(s,a); std::vector<char> m(msg*4+64);
    while(run){int r=zmq_recv(s,m.data(),m.size(),0); if(r>0) rx+=r;} zmq_close(s);});
  th.emplace_back([&,port]{ void* s=zmq_socket(ctx,ZMQ_PUB); int lin=0; zmq_setsockopt(s,ZMQ_SNDHWM,&hwm,4); zmq_setsockopt(s,ZMQ_LINGER,&lin,4); char a[64]; sprintf(a,"tcp://127.0.0.1:%d",port); zmq_bind(s,a);
    std::this_thread::sleep_for(std::chrono::milliseconds(300)); std::vector<float> b(msg,0.f); auto t0=std::chrono::steady_clock::now(); unsigned long long sent=0;
    while(run){ double el=std::chrono::duration<double>(std::chrono::steady_clock::now()-t0).count(); if(sent < el*rate){ zmq_send(s,b.data(),msg*4,ZMQ_DONTWAIT); sent+=msg*4; tx+=msg*4;} else std::this_thread::sleep_for(std::chrono::microseconds(200)); }
    zmq_close(s);}); }
 std::this_thread::sleep_for(std::chrono::milliseconds(300)); unsigned long long r0=rx, t0=tx; std::this_thread::sleep_for(std::chrono::seconds(4));
 double r=(rx-r0)/4.0, t=(tx-t0)/4.0; run=false; for(auto&x:th) x.join(); zmq_ctx_term(ctx);
 printf("msg %6zu floats (%5.0f kB) hwm %5d io %d: offered %.2f GB/s, received %.2f GB/s (%.0f %%)\n", msg, msg*4/1024.0, hwm, io, t/1e9, r/1e9, 100*r/t); }

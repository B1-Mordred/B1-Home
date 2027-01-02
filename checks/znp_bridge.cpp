// Run on a development host: c++ -std=c++17 checks/znp_bridge.cpp -o /tmp/znp-test && /tmp/znp-test
#include "../app/nodes/znp_bridge.h"
#include <algorithm>
#include <cassert>
#include <cstring>
#include <iostream>
#include <string>

using namespace b1_znp;

// The radio receives and emits only fragments, including binary NULs.
struct FakeUART {
  std::string input, output;
  int write(char *p, int size) {
    int n = std::min(size, 3);
    output.append(p, n);
    return n;
  }
  int read(char *p, int size) {
    int n = std::min({size, int(input.size()), 2});
    memcpy(p, input.data(), n);
    input.erase(0, n);
    return n;
  }
};

int main(int argc, char **) {
  Lease auth;
  auth.heartbeat(7, 1000);
  auth.renew(8, 1001);
  assert(!auth.active(1001));
  auth.heartbeat(8, 2000);
  auth.renew(7, 2100);
  auth.renew(7, 2200);
  assert(auth.active(12099) && !auth.active(12100));
  auth.heartbeat(9, UINT32_MAX-40);
  auth.renew(9, UINT32_MAX-30);
  assert(auth.active(20) && !auth.active(10000));
  auth.heartbeat(10, 35000);
  auth.stop();
  auth.renew(10, 35001);
  assert(!auth.active(35002));
  auto loopback = htonl(INADDR_LOOPBACK);
  int server = listen_on(0, loopback);
  assert(server >= 0);
  sockaddr_in target{};
  socklen_t len = sizeof(target);
  assert(getsockname(server, reinterpret_cast<sockaddr *>(&target), &len) == 0);
  int client = -1;
  Session session;
  FakeUART radio;
  std::string ping("\xfe\x00\x21\x01\x20", 5);
  std::string pong("\xfe\x02\x61\x01\x01\x00\x63", 7);
  if (argc > 1) {
    // Optional interoperability probe with zigbee-herdsman's real TCP client.
    std::cout << ntohs(target.sin_port) << std::endl;
    for (int i = 0; i < 10000; ++i) {
      assert(accept_one(server, client, loopback));
      if (client >= 0) {
        assert(session.pump(client, i, radio));
        if (radio.output == ping) {
          radio.input = pong;
          radio.output.clear();
        }
        if (received == pong.size()) return 0;
      }
      usleep(1000);
    }
    return 1;
  }
  auto connect_peer = [&]() {
    int peer = socket(AF_INET, SOCK_STREAM, 0);
    assert(peer >= 0 && connect(peer, reinterpret_cast<sockaddr *>(&target), len) == 0);
    return peer;
  };
  int wrong = connect_peer();
  assert(accept_one(server, client, htonl(0x7f000002)) && client == -1);
  close(wrong);
  int peer = connect_peer();
  assert(accept_one(server, client, loopback) && client >= 0);
  int second = connect_peer();
  int original = client;
  assert(accept_one(server, client, loopback) && client == original);
  char bytes[128];
  assert(recv(second, bytes, sizeof(bytes), 0) == 0);
  close(second);
  std::string request, reply, response;
  for (int i = 0; i < 257; ++i) { request += ping; reply += pong; }
  radio.input = reply;
  assert(send(peer, request.data(), request.size(), 0) == int(request.size()));
  assert(nonblocking(peer));
  for (int i = 0; i < 3000 && (response != reply || radio.output != request); ++i) {
    assert(session.pump(client, i, radio));
    int count = recv(peer, bytes, sizeof(bytes), 0);
    if (count > 0) response.append(bytes, count);
    usleep(100);
  }
  assert(response == reply && radio.output == request && sent == request.size() && received == reply.size());
  close(peer);
  assert(!session.pump(client, 3001, radio));
  close(client);
  close(server);
  Pending pending{};
  auto source = [](char *, int) { return 7; };
  auto stalled = [](char *, int) { return 0; };
  assert(pending.step(200, source, stalled, sent));
  assert(!pending.step(1700, source, stalled, sent));
}

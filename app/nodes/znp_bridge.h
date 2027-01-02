#pragma once
// One Z-Stack network processor on UART2. The TCP stream is raw ZNP.
// Only the registered B1 host on a trusted LAN may use it. No device discovery
// input, telnet negotiation, logs, command parser or firmware upload on this port.
#include <atomic>
#include <cstdint>
#include <cerrno>
#include <fcntl.h>
#include <unistd.h>
#ifdef ESP_PLATFORM
#include "driver/uart.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "lwip/inet.h"
#else
#include <arpa/inet.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#endif

namespace b1_znp {
enum Mode : uint32_t { LOCKED, LISTENING, LINKED, FAULT };
inline std::atomic<uint32_t> mode{LOCKED}, received{0}, sent{0}, errors{0};

// Only the ESPHome thread updates challenges. ZNP and IR independently
// consume their tickets so learning never interrupts a live coordinator.
struct Lease {
  uint32_t current{}, previous{}, stamp{};
  std::atomic<uint32_t> granted{0};
  void heartbeat(uint32_t nonce, uint32_t now) {
    previous = now - stamp <= 1500 ? current : 0;
    current = nonce;
    stamp = now;
  }
  void stop() {
    current = previous = 0;
    granted.store(0);
  }
  void renew(uint32_t nonce, uint32_t now) {
    if (!nonce || (nonce != current && nonce != previous) || now - stamp > 2000) return;
    previous = current = 0;
    granted.store(now);
  }
  bool active(uint32_t now) {
    uint32_t grant = granted.load();
    if (!grant) return false;
    if (static_cast<int32_t>(now - grant) < 10000) return true;
    granted.compare_exchange_strong(grant, 0);
    return false;
  }
};
inline Lease lease;

inline bool nonblocking(int fd) {
  return fcntl(fd, F_SETFL, O_NONBLOCK) == 0;
}

inline int listen_on(uint16_t port, uint32_t local = INADDR_ANY) {
  int fd = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (fd < 0) return -1;
  sockaddr_in address{};
  address.sin_family = AF_INET;
  address.sin_addr.s_addr = local;
  address.sin_port = htons(port);
  int yes = 1;
  setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));
  if (nonblocking(fd) && bind(fd, reinterpret_cast<sockaddr *>(&address), sizeof(address)) == 0 &&
      listen(fd, 1) == 0) return fd;
  close(fd);
  return -1;
}

inline bool again() {
  return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR;
}

// Do not queue a second session for later. Even an allowed peer must reconnect.
inline bool accept_one(int server, int &client, uint32_t allowed) {
  sockaddr_in peer{};
  socklen_t len = sizeof(peer);
  int fd = accept(server, reinterpret_cast<sockaddr *>(&peer), &len);
  if (fd < 0) return again();
  if (client >= 0 || !allowed || peer.sin_addr.s_addr != allowed || !nonblocking(fd)) {
    close(fd);
    return true;
  }
  int yes = 1, idle = 10, interval = 3, probes = 3;
  setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &yes, sizeof(yes));
  setsockopt(fd, SOL_SOCKET, SO_KEEPALIVE, &yes, sizeof(yes));
  setsockopt(fd, IPPROTO_TCP, TCP_KEEPIDLE, &idle, sizeof(idle));
  setsockopt(fd, IPPROTO_TCP, TCP_KEEPINTVL, &interval, sizeof(interval));
  setsockopt(fd, IPPROTO_TCP, TCP_KEEPCNT, &probes, sizeof(probes));
  client = fd;
  return true;
}

// Keep unconsumed bytes in each direction across short writes. A persistent
// stall closes the connection instead of skipping bytes in a binary frame.
struct Pending {
  char data[512];
  int offset{}, size{};
  uint32_t last{};
  template<class Read, class Write>
  bool step(uint32_t now, Read read, Write write, std::atomic<uint32_t> &counter) {
    if (!size) {
      size = read(data, sizeof(data));
      if (size <= 0) return size == 0;
      offset = 0;
      last = now;
    }
    int n = write(data + offset, size);
    if (n < 0 || n > size) return false;
    if (!n) return now - last < 1500;
    counter += n;
    offset += n;
    size -= n;
    last = now;
    return true;
  }
};

struct Session {
  Pending to_uart{}, to_peer{};
  template<class Radio>
  bool pump(int fd, uint32_t now, Radio &radio) {
    return to_uart.step(now, [fd](char *buf, int len) {
      int n = recv(fd, buf, len, 0);
      if (n < 0 && again()) return 0;
      return n > 0 ? n : -1;
    }, [&radio](char *buf, int len) { return radio.write(buf, len); }, sent) &&
    to_peer.step(now, [&radio](char *buf, int len) { return radio.read(buf, len); },
      [fd](char *buf, int len) {
        int n = send(fd, buf, len, 0);
        return n < 0 && again() ? 0 : n;
      }, received);
  }
};

#ifdef ESP_PLATFORM
inline uint32_t clock_ms() { return static_cast<uint32_t>(esp_timer_get_time() / 1000); }
inline void heartbeat(uint32_t nonce) { lease.heartbeat(nonce, clock_ms()); }
inline void renew(uint32_t nonce) { lease.renew(nonce, clock_ms()); }
inline void stop() { lease.stop(); }

struct Radio {
  QueueHandle_t events{};
  bool init() {
    uart_config_t cfg{};
    cfg.baud_rate = 115200;
    cfg.data_bits = UART_DATA_8_BITS;
    cfg.parity = UART_PARITY_DISABLE;
    cfg.stop_bits = UART_STOP_BITS_1;
    cfg.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
    cfg.source_clk = UART_SCLK_DEFAULT;
    return uart_param_config(UART_NUM_2, &cfg) == ESP_OK &&
      uart_set_pin(UART_NUM_2, 17, 16, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE) == ESP_OK &&
      uart_driver_install(UART_NUM_2, 8192, 0, 32, &events, 0) == ESP_OK;
  }
  void clear() {
    uart_flush_input(UART_NUM_2);
    xQueueReset(events);
  }
  bool healthy() {
    uart_event_t event;
    while (xQueueReceive(events, &event, 0) == pdTRUE)
      if (event.type != UART_DATA) return false;
    return true;
  }
  int read(char *buf, int len) { return uart_read_bytes(UART_NUM_2, buf, len, 0); }
  int write(char *buf, int len) { return uart_tx_chars(UART_NUM_2, buf, len); }
};

inline uint32_t host;
inline uint16_t listen_port;
inline void worker(void *) {
  Radio radio;
  if (!radio.init()) {
    mode = FAULT;
    ++errors;
    vTaskDelete(nullptr);
    return;
  }
  int server = -1, client = -1;
  Session session{};
  auto disconnect = [&]() {
    if (client >= 0) close(client);
    client = -1;
    session = {};
    radio.clear();
  };
  for (;;) {
    if (!lease.active(clock_ms())) {
      if (server >= 0) {
        disconnect();
        close(server);
        server = -1;
      }
      mode = LOCKED;
      vTaskDelay(pdMS_TO_TICKS(100));
      continue;
    }
    if (server < 0) server = listen_on(listen_port);
    bool opening = client < 0;
    if (server < 0 || !accept_one(server, client, host)) {
      ++errors;
      mode = FAULT;
      disconnect();
      if (server >= 0) close(server);
      server = -1;
      vTaskDelay(pdMS_TO_TICKS(1000));
      continue;
    }
    if (client >= 0) {
      if (opening) radio.clear();
      if (!radio.healthy() || !session.pump(client, clock_ms(), radio)) {
        ++errors;
        disconnect();
      }
    }
    mode = client >= 0 ? LINKED : LISTENING;
    vTaskDelay(client >= 0 ? 1 : pdMS_TO_TICKS(25));
  }
}

inline void begin(const char *b1, uint16_t port) {
  host = inet_addr(b1);
  listen_port = port;
  if (!host || host == INADDR_NONE || xTaskCreate(worker, "b1-znp", 6144, nullptr, 3, nullptr) != pdPASS) {
    mode = FAULT;
    ++errors;
  }
}
#endif
}  // namespace b1_znp

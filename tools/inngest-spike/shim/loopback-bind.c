// loopback-bind.dylib: keeps every listening socket of the process it is injected into on loopback.
//
// Why: `inngest start` 1.53.0 binds its HTTP API to --host, but its connect gateway (8289) and its two internal gRPC
// servers (50052, 50053) to the wildcard address, with no flag to change it (the -ip flags only set the address
// advertised to peers). This shim interposes bind(2): a wildcard IPv4 address becomes 127.0.0.1, a wildcard IPv6
// address becomes ::ffff:127.0.0.1 (the dual-stack socket then answers on 127.0.0.1 only). Any other address is
// left as is. Loaded by bin/inngest-spike-server through DYLD_INSERT_LIBRARIES; build: scripts/install.sh --apply.
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <string.h>

static int lb_bind(int fd, const struct sockaddr *addr, socklen_t len) {
  if (addr && addr->sa_family == AF_INET && len >= (socklen_t)sizeof(struct sockaddr_in)) {
    struct sockaddr_in a;
    memcpy(&a, addr, sizeof a);
    if (a.sin_addr.s_addr == htonl(INADDR_ANY)) {
      a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
      return bind(fd, (struct sockaddr *)&a, sizeof a);
    }
  } else if (addr && addr->sa_family == AF_INET6 && len >= (socklen_t)sizeof(struct sockaddr_in6)) {
    struct sockaddr_in6 a;
    memcpy(&a, addr, sizeof a);
    if (IN6_IS_ADDR_UNSPECIFIED(&a.sin6_addr)) {
      int off = 0;
      setsockopt(fd, IPPROTO_IPV6, IPV6_V6ONLY, &off, sizeof off);
      inet_pton(AF_INET6, "::ffff:127.0.0.1", &a.sin6_addr);
      return bind(fd, (struct sockaddr *)&a, sizeof a);
    }
  }
  return bind(fd, addr, len);
}

__attribute__((used)) static struct { const void *replacement; const void *replacee; } interposers[]
  __attribute__((section("__DATA,__interpose"))) = { { (const void *)lb_bind, (const void *)bind } };

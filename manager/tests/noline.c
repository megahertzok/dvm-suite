// SPDX-License-Identifier: MIT
// A pseudo-terminal has no modem control lines, and dvmhost will not open a port
// without them. Preloaded by test_hat.py only: answer that one query with "fine".
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdarg.h>
#include <sys/ioctl.h>
int ioctl(int fd, unsigned long req, ...) {
  va_list a; va_start(a, req); void *p = va_arg(a, void *); va_end(a);
  if (req == TIOCMGET) { *(int *)p = 0; return 0; }
  if (req == TIOCMSET) return 0;
  return ((int (*)(int, unsigned long, void *))dlsym(RTLD_NEXT, "ioctl"))(fd, req, p);
}

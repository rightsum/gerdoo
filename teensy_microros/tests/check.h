// Minimal host test harness for the firmware's pure modules (teensy_microros/rt). Run: make host-test
#pragma once
#include <cstdio>
#include <functional>
#include <string>
#include <vector>

struct TestCase { const char *name; std::function<void()> fn; };
inline std::vector<TestCase> &test_registry() { static std::vector<TestCase> r; return r; }
inline int &test_failures() { static int f = 0; return f; }

struct TestAdd { TestAdd(const char *n, std::function<void()> f) { test_registry().push_back({n, f}); } };
#define TEST(name) static void test_##name(); static TestAdd add_##name(#name, test_##name); static void test_##name()
#define CHECK(c) do { if (!(c)) { std::printf("  %s:%d CHECK(%s) failed\n", __FILE__, __LINE__, #c); test_failures()++; } } while (0)
#define CHECK_EQ(a, b) do { auto _a = (a); auto _b = (b); if (!(_a == _b)) { \
  std::printf("  %s:%d CHECK_EQ(%s, %s) failed: %lld != %lld\n", __FILE__, __LINE__, #a, #b, (long long)_a, (long long)_b); \
  test_failures()++; } } while (0)

inline int run_all_tests() {
  int passed = 0, failed = 0;
  for (auto &t : test_registry()) {
    int before = test_failures();
    t.fn();
    if (test_failures() == before) passed++; else { failed++; std::printf("FAIL %s\n", t.name); }
  }
  std::printf("%d passed, %d failed\n", passed, failed);
  return failed ? 1 : 0;
}

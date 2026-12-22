#pragma once

// Minimal, dependency-free test framework (same as the DF module's). No GoogleTest/Catch2 - just a
// registry of test functions plus assert-style macros that record failures
// instead of aborting, so one bad assertion doesn't hide the rest of a test.

#include <cmath>
#include <cstdio>
#include <functional>
#include <string>
#include <vector>

namespace agc::test {

struct TestCase {
    std::string name;
    std::function<void()> fn;
};

inline std::vector<TestCase>& registry() {
    static std::vector<TestCase> tests;
    return tests;
}

struct Registrar {
    Registrar(const std::string& name, const std::function<void()>& fn) {
        registry().push_back({name, fn});
    }
};

inline int g_failures = 0;

inline void reportFailure(const char* file, int line, const std::string& msg) {
    std::printf("  FAIL [%s:%d] %s\n", file, line, msg.c_str());
    ++g_failures;
}

inline int runAll() {
    int total = 0;
    for (const auto& t : registry()) {
        const int before = g_failures;
        t.fn();
        ++total;
        std::printf("%s %s\n", (g_failures == before) ? "PASS" : "FAIL", t.name.c_str());
    }
    std::printf("\n%d test(s), %d failure(s)\n", total, g_failures);
    return g_failures == 0 ? 0 : 1;
}

}  // namespace agc::test

#define AGC_TEST(name)                                                               \
    void name();                                                                      \
    static agc::test::Registrar registrar_##name(#name, name);                       \
    void name()

#define EXPECT_TRUE(cond)                                                             \
    do {                                                                              \
        if (!(cond)) agc::test::reportFailure(__FILE__, __LINE__, #cond " was false"); \
    } while (0)

#define EXPECT_FALSE(cond) EXPECT_TRUE(!(cond))

#define EXPECT_EQ(a, b)                                                               \
    do {                                                                              \
        if (!((a) == (b)))                                                            \
            agc::test::reportFailure(__FILE__, __LINE__, #a " == " #b " failed");    \
    } while (0)

#define EXPECT_NEAR(a, b, eps)                                                        \
    do {                                                                              \
        if (std::fabs((double)(a) - (double)(b)) > (eps))                             \
            agc::test::reportFailure(__FILE__, __LINE__, #a " ~= " #b " failed");    \
    } while (0)

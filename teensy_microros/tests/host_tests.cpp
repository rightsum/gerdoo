#include "check.h"

TEST(smoke) { CHECK_EQ(1 + 1, 2); }

int main() { return run_all_tests(); }

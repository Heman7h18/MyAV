// app.hpp - mon_scheduler's body, shared by the product (V6Radio) and the TEST-RADIO build (tests only).
#pragma once
#include <functional>
#include <memory>
#include <string>

#include "radio.hpp"

// rates[lane] = the stream rate asked for lane 0..3
// off[lane] (2026-12-01): no monitoring stream for that lane (the radio does not start or read it; DF still uses the input)
using RadioFactory = std::function<std::unique_ptr<mon::Radio>(const std::string& args, const double* rates, const bool* off)>;
int run_app(int argc, char** argv, const RadioFactory& make_radio);

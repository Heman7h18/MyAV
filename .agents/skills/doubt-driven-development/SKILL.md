---
name: doubt-driven-development
description: >-
  Enforces Doubt-Driven Development (DDD) methodology. Use whenever investigating bugs,
  validating hardware/silicon claims, verifying high-throughput streaming, reviewing critical code,
  or designing regression suites. Mandates zero assumptions, ruthless adversarial edge-case testing,
  and empirical hardware proof.
---

# Doubt-Driven Development (DDD) Skill

Doubt-Driven Development (DDD) is a rigorous engineering methodology that replaces confirmation bias with active, adversarial falsification. Under DDD, a design, fix, or claim is never assumed to work simply because it compiles, passes a synthetic check, or matches nominal theory.

---

## The Core Tenets of DDD

### 1. Zero Unverified Assumptions
- Never accept a default setting, configuration flag, or documentation claim as ground truth until verified empirically.
- If a parameter or register has not been explicitly inspected on the live hardware or RTL, treat it as unknown/untrusted.

### 2. Active Falsification (Adversarial Thinking)
- Do not design tests to prove a feature works; design tests engineered to make it fail.
- Always ask: *"Under what exact set of hostile conditions will this design break?"* (e.g., maximum burst traffic, disk contention, clock domain crossing jitter, counter rollovers).

### 3. Physical Silicon & Wire as the Sole Ground Truth
- Simulations and unit tests are necessary baselines, but physical silicon (FPGA fabric, ADC registers, NIC rings, network wire) is the sole arbiter of truth.
- A claim of "zero drops" or "phase alignment" requires hardware register verification and raw packet inspection.

### 4. Counter Wrap & Boundary Audits
- Check all sequence numbers and timestamp counters for finite-width wrap-around (e.g., 12-bit sequence numbers wrapping at 4096).
- Audit all asynchronous clock boundaries (e.g., Radio Core 200 MHz vs Channelizer 214 MHz) for metadata skew or FIFO latency jitter.

### 5. Telemetry Disambiguation
- Never conflate independent telemetry metrics. Always differentiate:
  - Hardware/FPGA overflows (`ovf`) vs OS kernel socket drops (`pkt`).
  - True signal loss vs activity gate threshold squelch (`mask 0000`).
  - Timed start acceptance vs physical phase coherence.

---

## The DDD Execution Workflow

When applying Doubt-Driven Development to a problem:

### Phase 1: Explicit Assumption Catalog
List every underlying assumption being made (e.g., network link state, buffer headroom, carrier stability, clock synchronization).

### Phase 2: Hostile Edge-Case Generation
Formulate the failure modes:
- What happens if the network interface drops carrier during execution?
- What happens if packets arrive at peak wire line rate (6.85 Gb/s)?
- What happens if the system experiences high I/O wait or CPU scheduling stalls?

### Phase 3: Empirical Hardware Verification
Execute tests directly on the target silicon/link. Measure actual throughput, inspect bitfields layer-by-layer, and record raw logs.

### Phase 4: Independent Adversarial Review
Review results with fresh-context skepticism. Verify whether test pass criteria could be masked by silent drops, counter wrapping, or display limits.


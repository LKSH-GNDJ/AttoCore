# Multi-chip links — design spec (MK3 layer 1)

**Status:** specified here, built in this tree. **Verification level:** RTL-simulated (data integrity,
ordering, counters, measured latency), plus synthesis and place-and-route of the link itself.
**Not:** a cycle-exact golden model of the CDC, clock recovery, DDR, or a routed board.

## 1. Why this and not something else

The v0.10.0 table lists one row as `not-implemented`: *"Multi-chip / off-chip links — serial links,
clock-domain crossing, multi-chip routing"*. Every other row is at least device-model or RTL-simulated.
It is also the gap that stops the project scaling past one FPGA: `snn_chain.v` and `snn_mesh.v` join
tiles with routers *inside* one clock domain, so a network larger than one device has nowhere to go.

The other two gaps from the audit are out of reach here and should stay open rather than be faked:
calibrated power and calibrated device constants need measured silicon data, and deadlock freedom of
the mesh needs a formal model of the whole network, not another property in the existing wrappers.

## 2. What a "chip link" is in this project

One unidirectional link carrying AER packets from chip A to chip B. A packet is the existing 16-bit
flit `{dx[3:0], dy[3:0], line[7:0]}` — the same shape `noc_router.v` and `aer_router.v` already use,
so a link can be dropped between any two blocks that speak that flit.

The two chips have **independent clocks**. Nothing in the link assumes the two clock frequencies are
related, and the testbench deliberately runs them at a non-integer ratio.

## 3. Protocol

Source-synchronous, one bit per forwarded clock edge, framed:

```
        ┌─────┬───────────────────────────────┬────────┐
  bit:  │  0  │  1 .. DATA_W                  │ DATA_W+1│
        │start│  payload, LSB first          │ parity  │
        └─────┴───────────────────────────────┴────────┘
```

* **start** is always 1, so a receiver that resynchronises has an unambiguous frame boundary.
* **payload** is the 16-bit flit, least-significant bit first.
* **parity** is even parity over the start bit and the payload. A corrupted frame is counted and
  dropped, never delivered — a link that silently forwards a wrong address is worse than one that
  loses the packet and says so.

`FRAME_BITS = DATA_W + 2` = 18 by default.

### Timing

* The transmitter divides `clk_tx` to produce the forwarded clock `ser_clk`: one full `ser_clk` period
  is `2 * HALF` cycles of `clk_tx` (default `HALF = 1`, so the bit rate is `clk_tx / 2`).
* `ser_data` changes on the **falling** edge of `ser_clk`; the receiver samples on the **rising** edge.
  That is centre-aligned by construction, which is the whole reason for the half-cycle offset.
* The receiver shifts on `ser_clk`, so it does not need to know `clk_tx`'s frequency at all.

### Crossing into the receiver's clock domain

The deserialiser runs on the forwarded clock, which is *not* the receiver's system clock. The
assembled word crosses with a **toggle handshake**, the standard two-flop pattern:

1. `req` toggles in the forwarded-clock domain when a good frame has been assembled.
2. `req` is synchronised into `clk_rx` through two flops.
3. On the synchronised edge, the receiver captures the held data, then toggles `ack` back.
4. `ack` is synchronised the same way; only then may the next frame be assembled.

Data is held stable for the whole round trip, so no data synchroniser is needed — only the handshake
is synchronised, which is the part that can be safely synchronised.

**Cost:** one round trip per packet, about 4–6 `clk_rx` cycles. That is the link's latency floor and
the spec says so rather than pretending a packet arrives in one cycle.

## 4. Back-pressure and loss

* The transmitter has a packet FIFO of depth `DEPTH`. If the source presents a packet while the FIFO is
  full, the packet is **dropped and counted** (`drops`), never silently overwritten.
* The receiver has an output FIFO of depth `DEPTH` with `out_ready`. If it is full when a frame
  arrives, the frame is **dropped and counted** (`rx_drops`) — the link cannot stall the far chip, so
  this is the honest behaviour for a one-way link with no credits.
* `frame_errors` counts parity or start-bit failures.

Throughput is therefore `FRAME_BITS * 2 * HALF` cycles of `clk_tx` per packet when the FIFOs are not
full, and the link is **not** lossless under overload. Both numbers are reported, not hidden.

## 5. Interfaces

```verilog
module serial_link #(
    parameter integer DATA_W = 16,   // flit width
    parameter integer DEPTH  = 4,    // packet FIFO depth at each end
    parameter integer HALF   = 1     // half-period of ser_clk, in clk_tx cycles
) (
    input  wire              clk_tx, rst_tx_n,
    input  wire              in_valid,      // packet to send
    input  wire [DATA_W-1:0] in_data,
    output wire              in_ready,      // FIFO has room
    output wire              ser_clk,       // forwarded clock (to the pad)
    output wire              ser_data,      // to the pad
    input  wire              clk_rx, rst_rx_n,
    output wire              out_valid,
    output wire [DATA_W-1:0] out_data,
    input  wire              out_ready,
    output wire [15:0]       sent, drops, frame_errors, rx_drops
);
```

Two resets because the two chips power up independently; the testbench asserts them at different times
on purpose.

## 6. How it is verified

1. **Python model** (`backend/core/link.py`): same framing, same FIFO rules, analytic latency and
   throughput. It produces the testbench vectors and is the reference for the packet stream.
2. **Self-checking testbench** (`hdl/serial_link_tb.v`): compares the delivered packet stream against
   the model's expected stream, checks ordering, checks the four counters, and checks that the
   **measured** latency matches the model's analytic latency within one frame. It runs at a
   non-integer clock ratio (10 ns transmit, 7 ns receive) with the resets staggered.
3. **Sweep**: `rtl_verify` gains `link` configs — several `DATA_W`, `DEPTH`, `HALF` and clock-ratio
   combinations, over seeds — so the link is not verified at one setting.
4. **Synthesis and place-and-route**: `serial_link` becomes the eighth design in `/api/synth`, so its
   cell count and Fmax are real numbers rather than a guess.
5. **API**: `/api/link/simulate` returns throughput, latency, drops, frame errors and the properties
   (in-order, nothing duplicated, nothing invented, counters reconcile).

## 7. What this deliberately does not do

* **No DDR, no clock recovery, no elastic buffer.** The forwarded clock is trusted; a real SerDes
  would recover it and would need 8b/10b or similar for DC balance. Saying "source-synchronous with a
  forwarded clock" is honest; claiming SerDes would not be.
* **One direction only.** A bidirectional link needs two of these plus an arbitration rule.
* **No credits, so overload loses packets** — counted, not hidden.
* **No board, no eye diagram, no jitter.** The timing claim is a nextpnr estimate on one device.
* **The CDC is verified by construction and by simulation, not formally.** A formal proof of a toggle
  handshake needs a metastability model that open-source yosys does not have.

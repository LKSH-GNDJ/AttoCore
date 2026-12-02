# Placeable NoC — the serial-pad wrapper (MK7 layer)

**Status:** specified here, built in this tree. **Verification level:** RTL-simulated (packets cross the
pads to the right port), synthesised, and **placed** — which is the whole point.
**Source:** `docs/V10_PLAN.md`, "Not done": *"`noc_router`/`noc_mesh` cannot be placed as top levels
(80+ bit ports exceed the HX8K I/O pins); a wrapper with a narrow serial port would be needed and was
not built."*

## 1. The problem, precisely

`noc_router.v` has five ports, each 16 data bits plus valid and ready in both directions: about 200
top-level pins. An iCE40 HX8K in ct256 has 206 I/O, and nextpnr still has to fit clock and reset — so
the router could be synthesised (cell counts) but never placed, and therefore never timed. Every Fmax
number in the README was for designs that happened to have narrow ports.

## 2. The wrapper

`hdl/noc_router_serial.v`: the same router, with each of its five ports behind a pair of
source-synchronous serial links — the MK3 link, already verified standalone.

```
   200 pins                                    54 pins
   in_valid[4:0] in_data[79:0] in_ready[4:0]   pad_clk_i[4:0]  pad_data_i[4:0]
   out_valid[4:0] out_data[79:0] out_ready[4:0] pad_clk_o[4:0] pad_data_o[4:0]
                                               clk, rst_n, stalls[15:0], link_errors[15:0], ovf[15:0]
```

The link gained one option to make this possible: **`EXTERNAL_RX`**. Its receiver can now clock on a
forwarded clock and data arriving *from the pad* (`ser_clk_i`/`ser_data_i`) instead of the pair the
module generates itself. With `EXTERNAL_RX = 0` — the default, and what every existing testbench uses —
behaviour is unchanged, and the link sweep still passes at 7 configurations.

## 3. What it costs, stated

A packet crossing a pad now takes a frame (18 bit times) instead of a cycle, and the router's
back-pressure stops at the pad: if the router's input FIFO is full, the packet waits in the link's
receive FIFO, and if that fills, the link drops and counts it. That is the link's documented behaviour,
not a new one — but it means the wrapper is **not** a transparent pin reduction. The pad is a real
interface with real latency and real loss under overload, and the `link_errors` output counts it.

## 4. Measured

| | router alone | behind serial pads |
|---|---|---|
| LUTs (iCE40) | 713 | **2293** |
| Flip-flops | 431 | 1767 |
| Logic cells placed | — | **3483 / 7680** |
| Fmax (post-route, seed 1) | *could not be placed* | **90.0 MHz** |

A 2×2 mesh of these would need four routers — about 9200 LUTs of routing against 7680 available — so
**area, not pins, is now the limit**, and that is arithmetic from the measured per-router figure, not a
placement.

## 5. What is verified, and what is not

* **Verified:** a packet addressed one hop east, injected on the local pad, leaves on the east pad; a
  packet addressed at this node comes back out of the local pad; no frame errors, no drops, no
  overflows; and a mutant that wires every egress pad to port 0's data is caught.
* **Not verified:** the wrapper under sustained load (the test sends two packets), the mesh behind pads
  (too large for the device), and anything about timing closure with real pin constraints — there are
  none.

## 6. Out of scope next

A pad-wrapped mesh on a bigger device; per-port credit-based flow control instead of the link's
drop-and-count; and pin constraints with a real `.pcf`, which would turn the Fmax estimate into
something closer to a design closure.

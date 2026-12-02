# Multi-chip routing — design spec (MK4 layer)

**Status:** specified here, built in this tree. **Verification level:** RTL-simulated (routing,
exactly-once delivery, per-chip counters), plus synthesis and place-and-route of the chain.
**Builds on:** `docs/MULTICHIP.md` (the link) and `hdl/aer_router.v` (packetising local spikes).

## 1. What was missing

MK3 verified **one** link between **two** chips. That is a wire, not a network: nothing in it decides
*which* chip a packet belongs to. The v0.10 table's remaining row — "Multi-chip routing" — is exactly
that decision. This layer adds it, so a packet can cross more than one die and arrive once, at the
right one.

## 2. Packet format

The link carries 16 bits, so the routing field goes inside them — no change to `serial_link.v`:

```
  15..12      11..0
 ┌────────┬──────────────┐
 │ dest   │ line         │
 └────────┴──────────────┘
```

* **dest** — destination chip id, 0..15. `dest == my_id` means "this one is mine".
* **line** — which input of the destination's tile receives the spike (a one-hot index).

`aer_router.v` already turns a local spike vector into a 16-bit packet using a per-source table, and
its 16-bit output width is exactly what this format needs: the table entry for source neuron `j` on
chip `k` **is** the packet `{dest, line}`. Nothing new is needed to packetise, and the router's own
merge/drop behaviour is already verified.

## 3. Chip router

`hdl/chip_router.v`, one per chip, two inputs (local packetiser, link from the previous chip) and two
outputs (local tile, link to the next chip):

| destination | action |
|---|---|
| `dest == MY_ID` | eject: pulse `line` on the local tile input, count `ejected` |
| `dest > MY_ID` and `dest < N_CHIPS` | forward on the outgoing link, count `forwarded` |
| `dest < MY_ID` or `dest >= N_CHIPS` | drop, count `dropped` — the chain is one-way, so a packet can only travel forward |

Arbitration: **local first**, then the link. That is a choice, not an accident — a local packet is a
one-cycle pulse from the packetiser and cannot be held, while a link packet sits in the link's receive
FIFO and can be. So the link is back-pressured (`out_ready`) rather than dropped, and a local packet
that finds the outgoing link busy is dropped and counted.

Consequence, stated rather than discovered later: **a busy link can drop local packets**. The chain is
not lossless under overload, exactly like the link it is built on.

## 4. Chain

`hdl/multichip_chain.v`: `N_CHIPS` chips in a line, chip `k` joined to chip `k+1` by a `serial_link`.
Local spike vectors go in per chip; ejected lines come out per chip.

**One clock for the whole chain in this top.** The inter-chip clock-domain crossing is the link's job
and is already verified standalone with independent clocks (10 ns transmit against 7 ns receive,
`docs/MULTICHIP.md`). Building a chain with a separate clock per chip would mean a clock array in the
port list and would re-verify the CDC rather than the routing, so this top uses one clock and says so.
A real multi-die board would give each chip its own clock; nothing in the link prevents it.

## 5. What is verified, and what that does not cover

Checked by `hdl/multichip_chain_tb.v` against `backend/core/multichip.py`:

1. **exactly-once delivery** — every packet injected appears exactly once, at its destination chip;
2. **the right line** — the ejected line equals the source neuron, so a packet cannot be delivered to
   the wrong input of the right chip;
3. **counters reconcile** — per chip, `ejected + forwarded + dropped` equals what that chip handled,
   and `dropped == 0` for a table that only addresses chips that exist and only forward;
4. **the packetiser never merged** — the stimulus is spaced so `aer_router`'s pending flags always
   drain; the testbench asserts its drop counter is zero, because a merge would make the expected
   stream wrong rather than the RTL.

Not covered: per-chip ordering across mixed local/link traffic (that needs a cycle-exact model of the
whole chain, and the link's own testbench already checks ordering at the link level); the CDC (link
level); lossless operation (there are no credits — see §3).

## 6. Interface

```verilog
module multichip_chain #(
    parameter integer N_CHIPS = 3,
    parameter integer N       = 4,    // neurons per chip
    parameter integer DEPTH   = 4,    // link FIFO depth
    parameter integer HALF    = 1     // forwarded clock half-period
) (
    input  wire clk, rst_n,
    input  wire [N_CHIPS*N-1:0]    ext_spikes,
    input  wire                    tbl_we,
    input  wire [7:0]              tbl_chip, tbl_addr,
    input  wire [15:0]             tbl_data,
    output wire [N_CHIPS-1:0]      ej_valid,
    output wire [N_CHIPS*12-1:0]   ej_line,
    output wire [16*N_CHIPS-1:0]   ejected, forwarded, dropped,
    output wire [16*N_CHIPS-1:0]   link_drops, link_errors
);
```

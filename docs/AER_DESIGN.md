# AER router: definition (v0.9.0)

Address-event representation (AER) sends a spike as a packet carrying the source address instead of a wire per neuron. This version adds one router and a small multi-core model. It is a teaching-scale design, not a network-on-chip.

## What it is
`hdl/aer_router.v`: one router per core. N_SRC source neurons in, a multicast table (source address to an N_DST-bit destination mask), one packet out per cycle.

- **Pending flags** hold events not yet sent (one bit per source). A spike sets its flag.
- **Round-robin arbiter** picks the next pending source after the last one served, so no source is starved.
- **Multicast table**: `table[src]` is a mask of destination inputs. Write port `tbl_we/tbl_addr/tbl_data`; a lookup in the same cycle sees the old value. Reset clears the table.
- **Output** (registered): `out_valid`, `out_src`, `out_mask`. Latency: a packet appears on the clock edge after its source is selected, so the earliest delivery is the second edge after the spike.
- **Loss is explicit.** If a source spikes while its flag is still set (and it is not being sent this very cycle), the two events merge and `drops` counts one lost event. Nothing is lost silently, and no loss happens while the router keeps up (average spikes per cycle below 1, bursts shorter than N_SRC).

## Model and checks
- `backend/core/aer.py`: cycle-accurate Python model of exactly this behaviour (`AerRouter`) and a feed-forward chain of crossbar cores joined by routers (`simulate_chain`).
- `hdl/aer_router_tb.v` replays golden vectors and compares `out_valid`, `out_src`, `out_mask` every cycle and `drops` at the end.
- Added to the configuration sweep (several N_SRC/N_DST, 2 seeds) and the mutation check (a router whose drop counter never counts must be caught); synthesised with Yosys.

## Acceptance
Golden vs RTL matches for every swept configuration; a mutant is caught; below the stated rate, drops = 0 and every spike produces exactly one packet; above it, drops equal in model and RTL.

## Not covered, stated up front
- Since v0.10 the router is wired between STDP tiles in RTL (`hdl/snn_chain.v`) and used as the unicast injector of `hdl/snn_mesh.v`; `out_ready` low holds the arbiter. The Python chain behind the Network screen is a separate model.
- The router itself has no multi-hop routing; the mesh is a separate module (`docs/V10_PLAN.md`). Flow control stalls the router but does not save the spike: a newer spike on a still-pending source merges and is counted as a drop. No timing/Fmax claim beyond what place-and-route reports for the router alone, no multi-chip.
- Fixed arbitration policy; the table is not learned.

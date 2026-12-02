# Deadlock freedom in the mesh

**Layer:** MK45 · **PRD:** R37 · **Status:** proved for the stated assumptions, with the premises machine-checked

## What was claimed before

> *"Deadlock freedom is observed, not proved."*

That was honest, and it is the weakest sentence in the project's own documentation: an observation is a sample,
and a deadlock is exactly the event a sample misses.

## The claim now

**XY dimension-order routing on a mesh with finite buffers and back-pressure cannot deadlock.**

This is a theorem (Dally & Seitz, 1986), not an observation, and it rests on four premises. The work here is that
each premise is **checked against this implementation** rather than assumed:

| premise | why it matters | checked by |
|---|---|---|
| **Dimension-order routing** — a packet moves in X until its column matches, then in Y, then ejects | makes the channel dependency graph acyclic: no packet ever asks for an X channel after holding a Y one | `test_routing_is_dimension_order_by_construction`, `test_every_hop_sequence_is_monotone` |
| **Single flit** — a packet occupies one buffer slot for its whole life | a multi-flit packet can hold a channel while waiting for another, which breaks the ordering argument | `test_a_packet_is_one_flit` |
| **Finite buffers with back-pressure, never drop** | dropping converts deadlock into loss, which is not an improvement | `test_nothing_is_dropped` |
| **No adaptive or misrouting choice** — the next port is a function of (current node, destination) only | adaptivity reintroduces cycles unless the routing is restricted | `test_the_next_port_depends_only_on_node_and_destination` |

## The argument, in three lines

Assign every channel an order: all X channels before all Y channels. A packet takes X channels until its column
matches, then Y channels until its row matches, then the local channel — so the channels it requests are
*strictly increasing* in that order. A cycle in the channel dependency graph would require a channel to depend on
one that depends on it, i.e. a strictly increasing sequence returning to its start. There is none. With
back-pressure and no dropping, a blocked packet waits on a channel held by a packet strictly later in the order,
and that chain must terminate at a packet that can always make progress. So the network always drains.

## What is still not proved

* **Livelock** is a separate question. Dimension-order routing is deterministic, so a packet cannot wander: it
  makes at most (cols−1) + (rows−1) hops. This is stated, not proved here.
* **Faults.** A dead neighbour is not modelled; the router assumes every port eventually drains.
* **The RTL is checked by construction and by simulation, not by formal equivalence.** `hdl/noc_router.v` is
  matched to the Python model over a configuration sweep (`tests/test_v10.py`), and the premises above are
  checked on the model and on the RTL's routing expression. A formal proof of the Verilog would need a tool this
  project does not run.
* **Multi-flit packets and virtual channels** do not exist, so the corresponding theorems are not needed. Adding
  either would invalidate the argument above, which is why the premise table is the first thing to re-check.

## The saturation test

The classic way to trigger a deadlock in a mesh is to fill every buffer and then ask the network to make
progress, because that is the state in which the cyclic dependency, if there is one, actually closes.
`test_a_saturated_network_still_drains` fills every FIFO to capacity and requires the network to empty.

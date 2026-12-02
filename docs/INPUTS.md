# Correlated input — the population drive (MK8 layer)

**Status:** specified here, built in this tree. **Verification level:** golden-model (statistical
identities with a stated error budget).
**Source:** `docs/FLOW_AND_GUI.md` §4, which lists the correlated-input generator under "out of scope for
this version ... Listed so their absence is a decision, not an omission". This reverses that decision.
Of that list, the power estimate, the mesh topologies and the router inside the crossbar RTL have all
since been built; this was the last one.

## 1. Why it matters

Every stimulus in the project until now was independent Bernoulli per channel
(`crossbar_sim.random_poisson_spike_trains`). That is the one input model a real population never has:
neurons share a drive. Independent channels also make the network's statistics trivially well behaved —
correlation is what turns a population into something that can burst, oscillate or synchronise.

## 2. The generator, and why this one

Exchangeable Bernoulli, chosen because its correlation coefficient is **exact**, not fitted:

```
with probability rho : every channel takes the same draw, Bernoulli(p)
otherwise            : each channel draws independently, Bernoulli(p)
```

```
marginal rate   P(x_j = 1)        = p
joint           P(x_j x_k = 1)    = rho·p + (1−rho)·p²
correlation     (joint − p²)/(p(1−p)) = rho
```

So `rho` is not a knob that "roughly" correlates the inputs: it **is** the pairwise correlation
coefficient, and the marginal rate is untouched. That is what makes it checkable, and it is why the
checks can be statistical identities with a 4σ budget instead of tolerances chosen to pass.

`rho = 0` reproduces the independent generator's distribution exactly, and the API keeps using the
original function in that case, so no existing behaviour or sequence changes. `rho = 1` makes every
channel identical.

## 3. What the network does with it

Correlation does not change the mean input rate, so it does not change the mean drive. It changes the
**variance**: a shared drive arrives in bursts, so the post-synaptic population fires in bursts.

Measured on the crossbar (8 inputs, 4 neurons, 800 cycles, excitatory-biased weights — see §4):

| rho | 0.0 | 0.5 | 0.9 |
|---|---|---|---|
| Fano factor of the per-cycle spike count | 0.99 | 1.41 | 1.27 |
| total post-synaptic spikes | 3 | 25 | 45 |

Two things to read carefully there. Correlation raises burstiness relative to independence at **both**
0.5 and 0.9 — but it is **not monotone in rho**, because the network is nonlinear. That is measured, not
assumed, and it is the same kind of honest result the power model reports about spike rate. The total
spike count also rises sharply, which is not a contradiction: the same mean charge delivered in bursts
overcomes a threshold that a steady trickle does not.

## 4. One stated choice in the network comparison

`network_effect()` draws the weights as usual and then **biases them positive** (clamped to the 4-bit
range). This is necessary and is stated rather than hidden: with a zero-mean weight matrix, "all inputs
fire together" delivers a net input of about zero, so fully correlated input produces *no* post-synaptic
spikes at all — a property of the weights, not of the correlation. The bias puts the population in the
excitatory-dominated regime where a shared drive is supposed to matter. The raw `/api/crossbar/*`
endpoints do **not** bias, so they can show either direction.

## 5. Checks

1. Marginal spike rate equals `p_spike` (4σ).
2. Pairwise correlation equals `rho` at 0.2, 0.5 and 0.9 (4σ each).
3. `rho = 1` gives identical channels.
4. `rho = 0` is indistinguishable from independent (correlation within noise of zero).
5. Measured correlation increases with `rho`.
6. Correlated input raises the output Fano factor relative to independent.
7. Same seed, same trains.

## 6. Out of scope next

Pairwise correlation is uniform across all pairs (exchangeable); real populations have structured
correlation (cell-type, distance, layer). No temporal correlation beyond the per-cycle draw — this is
not a shot-noise or Hawkes process, so there is no refractory structure or cross-correlation lag. No
plasticity of the input itself.

# Quantum confinement (Schrodinger-Poisson) in AttoSpike: definition (v0.7)

Extends docs/TCAD_DIRECTION.md. The classical Device Lab puts the inversion electrons at the oxide interface with a Boltzmann density. In a real MOS inversion layer the electrons sit in a narrow triangular well and form 2D subbands, which pushes the charge centroid away from the interface, lowers the inversion capacitance and raises the threshold voltage. This version adds that effect.

## Scope
- p-type Si (100), electrons only, 300 K. Two valley groups: Delta2 (2 valleys, m_z = 0.916, 2D density-of-states mass 0.19) and Delta4 (4 valleys, m_z = 0.19, 2D mass sqrt(0.916*0.19) = 0.417), in units of the free-electron mass. Lowest 4 subbands per group.
- Effective-mass Schrodinger equation along z, hard wall at the Si/SiO2 interface (no wavefunction penetration into the oxide), decaying at depth.
- Holes stay classical. Hole confinement in accumulation is NOT modelled, so accumulation C-V is the classical one.
- No band non-parabolicity, no strain, no exchange-correlation correction, no polysilicon depletion, no interface roughness.

## Method
Self-consistent loop at fixed surface potential psi_s: solve Schrodinger in the current potential, build n(x) = sum_i n2D_i |phi_i(x)|^2 with n2D_i = g_v (m_d kT / (pi hbar^2)) ln(1 + exp((EF - E_i)/kT)), then solve Poisson with the predictor-corrector form n(x) = n_q(x) exp((psi - psi_old)/Vt), which keeps the iteration stable. Pure-Python tridiagonal eigensolver (Sturm bisection plus inverse iteration). Quantum solve only for psi_s above phiF (electrons are negligible below); classical below.

Threshold under confinement: Vt is not defined by psi_s = 2 phiF any more. Stated criterion: Vg at which the quantum electron sheet density equals the classical sheet density at psi_s = 2 phiF. The quoted delta-Vt is the difference of the two Vg values at equal inversion charge.

## Checks (shown in the GUI)
1. Eigensolver vs infinite square well, n = 1..3 (analytic).
2. Eigensolver vs triangular well (Airy zeros 2.33811, 4.08795, 5.52056), n = 1..3.
3. Self-consistency converged at every quantum bias point.
4. Gauss: integral of rho equals the surface-field charge at a strong-inversion point.
5. Wavefunction normalisation: integral of n_q equals the sum of subband sheet densities.
6. Expected trends (qualitative, not analytic): delta-Vt > 0; inversion capacitance below the classical value at strong inversion; electron centroid further from the interface than classical.

## Out of scope next
Hole quantisation, non-parabolicity, oxide penetration, calibration against measured C-V, connecting to the compiled 1D EDR CAD binary as an independent cross-check (it has no source and runs only under MATLAB Runtime, so it cannot be called from this repo).

<!-- SPDX-License-Identifier: LicenseRef-MITNC-1.0 | zero-retrieval static prior | x4s_v2=efe3cad9.. catcore=83107873.. -->
# Structural & Categorical Proof Prior (x4s Tree v2 + CatCore)

High-level inspiration only; verify every Mathlib4 lemma via Lean.

## 1. Domain Compass (x4s v2 L1-1 Pure Math -> Mathlib4)
1. Algebra/Linear/Homological (`Algebra`, `LinearAlgebra`, `RingTheory`, `GroupTheory`, `FieldTheory`)
2. Number Theory (`NumberTheory`, `Data.Nat.Prime`, `Data.ZMod`)
3. Combinatorics/Graphs (`Combinatorics`, `Finset`, `Fintype`, `SimpleGraph`)
4. Real/Complex/Harmonic Analysis (`Analysis`, `MeasureTheory`, `Fourier`)
5. Functional/Operator Theory (`Analysis.Normed`, `Analysis.InnerProductSpace`)
6. ODE/PDE/Dynamics/Ergodic (`Dynamics`, `Ergodic`, `Calculus`)
7. Topology/Geom. Group Theory (`Topology`, `AlgebraicTopology`)
8. Diff./Metric/Convex/Discrete Geometry (`Geometry`, `Analysis.Convex`, `MetricSpace`)
9. Probability/Stochastic (`Probability`, `MeasureTheory`)
10. Optimization/Game/Control (`Order`, `Convex`, `Minimax`)
11. Logic/Computability/Categories (`CategoryTheory`, `Logic`, `Order.GaloisConnection`)
12. Info/Coding/Complexity (`InformationTheory`, `Data.Fin`, `BitVec`)

## 2. CatCore 12 Generating Functors (Pullback Inspiration)
When tactics stall, test if the goal pulls back along a universal equivalence:
- `F01 Shift Algebra Z[[X]]`: recurrences, linear operators, generating functions, polynomials.
- `F02 Pontryagin/Fourier Dual`: `Z/NZ`, character sums, convolution -> pointwise, Parseval.
- `F03 Primal-Dual/Adjoint`: variational inequalities, dual certificates, Lagrange multipliers.
- `F04 Semiring/Tropical DP`: min-plus/max-plus elimination, discrete path weights.
- `F05 Markov/Detailed Balance`: probabilistic method, coupling, invariant measures.
- `F06 Symplectic/Volume Flow`: det-1 invariants, Liouville/monotone quantities.
- `F07 Rayleigh-Ritz Spectral`: eigenvalues, quadratic forms, Cauchy-Schwarz/spectral bounds.
- `F08 Coboundary-Laplacian/Hodge`: incidence matrices, telescoping, double-counting, flows.
- `F09 Reflective/Diagonal`: self-reference, well-founded descent, canonical normal forms.
- `F10 Entropy/Bregman/KL`: convexity, Jensen/AM-GM/Holder/Pinsker/Shearer bounds.
- `F11 Fixed-Point/Minimax`: Banach/Brouwer/Kakutani/Knaster-Tarski, Von Neumann saddle.
- `F12 Symmetry/Quotient`: WLOG via group action, orbit-stabilizer, quotient invariants.

## 3. Orthogonal Proof Moves (For Relay Switches & Tree Leaves)
- `M1 Lawvere Diagonal`: extremal minimal counterexample or self-applying witness.
- `M2 Galois Adjunction`: rewrite bounds across `l a <= b <-> a <= r b`.
- `M3 Legendre-Fenchel`: replace nonlinear bounds with supporting hyperplanes.
- `M4 Stone/Compactness`: prove finite cases, lift via compactness or ultrafilters.
- `M5 Pullback Transport`: prove on canonical normal form (`Fin n`, `ZMod p`), transport via `Equiv`.
- `M6 Exact-to-Epsilon`: prove on dense/smooth approximations, pass to limit.
- `M7 Extremal Double-Counting`: bound bipartite incidences from both sides.
- `M8 Conditional Slice`: isolate the hardest core as one typed `sorry` lemma, verify reduction first.

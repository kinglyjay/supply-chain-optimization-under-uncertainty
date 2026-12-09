# NorthStar model specification (Layers 1–6, as built)

**What this is:** one place with every equation of the NorthStar model, exactly as the code implements it, each traced to the deck (`deck_formulation.md`) or to a logged ruling or decision (`decisions.md`). The layer documents explain each layer at length; this document states the complete model once, consistently.

**Status: for owner review.** `decisions.md` planned this document before any model was built. In practice the layers were built and approved one at a time, so this is written after the fact, from the code. Once you approve it, it is frozen, and any change to an equation is logged in `decisions.md` first. Parameter values and their evidence are in `assumptions.md`.

**How the layers fit:** one core model is extended layer by layer. Every later layer reuses the earlier constraints unchanged and only adds to them or restates a named row:

```
Layer 1 LP  ──►  Layer 4a/4b MILP (+ setups/changeovers)  ──►  Layer 5 (+ workforce, trucks)  ──►  Layer 6 (× 30 scenarios)
   │                                                                  ▲
   ├─ Layer 2: dual of the Layer 1 LP                                  │
   ├─ Layer 3: revised simplex on the Layer 1 LP          Additional Task 1 (late delivery): an option on the core, all layers
```

**Source key:** **D4** / **D5** = deck slide 4 / 5 · **A1–A12** = formulation rulings · **L1** = Layer 1 owner decisions · **D1–D7** = Layer 4 defaults · **T1–T5** = Task 6 decisions · **AT1** = Additional Task 1 · **S1–S4** = Task 7 decisions.

## 1. Sets and indices

| Symbol | Meaning | Data |
|---|---|---|
| p ∈ P | plants | P1, P2 |
| d ∈ D | distribution centres | D1, D2 |
| m ∈ M | markets | M1–M5 |
| n ∈ N | nodes holding stock: plants, DCs, markets (A7) | 9 |
| f, g ∈ F | product families | F1, F2 (exactly 2: A5) |
| a ∈ A | lanes, origin o(a), destination e(a), lead time L_a | 14 |
| t ∈ T | days, H = 21 | 1…21 |
| k ∈ K | shifts per plant | 1, 2, 3 |
| j ∈ J | days late, J = {0,…,G}, G = 3 | AT1 only |
| ω ∈ Ω | scenarios, probability p_ω | 30, Layer 6 only |

## 2. Parameters

| Symbol | Meaning | Source |
|---|---|---|
| D_mft | demand (point forecast; per scenario D_mftω in Layer 6) | Task 1, M5 |
| c_pf, a_pf | production cost, line hours per case | data |
| H_p | line hours per day at tightness C = 1.75 | A9/A10 |
| Ō_p, r_p | overtime cap, overtime cost per line hour (rate × crew) | A11, L1 |
| h_nf, I⁰_nf, E_nf | holding cost, opening stock, ending-stock target | data, L1 |
| S̄_n, B̄_n | storage limit, dock limit (≥ one truck, owner 2026-11-07) | D4, L1 |
| τ_a | per-case transport: handling, plus trip cost ÷ κ in Layers 1–4 (L1); handling only in Layer 5, where trips are counted | L1, T-layer |
| π_mf, β_m | lost-sales penalty (real M5 price), fill-rate target 0.95 | D4 |
| Δ_pfg, c^chg_pfg, w⁰_pf | changeover hours and cost (10 case prices, direction-scaled: R9), initial setup | D4, D1–D7 |
| G_pk, ρ_p, W^max_pk, ν_p, α_pkt | shift hours, crew, worker limit, wage, shift availability | D4, T1–T2 |
| κ, N̄, ē, θ, c^trip_a | truck capacity, fleet, premium limit, premium cost, trip cost | D4, T3–T4 |
| ε | shift tie-break, 0.01 CU per open shift-day (not a real cost) | T5 |
| p_j, c_j, CLV_mf | late penalty, churn probability, customer lifetime value | AT1 (M15–M17) |
| φ_ptω, λ | plant-hours fraction (0 during an outage), shortfall price multiple (1) | Layer 6 (O1–O5, S3) |

## 3. Layer 1: the LP (core)

**Variables** (continuous, ≥ 0): x_pft production; y_aft shipments sent on day t, defined only if t + L_a ≤ H (or ≤ H + G into markets with late delivery); I_nft end-of-day stock; u_mft lost sales; o_pt overtime.

**Arrivals** (the only place lead times enter): A_nft = Σ_{a∈in(n), t−L_a≥1} y_{a,f,t−L_a} + opening pipeline. **[D4]**

| # | Constraint | Source |
|---|---|---|
| 1.1 | Plant balance: I_pft = I_p,f,t−1 + x_pft − Σ_{a∈out(p)} y_aft | D4 |
| 1.2 | DC balance: I_dft = I_d,f,t−1 + A_dft − Σ_{a∈out(d)} y_aft | D4 |
| 1.3 | Market balance: I_mft = I_m,f,t−1 + A_mft + u_mft − D_mft (replaced by 7.2 with late delivery) | D4, A7 |
| 1.4 | u_mft ≤ D_mft | A6 |
| 1.5 | Capacity: Σ_f a_pf x_pft ≤ H_p + o_pt, o_pt ≤ Ō_p | A9/A11 |
| 1.6 | Storage: Σ_f I_nft ≤ S̄_n | D4 |
| 1.7 | Dock: Σ_f A_nft ≤ B̄_n (DCs and markets) | D4 |
| 1.8 | Fill rate: Σ_{f,t} u_mft ≤ (1 − β_m) Σ_{f,t} D_mft (hard; soft in Layer 6, 8.3) | D4, A1 |
| 1.9 | Ending stock: I_n,f,H ≥ E_nf (DCs, markets) | L1 |

**Objective:** min Σ c x + Σ h I + Σ τ y + Σ π u + Σ r o **[D4, L1]**

## 4. Layer 2: duality (Layer 1 LP)

The dual of the Layer 1 LP is derived row by row and solved as its own LP, with dual prices λ on balances, μ on line hours, ν on storage and φ on the fill rate **[D5]**. Strong duality and complementary slackness are checked numerically, and ∂Z*/∂H_pt = −μ_pt is verified by re-solving. Derivation and sign conventions: `duality.md`. No new model constraints.

## 5. Layer 3: revised simplex (Layer 1 LP)

A two-phase revised simplex (basis B, prices y = c_B B⁻¹, reduced costs r_j = c_j − yA_j, ratio test) **[D5]**, run on the Layer 1 LP in standard form and benchmarked against HiGHS simplex and interior point. It is an algorithm, not a model change. Details: `revised_simplex.md`.

## 6. Layer 4: setups and changeovers (on Layer 1)

### 4a: simple setups **[D4 notes]**
z_pft ∈ {0,1}; x_pft ≤ M_pft z_pft; line hours become Σ_f a_pf x_pft + Σ_f s_pf z_pft ≤ H_p + o_pt; cost + Σ c^set_pf z_pft.

### 4b: line state and sequence-dependent changeovers **[D4]** (the base for Layer 5)

| # | Constraint | Source |
|---|---|---|
| 4.1 | w_pft ∈ {0,1}: set up for f at the start of day t (t = 1…H+1); q_pfgt ∈ {0,1}: switch f→g on day t | D4 |
| 4.2 | w_pf1 = w⁰_pf (initial setup given) | D1–D7 |
| 4.3 | Σ_f w_pft = 1 | D4 |
| 4.4 | Flow: w_pft + Σ_{g≠f} q_pgft = w_pf,t+1 + Σ_{g≠f} q_pfgt | D4 (valid for 2 families: A5) |
| 4.5 | x_pft ≤ M_pft w_pft + Σ_{g≠f} M^in_pgft q_pgft | D4 |
| 4.6 | Line hours: Σ_f a_pf x_pft + Σ_{f≠g} Δ_pfg q_pfgt ≤ H_p + o_pt (restates 1.5) | D4, A9 |
| 4.7 | M_pft = min(capacity limit, need limit): capacity = (H_p + Ō_p − hours lost) / a_pf; need = demand the batch can still physically reach (from day t + reach − G with late delivery) + reachable ending-stock targets. Removes no optimal plan | Task 5 (tight bounds) |

**Objective:** Layer 1 + Σ c^chg_pfg q_pfgt.

## 7. Layer 5: workforce and trucks (on 4b)

| # | Constraint | Source |
|---|---|---|
| 5.1 | σ_pkt ∈ {0,1}, ω_pkt ∈ ℤ₊, r_pkt ≥ 0 (line hours run in shift k) | D4 |
| 5.2 | σ_pkt ≤ α_pkt (availability); ω_pkt ≤ W^max_pk σ_pkt | D4 |
| 5.3 | Shift order σ_p,k+1,t ≤ σ_pkt where later shifts are no better (checked in code, not assumed) | symmetry breaking |
| 5.4 | Running hours split across shifts: Σ_f a_pf x_pft + Σ Δ q ≤ Σ_k r_pkt + o_pt | A3 |
| 5.5 | r_pkt ≤ G_pk σ_pkt | D4 |
| 5.6 | **Labor-hours rule:** ρ_p r_pkt ≤ G_pk ω_pkt (the line runs only with a full crew) | A3, T1 |
| 5.7 | Overtime only with an open shift: o_pt ≤ Ō_p σ_p1t | A4 |
| 5.8 | n_at ∈ ℤ₊, 0 ≤ n_at ≤ ⌈B̄_e(a)/κ⌉; e_t ∈ ℤ₊, e_t ≤ ē | D4, T3 |
| 5.9 | Σ_f y_aft ≤ κ n_at | D4 |
| 5.10 | Fleet: Σ_a Σ_{j: j ≤ t ≤ j+2L_a−1} n_aj ≤ N̄ + e_t (a truck is out 2L_a days) | D4 |
| 5.11 | Capacity 4.6 still applies: both limits hold (A9/A10) | A9/A10 |

**Objective:** 4b (with τ = handling only) + Σ ν_p G_pk ω_pkt + Σ c^trip_a n_at + θ Σ e_t + ε Σ σ_pkt **[D4, T1–T5]**. Overtime stays r_p o_pt (a full crew at the overtime rate).

## 8. Additional Task 1: late delivery (an option on the core, used by every layer)

| # | Constraint | Source |
|---|---|---|
| 7.1 | s_mfdj ≥ 0: demand due day d, handed over j days late; D_mfd = Σ_j s_mfdj + u_mfd | AT1 |
| 7.2 | Market balance: I_mft = I_m,f,t−1 + A_mft − Σ_{j, t−j≥1} s_m,f,t−j,j (replaces 1.3) | AT1 |
| 7.3 | After the horizon (days H+1…H+G): arrivals serve only outstanding demand, cumulatively; arrivals after = deliveries after; dock limits apply | AT1 (owner's terminal rule) |
| 7.4 | Fill rate 1.8 unchanged in form; with u = "lost for good" it measures eventual fill | AT1 |

**Added cost:** Σ p_j s_mfdj + Σ c_j CLV_mf s_mfdj. CLV = 4 × (π_mf − mean c_f) (M17).

## 9. Layer 6: two-stage stochastic (on Layer 5, with late delivery on)

**Stage 1 (root):** σ_pkt, ω_pkt, b_at ∈ ℤ₊ (booked regular trips). **[D5; S1, S2]** Changeovers are stage 2 **[A2]**.

**Per scenario ω:** a full copy of Layer 5 with its own variables, including copies σ_pktω, ω_pktω, b_atω, and these changes:

| # | Constraint | Source |
|---|---|---|
| 8.1 | n_atω = b_atω + e^x_atω, e^x ≥ 0 continuous; booked trucks on the road ≤ N̄; extra trips on the road ≤ h_tω ≤ ē (premium, continuous) (replaces 5.10) | S1, S2 |
| 8.2 | On outage days (φ_ptω < 1): Σ a x + Σ Δ q ≤ φ_ptω H_p + o_ptω, and o_ptω ≤ φ_ptω Ō_p | D5, O1–O5 |
| 8.3 | Soft fill rate: z_mω ≥ Σ u_mftω − (1 − β_m) Σ D_mftω, z ≥ 0 (replaces 1.8) | A1, S3 |
| 8.4 | **Nonanticipativity:** σ_pktω = σ_pkt, ω_pktω = ω_pkt, b_atω = b_at for every ω | D5 |

**Scenario cost:** C_ω = Layer 5 + late-delivery cost (with trips Σ c^trip(b + e^x) and premium θ Σ h) + λ Σ_m π̄_m z_mω, with π̄_m the market's demand-weighted price.

**Objective (SP):** min Σ_ω p_ω C_ω.

**Value measures [D5]:** EV (mean demand, expected hours 1 − P(outage)); EEV (EV's stage 1 fixed, each scenario re-optimized); WS (each scenario alone); VSS = EEV − SP; EVPI = SP − WS; reported with proven ranges. Details: `stochastic_formulation.md`.

## 10. Where each deck equation went

| Deck item (`deck_formulation.md`) | As built | Change and reason |
|---|---|---|
| D4 objective | Sections 3, 6, 7 | Trip cost per case in Layers 1–4 (L1); tie-break added (T5) |
| D4 inventory balance | 1.1–1.3 (7.2 with late delivery) | Split by node type; market stock allowed (A7); u ≤ D added (A6) |
| D4 storage, dock | 1.6, 1.7 | None |
| D4 service level | 1.8, 8.3 | Soft in Layer 6 (A1) |
| D4 line hours `≤ GΣσ + o` | 4.6 plus 5.4–5.6 | Both limits apply (A9/A10); capacity tied to workers through the labor-hours rule (A3, T1) |
| D4 x ≤ M(w + Σq), Σw = 1, flow | 4.3–4.5 | M made tight (4.7) |
| D4 ρσ ≤ ω ≤ W^max σ | 5.2, 5.6 | Lower bound replaced by the labor-hours rule: a part-staffed shift runs the line for fewer hours (A3, T1) |
| D4 o ≤ Ō | 5.7 | Only on open shifts (A4) |
| D4 trucks, fleet | 5.8–5.10 | Trip bounds from docks |
| D5 two-stage | Section 9 | Changeovers stage 2 (A2); booked trucks stage 1 (S2); soft fill rate (A1) |
| D5 VSS, EVPI | Section 9 | With proven ranges, since solves stop at gaps |
| D5 CVaR, rolling horizon, DP | Not built yet | Layers 7–9 |

## 11. Not in the model (by decision)

- No backlog beyond 3 days: unmet demand after the grace period is lost (A8, AT1).
- No shipments arriving after day 21, except late-delivery backlog into markets (L1, AT1).
- Free in-transit holding (L1, Q7–Q13).
- Two families only; the changeover flow needs subtour elimination for three or more (A5).
- Deterministic in Layers 1–5; two-stage only in Layer 6, so recourse sees all 21 days at once (A12).

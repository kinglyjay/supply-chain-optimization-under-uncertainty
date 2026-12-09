# Deck formulation, as printed

A faithful copy of the equations on slides 4 and 5, read from the deck's equation images. **Nothing here is corrected.** It records what the deck says, including the defects ruled on in `decisions.md`, and the corrected equations will go in the specification.

**Notation:** `_{}` is a subscript or the range under a summation, `^{}` is a superscript, and a bar over a symbol is written as in S̄.

## Slide 4: integrated MILP

**Objective**
```
min  Σ_{p,f,t} c_{pf} x_{pft}  +  Σ_{p,f,g,t} c^{chg}_{pfg} q_{pfgt}
       +  Σ_{p,k,t} r^{reg} G ω_{pkt}  +  Σ_{p,t} r^{ot} ρ o_{pt}

     +  Σ_{n,f,t} h_{nf} I_{nft}  +  Σ_{a,f,t} c^{u}_{a} y_{aft}
       +  Σ_{a,t} c^{trip}_{a} n_{at}  +  θ Σ_{t} e_{t}  +  Σ_{m,f,t} π_{mf} u_{mft}
```

**Inventory balance, with pipeline stock**
```
I_{nft} = I_{n,f,t−1} + x_{nft} + Σ_{a∈in(n)} y_{a,f,t−L_a}
          − Σ_{a∈out(n)} y_{aft} − D_{nft} + u_{nft}      ∀ n,f,t
```

**Capacity and service level**
```
Σ_{f} I_{nft} ≤ S̄_{n},      Σ_{f} Σ_{a∈in(n)} y_{a,f,t−L_a} ≤ B̄_{n}

Σ_{f,t} u_{mft} ≤ (1−β) Σ_{f,t} D_{mft}
```

**Line hours, setups and changeovers**
```
Σ_{f} a_{pf} x_{pft} + Σ_{f≠g} Δ_{pfg} q_{pfgt} ≤ G Σ_{k} σ_{pkt} + o_{pt}

x_{pft} ≤ M_{pft} ( w_{pft} + Σ_{g≠f} q_{pgft} )

Σ_{f} w_{pft} = 1

w_{pft} + Σ_{g≠f} q_{pgft} = w_{pf,t+1} + Σ_{g≠f} q_{pfgt}
```

**Workforce and trucks**
```
ρ σ_{pkt} ≤ ω_{pkt} ≤ W^{max}_{pk} σ_{pkt}

o_{pt} ≤ Ō

Σ_{f} y_{aft} ≤ κ n_{at}

Σ_{a} Σ_{j=t−2L_a+1}^{t} n_{aj} ≤ N̄ + e_{t},      e_{t} ≤ ē
```

**Definitions, from the speaker notes**
- **Indices:** p plant, d DC, m market, n any node, a lane, f and g product families, k shift, t day.
- **Decisions:** x production; w line is set up for family f at the start of day t (0/1); q changeover from f to g on day t (0/1); σ shift k is open (0/1); ω workers on shift; o overtime hours; y units shipped on lane a; n truck trips (integer); e premium extra trucks (integer); I inventory; u lost sales at markets.
- **Parameters:** c unit production cost; c^chg changeover cost; Δ changeover time; a hours per unit; G shift hours; r^reg and r^ot regular and overtime rates; ρ crew size; W^max max workers; Ō overtime cap; h holding cost; c^u and c^trip transport cost per unit and per trip; κ truck capacity; N̄ fleet size; θ premium truck cost; L_a lead time; S̄ storage and B̄ dock capacity; β fill-rate target; π shortage penalty; M big-M.
- **Domains:** w, q, σ binary; n, e, ω integer; everything else non-negative.
- **Balance:** x appears only at plants, and D and u only at markets; arrivals use the lag t − L_a.
- **Layers:** Layer 1 is the LP (no w, q, σ, n, e). Layer 4 adds the setup and changeover block. Layer 5 adds workforce and trucks. Layer 4a uses one setup indicator z; the slide shows 4b.

## Slide 5: layers on top of the MILP

**Layers 2–3: duals and simplex**
```
max  b^T λ   s.t.   A^T λ ≤ c

∂Z*/∂H_{pt} = − μ_{pt}
```
Notes: λ on balances, μ on line hours, ν on storage, φ on the fill rate. For truck and labor duals, fix the integers and re-solve as an LP. Revised simplex: basis B, prices y = c_B B⁻¹, reduced costs r_j = c_j − y A_j, ratio test.

**Layer 6: two-stage stochastic**
```
min  C_1(w,q,σ,ω)
     + Σ_{s} p_s R_s(·)
```
Constraints: "slide-1 model, per scenario." Stage 1 covers line setup and changeover, shifts and workers. Recourse covers production, shipments, inventory, lost sales, overtime and trucks. A disruption scenario sets plant hours to zero for 2–4 days.

**Layer 6: value measures**
```
VSS = EEV − SP ≥ 0

EVPI = SP − WS
```
EEV is the mean-demand plan on all scenarios; WS is each scenario alone; SP is the stochastic solution.

**Layer 7: CVaR**
```
min  𝔼[Z] + λ ( η + (1/(1−α)) Σ_{s} p_s v_s )

v_s ≥ Z_s − η,      v_s ≥ 0
```
Sweep λ over 0, 0.25, 0.5, 1, 2 and plot expected cost against CVaR.

**Layer 8: rolling horizon** (slide text; no equation image)
```
for each day τ = 1, …, 21
    update forecast and known outages
    solve the MILP on [τ, τ+W−1], with terminal stock ≥ safety stock
    implement day τ only
    observe demand and update the state
```

**Layer 9: dynamic program**
```
V_t(I) = min_{x≥0}  K 1[x>0] + c x
         + 𝔼[ h (I+x−D)^+ + π (D−I−x)^+ ]
         + 𝔼[ V_{t+1}( (I+x−D)^+ ) ]
```
Backward DP over an inventory grid for one DC and one family with fixed order cost K; compared with the MILP plan on the same single-node instance.

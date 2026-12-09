# References and verification status

Each source below is marked by what was actually checked. A verified citation means the paper exists with those details, not that every claim about it was read.

**Citation decisions (confirmed by the project owner):**
- Gruson, Cordeau and Jans (2018) is the primary reference for the cost ranges, θ values and capacity factors.
- The capacity formula and C = {1.5, 1.75, 2.0} are credited to Gruson et al. (2018), Eq. (35).
- Trigeiro et al. (1989) is cited only for the general concept that capacity tightness drives lot-sizing difficulty.

Slide 6 of the deck still says "Trigeiro-style", so it no longer matches this attribution. The deck hasn't been changed.

| Source | Citation checked? | Content read? | Used for |
|---|---|---|---|
| Gruson, Cordeau and Jans (2018) | Yes | Working-paper version only | Cost ranges, θ values, capacity factors |
| Gade and Küçükyavuz (2013) | Partly: volume needs checking | No | Original source of the instances Gruson et al. use |
| Trigeiro, Thomas and McClain (1989) | Yes | Abstract summary only | The deck's "Trigeiro-style" label |
| M5 dataset | Mirror metadata and checksum | Yes, the data files | Demand, calendar, prices |

## Gruson, Cordeau and Jans (2018)

M. Gruson, J.-F. Cordeau and R. Jans. "The impact of service level constraints in deterministic lot sizing with backlogging." *Omega* 79, 91–103, 2018. DOI [10.1016/j.omega.2017.08.003](https://doi.org/10.1016/j.omega.2017.08.003). Earlier version: [GERAD G-2016-68](https://www.gerad.ca/en/papers/G-2016-68).

**Read:** the [HEC Montréal working-paper PDF](https://chairelogistique.hec.ca/wp-content/uploads/2016/11/SLLS.pdf). The Omega version is paywalled and was not read.

| Parameter | What the working paper states | Location |
|---|---|---|
| Holding cost | Uniform on [1, 5], time-variant | Section 6, PDF p. 18 |
| Variable production cost | Uniform on [1, 10], time-variant | Section 6, PDF p. 18 |
| Setup cost | θ × variable production cost, θ ∈ {500, 1000, 2500, 5000} | Section 6, PDF p. 18 |
| Service level intensity | {0.99, 0.95, 0.9, 0.5} | Section 6, PDF p. 18 |
| Capacity per period | C × (total demand over all items) / number of periods | Section 6.5, equation (35), PDF p. 35 |
| Capacity factor C | {2, 1.75, 1.5} | Section 6.5, PDF p. 35 |

**To verify before final submission:** everything above was read in the working paper. Compare the values and the equation number with the published Omega version, because "(35)" may be numbered differently there. Until then, cite the equation as numbered in the working paper.

## Gade and Küçükyavuz (2013)

D. Gade and S. Küçükyavuz. "Formulations for dynamic lot sizing with service levels." *Naval Research Logistics*, 2013, pp. 87–101.

Gruson et al. state that their instances are based on this paper. It wasn't read here. Their reference list gives the volume as 13, which should be checked against the journal before it is cited. A [preprint listing](https://optimization-online.org/2010/12/2844/) exists.

## Trigeiro, Thomas and McClain (1989)

W. W. Trigeiro, L. J. Thomas and J. O. McClain. "Capacitated lot sizing with setup times." *Management Science* 35(3), 353–366, 1989. DOI [10.1287/mnsc.35.3.353](https://doi.org/10.1287/mnsc.35.3.353).

**Read:** only [an abstract summary](https://ideas.repec.org/a/inm/ormnsc/v35y1989i3p353-366.html), which treats capacity tightness as an indicator of problem difficulty.

**Scope of this citation:** the general concept only, which the abstract summary supports. The Gruson working paper doesn't mention Trigeiro, and the full text wasn't read, so nothing more specific should be attributed to it.

## M5 dataset

**Original source:** the [Kaggle M5 Forecasting - Accuracy competition](https://www.kaggle.com/competitions/m5-forecasting-accuracy/data).

**Copy used:** [Zenodo record 12636070](https://zenodo.org/records/12636070), "M5 Forecasting Accuracy dataset", published 2024-07-03, creator listed as Kaggle, license listed as CC BY 4.0. File `m5-forecasting-accuracy.zip`, MD5 `86f57416a314197f40a17cc6fc60cbb4`, which was verified after download. The generator refuses to run if the checksum differs.

**To verify:**
1. This is a third-party mirror. Its license statement isn't Kaggle's, so check the Kaggle competition rules before redistributing the data.
2. If a Kaggle account is available, compare the Kaggle download with this copy.
3. An academic citation for the M5 competition wasn't verified here, so find and check one before citing it in the report.

## Standard textbook and method references (added for the final report)

These are standard references for the methods used. They are cited from the author's knowledge and were **not checked in this project**; verify each (especially volume and page numbers) before submission.

| Source | Used for |
|---|---|
| R. Bellman. *Dynamic Programming.* Princeton University Press, 1957. | Bellman equation, backward recursion (Layer 9) |
| H. Scarf. "The optimality of (S, s) policies in the dynamic inventory problem." In K. J. Arrow, S. Karlin and P. Suppes (eds.), *Mathematical Methods in the Social Sciences, 1959*, Stanford University Press, 1960. | (s, S) policy structure (Layer 9) |
| H. M. Wagner and T. M. Whitin. "Dynamic version of the economic lot size model." *Management Science* 5(1), 89–96, 1958. | Single-item lot sizing (the DP comparison MILP) |
| R. T. Rockafellar and S. Uryasev. "Optimization of conditional value-at-risk." *Journal of Risk* 2(3), 21–41, 2000. | CVaR formulation (Layer 7) |
| J. R. Birge and F. Louveaux. *Introduction to Stochastic Programming*, 2nd edition. Springer, 2011. | Two-stage stochastic programming, VSS and EVPI (Layer 6) |
| G. B. Dantzig. *Linear Programming and Extensions.* Princeton University Press, 1963. | Simplex method, duality (Layers 1–3) |
| Q. Huangfu and J. A. J. Hall. "Parallelizing the dual revised simplex method." *Mathematical Programming Computation* 10, 119–142, 2018. | HiGHS, the open-source solver used |

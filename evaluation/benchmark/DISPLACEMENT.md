# Webpage Displacement Evaluation · phase320-v1

[Calculation flow](DISPLACEMENT_FLOW.md) · [Fourier derivation](PHASE_CORRELATION.md) · [Implementation](displacement.py)

In the reference viewport, let M be the number of textured reference sample points, V the set of points that pass validation, and N = |V|. The working image width is 960, the maximum local window is 320×320, and the nominal half-diagonal is $L=160\sqrt{2}$. If displacement $(u_i,v_i)$ is recovered in reference-image pixels and the reference width is W, then

$$
d_i=\min\left(1,\frac{960\sqrt{u_i^2+v_i^2}}{W L}\right),\quad
D=\frac1N\sum_{i\in V}d_i,\qquad R=\frac NM.
$$

Windows truncated at an edge still use the nominal scale, avoiding different scores for the same displacement merely because it is near an edge. The half-diagonal defines the scale of signed circular displacement for a full window; it does not guarantee that a shift that large can actually be measured. Displacement and coverage are reported independently. Missing measurements may come from insufficient texture, style changes, or missing content.

For reference-image height H, sample-point vertical coordinate y, and depth t, define

$$
C(t)=\frac1N\sum_{i\in V,\ y_i/H\le t} d_i .
$$

Starting at 0, the first row's sample points enter the first bin, and a value is recorded every 1% of height. The denominator is fixed, so the curve is nondecreasing and ends at D. Its slope depends on both displacement and valid-point density, so it cannot be interpreted directly as accumulated CSS error.

| Field | Meaning |
|---|---|
| `normalized_displacement` | D, in 0–1; lower is better |
| `offset_coverage` | R, in 0–1; higher is better |
| `displacement.cumulative` | 101 values in 0–1, indexed by percentage page depth |
| `offset_pct` | Mean Euclidean distance of valid points as a percentage of page width, for diagnostics |
| `displacement.mean_px` | Mean displacement length in source-image pixels |
| `displacement.curve` | Retained per-row signed median, for diagnostics |

When N is zero, D is null and the cumulative curve is empty. When M is zero, R is also null. Aggregate defined metrics with equal page weight and report the number of valid pages. Result tables and curves multiply D, R, and C by 100. When comparing two methods, also recompute on their shared valid points; the intersection represents only the part both methods can measure.

Results from the older two-path implementation and different denominators must not be mixed. The original implementation and long-form notes are kept locally in `legacy/displacement_v1` and are not included in this repository.

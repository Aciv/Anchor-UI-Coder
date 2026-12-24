# From Two Screenshots to a Cumulative Curve

1. Load grayscale images at the same reference viewport and resize proportionally to a width of 960. Divide into roughly 80×80 cells and keep cells whose Canny edge ratio is at least 1.2%. Place one reference sample point at the edge centroid of each cell.
2. Extract a local window of radius 160 at the same position, clipping directly at image edges. Filter out low-texture windows, apply a Hann window for phase correlation, correct the half-pixel offset for odd transformed sizes, and keep candidates with response greater than 0.04.
3. Compare against the eight-neighbor candidates. A candidate gets one vote if both axis deviations are at most 14.4 working pixels. Responses above 0.5 require one vote; others require two votes. After shifting, the center must lie inside the target image, and the edge ratio within a 40×40 area around the center must be at least 1%.
4. Convert displacement back to source-image pixels for diagnostics. For scoring, consistently use the working-image displacement length divided by the window half-diagonal. Average over all valid points and also report the ratio of valid points to reference points.
5. Assign reference sample points to 1% depth bins by their vertical coordinate. Sum scores in each bin, always dividing by the total number of valid points on the page. Aggregate pages with equal weight.

For example, suppose 2 of 4 reference points are measurable, at 20% and 80% depth, with window-normalized scores 0.1 and 0.3. Coverage is 50%, the cumulative curve reaches 0.05 at 20% and 0.20 at 80%, and the full-page displacement is 0.20.

[Metric formula and edge cases](DISPLACEMENT.md) · [Mathematical derivation](PHASE_CORRELATION.md)

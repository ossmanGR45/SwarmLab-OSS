# ADR 0010 · Synchronized decision comparison

Accepted by the owner on 2026-12-27 for SL-037.

Extend Compare runs with Outcomes and Decisions. Offer links from Laboratory and Results, saved pairs and atomic head-to-head admission from one experiment. Reuse DecisionTrace v1 for Rule-based, Random and frozen checkpoints including identical policies. Adaptive learning remains excluded.

Align by absolute tick and agent ID. Compare observed state and legal options, intended action, execution including conflict, and reward and settled state separately. Exclude policy identity and Q-values from environmental comparison. Identify first divergence by intended action only, requiring compatible starts and complete population evidence from tick zero through the marker. Otherwise qualify the earliest shared difference or report insufficient evidence. Different scenarios or builds allow descriptive inspection only.

Use two Village views, shared keyboard controls, playback speed and difference markers. Label the last committed map sample and show all gaps and terminal states. Use deterministic explanations from recorded facts. Interpolating missing evidence, causal attribution and hosted model calls would weaken reproducibility. Preserve the existing outcome comparison and storage formats.

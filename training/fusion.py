"""
Fusion of the two selection pipelines: each feature enters the fused set once.

The fused set is PipeA's features, then PipeB's features that PipeA did not select, then the
phmmer features. `pipe_b_keep` (stored in each fold artifact) marks the PipeB columns that are kept.
"""
import numpy as np


def pipe_columns(vt, anova, mrmr_idx, boruta_mask):
    """Original input-column index of each feature a pipeline outputs, in output order."""
    cols = np.flatnonzero(vt.get_support())
    if anova["type"] == "global":
        cols = cols[anova["skb"].get_support()]
    else:
        pf_end, phy_end = anova["pf_end"], anova["phy_end"]
        cols = np.concatenate([cols[:pf_end][anova["skb_pf"].get_support()],
                               cols[pf_end:phy_end],
                               cols[phy_end:][anova["skb_hmm"].get_support()]])
    return cols[np.asarray(mrmr_idx)][np.asarray(boruta_mask)]


def b_keep(cols_a, cols_b):
    """PipeB columns not already selected by PipeA."""
    return ~np.isin(cols_b, cols_a)


def keep_of(art):
    """The stored PipeB keep mask, or None (keep all columns)."""
    return art.get("pipe_b_keep")

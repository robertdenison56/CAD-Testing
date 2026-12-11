"""Figures 1 to 3 of the paper (docs/paper), every model with a full run on all five sets.

Figure 1: effective score by model and set, from benchmarks/runs/leaderboard.json.
Figure 2: score against a shorter time limit, from benchmarks/runs/time_limits.json
(written by scripts/paper_time_limits.py).
Figure 3: lost points by cause, from benchmarks/runs/FAILURE_CAUSES.md and
FAILURE_CAUSES_HOSTED.md (`python -m roaddraft.eval causes --no-write --table ...` on the
hosted models' full runs of d1-real and the two hard D1 sets).

    python scripts/paper_figures.py OUT_DIR
    # writes fig1_scores.png, fig2_time_limits.png, fig3_causes.png
"""
import json, re, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

RUNS = Path(__file__).resolve().parent.parent / "benchmarks" / "runs"
SETS = [("d1-test", "seeded, one step"), ("d1-test-hard", "seeded, whole job"),
        ("d1-real", "real, one step"), ("d1-real-hard", "real, whole job"),
        ("hard-pilots", "pass or fail")]
# overall rank order; (run-id key, label, tier)
MODELS = [("claude-opus-5-5", "Claude Opus 5.5", "f"), ("gpt-6.1-terra", "GPT-6.1 Terra", "f"),
          ("claude-sonnet-5-5", "Claude Sonnet 5.5", "f"), ("nemotron-3.5-super-vl", "Nemotron 3.5 Super VL", "h"),
          ("gemma-4-31b", "Gemma 4 31B", "h"), ("qwen3.6-35b-a3b", "Qwen3.6-35B", "h"),
          ("gpt-6-luna", "GPT-6 Luna", "f"), ("gpt-oss-120b", "gpt-oss-120b", "h"),
          ("gemma-4-12b", "Gemma 4 12B", "l"), ("qwen3.5-9b", "Qwen3.5-9B", "l"),
          ("mistral-small-4", "Mistral Small 4", "h")]
SHADES = {"f": ["#12395f", "#2a78d6", "#6aa8ea", "#b3d1f3"],                      # frontier: blues
          "h": ["#7a2a0c", "#b8451a", "#ec6a37", "#f39a6e", "#f9c9ab"],           # hosted: oranges
          "l": ["#0f7a4f", "#5fc79a"]}                                            # local: greens
def colors():
    n = {"f": 0, "h": 0, "l": 0}; out = {}
    for key, _, tier in MODELS:
        out[key] = SHADES[tier][n[tier]]; n[tier] += 1
    return out
def model_of(run_id):
    if not run_id.endswith("-v3") or "cost5" in run_id:
        return None
    hits = [k for k, _, _ in MODELS if k in run_id]
    return hits[0] if len(hits) == 1 else None
def style(ax):
    for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#b5b5ad"); ax.tick_params(length=0, colors="#333333")

def fig1(out):
    boards = json.load(open(RUNS / "leaderboard.json"))["boards"]
    col = colors(); fig, ax = plt.subplots(figsize=(6.5, 3.9), dpi=300)
    w = 0.8 / len(MODELS)
    for si, (s, _) in enumerate(SETS):
        rows = {model_of(r["run_id"]): r for r in boards[s]["ranked"] if model_of(r["run_id"])}
        assert len(rows) == len(MODELS), (s, sorted(rows))
        for mi, (key, label, _) in enumerate(MODELS):
            r = rows[key]; x = si - 0.4 + w * (mi + 0.5); m = r["effective_mean"]
            ax.bar(x, m, w * 0.92, color=col[key], label=label if si == 0 else None, zorder=2)
            ax.plot([x, x], [r["ci_low"], r["ci_high"]], color="#333333", lw=0.6, zorder=3)
    ax.set_xticks(range(len(SETS))); ax.set_xticklabels([f"{s}\n{d}" for s, d in SETS], fontsize=7.5)
    ax.set_ylim(0, 100); ax.set_ylabel("Effective score (0–100)", fontsize=8, color="#333333")
    ax.tick_params(axis="y", labelsize=8); ax.yaxis.grid(True, color="#e2e2dc", lw=0.6, zorder=0); style(ax)
    fig.legend(loc="upper center", ncol=4, frameon=False, fontsize=7, handlelength=1, handleheight=1, columnspacing=1.2)
    fig.tight_layout(rect=(0, 0, 1, 0.87)); fig.savefig(out / "fig1_scores.png"); plt.close(fig)

def fig_limits(out):
    data = json.load(open(RUNS / "time_limits.json")); limits = [str(t) for t in data["limits_min"]]
    rows = {model_of(m["sets"]["d1-test"]["run_id"]): m for m in data["models"]}
    assert set(rows) == {k for k, _, _ in MODELS}, sorted(rows)
    col = colors(); xs = list(range(len(limits) + 1))
    fig, axes = plt.subplots(2, 3, figsize=(6.5, 4.9), dpi=300); axes = axes.ravel()
    for i, (s, d) in enumerate(SETS):
        ax = axes[i]
        for key, label, _ in reversed(MODELS):
            c = rows[key]["sets"][s]; ys = [c["at"][t] for t in limits] + [c["as_run"]]
            ax.plot(xs, ys, color=col[key], lw=1.3, marker="o", ms=2.2, zorder=3, label=label,
                    solid_capstyle="round")
        ax.set_title(f"{s}  ({d})", fontsize=8, loc="left", color="#1f2a37")
        ax.set_ylim(0, 100); ax.set_yticks([0, 25, 50, 75, 100]); ax.set_xlim(-0.3, xs[-1] + 0.3)
        ax.set_xticks(xs); ax.set_xticklabels(limits + ["as\nrun"], fontsize=7, linespacing=0.9)
        ax.tick_params(axis="y", labelsize=7, labelleft=(i % 3 == 0))
        ax.yaxis.grid(True, color="#e2e2dc", lw=0.6, zorder=0); style(ax)
        if i % 3 == 0: ax.set_ylabel("Effective score", fontsize=8, color="#333333")
        if i >= 2: ax.set_xlabel("Time limit (minutes)", fontsize=8, color="#333333")
    axes[5].axis("off")
    h = [plt.Line2D([0], [0], color=col[k], lw=1.6, marker="o", ms=2.6) for k, _, _ in MODELS]
    axes[5].legend(h, [n for _, n, _ in MODELS], loc="center left", frameon=False, fontsize=7,
                   handlelength=1.6, labelspacing=0.55)
    fig.tight_layout(); fig.savefig(out / "fig2_time_limits.png"); plt.close(fig)

def causes():
    data = {}
    for name in ("FAILURE_CAUSES.md", "FAILURE_CAUSES_HOSTED.md"):
        s = None
        for line in open(RUNS / name):
            h = re.match(r"## `(.+)`", line)
            if h: s = h.group(1); continue
            m = re.match(r"\| `(e3-[^`]+)` \|(.+)\|", line)
            if not (m and s): continue
            key = model_of(m.group(1))
            if not key: continue
            c = [float(v.split("(")[0]) for v in m.group(2).split("|")[:7]]
            data[(s, key)] = dict(lost=c[1], std=c[2], tool=c[3], reas=c[4], other=c[5] + c[6])
    return data

def fig2(out):
    data = causes(); parts = [("std", "Standard", "#2a78d6"), ("tool", "Tool use", "#ec6a37"),
                              ("reas", "Reasoning", "#1baf7a"), ("other", "Budget or unresolved", "#9a9a93")]
    fig, axes = plt.subplots(2, 3, figsize=(6.5, 6.2), dpi=300); axes = axes.ravel()
    for i, (s, d) in enumerate(SETS):
        ax = axes[i]
        for mi, (key, label, _) in enumerate(MODELS):
            r = data[(s, key)]; left = 0; y = len(MODELS) - 1 - mi
            for p, _, c in parts:
                ax.barh(y, r[p], 0.62, left=left, color=c, edgecolor="white", lw=0.5, zorder=2); left += r[p]
            ax.text(left + 2, y, f"{r['lost']:.1f}", va="center", fontsize=6.5, color="#333333")
        ax.set_title(f"{s}  ({d})", fontsize=8, loc="left", color="#1f2a37")
        ax.set_xlim(0, 118); ax.set_xticks([0, 25, 50, 75, 100]); ax.tick_params(axis="x", labelsize=7)
        ax.set_yticks(range(len(MODELS)))
        ax.set_yticklabels([m[1] for m in reversed(MODELS)] if i % 3 == 0 else [], fontsize=7.5)
        ax.xaxis.grid(True, color="#e2e2dc", lw=0.6, zorder=0); style(ax)
        ax.spines["bottom"].set_visible(False); ax.axvline(0, color="#b5b5ad", lw=1)
        if i >= 3: ax.set_xlabel("Points lost per task", fontsize=8, color="#333333")
    axes[5].axis("off")
    h = [plt.Rectangle((0, 0), 1, 1, color=c) for _, _, c in parts]
    axes[5].legend(h, [n for _, n, _ in parts], title="Cause", loc="center left", frameon=False,
                   fontsize=8, title_fontsize=8, handlelength=1, handleheight=1, labelspacing=1, alignment="left")
    fig.tight_layout(); fig.savefig(out / "fig3_causes.png"); plt.close(fig)

if __name__ == "__main__":
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    plt.rcParams["font.family"] = ["Helvetica", "Arial", "DejaVu Sans"]
    fig1(out); fig_limits(out); fig2(out); print("wrote", out)

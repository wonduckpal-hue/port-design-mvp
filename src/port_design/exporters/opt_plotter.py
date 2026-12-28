import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from ..optimizer import OptimizationSummary

def _setup_korean_font():
    font_path = "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"
    if os.path.exists(font_path):
        font_manager.fontManager.addfont(font_path)
        plt.rcParams["font.family"] = "NanumGothic"
    plt.rcParams["axes.unicode_minus"] = False

def plot_optimization_pareto(
    summary: OptimizationSummary,
    save_path: str = "outputs/05_caisson_pareto_optimization.png",
) -> str:
    _setup_korean_font()

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.6), dpi=300, gridspec_kw={"width_ratios": [1.35, 1.0]})

    ng_p1 = [r for r in summary.all_results if not r.phase1_ok]
    ng_p2 = [r for r in summary.all_results if r.phase1_ok and not r.all_ok]
    ok_all = [r for r in summary.all_results if r.all_ok]
    pareto = summary.pareto_front

    # [좌측 패널] 파레토 프론티어 (총공사비 vs 최소 안전여유비)
    if ng_p1:
        ax1.scatter([r.cost_total_krw / 1e6 for r in ng_p1], [r.min_margin_ratio for r in ng_p1],
                    c="#BDC3C7", marker="x", s=34, alpha=0.65, label="NG (Phase 1 외적/월파 미달)")
    if ng_p2:
        ax1.scatter([r.cost_total_krw / 1e6 for r in ng_p2], [r.min_margin_ratio for r in ng_p2],
                    c="#E67E22", marker="^", s=46, alpha=0.75, label="NG (Phase 2 비숍 지지력 미달)")
    if ok_all:
        ax1.scatter([r.cost_total_krw / 1e6 for r in ok_all], [r.min_margin_ratio for r in ok_all],
                    c="#2E86C1", marker="o", s=52, alpha=0.75, label="ALL OK (기준 만족 후보)")

    if pareto:
        px = [r.cost_total_krw / 1e6 for r in pareto]
        py = [r.min_margin_ratio for r in pareto]
        ax1.plot(px, py, color="#1B365D", lw=2.2, ls="-", zorder=6, label="파레토 프론티어 (VE 대안선)")
        ax1.scatter(px, py, c="#1B365D", s=70, zorder=7)

    if summary.optimal:
        opt = summary.optimal
        ox, oy = opt.cost_total_krw / 1e6, opt.min_margin_ratio
        ax1.scatter([ox], [oy], c="#C0392B", marker="*", s=240, zorder=9, label="최소 공사비 최적안")
        ax1.annotate(
            f"최적안: {ox:.1f}백만원/m\nB={opt.B:.1f}m, 마루 DL {opt.crest_dl:+.1f}m\n치환 DL {opt.rep_bottom_dl:+.1f}m (여유비 {oy:.2f})",
            xy=(ox, oy), xytext=(ox + (max([r.cost_total_krw/1e6 for r in summary.all_results]) - ox)*0.12 + 2.0, oy - 0.12),
            fontsize=8.3, fontweight="bold", color="#922B21",
            bbox=dict(boxstyle="round,pad=0.35", facecolor="#FDEDEC", edgecolor="#C0392B"),
            arrowprops=dict(arrowstyle="->", color="#C0392B", lw=1.2), zorder=10
        )

    ax1.axhline(1.0, color="#C0392B", ls="--", lw=1.2, alpha=0.8)
    ax1.text(ax1.get_xlim()[0] + 0.5, 1.015, "기준 하한 (여유비 = 1.0)", fontsize=8.0, color="#C0392B")
    ax1.set_title("단면 조합별 공사비 vs 최소 안전여유비 (파레토 탐색)", fontsize=10.5, fontweight="bold", color="#1B365D", pad=10)
    ax1.set_xlabel("단위연장당 개략 공사비 (백만원/m)", fontsize=9)
    ax1.set_ylabel("최소 안전여유비 min(Fs/기준, qa/qmax)", fontsize=9)
    ax1.grid(True, linestyle=":", alpha=0.45)
    ax1.legend(loc="lower right", fontsize=7.8, framealpha=0.92)

    # [우측 패널] 파레토 상위안 공종별 공사비 구성 비교
    show_list = pareto[:5] if pareto else ok_all[:5]
    if show_list:
        labels = [f"B={r.B:.0f}\n마루{r.crest_dl:+.1f}\n치환{r.rep_bottom_dl:+.1f}" for r in show_list]
        c_cais = np.array([r.cost_caisson_krw / 1e6 for r in show_list])
        c_mnd = np.array([r.cost_mound_krw / 1e6 for r in show_list])
        c_rep = np.array([r.cost_replace_krw / 1e6 for r in show_list])
        x_idx = np.arange(len(show_list))

        ax2.bar(x_idx, c_cais, width=0.52, color="#1B365D", label="케이슨·상치·속채움")
        ax2.bar(x_idx, c_mnd, bottom=c_cais, width=0.52, color="#5D6D7E", label="기초·피복 사석 마운드")
        ax2.bar(x_idx, c_rep, bottom=c_cais + c_mnd, width=0.52, color="#2E86C1", label="준설·굴착치환 사석")

        totals = c_cais + c_mnd + c_rep
        for i, (tot, r) in enumerate(zip(totals, show_list)):
            ax2.text(i, tot + max(totals) * 0.02, f"{tot:.1f}\n(Fs:{r.fs_bishop:.2f})",
                     ha="center", va="bottom", fontsize=8.0, fontweight="bold", color="#1B365D")

        ax2.set_xticks(x_idx)
        ax2.set_xticklabels(labels, fontsize=8.0)
        ax2.set_ylim(0, max(totals) * 1.20)
        ax2.set_ylabel("단위연장당 공사비 (백만원/m)", fontsize=9)
        ax2.set_title("파레토 주요 대안 공종별 공사비 구성", fontsize=10.5, fontweight="bold", color="#1B365D", pad=10)
        ax2.grid(True, axis="y", linestyle=":", alpha=0.45)
        ax2.legend(loc="upper left", fontsize=8.0, framealpha=0.92)
    else:
        ax2.text(0.5, 0.5, "기준을 모두 만족하는\n후보 단면이 없습니다.\n탐색 범위를 넓혀주세요.",
                 ha="center", va="center", fontsize=11, color="#C0392B", fontweight="bold")
        ax2.axis("off")

    fig.tight_layout()
    abs_path = os.path.abspath(save_path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    fig.savefig(abs_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return abs_path

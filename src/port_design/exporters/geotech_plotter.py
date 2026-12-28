import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib import font_manager
from ..schemas import CaissonGeometry, StabilityCaseResult
from ..geotech import (
    FoundationSoilInput, HansenResult, BishopBearingResult,
    _ground_surface_z, _replacement_bottom_z
)

LAYER_COLORS = ["#EFE6D5", "#DFCFAF", "#CEB991", "#BBA375"]

def _setup_korean_font():
    font_path = "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"
    if os.path.exists(font_path):
        font_manager.fontManager.addfont(font_path)
        plt.rcParams["font.family"] = "NanumGothic"
    plt.rcParams["axes.unicode_minus"] = False

def plot_bishop_slip_circle(
    geom: CaissonGeometry,
    st: StabilityCaseResult,
    soil: FoundationSoilInput,
    hansen: HansenResult,
    bishop: BishopBearingResult,
    save_path: str = "outputs/phase2_foundation_bearing.png",
) -> str:
    _setup_korean_font()

    B = geom.caisson_width
    z_base, z_crest, z_bed = geom.caisson_base_dl, geom.crest_dl, geom.seabed_dl
    z_hard = soil.hard_layer_dl

    fig, ax = plt.subplots(figsize=(12.2, 6.2), dpi=300)

    x_min = min(-geom.mound_berm_width - 12.0, bishop.x_entry - 6.0)
    x_max = max(B + soil.rear_berm_width + 20.0, bishop.x_exit + 6.0)

    # 1. 지지층
    ax.fill_between([x_min, x_max], z_hard - 3.5, z_hard, color="#95A5A6", alpha=0.45, hatch="///", label="지지층")
    ax.axhline(z_hard, color="#566573", lw=1.3, ls="--")

    # 2. 원지반 다층 표시
    for i, lyr in enumerate(soil.layers):
        col = LAYER_COLORS[i % len(LAYER_COLORS)]
        ax.fill_between([x_min, x_max], lyr.bottom_dl, lyr.top_dl, color=col, alpha=0.9, zorder=1)
        ax.axhline(lyr.bottom_dl, color="#8D7B68", lw=0.8, ls=":", zorder=2)
        strength_txt = f"cu={lyr.c0:.0f}+{lyr.c_grad:.1f}z" if lyr.phi_deg < 1e-6 else f"φ={lyr.phi_deg:.0f}°"
        ax.text(x_max - 0.8, 0.5 * (lyr.top_dl + lyr.bottom_dl),
                f"{lyr.name} ({strength_txt})", ha="right", va="center",
                fontsize=8.2, color="#4A3F35", fontweight="bold", zorder=3)

    # 3. 굴착치환 사석층 (사다리꼴)
    xs = np.linspace(x_min, x_max, 500)
    rep = soil.replacement
    if rep is not None and rep.enabled and rep.bottom_dl < z_bed:
        z_rep = _replacement_bottom_z(xs, B, z_bed, rep)
        ax.fill_between(xs, z_rep, z_bed, where=(z_rep < z_bed - 1e-4),
                        facecolor="#A6B1B7", edgecolor="#34495E", hatch="xxx", lw=1.3, zorder=3,
                        label=f"굴착치환 사석 (저면 DL {rep.bottom_dl:+.1f}m, c={rep.c:.0f}, φ={rep.phi_deg:.0f}°)")
        ax.text(B / 2.0, 0.5 * (z_bed + rep.bottom_dl),
                f"굴착치환 사석 (t = {z_bed - rep.bottom_dl:.1f} m)",
                ha="center", va="center", fontsize=8.5, fontweight="bold", color="#1B2631",
                bbox=dict(boxstyle="round,pad=0.2", facecolor="white", alpha=0.75, edgecolor="none"), zorder=4)

    # 4. 사석 마운드
    zs = _ground_surface_z(xs, geom, soil)
    ax.fill_between(xs, z_bed, zs, where=(zs > z_bed), facecolor="#BDC3C7", edgecolor="#5D6D7E",
                    hatch="...", lw=1.2, zorder=4, label=f"사석 마운드 (c={soil.mound_c:.0f}, φ={soil.mound_phi_deg:.0f}°)")

    # 5. 케이슨 본체
    ax.add_patch(patches.Rectangle(
        (0.0, z_base), B, z_crest - z_base,
        facecolor="#F2F4F4", edgecolor="#1B365D", lw=2.0, zorder=5
    ))
    ax.text(B / 2.0, (z_base + z_crest) / 2.0, f"케이슨\nB = {B:.1f} m",
            ha="center", va="center", fontsize=9.5, fontweight="bold", color="#1B365D", zorder=6)

    # 6. 임계활동원 및 슬라이스 분할선
    x_arc = np.linspace(bishop.x_entry, bishop.x_exit, 220)
    z_arc = bishop.zc - np.sqrt(np.maximum(bishop.radius ** 2 - (x_arc - bishop.xc) ** 2, 0.0))
    ax.plot(x_arc, z_arc, color="#C0392B", lw=2.7, zorder=8,
            label=f"임계활동원 (Bishop Fs={bishop.fs_min:.3f}, {bishop.status})")

    for sl in bishop.slices[::2]:
        ax.plot([sl.x_mid, sl.x_mid], [sl.z_bot, sl.z_top], color="#C0392B", lw=0.55, alpha=0.5, zorder=7)

    ax.scatter([bishop.xc], [bishop.zc], color="#C0392B", s=45, zorder=9)
    ax.plot([bishop.xc, bishop.x_entry], [bishop.zc, z_base], color="#C0392B", ls=":", lw=1.0, alpha=0.75)
    z_ex = float(_ground_surface_z(np.array([bishop.x_exit]), geom, soil)[0])
    ax.plot([bishop.xc, bishop.x_exit], [bishop.zc, z_ex], color="#C0392B", ls=":", lw=1.0, alpha=0.75)
    ax.text(bishop.xc + 0.7, bishop.zc, f"O({bishop.xc:.1f}, {bishop.zc:.1f})\nR = {bishop.radius:.1f} m",
            fontsize=8.2, color="#922B21", fontweight="bold")

    # 7. 결과 요약 박스
    summary = (
        f"[{st.case_name}]\n"
        f"• 하중: ΣV={st.sum_V:,.0f} kN/m, ΣH={st.sum_H:,.0f} kN/m, 접지[{bishop.x_entry:.1f}~{B:.1f}m]\n"
        f"• Hansen ({hansen.bearing_layer_name}, B'f={hansen.dispersed_width_ground:.1f}m): "
        f"qu={hansen.ultimate_capacity_qu:.0f} kPa, Fs={hansen.fs_bearing:.2f} ({hansen.status})\n"
        f"• Bishop ({bishop.evaluated_circles}회 탐색, 최저 DL {bishop.z_tan:+.1f}m): "
        f"Fs={bishop.fs_min:.3f} (기준>={bishop.fs_required:.2f}, {bishop.status})"
    )
    ax.text(0.015, 0.97, summary, transform=ax.transAxes, va="top", ha="left",
            fontsize=8.4, bbox=dict(boxstyle="round,pad=0.45", facecolor="white", edgecolor="#1B365D", alpha=0.94),
            zorder=10)

    ax.set_xlim(x_min, x_max)
    ax.set_ylim(z_hard - 3.5, max(z_crest + 4.0, bishop.zc + 3.0))
    ax.set_aspect("equal", adjustable="box")
    ax.set_title("Phase 2 다층·굴착치환 기초지반 지지력 검토 (Hansen vs KDS 64 11 00 간편 비숍법)",
                 fontsize=11, fontweight="bold", color="#1B365D", pad=10)
    ax.set_xlabel("수평 거리 x (m, 케이슨 전면=0 / 후단=B)", fontsize=9)
    ax.set_ylabel("표고 DL (m)", fontsize=9)
    ax.grid(True, linestyle=":", alpha=0.4)
    ax.legend(loc="lower right", fontsize=8.0, framealpha=0.94)

    fig.tight_layout()
    abs_path = os.path.abspath(save_path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    fig.savefig(abs_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return abs_path

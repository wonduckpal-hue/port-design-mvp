import os
import numpy as np
import matplotlib
matplotlib.use("Agg")  # 코랩 비대화형 백엔드 강제 (파일 저장 안정화)
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib import font_manager
from ..schemas import CaissonGeometry, GodaWaveResult, StabilityCaseResult

def _setup_korean_font():
    font_path = "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"
    if os.path.exists(font_path):
        font_manager.fontManager.addfont(font_path)
        plt.rcParams["font.family"] = "NanumGothic"
    plt.rcParams["axes.unicode_minus"] = False

def _bearing_profile(B: float, st: StabilityCaseResult):
    x_R = (st.sum_Mr - st.sum_Mo) / st.sum_V
    if x_R <= 0:
        return np.array([0.0, B]), np.array([0.0, 0.0])
    if abs(st.eccentricity_e) <= B / 6.0:
        if st.eccentricity_e >= 0:
            return np.array([0.0, B]), np.array([st.q_min, st.q_max])
        return np.array([0.0, B]), np.array([st.q_max, st.q_min])
    x_zero = max(0.0, B - 3.0 * x_R)
    return np.array([0.0, x_zero, B]), np.array([0.0, 0.0, st.q_max])

def plot_caisson_analysis(
    geom: CaissonGeometry,
    goda: GodaWaveResult,
    st_wave: StabilityCaseResult,
    st_eq: StabilityCaseResult,
    save_path: str = "outputs/caisson_section_analysis.png",
) -> str:
    _setup_korean_font()

    B = geom.caisson_width
    wl = goda.water_level
    z_base = geom.caisson_base_dl
    z_crest = geom.crest_dl
    z_mound = geom.mound_top_dl
    z_bed = geom.seabed_dl

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(13.5, 5.8), dpi=300,
        gridspec_kw={"width_ratios": [1.45, 1.0]}
    )

    # [좌측 패널] 케이슨 단면 + 고다 수평파압 + 저면 양압력
    slope_front = 2.0 * max(z_mound - z_bed, 0.0)
    x_mound_toe = -geom.mound_berm_width - slope_front
    x_mound_rear_berm = B + 3.0
    x_mound_rear_toe = x_mound_rear_berm + 2.0 * max(z_base - z_bed, 0.0)

    x_min_plot = min(x_mound_toe - 4.0, -B * 0.95)
    x_max_plot = x_mound_rear_toe + 3.0
    ax1.fill_between([x_min_plot, x_max_plot], z_bed - 3.0, z_bed, color="#E6DFD3", zorder=1)
    ax1.plot([x_min_plot, x_max_plot], [z_bed, z_bed], color="#7A6A53", lw=1.4, zorder=2)

    mound_poly = [
        (x_mound_toe, z_bed), (-geom.mound_berm_width, z_mound),
        (0.0, z_mound), (0.0, z_base),
        (x_mound_rear_berm, z_base), (x_mound_rear_toe, z_bed),
    ]
    ax1.add_patch(patches.Polygon(
        mound_poly, closed=True, facecolor="#C8CDD0", edgecolor="#5D6D7E",
        hatch="...", lw=1.2, zorder=3, label="사석 마운드"
    ))

    ax1.fill_between([x_min_plot, 0.0], z_bed, wl, color="#D6EAF8", alpha=0.55, zorder=1)
    ax1.plot([x_min_plot, 0.0], [wl, wl], color="#1F618D", ls="--", lw=1.3, zorder=4)
    ax1.text(x_min_plot + 0.6, wl + 0.35, f"D.W.L (DL {wl:+.2f} m)", color="#1F618D", fontsize=8.5, fontweight="bold")

    ax1.add_patch(patches.Rectangle(
        (0.0, z_base), B, z_crest - z_base,
        facecolor="#F2F4F4", edgecolor="#1B365D", lw=2.0, zorder=5
    ))
    ax1.text(B / 2.0, (z_base + z_crest) / 2.0,
             f"케이슨\nB = {B:.1f} m\nH = {z_crest - z_base:.1f} m",
             ha="center", va="center", fontsize=9.5, fontweight="bold", color="#1B365D", zorder=6)

    p_scale = (B * 0.42) / max(goda.p1, 1.0)
    z_wave_top = min(z_crest, wl + goda.eta_star)
    wave_poly = [
        (0.0, z_base), (-goda.p3 * p_scale, z_base),
        (-goda.p1 * p_scale, wl), (-goda.p4 * p_scale, z_wave_top), (0.0, z_wave_top),
    ]
    ax1.add_patch(patches.Polygon(
        wave_poly, closed=True, facecolor="#E74C3C", alpha=0.28,
        edgecolor="#C0392B", lw=1.6, zorder=6, label="고다 수평파압 (P)"
    ))
    ax1.annotate(f"p1 = {goda.p1:.1f} kPa", xy=(-goda.p1 * p_scale, wl),
                 xytext=(-goda.p1 * p_scale - 1.0, wl + 1.4), ha="right",
                 fontsize=8.2, fontweight="bold", color="#922B21",
                 arrowprops=dict(arrowstyle="->", color="#922B21", lw=0.9))
    ax1.text(-goda.p3 * p_scale - 0.3, z_base + 0.4, f"p3={goda.p3:.1f}",
             ha="right", fontsize=7.8, color="#922B21")
    if goda.p4 > 0.1:
        ax1.text(-goda.p4 * p_scale - 0.3, z_wave_top + 0.2, f"p4={goda.p4:.1f}",
                 ha="right", fontsize=7.8, color="#922B21")

    u_scale = min(2.8, (z_base - z_bed) * 0.75) / max(goda.pu, 1.0)
    uplift_poly = [(0.0, z_base), (0.0, z_base - goda.pu * u_scale), (B, z_base)]
    ax1.add_patch(patches.Polygon(
        uplift_poly, closed=True, facecolor="#2E86C1", alpha=0.35,
        edgecolor="#1B4F72", lw=1.5, zorder=6, label="저면 양압력 (U)"
    ))
    ax1.text(0.4, z_base - goda.pu * u_scale - 0.8,
             f"pu = {goda.pu:.1f} kPa (U = {goda.U_total:.0f} kN/m)",
             fontsize=8.0, fontweight="bold", color="#1B4F72", zorder=7)

    for z_val, lbl in [(z_crest, "마루"), (z_mound, "피복"), (z_base, "저면"), (z_bed, "해저")]:
        ax1.text(x_max_plot - 0.3, z_val, f"{lbl} DL {z_val:+.1f}m", ha="right", va="center",
                 fontsize=7.6, color="#34495E")

    ax1.set_xlim(x_min_plot, x_max_plot)
    ax1.set_ylim(z_bed - 3.0, z_crest + 3.2)
    ax1.set_aspect("equal", adjustable="box")
    ax1.set_title(f"케이슨 단면 및 고다 파압·양압력 분포 (P={goda.P_total:.0f} kN/m)",
                  fontsize=10.5, fontweight="bold", color="#1B365D", pad=10)
    ax1.set_xlabel("수평 거리 x (m, 전면벽=0 / 후단전도축=B)", fontsize=8.8)
    ax1.set_ylabel("표고 DL (m)", fontsize=8.8)
    ax1.grid(True, linestyle=":", alpha=0.45)
    ax1.legend(loc="upper right", fontsize=8.0, framealpha=0.92)

    # [우측 패널] 저면 지반반력(단압) 분포 비교
    xw, qw = _bearing_profile(B, st_wave)
    xe, qe = _bearing_profile(B, st_eq)

    ax2.fill_between(xw, 0, qw, color="#E74C3C", alpha=0.22)
    ax2.plot(xw, qw, color="#C0392B", lw=2.2,
             label=f"파랑 시 (qmax={st_wave.q_max:.1f}, Fs활동={st_wave.fs_sliding:.2f})")
    ax2.fill_between(xe, 0, qe, color="#1F618D", alpha=0.20)
    ax2.plot(xe, qe, color="#1B4F72", lw=2.2, ls="-.",
             label=f"지진 시 (qmax={st_eq.q_max:.1f}, Fs활동={st_eq.fs_sliding:.2f})")
    ax2.axhline(geom.allowable_mound_bearing, color="#D35400", ls="--", lw=1.6,
                label=f"마운드 허용지지력 qa = {geom.allowable_mound_bearing:.0f} kN/m²")

    ax2.scatter([B, B], [st_wave.q_max, st_eq.q_max], color=["#C0392B", "#1B4F72"], zorder=5)
    ax2.text(B - 0.3, st_wave.q_max + 15, f"{st_wave.q_max:.1f}", ha="right",
             fontsize=8.5, fontweight="bold", color="#C0392B")
    ax2.text(B - 0.3, st_eq.q_max + 15, f"{st_eq.q_max:.1f}", ha="right",
             fontsize=8.5, fontweight="bold", color="#1B4F72")

    y_upper = max(geom.allowable_mound_bearing, st_wave.q_max, st_eq.q_max) * 1.22
    ax2.set_xlim(0, B)
    ax2.set_ylim(0, y_upper)
    ax2.set_title("저면 지반반력(단압) 분포 비교", fontsize=10.5, fontweight="bold", color="#1B365D", pad=10)
    ax2.set_xlabel("케이슨 저면 위치 x (m, 0=전면 / B=후단)", fontsize=8.8)
    ax2.set_ylabel("저면 지반반력 q (kN/m²)", fontsize=8.8)
    ax2.grid(True, linestyle=":", alpha=0.45)
    ax2.legend(loc="upper left", fontsize=8.0, framealpha=0.92)

    fig.tight_layout()
    abs_path = os.path.abspath(save_path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    fig.savefig(abs_path, dpi=300, bbox_inches="tight")
    plt.close(fig)

    if not os.path.exists(abs_path) or os.path.getsize(abs_path) == 0:
        raise RuntimeError(f"PNG 파일 저장 실패: {abs_path}")
    return abs_path

import math
from typing import Dict
from .schemas import (
    WaveCondition, CaissonGeometry, ArmorInput,
    GodaWaveResult, OvertoppingResult, ArmorCompareResult,
    TraceStep, GuardrailWarning
)

G = 9.81

def solve_wavelength(T: float, h: float, tol: float = 1e-10) -> float:
    """선형파 분산관계식 ω² = g*k*tanh(kh) Newton-Raphson 해법"""
    omega = 2.0 * math.pi / T
    y = (omega ** 2) * h / G
    x = max(y, math.sqrt(y))
    for _ in range(50):
        th = math.tanh(x)
        sech2 = 1.0 - th * th
        fx = x * th - y
        dfx = th + x * sech2
        dx = fx / dfx
        x -= dx
        if abs(dx) < tol:
            break
    return 2.0 * math.pi * h / x

def calc_goda_wave_pressure(
    wave: WaveCondition,
    geom: CaissonGeometry,
    water_level: float,
    gamma_w: float = 10.1,
    include_impulsive: bool = True,
) -> GodaWaveResult:
    traces, warnings = [], []

    h = water_level - geom.seabed_dl
    h_prime = water_level - geom.caisson_base_dl
    d = water_level - geom.mound_top_dl
    hc = geom.crest_dl - water_level
    B = geom.caisson_width
    beta = math.radians(wave.wave_angle_deg)

    if d <= 0:
        raise ValueError(f"피복 상단 수심 d={d:.2f}m가 0 이하입니다. 설계수위와 마운드 표고를 확인하세요.")

    L0 = G * (wave.Ts ** 2) / (2.0 * math.pi)
    L = solve_wavelength(wave.Ts, h)
    h_b = h + 5.0 * wave.Hs * wave.seabed_slope

    # KDS 64 10 20 고다 쇄파한계파고 (15*tan(θ)^(4/3) 적용)
    Hb_limit = 0.17 * L0 * (
        1.0 - math.exp(-1.5 * math.pi * h_b / L0 * (1.0 + 15.0 * (wave.seabed_slope ** (4.0 / 3.0))))
    )
    H_max = min(1.8 * wave.Hs, Hb_limit)

    kh2 = min(4.0 * math.pi * h / L, 100.0)
    kh1 = min(2.0 * math.pi * h / L, 100.0)

    alpha_1 = 0.6 + 0.5 * ((kh2 / math.sinh(kh2)) ** 2)
    alpha_2 = min(((h_b - d) / (3.0 * h_b)) * ((H_max / d) ** 2), 2.0 * d / H_max)
    alpha_3 = 1.0 - (h_prime / h) * (1.0 - 1.0 / math.cosh(kh1))

    # Takahashi / CEM Part VI 충격쇄파압 계수 α_I 판별
    alpha_I = 0.0
    if include_impulsive:
        alpha_I0 = min(H_max / d, 2.0)
        d11 = 0.93 * (geom.mound_berm_width / L - 0.12) + 0.36 * ((h - d) / h - 0.6)
        d22 = -0.36 * (geom.mound_berm_width / L - 0.12) + 0.93 * ((h - d) / h - 0.6)
        delta_1 = 20.0 * d11 if d11 <= 0 else 15.0 * d11
        delta_2 = 4.9 * d22 if d22 <= 0 else 3.0 * d22

        c1 = math.cosh(min(abs(delta_1), 50.0))
        if delta_2 <= 0:
            alpha_I1 = max(math.cos(delta_2) / c1, 0.0)
        else:
            alpha_I1 = 1.0 / (c1 * math.sqrt(math.cosh(min(delta_2, 50.0))))
        alpha_I = alpha_I0 * alpha_I1

    is_impulsive = include_impulsive and (alpha_I > alpha_2)
    alpha_star = max(alpha_2, alpha_I) if include_impulsive else alpha_2

    if is_impulsive:
        warnings.append(GuardrailWarning(
            code="IMPULSIVE_BREAKING_WAVE",
            severity="CRITICAL",
            standard_ref="KDS 64 10 20 / CEM Part VI",
            message=f"충격쇄파압 계수 α_I({alpha_I:.3f})가 α_2({alpha_2:.3f})를 초과합니다 (d/h={d/h:.2f}).",
            recommendation="소파블록 피복, 마운드 소단폭 조정 또는 수리모형실험 검토를 권고합니다."
        ))

    eta_star = 0.75 * (1.0 + math.cos(beta)) * H_max
    p1 = 0.5 * (1.0 + math.cos(beta)) * (alpha_1 + alpha_star * (math.cos(beta) ** 2)) * gamma_w * H_max
    p2 = p1 / math.cosh(kh1)
    p3 = alpha_3 * p1
    p4 = p1 * (1.0 - hc / eta_star) if eta_star > hc else 0.0
    hc_star = min(eta_star, hc)

    # 고다식 저면 삼각형 양압력 (α_2/α_I 미포함)
    pu = 0.5 * (1.0 + math.cos(beta)) * alpha_1 * alpha_3 * gamma_w * H_max

    # 합력 및 후단 지점(전도축) 기준 전도모멘트
    P_sub = 0.5 * (p1 + p3) * h_prime
    z_sub = (h_prime / 3.0) * (2.0 * p1 + p3) / (p1 + p3)
    P_sup = 0.5 * (p1 + p4) * hc_star
    z_sup = h_prime + (hc_star / 3.0) * (p1 + 2.0 * p4) / (p1 + p4) if (p1 + p4) > 0 else h_prime

    P_total = P_sub + P_sup
    M_P = P_sub * z_sub + P_sup * z_sup
    U_total = 0.5 * pu * B
    M_U = U_total * (2.0 / 3.0) * B

    traces.extend([
        TraceStep(item="설계파장", symbol="L", standard_ref="KDS 64 10 20",
                  formula="ω² = g·k·tanh(kh)", substitution=f"T={wave.Ts}s, h={h:.2f}m", value=round(L, 3), unit="m"),
        TraceStep(item="최고파고", symbol="H_max", standard_ref="KDS 64 10 20",
                  formula="min(1.8·H_1/3, H_b)", substitution=f"min({1.8*wave.Hs:.2f}, {Hb_limit:.2f})", value=round(H_max, 3), unit="m"),
        TraceStep(item="정수면 파압강도", symbol="p1", standard_ref="KDS 64 10 20",
                  formula="0.5(1+cosβ)(α1+α*cos²β)γw·Hmax",
                  substitution=f"α1={alpha_1:.3f}, α*={alpha_star:.3f}, Hmax={H_max:.2f}", value=round(p1, 2), unit="kN/m²"),
        TraceStep(item="저면 선단 양압력", symbol="pu", standard_ref="KDS 64 10 20",
                  formula="0.5(1+cosβ)α1·α3·γw·Hmax",
                  substitution=f"α1={alpha_1:.3f}, α3={alpha_3:.3f}", value=round(pu, 2), unit="kN/m²"),
    ])

    return GodaWaveResult(
        water_level=water_level, wavelength_L=L, H_max=H_max, eta_star=eta_star,
        alpha_1=alpha_1, alpha_2=alpha_2, alpha_3=alpha_3, alpha_I=alpha_I,
        is_impulsive=is_impulsive, p1=p1, p2=p2, p3=p3, p4=p4, pu=pu,
        P_total=P_total, U_total=U_total, M_P=M_P, M_U=M_U,
        traces=traces, warnings=warnings
    )

def calc_eurotop_overtopping(
    wave: WaveCondition,
    geom: CaissonGeometry,
    water_level: float,
    eurotop_cfg: Dict,
    q_allowable: float = 0.01,
) -> OvertoppingResult:
    traces, warnings = [], []
    Hm0 = wave.Hs
    Tm_10 = wave.Tm_10 if wave.Tm_10 else wave.Ts / 1.05
    if wave.Tm_10 is None:
        traces.append(TraceStep(
            item="스펙트럼 주기 환산", symbol="T_m-1,0", standard_ref="EurOtop 2018",
            formula="T_1/3 / 1.05", substitution=f"{wave.Ts:.2f} / 1.05", value=round(Tm_10, 3), unit="s"
        ))

    h = water_level - geom.seabed_dl
    d = water_level - geom.mound_top_dl
    Rc = geom.crest_dl - water_level
    Lm_10 = G * (Tm_10 ** 2) / (2.0 * math.pi)
    sm_10 = Hm0 / Lm_10

    rc_hm0 = Rc / Hm0
    foreshore_idx = (h ** 2) / (Hm0 * Lm_10)
    d_star = 1.35 * (d / Hm0) * (h / Lm_10)
    scale = math.sqrt(G * (Hm0 ** 3))

    if (d / h) > 0.6 and foreshore_idx > 0.23:
        regime = "plain_vertical_non_impulsive"
        c_m = eurotop_cfg["eq_7_1_mean"]
        c_d = eurotop_cfg["eq_7_2_design"]
        q_mean = scale * c_m["a"] * math.exp(-((c_m["b"] * rc_hm0) ** c_m["c"]))
        q_design = scale * c_d["a"] * math.exp(-((c_d["b"] * rc_hm0) ** c_d["c"]))
    elif (d / h) <= 0.6 and d_star <= 0.3:
        regime = "composite_impulsive"
        comp_factor = 1.3 * math.sqrt(d / h)
        if rc_hm0 < 1.35:
            q_mean = scale * comp_factor * 0.011 * math.sqrt(Hm0 / (h * sm_10)) * math.exp(-2.2 * rc_hm0)
        else:
            q_mean = scale * comp_factor * 0.0014 * math.sqrt(Hm0 / (h * sm_10)) * (rc_hm0 ** -3.0)
        q_design = q_mean * eurotop_cfg["impulsive_design_factor"]
    else:
        regime = "foreshore_non_impulsive"
        c_m = eurotop_cfg["eq_7_5_mean"]
        c_d = eurotop_cfg["eq_7_6_design"]
        q_mean = scale * c_m["a"] * math.exp(-c_m["b"] * rc_hm0)
        q_design = scale * c_d["a"] * math.exp(-c_d["b"] * rc_hm0)

    if rc_hm0 < 0.1 or rc_hm0 > 3.5:
        warnings.append(GuardrailWarning(
            code="EUROTOP_RC_HM0_RANGE",
            severity="WARNING",
            standard_ref="EurOtop 2018 Ch. 7",
            message=f"상대마루높이 Rc/Hm0 = {rc_hm0:.2f}가 일반 실험 유효범위(0.1~3.5)를 벗어났습니다.",
            recommendation="극단적 월파 또는 미소 월파 영역이므로 수리모형실험이나 보수적 여유고 확보를 검토하세요."
        ))

    status = "OK" if q_design <= q_allowable else "NG"
    traces.append(TraceStep(
        item="설계 월파량", symbol="q_design", standard_ref=f"EurOtop 2018 ({regime})",
        formula="q(+1σ) <= q_allow", substitution=f"{q_design:.5f} vs {q_allowable:.5f}",
        value=round(q_design, 6), unit="m³/s/m"
    ))

    return OvertoppingResult(
        freeboard_Rc=Rc, regime=regime, q_mean=q_mean, q_design=q_design,
        q_allowable=q_allowable, status=status, traces=traces, warnings=warnings
    )

def compare_armor_weights(wave: WaveCondition, armor: ArmorInput) -> ArmorCompareResult:
    traces, warnings = [], []
    Hs = wave.Hs
    Tm = wave.Tm if wave.Tm else wave.Ts / 1.1
    delta = (armor.unit_weight_armor / armor.unit_weight_water) - 1.0
    tan_a = 1.0 / armor.slope_cot

    # 1. KDS 64 45 10 Hudson 식
    W_hudson = (armor.unit_weight_armor * (Hs ** 3)) / (armor.hudson_kd * (delta ** 3) * armor.slope_cot)
    Dn50_hudson = (W_hudson / armor.unit_weight_armor) ** (1.0 / 3.0)

    # 2. CEM Part VI Van der Meer 식 (사석)
    N = min(wave.storm_wave_count, 7500)
    if wave.storm_wave_count > 7500:
        warnings.append(GuardrailWarning(
            code="VDM_N_CLAMPED", severity="INFO", standard_ref="CEM Part VI",
            message="폭풍 파랑수 N이 상한(7,500)을 초과하여 7,500으로 제한 적용했습니다.",
            recommendation="장시간 폭풍 조건 시 누적 피해수준(Sd) 민감도를 추가 확인하세요."
        ))

    sm = (2.0 * math.pi * Hs) / (G * (Tm ** 2))
    xi_m = tan_a / math.sqrt(sm)
    P = armor.permeability_P
    Sd = armor.damage_level_Sd
    xi_cr = (6.2 * (P ** 0.31) * math.sqrt(tan_a)) ** (1.0 / (P + 0.5))

    if xi_m < xi_cr:
        vdm_regime = "plunging"
        Ns = 6.2 * (P ** 0.18) * ((Sd / math.sqrt(N)) ** 0.2) * (xi_m ** -0.5)
    else:
        vdm_regime = "surging"
        Ns = 1.0 * (P ** -0.13) * ((Sd / math.sqrt(N)) ** 0.2) * math.sqrt(armor.slope_cot) * (xi_m ** P)

    Dn50_vdm = Hs / (delta * Ns)
    W_vdm = armor.unit_weight_armor * (Dn50_vdm ** 3)
    ratio = W_vdm / W_hudson

    traces.extend([
        TraceStep(item="Hudson 피복석 중량", symbol="W_Hudson", standard_ref="KDS 64 45 10",
                  formula="γr·H³ / (KD·Δ³·cotα)", substitution=f"KD={armor.hudson_kd}, Δ={delta:.3f}",
                  value=round(W_hudson / 9.81, 3), unit="ton"),
        TraceStep(item="Van der Meer 피복석 중량", symbol="W_VdM", standard_ref=f"CEM Part VI ({vdm_regime})",
                  formula="γr·(Hs/(Δ·Ns))³", substitution=f"ξm={xi_m:.2f}, ξcr={xi_cr:.2f}, Ns={Ns:.2f}",
                  value=round(W_vdm / 9.81, 3), unit="ton"),
    ])

    return ArmorCompareResult(
        hudson_W_kN=W_hudson, hudson_W_ton=W_hudson / G, hudson_Dn50=Dn50_hudson,
        vdm_regime=vdm_regime, vdm_W_kN=W_vdm, vdm_W_ton=W_vdm / G, vdm_Dn50=Dn50_vdm,
        vdm_to_hudson_ratio=ratio, traces=traces, warnings=warnings
    )

import math
from typing import List, Tuple, Optional
import numpy as np
from pydantic import BaseModel, Field, model_validator
from .schemas import CaissonGeometry, StabilityCaseResult, TraceStep, GuardrailWarning, CheckStatus

class SoilLayer(BaseModel):
    """원지반 개별 지층 정의 (상단 표고 -> 하단 표고)"""
    name: str = Field(..., description="지층명 (예: 상부 연약점토)")
    top_dl: float = Field(..., description="지층 상단 표고 (DL m)")
    bottom_dl: float = Field(..., description="지층 하단 표고 (DL m)")
    gamma_sub: float = Field(..., gt=0, description="수중단위중량 γ' (kN/m³)")
    c0: float = Field(0.0, ge=0.0, description="지층 상단 기준 점착력 c0 (kN/m²)")
    c_grad: float = Field(0.0, ge=0.0, description="심도별 점착력 증가율 kc (kN/m²/m)")
    phi_deg: float = Field(0.0, ge=0.0, le=45.0, description="내부마찰각 φ (deg)")

    @model_validator(mode="after")
    def check_dl(self) -> "SoilLayer":
        if self.top_dl <= self.bottom_dl:
            raise ValueError(f"{self.name}: top_dl({self.top_dl})은 bottom_dl({self.bottom_dl})보다 높아야 합니다.")
        return self

class ReplacementZone(BaseModel):
    """굴착치환 사석층 제원 (사다리꼴 단면)"""
    enabled: bool = Field(True, description="굴착치환 적용 여부")
    bottom_dl: float = Field(..., description="치환 저면 표고 (DL m)")
    front_bottom_offset: float = Field(3.0, ge=0.0, description="케이슨 전면(x=0) 기준 치환 저면 외측 여유폭 (m)")
    rear_bottom_offset: float = Field(5.0, ge=0.0, description="케이슨 후단(x=B) 기준 치환 저면 외측 여유폭 (m)")
    slope_cot: float = Field(1.5, ge=0.5, le=4.0, description="굴착 사면경사 cot(α) (통상 1:1.0 ~ 1:1.5)")
    gamma_sub: float = Field(10.0, gt=0, description="치환사석 수중단위중량 (kN/m³)")
    c: float = Field(20.0, ge=0.0, description="치환사석 점착력 (kN/m², KDS 64 11 00 표준=20)")
    phi_deg: float = Field(35.0, ge=30.0, le=45.0, description="치환사석 내부마찰각 (deg, KDS 64 11 00 표준=35)")

class FoundationSoilInput(BaseModel):
    """사석 마운드 + 굴착치환 사석 + 다층 원지반 통합 입력"""
    mound_gamma_sub: float = Field(10.0, gt=0, description="사석 마운드 수중단위중량 γ'_m (kN/m³)")
    mound_c: float = Field(20.0, ge=0.0, description="사석 마운드 점착력 (kN/m², KDS 64 11 00=20)")
    mound_phi_deg: float = Field(35.0, ge=30.0, le=45.0, description="사석 마운드 내부마찰각 (deg, KDS 64 11 00=35)")
    rear_berm_width: float = Field(3.5, ge=0.0, description="후면 마운드 소단폭 (m)")
    rear_slope_cot: float = Field(2.0, ge=1.0, le=5.0, description="후면 마운드 사면경사 cot(α)")
    spread_ratio: float = Field(1.0, ge=0.0, le=1.5, description="사석 하중분산비 H:V (1:1=1.0, 2:1=0.5)")

    replacement: Optional[ReplacementZone] = Field(None, description="굴착치환 사석 설정")
    layers: List[SoilLayer] = Field(..., min_length=1, description="원지반 다층 정보 (상부->하부 순)")
    hard_layer_dl: float = Field(..., description="지지층(활동 한계면) 상단 표고 (DL m)")

    @model_validator(mode="after")
    def sort_layers(self) -> "FoundationSoilInput":
        self.layers = sorted(self.layers, key=lambda lyr: lyr.top_dl, reverse=True)
        return self

class BishopSliceData(BaseModel):
    """검산 엑셀 출력용 개별 슬라이스 상세 데이터"""
    idx: int
    layer_name: str
    x_mid: float
    b_i: float
    z_top: float
    z_bot: float
    W_i: float
    Q_i: float
    P_i: float
    c_i: float
    phi_deg: float
    sin_a: float
    cos_a: float

class HansenResult(BaseModel):
    case_name: str
    bearing_layer_name: str
    bearing_dl: float
    mound_thickness: float
    replacement_thickness: float
    effective_width_base: float
    spread_front: float
    spread_rear: float
    dispersed_width_ground: float
    applied_stress_q: float
    c_rep: float
    bearing_phi_deg: float
    bearing_gamma_sub: float
    surcharge_q0: float
    ultimate_capacity_qu: float
    Nc: float; Nq: float; Ngamma: float
    ic: float; iq: float; igamma: float
    fs_bearing: float
    fs_required: float
    status: CheckStatus
    traces: List[TraceStep] = []
    warnings: List[GuardrailWarning] = []

class BishopBearingResult(BaseModel):
    case_name: str
    fs_min: float
    fs_required: float
    status: CheckStatus
    contact_width: float
    load_check_V: float
    xc: float; zc: float; radius: float
    z_tan: float
    x_entry: float; x_exit: float
    driving_V: float
    driving_H: float
    resisting_total: float
    evaluated_circles: int
    slices: List[BishopSliceData] = []
    traces: List[TraceStep] = []
    warnings: List[GuardrailWarning] = []

def _ground_surface_z(x: np.ndarray, geom: CaissonGeometry, soil: FoundationSoilInput) -> np.ndarray:
    B = geom.caisson_width
    z_base, z_mound, z_bed = geom.caisson_base_dl, geom.mound_top_dl, geom.seabed_dl
    z = np.full_like(x, z_bed, dtype=float)

    front_slope_len = 2.0 * max(z_mound - z_bed, 0.0)
    x_front_berm = -geom.mound_berm_width
    x_front_toe = x_front_berm - front_slope_len

    m_fslope = (x >= x_front_toe) & (x < x_front_berm)
    if front_slope_len > 0:
        z[m_fslope] = z_bed + (x[m_fslope] - x_front_toe) / front_slope_len * (z_mound - z_bed)
    z[(x >= x_front_berm) & (x < 0.0)] = z_mound

    x_rear_berm = B + soil.rear_berm_width
    z[(x >= 0.0) & (x <= x_rear_berm)] = z_base

    rear_slope_len = soil.rear_slope_cot * max(z_base - z_bed, 0.0)
    x_rear_toe = x_rear_berm + rear_slope_len
    m_rslope = (x > x_rear_berm) & (x < x_rear_toe)
    if rear_slope_len > 0:
        z[m_rslope] = z_base - (x[m_rslope] - x_rear_berm) / rear_slope_len * (z_base - z_bed)
    return z

def _replacement_bottom_z(x: np.ndarray, B: float, seabed_dl: float, rep: Optional[ReplacementZone]) -> np.ndarray:
    """수평좌표 x별 굴착치환 사석 저면 표고 z_rep(x) 반환 (치환 외 구간은 seabed_dl)"""
    z_rep = np.full_like(x, seabed_dl, dtype=float)
    if rep is None or not rep.enabled or rep.bottom_dl >= seabed_dl:
        return z_rep

    d_rep = seabed_dl - rep.bottom_dl
    x_bot_L = -rep.front_bottom_offset
    x_bot_R = B + rep.rear_bottom_offset
    x_top_L = x_bot_L - rep.slope_cot * d_rep
    x_top_R = x_bot_R + rep.slope_cot * d_rep

    # 중앙 치환 저면 구간
    z_rep[(x >= x_bot_L) & (x <= x_bot_R)] = rep.bottom_dl

    # 좌측 굴착 사면
    m_L = (x >= x_top_L) & (x < x_bot_L)
    if np.any(m_L):
        z_rep[m_L] = seabed_dl - (x[m_L] - x_top_L) / rep.slope_cot

    # 우측 굴착 사면
    m_R = (x > x_bot_R) & (x <= x_top_R)
    if np.any(m_R):
        z_rep[m_R] = seabed_dl - (x_top_R - x[m_R]) / rep.slope_cot

    return z_rep

def _contact_start_x(B: float, st: StabilityCaseResult) -> float:
    x_R = (st.sum_Mr - st.sum_Mo) / st.sum_V
    if abs(st.eccentricity_e) <= B / 6.0:
        return 0.0
    return max(0.0, B - 3.0 * x_R)

def _actual_bearing_stress(x: np.ndarray, B: float, st: StabilityCaseResult) -> np.ndarray:
    q = np.zeros_like(x, dtype=float)
    in_base = (x >= 0.0) & (x <= B)
    if not np.any(in_base):
        return q
    x_in = x[in_base]
    x_R = (st.sum_Mr - st.sum_Mo) / st.sum_V
    if x_R <= 0:
        return q

    if abs(st.eccentricity_e) <= B / 6.0:
        if st.eccentricity_e >= 0:
            q[in_base] = st.q_min + (st.q_max - st.q_min) * (x_in / B)
        else:
            q[in_base] = st.q_max - (st.q_max - st.q_min) * (x_in / B)
    else:
        x_zero = max(0.0, B - 3.0 * x_R)
        active = x_in >= x_zero
        q_vals = np.zeros_like(x_in)
        if B > x_zero:
            q_vals[active] = st.q_max * (x_in[active] - x_zero) / (B - x_zero)
        q[in_base] = q_vals
    return q

def _find_layer_at_z(z_val: float, layers: List[SoilLayer]) -> SoilLayer:
    for lyr in layers:
        if lyr.bottom_dl - 1e-6 <= z_val <= lyr.top_dl + 1e-6:
            return lyr
    return layers[-1]

def _overburden_soil_pressure(z_top: float, z_target: float, layers: List[SoilLayer]) -> float:
    """해저면(z_top)부터 z_target까지의 원지반 유효상재압 ∫γ'dz 계산"""
    if z_target >= z_top:
        return 0.0
    q = 0.0
    for lyr in layers:
        ov_top = min(z_top, lyr.top_dl)
        ov_bot = max(z_target, lyr.bottom_dl)
        if ov_top > ov_bot:
            q += (ov_top - ov_bot) * lyr.gamma_sub
    return q

def evaluate_hansen_bearing(
    geom: CaissonGeometry,
    st: StabilityCaseResult,
    soil: FoundationSoilInput,
    fs_required: float = 1.5,
    mound_surcharge_ratio: float = 0.5,
) -> HansenResult:
    """
    사석 마운드 + 굴착치환 사석 하중분산 기반 Hansen(1970) 편심·경사 지지력 검토
    """
    traces, warnings = [], []
    B = geom.caisson_width
    z_base, z_bed = geom.caisson_base_dl, geom.seabed_dl
    V, H = st.sum_V, st.sum_H

    t_mound = max(z_base - z_bed, 0.0)
    rep = soil.replacement
    rep_active = (rep is not None) and rep.enabled and (rep.bottom_dl < z_bed)
    t_rep = (z_bed - rep.bottom_dl) if rep_active else 0.0
    t_total = t_mound + t_rep
    z_bearing = rep.bottom_dl if rep_active else z_bed

    B_eff = max(B - 2.0 * abs(st.eccentricity_e), 0.1)
    raw_spread = soil.spread_ratio * t_total

    if rep_active:
        spread_front = min(raw_spread, rep.front_bottom_offset)
        spread_rear = min(raw_spread, rep.rear_bottom_offset)
        if raw_spread > rep.rear_bottom_offset:
            warnings.append(GuardrailWarning(
                code="REPLACEMENT_WIDTH_NARROW", severity="INFO", standard_ref="KDS 64 11 00",
                message=f"후면 치환 여유폭({rep.rear_bottom_offset:.1f}m)이 하중분산폭({raw_spread:.1f}m)보다 작아 분산폭을 제한했습니다.",
                recommendation="다층·치환 단면의 실제 활동면을 반영하는 간편 비숍법 결과를 주 판정으로 확인하세요."
            ))
    else:
        spread_front = raw_spread
        spread_rear = min(raw_spread, soil.rear_berm_width + 0.5 * soil.rear_slope_cot * t_mound)

    B_f = B_eff + spread_front + spread_rear
    q_app = V / B_f

    # 치환 저면(z_bearing)에서의 원지반 유효상재압 + 마운드 상재압 반영
    q_soil_ov = _overburden_soil_pressure(z_bed, z_bearing, soil.layers)
    q0 = q_soil_ov + mound_surcharge_ratio * soil.mound_gamma_sub * t_mound

    # 지지 대상 지층 판별 (z_bearing 바로 하부 지층)
    if z_bearing <= soil.hard_layer_dl + 1e-6:
        warnings.append(GuardrailWarning(
            code="FULL_REPLACEMENT_TO_HARD_LAYER", severity="INFO", standard_ref="KDS 64 11 00",
            message=f"치환 저면(DL {z_bearing:+.1f}m)이 지지층(DL {soil.hard_layer_dl:+.1f}m)에 도달한 전면치환 조건입니다.",
            recommendation="지지층 원지반 정수를 별도 입력해 단압 및 지지력을 최종 확인하세요."
        ))
    bearing_lyr = _find_layer_at_z(z_bearing - 0.05, soil.layers)

    # 대표 점착력: 점성토(φ=0)는 지지면 하부 B'_f/4 깊이 평균 강도 근사
    depth_in_lyr = max(bearing_lyr.top_dl - z_bearing, 0.0)
    if bearing_lyr.phi_deg < 1e-6:
        z_rep_c = max(z_bearing - 0.25 * B_f, soil.hard_layer_dl)
        mid_lyr = _find_layer_at_z(z_rep_c, soil.layers)
        c_top = bearing_lyr.c0 + bearing_lyr.c_grad * depth_in_lyr
        c_mid = mid_lyr.c0 + mid_lyr.c_grad * max(mid_lyr.top_dl - z_rep_c, 0.0)
        c_rep = 0.5 * (c_top + c_mid)
    else:
        c_rep = bearing_lyr.c0 + bearing_lyr.c_grad * depth_in_lyr

    phi_deg = bearing_lyr.phi_deg
    phi = math.radians(phi_deg)

    if phi_deg < 1e-6:
        Nc, Nq, Ngamma = math.pi + 2.0, 1.0, 0.0
        ratio_H = H / (B_f * max(c_rep, 1e-6))
        if ratio_H >= 1.0:
            ic, iq, igamma, qu = 0.0, 1.0, 1.0, q0
            warnings.append(GuardrailWarning(
                code="HANSEN_CLAY_SLIDING", severity="CRITICAL", standard_ref="Hansen (1970)",
                message=f"수평력 H({H:.1f}kN/m)가 {bearing_lyr.name} 수평 전단저항({B_f*c_rep:.1f}kN/m)을 초과합니다.",
                recommendation="굴착치환 심도 확대, DCM/SCP 개량 또는 케이슨 폭 확대를 검토하세요."
            ))
        else:
            ic, iq, igamma = 0.5 * (1.0 + math.sqrt(1.0 - ratio_H)), 1.0, 1.0
            qu = c_rep * Nc * ic + q0
    else:
        Nq = math.exp(math.pi * math.tan(phi)) * (math.tan(math.pi / 4.0 + phi / 2.0) ** 2)
        Nc = (Nq - 1.0) / math.tan(phi)
        Ngamma = 1.5 * (Nq - 1.0) * math.tan(phi)
        denom = V + B_f * c_rep / math.tan(phi)
        iq = max(1.0 - 0.5 * H / denom, 0.0) ** 5
        igamma = max(1.0 - 0.7 * H / denom, 0.0) ** 5
        ic = iq - (1.0 - iq) / max(Nq - 1.0, 1e-6)
        qu = c_rep * Nc * ic + q0 * Nq * iq + 0.5 * bearing_lyr.gamma_sub * B_f * Ngamma * igamma

    fs = qu / q_app if q_app > 0 else 999.0
    status: CheckStatus = "OK" if fs >= fs_required else "NG"

    traces.extend([
        TraceStep(item="사석 분산폭 (치환 포함)", symbol="B'_f", standard_ref="KDS 64 11 00",
                  formula="B' + ΔB_front + ΔB_rear (총 사석두께 t)",
                  substitution=f"t={t_total:.1f}m(마운드{t_mound:.1f}+치환{t_rep:.1f}), B'f={B_f:.2f}m",
                  value=round(B_f, 3), unit="m"),
        TraceStep(item="Hansen 극한지지력", symbol="q_u", standard_ref="Hansen (1970)",
                  formula="c·Nc·ic + q0·Nq·iq + 0.5·γ'·B'f·Nγ·iγ",
                  substitution=f"{bearing_lyr.name}, c={c_rep:.1f}, φ={phi_deg:.1f}°, q0={q0:.1f}",
                  value=round(qu, 1), unit="kN/m²"),
        TraceStep(item="Hansen 지지력 안전율", symbol="Fs_Hansen", standard_ref="KDS 64 11 00",
                  formula="q_u / (ΣV / B'_f)",
                  substitution=f"{qu:.1f} / {q_app:.1f} (기준 >= {fs_required:.2f})",
                  value=round(fs, 3)),
    ])

    return HansenResult(
        case_name=st.case_name, bearing_layer_name=bearing_lyr.name, bearing_dl=z_bearing,
        mound_thickness=t_mound, replacement_thickness=t_rep,
        effective_width_base=B_eff, spread_front=spread_front, spread_rear=spread_rear,
        dispersed_width_ground=B_f, applied_stress_q=q_app,
        c_rep=c_rep, bearing_phi_deg=phi_deg, bearing_gamma_sub=bearing_lyr.gamma_sub,
        surcharge_q0=q0, ultimate_capacity_qu=qu,
        Nc=Nc, Nq=Nq, Ngamma=Ngamma, ic=ic, iq=iq, igamma=igamma,
        fs_bearing=fs, fs_required=fs_required, status=status,
        traces=traces, warnings=warnings
    )

def _solve_kds_bishop_multilayer(
    xc: float, zc: float, x_zero: float,
    geom: CaissonGeometry, st: StabilityCaseResult, soil: FoundationSoilInput,
    n_load: int = 20, n_rear: int = 18, collect_slices: bool = False
):
    """KDS 64 11 00 다층 + 굴착치환 사석 간편 비숍법 단일 원호 해석"""
    B = geom.caisson_width
    z_base, z_bed = geom.caisson_base_dl, geom.seabed_dl
    rep = soil.replacement
    rep_enabled = (rep is not None) and rep.enabled and (rep.bottom_dl < z_bed)

    if xc <= x_zero + 0.5 or zc <= z_base + 0.5:
        return None

    R = math.hypot(xc - x_zero, zc - z_base)
    z_tan = zc - R
    if z_tan < soil.hard_layer_dl - 1e-6 or z_tan > z_base - 1.0:
        return None

    # 우측 지표 탈출점 탐색
    x_scan = np.linspace(x_zero + 0.05, xc + R - 1e-4, 220)
    z_arc_scan = zc - np.sqrt(np.maximum(R ** 2 - (x_scan - xc) ** 2, 0.0))
    z_surf_scan = _ground_surface_z(x_scan, geom, soil)
    diff = z_arc_scan - z_surf_scan

    out_idx = np.where(diff >= 0.0)[0]
    if len(out_idx) == 0 or int(out_idx[0]) == 0:
        return None
    k = int(out_idx[0])
    d0, d1 = diff[k - 1], diff[k]
    t = -d0 / (d1 - d0) if (d1 - d0) > 1e-12 else 0.0
    x_exit = float(x_scan[k - 1] + t * (x_scan[k] - x_scan[k - 1]))
    if x_exit <= B + 0.5:
        return None

    edges_load = np.linspace(x_zero, B, n_load + 1)
    edges_rear = np.linspace(B, x_exit, n_rear + 1)
    edges = np.concatenate([edges_load[:-1], edges_rear])

    x_mid = 0.5 * (edges[:-1] + edges[1:])
    b_i = edges[1:] - edges[:-1]
    z_top = _ground_surface_z(x_mid, geom, soil)
    z_bot = zc - np.sqrt(np.maximum(R ** 2 - (x_mid - xc) ** 2, 0.0))

    valid = z_top > z_bot
    if np.count_nonzero(valid) < 8:
        return None

    x_mid, b_i, z_top, z_bot = x_mid[valid], b_i[valid], z_top[valid], z_bot[valid]
    z_rep_x = _replacement_bottom_z(x_mid, B, z_bed, rep)

    # 1) 다층 + 굴착치환 슬라이스 자중 정확 적분
    h_mound = np.maximum(0.0, z_top - np.maximum(z_bot, z_bed))
    W_i = h_mound * soil.mound_gamma_sub * b_i

    if rep_enabled:
        h_rep = np.maximum(0.0, np.minimum(z_top, z_bed) - np.maximum(z_bot, z_rep_x))
        W_i = W_i + h_rep * rep.gamma_sub * b_i
        soil_top_limit = np.minimum(z_top, z_rep_x)
    else:
        soil_top_limit = np.minimum(z_top, z_bed)

    for lyr in soil.layers:
        ov_top = np.minimum(soil_top_limit, lyr.top_dl)
        ov_bot = np.maximum(z_bot, lyr.bottom_dl)
        h_lyr = np.maximum(0.0, ov_top - ov_bot)
        W_i = W_i + h_lyr * lyr.gamma_sub * b_i

    # 2) 케이슨 실제 저면반력 q(x) 재하
    q_i = _actual_bearing_stress(x_mid, B, st)
    Q_i = q_i * b_i
    load_check_V = float(np.sum(Q_i))
    P_i = W_i + Q_i

    # 3) 원호 저면(z_bot) 위치별 전단강도 (마운드 / 치환사석 / 원지반 다층)
    n_sl = len(x_mid)
    c_i = np.zeros(n_sl, dtype=float)
    phi_deg_i = np.zeros(n_sl, dtype=float)
    layer_names = [""] * n_sl if collect_slices else None

    # 기본값: 원지반 다층 매핑
    for lyr in reversed(soil.layers):
        mask = (z_bot <= lyr.top_dl + 1e-6) & (z_bot >= lyr.bottom_dl - 1e-6)
        c_i[mask] = lyr.c0 + lyr.c_grad * np.maximum(lyr.top_dl - z_bot[mask], 0.0)
        phi_deg_i[mask] = lyr.phi_deg
        if collect_slices:
            for idx_m in np.where(mask)[0]:
                layer_names[idx_m] = lyr.name

    # 치환사석 덮어쓰기
    if rep_enabled:
        in_rep = (z_bot <= z_bed + 1e-9) & (z_bot >= z_rep_x - 1e-9) & (z_rep_x < z_bed - 1e-6)
        c_i[in_rep] = rep.c
        phi_deg_i[in_rep] = rep.phi_deg
        if collect_slices:
            for idx_m in np.where(in_rep)[0]:
                layer_names[idx_m] = "굴착치환 사석"

    # 사석 마운드 덮어쓰기
    in_mound = z_bot > z_bed + 1e-9
    c_i[in_mound] = soil.mound_c
    phi_deg_i[in_mound] = soil.mound_phi_deg
    if collect_slices:
        for idx_m in np.where(in_mound)[0]:
            layer_names[idx_m] = "사석 마운드"

    sin_a = (xc - x_mid) / R
    cos_a = np.sqrt(np.maximum(1.0 - sin_a ** 2, 1e-6))
    tan_phi_i = np.tan(np.radians(phi_deg_i))

    lever_H = zc - z_base
    driving_V = float(np.sum(P_i * sin_a))
    driving_H = float(st.sum_H * lever_H / R)
    driving = driving_V + driving_H
    if driving <= 1e-2:
        return None

    Fs = 1.5
    resisting = 0.0
    for _ in range(35):
        m_alpha = cos_a + (sin_a * tan_phi_i) / Fs
        if np.min(m_alpha) < 0.2:
            return None
        resisting = float(np.sum((c_i * b_i + P_i * tan_phi_i) / m_alpha))
        Fs_new = resisting / driving
        if Fs_new <= 0:
            return None
        if abs(Fs_new - Fs) < 1e-5:
            Fs = Fs_new
            break
        Fs = Fs_new

    slices_out = []
    if collect_slices:
        for i in range(n_sl):
            slices_out.append(BishopSliceData(
                idx=i + 1, layer_name=layer_names[i] or soil.layers[-1].name,
                x_mid=float(x_mid[i]), b_i=float(b_i[i]),
                z_top=float(z_top[i]), z_bot=float(z_bot[i]),
                W_i=float(W_i[i]), Q_i=float(Q_i[i]), P_i=float(P_i[i]),
                c_i=float(c_i[i]), phi_deg=float(phi_deg_i[i]),
                sin_a=float(sin_a[i]), cos_a=float(cos_a[i])
            ))

    return Fs, R, x_exit, driving_V, driving_H, resisting, load_check_V, slices_out

def evaluate_bishop_bearing(
    geom: CaissonGeometry,
    st: StabilityCaseResult,
    soil: FoundationSoilInput,
    fs_required: float = 1.0,
) -> BishopBearingResult:
    """KDS 64 11 00 / OCDI 다층 + 굴착치환 사석 간편 비숍법 2단계 임계원 탐색"""
    traces, warnings = [], []
    B = geom.caisson_width
    z_base = geom.caisson_base_dl
    x_zero = _contact_start_x(B, st)
    B_c = B - x_zero

    best = None
    eval_count = 0

    xc_grid = np.linspace(x_zero + 0.35 * B_c, B + 1.3 * B, 26)
    zc_grid = np.linspace(z_base + 0.25 * B_c, z_base + 2.2 * B, 26)

    for xc in xc_grid:
        for zc in zc_grid:
            eval_count += 1
            res = _solve_kds_bishop_multilayer(
                float(xc), float(zc), x_zero, geom, st, soil, n_load=16, n_rear=14, collect_slices=False
            )
            if res is not None:
                fs = res[0]
                if best is None or fs < best[0]:
                    best = (fs, float(xc), float(zc))

    if best is None:
        raise RuntimeError("유효한 활동원호를 찾지 못했습니다. 지층 표고와 지지층(hard_layer_dl)을 확인하세요.")

    _, bx, bz = best
    dx = (xc_grid[1] - xc_grid[0]) * 1.5
    dz = (zc_grid[1] - zc_grid[0]) * 1.5

    for xc in np.linspace(max(x_zero + 0.5, bx - dx), bx + dx, 11):
        for zc in np.linspace(max(z_base + 0.5, bz - dz), bz + dz, 11):
            eval_count += 1
            res = _solve_kds_bishop_multilayer(
                float(xc), float(zc), x_zero, geom, st, soil, n_load=24, n_rear=20, collect_slices=False
            )
            if res is not None and res[0] < best[0]:
                best = (res[0], float(xc), float(zc))

    # 최종 임계원에 대해 검산 엑셀용 슬라이스 데이터(총 36분할) 추출
    _, xc_opt, zc_opt = best
    final = _solve_kds_bishop_multilayer(
        xc_opt, zc_opt, x_zero, geom, st, soil, n_load=20, n_rear=16, collect_slices=True
    )
    fs_min, R, x_ex, dV, dH, R_tot, load_V, slices_data = final
    z_tan = zc_opt - R
    status: CheckStatus = "OK" if fs_min >= fs_required else "NG"

    if status == "NG":
        warnings.append(GuardrailWarning(
            code="FOUNDATION_BEARING_NG", severity="CRITICAL", standard_ref="KDS 64 11 00",
            message=f"간편 비숍법 최소 지지력 안전율({fs_min:.3f})이 허용기준({fs_required:.2f}) 미만입니다.",
            recommendation="굴착치환 사석 심도/폭 확대, DCM·SCP 지반개량 또는 케이슨 폭 확대를 검토하세요."
        ))

    rep_txt = f"치환 DL {soil.replacement.bottom_dl:+.1f}m" if (soil.replacement and soil.replacement.enabled) else "무치환"
    traces.append(TraceStep(
        item="다층 간편 비숍법 지지력", symbol="Fs_Bishop", standard_ref="KDS 64 11 00 / OCDI",
        formula="실제 저면반력 q(x) + 다층·치환 슬라이스 적분",
        substitution=f"{rep_txt}, 중심({xc_opt:.1f},{zc_opt:.1f}), R={R:.1f}m, 최저 DL {z_tan:+.1f}m",
        value=round(fs_min, 3)
    ))

    return BishopBearingResult(
        case_name=st.case_name, fs_min=fs_min, fs_required=fs_required, status=status,
        contact_width=B_c, load_check_V=load_V,
        xc=xc_opt, zc=zc_opt, radius=R, z_tan=z_tan, x_entry=x_zero, x_exit=x_ex,
        driving_V=dV, driving_H=dH, resisting_total=R_tot,
        evaluated_circles=eval_count, slices=slices_data, traces=traces, warnings=warnings
    )

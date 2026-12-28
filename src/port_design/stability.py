from typing import Dict, Optional, Literal
from .schemas import CaissonGeometry, GodaWaveResult, StabilityCaseResult, TraceStep, GuardrailWarning

def evaluate_caisson_stability(
    geom: CaissonGeometry,
    load_case: Literal["wave", "seismic"],
    allowable_cfg: Dict,
    goda: Optional[GodaWaveResult] = None,
    kh: float = 0.0,
) -> StabilityCaseResult:
    traces, warnings = [], []
    B = geom.caisson_width
    W_eff = geom.total_air_weight - geom.buoyancy_at_wl
    M_R = W_eff * geom.centroid_x_from_heel

    if load_case == "wave":
        if goda is None:
            raise ValueError("파랑 시 검토에는 GodaWaveResult가 필요합니다.")
        sum_V = W_eff - goda.U_total
        sum_H = goda.P_total
        sum_Mo = goda.M_P + goda.M_U
        req_slide = allowable_cfg["wave"]["sliding"]
        req_over = allowable_cfg["wave"]["overturning"]
        case_name = f"파랑 시 (DL {goda.water_level:+.2f}m)"
    else:
        # KDS 64 17 00: 지진 시 설계파압·파랑양압력 동시 발생 제외, 관성력은 공기중 총자중 기준
        H_eq = kh * geom.total_air_weight
        sum_V = W_eff
        sum_H = H_eq
        sum_Mo = H_eq * geom.centroid_z_from_base
        req_slide = allowable_cfg["seismic"]["sliding"]
        req_over = allowable_cfg["seismic"]["overturning"]
        case_name = f"지진 시 (kh={kh:.3f})"

    if sum_V <= 0:
        raise ValueError("유효연직력(ΣV)이 0 이하입니다. 부상 또는 단면 부족 상태입니다.")

    fs_slide = (geom.friction_coeff * sum_V) / sum_H if sum_H > 0 else 999.0
    fs_over = M_R / sum_Mo if sum_Mo > 0 else 999.0

    x_R = (M_R - sum_Mo) / sum_V
    e = (B / 2.0) - x_R

    if x_R <= 0:
        q_max, q_min, bearing_status = 99999.0, 0.0, "NG"
        warnings.append(GuardrailWarning(
            code="OVERTURNING_FAILURE", severity="CRITICAL", standard_ref="KDS 64 45 10",
            message="합력 작용위치(x_R)가 저면 바깥으로 이탈했습니다.",
            recommendation="케이슨 폭(B)을 확대하거나 중량을 증대하세요."
        ))
    elif abs(e) <= B / 6.0:
        q_max = (sum_V / B) * (1.0 + 6.0 * abs(e) / B)
        q_min = (sum_V / B) * (1.0 - 6.0 * abs(e) / B)
        bearing_status = "OK" if q_max <= geom.allowable_mound_bearing else "NG"
    else:
        # 삼각형 분포 (저면 일부 이격)
        q_max = (2.0 * sum_V) / (3.0 * x_R)
        q_min = 0.0
        bearing_status = "OK" if q_max <= geom.allowable_mound_bearing else "NG"

    slide_status = "OK" if fs_slide >= req_slide else "NG"
    over_status = "OK" if fs_over >= req_over else "NG"
    overall = "OK" if all(s == "OK" for s in [slide_status, over_status, bearing_status]) else "NG"

    traces.extend([
        TraceStep(item="활동 안전율", symbol="Fs_slide", standard_ref="KDS 64 45 10 / 64 17 00",
                  formula="μ·ΣV / ΣH", substitution=f"{geom.friction_coeff}×{sum_V:.1f} / {sum_H:.1f}",
                  value=round(fs_slide, 3)),
        TraceStep(item="전도 안전율", symbol="Fs_over", standard_ref="KDS 64 45 10 / 64 17 00",
                  formula="ΣMr / ΣMo", substitution=f"{M_R:.1f} / {sum_Mo:.1f}",
                  value=round(fs_over, 3)),
        TraceStep(item="저면 최대단압", symbol="q_max", standard_ref="KDS 64 45 10",
                  formula="사다리꼴/삼각형 분포", substitution=f"e={e:.3f}m (B/6={B/6:.3f}m)",
                  value=round(q_max, 1), unit="kN/m²"),
    ])

    return StabilityCaseResult(
        case_name=case_name, sum_V=sum_V, sum_H=sum_H, sum_Mr=M_R, sum_Mo=sum_Mo,
        fs_sliding=fs_slide, fs_sliding_req=req_slide, sliding_status=slide_status,
        fs_overturning=fs_over, fs_overturning_req=req_over, overturning_status=over_status,
        eccentricity_e=e, q_max=q_max, q_min=q_min, q_allowable=geom.allowable_mound_bearing,
        bearing_status=bearing_status, overall_status=overall, traces=traces, warnings=warnings
    )

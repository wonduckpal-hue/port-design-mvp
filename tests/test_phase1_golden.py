import math
import yaml
import pytest
from port_design.schemas import WaveCondition, CaissonGeometry, ArmorInput
from port_design.hydraulics import (
    solve_wavelength, calc_goda_wave_pressure,
    calc_eurotop_overtopping, compare_armor_weights
)
from port_design.stability import evaluate_caisson_stability

@pytest.fixture(scope="module")
def cfg():
    with open("standards/codes.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

@pytest.fixture
def base_wave():
    return WaveCondition(Hs=4.5, Ts=10.5, wave_angle_deg=15.0, seabed_slope=0.01)

@pytest.fixture
def base_geom():
    return CaissonGeometry(
        crest_dl=6.5, caisson_base_dl=-10.0, caisson_width=14.0,
        mound_top_dl=-8.5, mound_berm_width=5.0, seabed_dl=-13.0,
        total_air_weight=4800.0, buoyancy_at_wl=1700.0,
        centroid_x_from_heel=7.0, centroid_z_from_base=7.8
    )

def test_dispersion_relation_residual():
    """선형파 분산관계식 ω² = g·k·tanh(kh) 수렴 정확도 및 심해 극한 검증"""
    T, h = 10.0, 15.0
    L = solve_wavelength(T, h)
    k = 2.0 * math.pi / L
    omega = 2.0 * math.pi / T
    residual = abs(omega ** 2 - 9.81 * k * math.tanh(k * h))
    assert residual < 1e-8

    # 심해 조건(h/L > 0.5)에서 L ≈ gT²/(2π) 일치 확인
    L_deep = solve_wavelength(8.0, 200.0)
    L0 = 9.81 * (8.0 ** 2) / (2.0 * math.pi)
    assert math.isclose(L_deep, L0, rel_tol=1e-4)

def test_goda_wave_angle_and_impulsive_guardrail(base_wave, base_geom):
    """직각 입사파(β=0)가 경사 입사파보다 크며, 얕은 마운드 조건에서 충격쇄파 경고 발생 확인"""
    w_normal = base_wave.model_copy(update={"wave_angle_deg": 0.0})
    res_0 = calc_goda_wave_pressure(w_normal, base_geom, water_level=2.0)
    res_15 = calc_goda_wave_pressure(base_wave, base_geom, water_level=2.0)
    assert res_0.p1 > res_15.p1
    assert res_0.P_total > res_15.P_total

    # 높은 마운드(d/h <= 0.4) + 넓은 소단폭 -> Takahashi 충격쇄파압 경고 유도
    shallow_mound = base_geom.model_copy(update={
        "mound_top_dl": -3.5, "caisson_base_dl": -4.5, "mound_berm_width": 12.0
    })
    res_imp = calc_goda_wave_pressure(w_normal, shallow_mound, water_level=1.0)
    assert res_imp.is_impulsive is True
    assert any(w.code == "IMPULSIVE_BREAKING_WAVE" for w in res_imp.warnings)

def test_eurotop_monotonicity_and_design_margin(cfg, base_wave, base_geom):
    """EurOtop 설계값(+1σ)이 평균값보다 크고, 마루높이 증가 시 월파량 단조 감소 확인"""
    r_low = calc_eurotop_overtopping(base_wave, base_geom, water_level=2.0, eurotop_cfg=cfg["eurotop_2018"])
    high_crest = base_geom.model_copy(update={"crest_dl": 8.5})
    r_high = calc_eurotop_overtopping(base_wave, high_crest, water_level=2.0, eurotop_cfg=cfg["eurotop_2018"])

    assert r_low.q_design > r_low.q_mean
    assert r_high.q_design < r_low.q_design

    # 극단적 저마루(Rc/Hm0 < 0.1)에서 유효범위 경고 확인
    very_low = base_geom.model_copy(update={"crest_dl": 2.2})
    r_warn = calc_eurotop_overtopping(base_wave, very_low, water_level=2.0, eurotop_cfg=cfg["eurotop_2018"])
    assert any(w.code == "EUROTOP_RC_HM0_RANGE" for w in r_warn.warnings)

def test_armor_hudson_and_vdm_regimes():
    """Hudson 중량 비례성 및 Van der Meer 권파/쇄파 전환·N 상한 클램핑 확인"""
    armor = ArmorInput(hudson_kd=4.0, slope_cot=2.0, permeability_P=0.4, damage_level_Sd=2.0)

    # 단주기 급파 -> plunging, 장주기 완파 -> surging
    w_steep = WaveCondition(Hs=4.0, Ts=7.0, storm_wave_count=9000)
    w_long = WaveCondition(Hs=2.0, Ts=14.0, storm_wave_count=3000)

    res_steep = compare_armor_weights(w_steep, armor)
    res_long = compare_armor_weights(w_long, armor)

    assert res_steep.vdm_regime == "plunging"
    assert res_long.vdm_regime == "surging"
    assert any(w.code == "VDM_N_CLAMPED" for w in res_steep.warnings)

    # Hudson W는 Hs^3에 정확히 비례 (4.0^3 / 2.0^3 = 8.0)
    assert math.isclose(res_steep.hudson_W_kN / res_long.hudson_W_kN, 8.0, rel_tol=1e-9)

def test_eccentricity_boundary_continuity_and_seismic_exclusion(cfg):
    """편심 e = B/6 경계 직전·직후 저면단압 연속성 및 지진 시 파랑양압력 배제 검증"""
    # B=12m -> B/6=2m, W_eff=3000kN/m -> e=2m일 때 qmax = 2*3000/12 = 500 kN/m²
    geom = CaissonGeometry(
        crest_dl=5.0, caisson_base_dl=-10.0, caisson_width=12.0,
        mound_top_dl=-8.5, mound_berm_width=4.0, seabed_dl=-13.0,
        total_air_weight=4000.0, buoyancy_at_wl=1000.0,
        centroid_x_from_heel=6.0, centroid_z_from_base=6.0
    )
    # Mo = kh * 4000 * 6 = 24000 * kh -> kh = 0.25에서 정확히 e = B/6
    st_trap = evaluate_caisson_stability(geom, "seismic", cfg["allowable_fs"], kh=0.25 - 1e-6)
    st_tri = evaluate_caisson_stability(geom, "seismic", cfg["allowable_fs"], kh=0.25 + 1e-6)

    assert math.isclose(st_trap.q_max, 500.0, rel_tol=1e-4)
    assert math.isclose(st_tri.q_max, 500.0, rel_tol=1e-4)
    assert math.isclose(st_trap.q_max, st_tri.q_max, rel_tol=1e-4)
    assert st_tri.q_min == 0.0
    # 지진 시 sum_V는 파랑양압력 차감 없이 W_eff와 동일
    assert math.isclose(st_trap.sum_V, 3000.0, rel_tol=1e-9)

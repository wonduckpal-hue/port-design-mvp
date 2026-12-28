import math
from typing import Dict, Tuple, Optional
import yaml
from pydantic import BaseModel, Field
from .schemas import CaissonGeometry, ArmorCompareResult
from .geotech import FoundationSoilInput

G = 9.81

class CaissonSectionDetail(BaseModel):
    """케이슨 실제 부재 두께 및 철근비 제원 (실무 물량·자중 산출용)"""
    caisson_length: float = Field(20.0, gt=5.0, description="케이슨 1함 연장 Lc (m)")
    t_bottom: float = Field(1.0, gt=0.4, description="저판 두께 (m)")
    t_front_wall: float = Field(0.60, gt=0.3, description="전면 외벽 두께 (m)")
    t_rear_wall: float = Field(0.50, gt=0.3, description="후면 외벽 두께 (m)")
    t_side_wall: float = Field(0.50, gt=0.3, description="양 측벽(단부) 두께 (m)")
    t_inner_wall: float = Field(0.35, gt=0.2, description="내부 종·횡격벽 두께 (m)")
    target_cell_size: float = Field(4.0, gt=2.0, description="격실 표준 간격 (m)")
    parapet_height: float = Field(3.5, ge=1.0, description="상치콘크리트 높이 (m)")
    parapet_fill_ratio: float = Field(0.85, ge=0.4, le=1.0, description="상치콘크리트 단면 충실률")

    rebar_kg_per_m3_box: float = Field(135.0, gt=50.0, description="케이슨 구체 철근비 (kg/m³)")
    rebar_kg_per_m3_cap: float = Field(65.0, gt=20.0, description="상치콘크리트 철근비 (kg/m³)")

    gamma_concrete: float = Field(24.0, gt=20.0)
    gamma_concrete_sub: float = Field(14.0, gt=10.0)
    gamma_fill: float = Field(18.0, gt=14.0)
    gamma_fill_sub: float = Field(10.0, gt=7.0)

class DetailedCostBreakdown(BaseModel):
    """단위연장(1m)당 실무 공종별 물량 및 공사비 내역"""
    # 물량
    vol_box_concrete: float        # m³/m
    vol_cap_concrete: float        # m³/m
    vol_total_concrete: float      # m³/m
    concrete_ratio_actual: float   # 실제 콘크리트 체적비
    rebar_ton: float               # ton/m
    formwork_m2: float             # m²/m
    vol_fill: float                # m³/m
    hull_weight_per_unit_ton: float # 1함 공기중 빈 함체 중량 (ton)
    install_tier_label: str        # 적용 장비 급수
    vol_core_stone: float          # m³/m (기초사석)
    vol_armor_stone: float         # m³/m (피복석)
    area_leveling_m2: float        # m²/m (수중 고르기)
    vol_replace: float             # m³/m (준설·치환사석)

    # 공종별 직접공사비 (원/m)
    cost_concrete_rebar_form: float
    cost_fab_install: float
    cost_fill: float
    cost_mound_total: float
    cost_replace_total: float
    direct_cost_krw: float         # 순공사비 (직접비 소계)
    indirect_cost_krw: float       # 제경비
    vat_krw: float                 # 부가세 (옵션)
    total_cost_krw: float          # 총 공사비 (원/m)

    # 단가 메타 스탬프
    price_effective_date: str
    escalation_factor: float

def load_unit_prices(yaml_path: str = "standards/unit_prices.yaml") -> Dict:
    with open(yaml_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def build_detailed_caisson(
    base_geom: CaissonGeometry,
    B: float,
    crest_dl: float,
    water_level: float,
    sec: CaissonSectionDetail,
) -> Tuple[CaissonGeometry, Dict[str, float]]:
    """
    실제 외벽·격벽·저판·상치 두께를 반영해 정확한 물량·자중·부력·무게중심(DL 기준) 산정
    """
    z_base = base_geom.caisson_base_dl
    H_tot = crest_dl - z_base
    if H_tot <= sec.parapet_height + 1.5:
        raise ValueError(f"케이슨 총고({H_tot:.1f}m)가 상치높이({sec.parapet_height:.1f}m) 대비 너무 작습니다.")

    h_cap = sec.parapet_height
    h_box = H_tot - h_cap
    z_box_top = z_base + h_box
    h_wall = max(h_box - sec.t_bottom, 0.5)

    # 격실 수 및 벽체 두께 합계
    n_cells_w = max(2, int(round(B / sec.target_cell_size)))
    n_long_inner = n_cells_w - 1
    n_cells_l = max(2, int(round(sec.caisson_length / sec.target_cell_size)))
    n_trans_inner = n_cells_l - 1

    # 1) 구체 콘크리트 체적 (m³/m)
    v_bottom = B * sec.t_bottom
    w_long_walls = sec.t_front_wall + sec.t_rear_wall + n_long_inner * sec.t_inner_wall
    v_long_walls = w_long_walls * h_wall

    cavity_w = max(B - w_long_walls, 0.5)
    trans_wall_ratio = (2.0 * sec.t_side_wall + n_trans_inner * sec.t_inner_wall) / sec.caisson_length
    v_trans_walls = trans_wall_ratio * cavity_w * h_wall

    v_box_conc = v_bottom + v_long_walls + v_trans_walls
    v_fill = max(0.0, B * h_box - v_box_conc)
    v_cap_conc = B * h_cap * sec.parapet_fill_ratio
    v_tot_conc = v_box_conc + v_cap_conc

    # 2) 거푸집 면적 (m²/m): 외벽 양면 + 종격벽 양면 + 횡격벽 양면(연장당 환산) + 상치 측면
    form_box = (2.0 * (2 + n_long_inner) * h_wall) + (2.0 * (1 + n_trans_inner) / sec.caisson_length * cavity_w * h_wall)
    form_cap = 2.0 * h_cap
    form_total = form_box + form_cap

    # 3) 철근량 (ton/m)
    rebar_ton = (v_box_conc * sec.rebar_kg_per_m3_box + v_cap_conc * sec.rebar_kg_per_m3_cap) / 1000.0

    # 4) 1함 빈 함체 중량 (ton, FD/크레인 장비 급수 판정 기준)
    hull_weight_ton = (v_box_conc * sec.caisson_length * sec.gamma_concrete) / G

    # 5) 수위(DL) 기준 구간별 정확한 공기중 자중·유효자중·무게중심 산정
    h_box_sub = max(0.0, min(water_level, z_box_top) - z_base)
    h_box_dry = h_box - h_box_sub
    sub_ratio_box = h_box_sub / h_box

    h_cap_sub = max(0.0, min(water_level, crest_dl) - z_box_top)
    sub_ratio_cap = h_cap_sub / h_cap

    W_box_air = v_box_conc * sec.gamma_concrete + v_fill * sec.gamma_fill
    W_box_eff = (
        v_box_conc * ((1.0 - sub_ratio_box) * sec.gamma_concrete + sub_ratio_box * sec.gamma_concrete_sub)
        + v_fill * ((1.0 - sub_ratio_box) * sec.gamma_fill + sub_ratio_box * sec.gamma_fill_sub)
    )
    W_cap_air = v_cap_conc * sec.gamma_concrete
    W_cap_eff = v_cap_conc * ((1.0 - sub_ratio_cap) * sec.gamma_concrete + sub_ratio_cap * sec.gamma_concrete_sub)

    W_air = W_box_air + W_cap_air
    W_eff = W_box_eff + W_cap_eff
    U_b = max(0.0, W_air - W_eff)

    # 지진 관성력용 공기중 총자중 무게중심 높이 (저면 기준)
    z_cg = (W_box_air * (0.5 * h_box) + W_cap_air * (h_box + 0.5 * h_cap)) / W_air

    geom_out = base_geom.model_copy(update={
        "crest_dl": crest_dl,
        "caisson_width": B,
        "total_air_weight": round(W_air, 2),
        "buoyancy_at_wl": round(U_b, 2),
        "centroid_x_from_heel": B / 2.0,
        "centroid_z_from_base": round(z_cg, 3),
    })

    qty = {
        "vol_box_concrete": v_box_conc,
        "vol_cap_concrete": v_cap_conc,
        "vol_total_concrete": v_tot_conc,
        "concrete_ratio_actual": v_tot_conc / (B * H_tot),
        "rebar_ton": rebar_ton,
        "formwork_m2": form_total,
        "vol_fill": v_fill,
        "hull_weight_per_unit_ton": hull_weight_ton,
    }
    return geom_out, qty

def calc_detailed_cost(
    geom: CaissonGeometry,
    qty: Dict[str, float],
    soil: FoundationSoilInput,
    rep_bottom_dl: float,
    price_table: Dict,
    sec: CaissonSectionDetail,
    armor_res: Optional[ArmorCompareResult] = None,
) -> DetailedCostBreakdown:
    """외부 YAML 단가표 + 건설공사비지수 에스컬레이션을 반영한 공종별 공사비 산정"""
    meta = price_table["meta"]
    esc = float(meta["current_cost_index"]) / float(meta["base_cost_index"])

    B = geom.caisson_width
    z_bed = geom.seabed_dl
    t_base = max(0.0, geom.caisson_base_dl - z_bed)
    t_front = max(0.0, geom.mound_top_dl - z_bed)

    # 1) 케이슨 본체·상치 직접비 (콘크리트 + 철근 + 거푸집)
    cw = price_table["caisson_works"]
    c_crf = (
        qty["vol_total_concrete"] * cw["concrete_ready_mix_and_pour"]
        + qty["rebar_ton"] * cw["rebar_supply_and_place"]
        + qty["formwork_m2"] * cw["formwork_slip_and_gang"]
    ) * esc
    c_fill = qty["vol_fill"] * cw["fill_material"] * esc

    # 2) 1함 빈 함체 중량 구간별 제작·진수·예인·거치비 (단위연장 1m 환산)
    hull_w = qty["hull_weight_per_unit_ton"]
    tier_label, tier_rate = "", 0.0
    for tier in price_table["fabrication_install_tiers"]:
        if hull_w <= float(tier["max_hull_weight_ton"]):
            tier_label = tier["label"]
            tier_rate = float(tier["cost_per_ton"])
            break
    c_fab_inst = (hull_w / sec.caisson_length) * tier_rate * esc

    # 3) 사석 마운드 분리 (기초사석 vs 피복석 2층 vs 수중 고르기)
    total_mound_vol = (
        0.5 * (2.0 * t_front) * t_front
        + geom.mound_berm_width * t_front
        + (B + soil.rear_berm_width) * t_base
        + 0.5 * (soil.rear_slope_cot * t_base) * t_base
    )
    # 피복층 2층 두께 (Phase 1 결과 연동, 미입력 시 기본 1.5m)
    dn50 = max(armor_res.hudson_Dn50, armor_res.vdm_Dn50) if armor_res else 0.75
    t_armor = min(2.0 * 1.0 * dn50, max(t_front, 0.5))
    front_slope_len = math.hypot(2.0 * t_front, t_front)
    rear_slope_len = math.hypot(soil.rear_slope_cot * t_base, t_base)
    armor_cover_len = front_slope_len + geom.mound_berm_width + soil.rear_berm_width + rear_slope_len
    vol_armor = min(total_mound_vol * 0.65, armor_cover_len * t_armor)
    vol_core = max(0.0, total_mound_vol - vol_armor)
    area_leveling = B + 2.0  # 케이슨 저면 + 전·후 1.0m 여유 고르기

    mw = price_table["mound_works"]
    c_mound = (
        vol_core * mw["core_stone"]
        + vol_armor * mw["armor_stone"]
        + area_leveling * mw["bed_leveling"]
    ) * esc

    # 4) 연약지반 굴착치환 (준설·굴착 + 치환사석)
    rep = soil.replacement
    if rep is None or rep_bottom_dl >= z_bed - 1e-6:
        vol_rep = 0.0
    else:
        d_rep = z_bed - rep_bottom_dl
        w_bot = B + rep.front_bottom_offset + rep.rear_bottom_offset
        w_top = w_bot + 2.0 * rep.slope_cot * d_rep
        vol_rep = 0.5 * (w_bot + w_top) * d_rep

    rw = price_table["replacement_works"]
    c_rep = vol_rep * (rw["dredging_excavation"] + rw["replacement_stone"]) * esc

    # 5) 순공사비 + 제경비 + 부가세
    direct_cost = c_crf + c_fab_inst + c_fill + c_mound + c_rep
    ov = price_table["overhead"]
    indirect_cost = direct_cost * float(ov["indirect_rate"])
    subtotal = direct_cost + indirect_cost
    vat = subtotal * float(ov["vat_rate"]) if ov.get("include_vat", False) else 0.0
    total_cost = subtotal + vat

    return DetailedCostBreakdown(
        vol_box_concrete=qty["vol_box_concrete"],
        vol_cap_concrete=qty["vol_cap_concrete"],
        vol_total_concrete=qty["vol_total_concrete"],
        concrete_ratio_actual=qty["concrete_ratio_actual"],
        rebar_ton=qty["rebar_ton"],
        formwork_m2=qty["formwork_m2"],
        vol_fill=qty["vol_fill"],
        hull_weight_per_unit_ton=hull_w,
        install_tier_label=tier_label,
        vol_core_stone=vol_core,
        vol_armor_stone=vol_armor,
        area_leveling_m2=area_leveling,
        vol_replace=vol_rep,
        cost_concrete_rebar_form=c_crf,
        cost_fab_install=c_fab_inst,
        cost_fill=c_fill,
        cost_mound_total=c_mound,
        cost_replace_total=c_rep,
        direct_cost_krw=direct_cost,
        indirect_cost_krw=indirect_cost,
        vat_krw=vat,
        total_cost_krw=total_cost,
        price_effective_date=str(meta["effective_date"]),
        escalation_factor=esc,
    )

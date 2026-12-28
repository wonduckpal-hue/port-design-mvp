from typing import List, Optional, Dict
import pandas as pd
from pydantic import BaseModel

from .schemas import WaveCondition, CaissonGeometry, ArmorInput
from .hydraulics import calc_goda_wave_pressure, calc_eurotop_overtopping, compare_armor_weights
from .stability import evaluate_caisson_stability
from .geotech import FoundationSoilInput, ReplacementZone, evaluate_bishop_bearing
from .cost_engine import (
    CaissonSectionDetail, DetailedCostBreakdown,
    build_detailed_caisson, calc_detailed_cost
)

class CandidateResult(BaseModel):
    B: float
    crest_dl: float
    rep_bottom_dl: float
    rep_depth: float
    q_design: float
    fs_wave_slide: float
    fs_wave_over: float
    q_wave_max: float
    fs_eq_slide: float
    fs_eq_over: float
    q_eq_max: float
    fs_bishop: Optional[float] = None
    phase1_ok: bool
    all_ok: bool
    fail_reason: str
    min_margin_ratio: float
    cost_detail: DetailedCostBreakdown
    # 기존 opt_plotter.py 호환 필드
    cost_caisson_krw: float
    cost_mound_krw: float
    cost_replace_krw: float
    cost_total_krw: float
    is_pareto: bool = False

class OptimizationSummary(BaseModel):
    total_evaluated: int
    feasible_count: int
    optimal: Optional[CandidateResult] = None
    pareto_front: List[CandidateResult] = []
    all_results: List[CandidateResult] = []

def run_caisson_optimization(
    wave: WaveCondition,
    base_geom: CaissonGeometry,
    base_soil: FoundationSoilInput,
    cfg: Dict,
    price_table: Dict,
    water_level: float,
    kh: float,
    q_allowable: float,
    fs_bishop_req: float,
    width_candidates: List[float],
    crest_dl_candidates: List[float],
    rep_bottom_dl_candidates: List[float],
    sec_detail: Optional[CaissonSectionDetail] = None,
    armor_input: Optional[ArmorInput] = None,
) -> OptimizationSummary:
    sec = sec_detail or CaissonSectionDetail()
    armor_res = compare_armor_weights(wave, armor_input) if armor_input else None
    results: List[CandidateResult] = []

    valid_rep_dls = sorted(
        {dl for dl in rep_bottom_dl_candidates if dl >= base_soil.hard_layer_dl - 1e-6},
        reverse=True,
    )
    rep_template = base_soil.replacement or ReplacementZone(
        enabled=True, bottom_dl=base_geom.seabed_dl,
        front_bottom_offset=4.0, rear_bottom_offset=6.0, slope_cot=1.5,
        gamma_sub=10.0, c=20.0, phi_deg=35.0
    )

    for B in width_candidates:
        for crest_dl in crest_dl_candidates:
            geom_cand, qty = build_detailed_caisson(base_geom, B, crest_dl, water_level, sec)

            goda = calc_goda_wave_pressure(wave, geom_cand, water_level=water_level)
            over = calc_eurotop_overtopping(
                wave, geom_cand, water_level=water_level,
                eurotop_cfg=cfg["eurotop_2018"], q_allowable=q_allowable
            )
            st_wave = evaluate_caisson_stability(geom_cand, "wave", cfg["allowable_fs"], goda=goda)
            st_eq = evaluate_caisson_stability(geom_cand, "seismic", cfg["allowable_fs"], kh=kh)

            p1_fails = []
            if over.status != "OK": p1_fails.append("월파")
            if st_wave.sliding_status != "OK": p1_fails.append("파랑활동")
            if st_wave.overturning_status != "OK": p1_fails.append("파랑전도")
            if st_wave.bearing_status != "OK": p1_fails.append("파랑단압")
            if st_eq.sliding_status != "OK": p1_fails.append("지진활동")
            if st_eq.overturning_status != "OK": p1_fails.append("지진전도")
            if st_eq.bearing_status != "OK": p1_fails.append("지진단압")
            phase1_ok = len(p1_fails) == 0

            p1_margins = [
                st_wave.fs_sliding / st_wave.fs_sliding_req,
                st_wave.fs_overturning / st_wave.fs_overturning_req,
                st_wave.q_allowable / max(st_wave.q_max, 1e-6),
                st_eq.fs_sliding / st_eq.fs_sliding_req,
                st_eq.fs_overturning / st_eq.fs_overturning_req,
                st_eq.q_allowable / max(st_eq.q_max, 1e-6),
            ]

            for rep_dl in valid_rep_dls:
                is_rep = rep_dl < base_geom.seabed_dl - 1e-6
                rep_depth = max(0.0, base_geom.seabed_dl - rep_dl)
                soil_cand = base_soil.model_copy(update={
                    "replacement": rep_template.model_copy(update={"enabled": is_rep, "bottom_dl": rep_dl})
                    if is_rep else None
                })

                cd = calc_detailed_cost(geom_cand, qty, soil_cand, rep_dl, price_table, sec, armor_res)
                ov_mult = 1.0 + float(price_table["overhead"]["indirect_rate"])
                c_caisson_plot = (cd.cost_concrete_rebar_form + cd.cost_fab_install + cd.cost_fill) * ov_mult
                c_mound_plot = cd.cost_mound_total * ov_mult
                c_rep_plot = cd.cost_replace_total * ov_mult

                if not phase1_ok:
                    results.append(CandidateResult(
                        B=B, crest_dl=crest_dl, rep_bottom_dl=rep_dl, rep_depth=rep_depth,
                        q_design=over.q_design,
                        fs_wave_slide=st_wave.fs_sliding, fs_wave_over=st_wave.fs_overturning, q_wave_max=st_wave.q_max,
                        fs_eq_slide=st_eq.fs_sliding, fs_eq_over=st_eq.fs_overturning, q_eq_max=st_eq.q_max,
                        fs_bishop=None, phase1_ok=False, all_ok=False,
                        fail_reason=",".join(p1_fails), min_margin_ratio=min(p1_margins),
                        cost_detail=cd,
                        cost_caisson_krw=c_caisson_plot, cost_mound_krw=c_mound_plot,
                        cost_replace_krw=c_rep_plot, cost_total_krw=cd.total_cost_krw
                    ))
                    continue

                b_res = evaluate_bishop_bearing(geom_cand, st_wave, soil_cand, fs_required=fs_bishop_req)
                all_ok = phase1_ok and (b_res.status == "OK")
                results.append(CandidateResult(
                    B=B, crest_dl=crest_dl, rep_bottom_dl=rep_dl, rep_depth=rep_depth,
                    q_design=over.q_design,
                    fs_wave_slide=st_wave.fs_sliding, fs_wave_over=st_wave.fs_overturning, q_wave_max=st_wave.q_max,
                    fs_eq_slide=st_eq.fs_sliding, fs_eq_over=st_eq.fs_overturning, q_eq_max=st_eq.q_max,
                    fs_bishop=b_res.fs_min, phase1_ok=True, all_ok=all_ok,
                    fail_reason="OK" if all_ok else "비숍지지력",
                    min_margin_ratio=min(p1_margins + [b_res.fs_min / fs_bishop_req]),
                    cost_detail=cd,
                    cost_caisson_krw=c_caisson_plot, cost_mound_krw=c_mound_plot,
                    cost_replace_krw=c_rep_plot, cost_total_krw=cd.total_cost_krw
                ))

    feasible = sorted([r for r in results if r.all_ok], key=lambda x: x.cost_total_krw)
    pareto: List[CandidateResult] = []
    best_margin = -1.0
    for cand in feasible:
        if cand.min_margin_ratio > best_margin + 1e-6:
            cand.is_pareto = True
            pareto.append(cand)
            best_margin = cand.min_margin_ratio

    return OptimizationSummary(
        total_evaluated=len(results), feasible_count=len(feasible),
        optimal=feasible[0] if feasible else None,
        pareto_front=pareto, all_results=results,
    )

def optimization_to_dataframe(summary: OptimizationSummary) -> pd.DataFrame:
    rows = []
    for r in summary.all_results:
        cd = r.cost_detail
        rows.append({
            "판정": "OK" if r.all_ok else f"NG({r.fail_reason})",
            "파레토": "★" if r.is_pareto else "",
            "폭 B(m)": r.B,
            "마루(DL)": r.crest_dl,
            "치환(DL)": r.rep_bottom_dl,
            "콘크리트비": f"{cd.concrete_ratio_actual*100:.1f}%",
            "1함중량(t)": round(cd.hull_weight_per_unit_ton, 0),
            "장비급수": cd.install_tier_label.split("(")[0].strip(),
            "비숍Fs": round(r.fs_bishop, 3) if r.fs_bishop is not None else None,
            "순공사비(백만/m)": round(cd.direct_cost_krw / 1e6, 2),
            "총공사비(백만/m)": round(cd.total_cost_krw / 1e6, 2),
        })
    return pd.DataFrame(rows).sort_values(by=["판정", "총공사비(백만/m)"], ascending=[False, True])

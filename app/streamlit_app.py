import os
import sys
import copy
import zipfile
import tempfile
from pathlib import Path
import yaml
import numpy as np
import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

PRICE_YAML_PATH = str(ROOT_DIR / "standards" / "unit_prices.yaml")

from port_design.schemas import WaveCondition, CaissonGeometry, ArmorInput
from port_design.hydraulics import calc_goda_wave_pressure, calc_eurotop_overtopping, compare_armor_weights
from port_design.stability import evaluate_caisson_stability
from port_design.geotech import (
    SoilLayer, ReplacementZone, FoundationSoilInput,
    evaluate_hansen_bearing, evaluate_bishop_bearing
)
from port_design.cost_engine import (
    CaissonSectionDetail, load_unit_prices, build_detailed_caisson, calc_detailed_cost
)
from port_design.price_updater import (
    fetch_kosis_cost_index, apply_cost_index_update,
    export_price_template_xlsx, import_price_template_xlsx
)
from port_design.optimizer import run_caisson_optimization, optimization_to_dataframe
from port_design.exporters.section_plotter import plot_caisson_analysis
from port_design.exporters.geotech_plotter import plot_bishop_slip_circle
from port_design.exporters.opt_plotter import plot_optimization_pareto
from port_design.exporters.docx_builder import build_docx_report
from port_design.exporters.xlsx_builder import build_verification_xlsx

st.set_page_config(page_title="항만구조물 자동설계 · VE 최적화 앱 (DL 기준)", layout="wide")

@st.cache_data
def load_standards():
    with open(ROOT_DIR / "standards" / "codes.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

cfg = load_standards()

if "price_table" not in st.session_state:
    st.session_state["price_table"] = load_unit_prices(PRICE_YAML_PATH)

st.title("항만구조물 중력식 케이슨 자동설계 및 VE 최적화")
st.caption("기준: KDS 64 10 20 · KDS 64 11 00 · KDS 64 45 10 · KDS 64 17 00 · EurOtop (2018) · CEM Part VI  |  표고 기준: DL (m)")

# =========================================================
# 사이드바: 1) 자연조건  2) 피복재  3) 최신 물가정보 업데이트
# =========================================================
with st.sidebar:
    st.header("1. 프로젝트 및 자연조건 (DL)")
    project_name = st.text_input("프로젝트명", value="○○항 외곽시설 실시설계")
    wl = st.number_input("설계수위 (DL m)", value=2.0, step=0.2)
    Hs = st.number_input("유의파고 Hs (m)", min_value=0.5, value=4.5, step=0.2)
    Ts = st.number_input("유의파주기 Ts (s)", min_value=3.0, value=10.5, step=0.5)
    wave_angle = st.number_input("입사파각 β (deg)", min_value=0.0, max_value=85.0, value=15.0, step=5.0)
    seabed_slope = st.number_input("해저면 경사 tan(θ)", min_value=0.0, max_value=0.15, value=0.01, step=0.005, format="%.4f")
    kh = st.number_input("설계수평진도 kh", min_value=0.0, max_value=0.40, value=0.11, step=0.01, format="%.3f")
    q_allow = st.number_input("허용 월파량 q_allow (m³/s/m)", min_value=0.0001, value=0.05, step=0.01, format="%.4f")

    st.divider()
    st.header("2. 피복재 비교 제원")
    hudson_kd = st.number_input("Hudson 안정계수 KD", min_value=1.0, value=4.0, step=0.5)
    armor_cot = st.number_input("피복 사면경사 cot(α)", min_value=1.2, max_value=5.0, value=2.0, step=0.25)
    vdm_P = st.slider("Van der Meer 투수계수 P", 0.1, 0.6, 0.4, 0.05)
    vdm_Sd = st.number_input("Van der Meer 피해수준 Sd", min_value=1.0, max_value=12.0, value=2.0, step=0.5)

    st.divider()
    st.header("3. 최신 물가정보 및 단가표")
    pt_cur = st.session_state["price_table"]
    cur_esc = float(pt_cur["meta"]["current_cost_index"]) / float(pt_cur["meta"]["base_cost_index"])
    st.info(
        f"기준일: **{pt_cur['meta']['effective_date']}**\n\n"
        f"건설공사비지수: {pt_cur['meta']['base_cost_index']} → **{pt_cur['meta']['current_cost_index']}** ({cur_esc:.4f}배)\n\n"
        f"출처: {pt_cur['meta']['source']}"
    )

    with st.expander("A. 건설공사비지수 에스컬레이션", expanded=False):
        idx_mode = st.radio("반영 방식", ["수동 지수 입력", "KOSIS API 자동 조회"], horizontal=True)
        if idx_mode == "수동 지수 입력":
            new_idx = st.number_input("최신 건설공사비지수", value=float(pt_cur["meta"]["current_cost_index"]), step=0.5)
            new_prd = st.text_input("적용 기준월", value=str(pt_cur["meta"]["effective_date"]))
            if st.button("지수 보정 반영", use_container_width=True):
                updated = apply_cost_index_update(
                    latest_index=new_idx, period_label=new_prd,
                    source_note=f"건설공사비지수 수동 반영 ({new_prd})", yaml_path=PRICE_YAML_PATH
                )
                st.session_state["price_table"] = updated
                st.success(f"지수 {new_idx:.2f} 반영 완료")
                st.rerun()
        else:
            kosis_key = st.text_input("KOSIS Open API 키", type="password")
            kosis_tbl = st.text_input("통계표 ID (tblId)", value="DT_39701_A001")
            if st.button("KOSIS 최신 지수 조회·반영", use_container_width=True):
                if not kosis_key:
                    st.warning("KOSIS API 키를 입력하세요.")
                else:
                    try:
                        prd_de, val, cat_nm = fetch_kosis_cost_index(api_key=kosis_key, tbl_id=kosis_tbl)
                        updated = apply_cost_index_update(
                            latest_index=val, period_label=prd_de,
                            source_note=f"KOSIS {cat_nm} ({prd_de})", yaml_path=PRICE_YAML_PATH
                        )
                        st.session_state["price_table"] = updated
                        st.success(f"{cat_nm} ({prd_de}): {val:.2f} 반영 완료")
                        st.rerun()
                    except Exception as e:
                        st.error(f"KOSIS 조회 실패: {e}")

    with st.expander("B. 조달청·사내 단가표 Excel 연동", expanded=False):
        with tempfile.TemporaryDirectory() as tmpdir:
            tpl_file = export_price_template_xlsx(PRICE_YAML_PATH, save_path=os.path.join(tmpdir, "unit_price_template.xlsx"))
            st.download_button(
                "표준 단가 템플릿 (.xlsx) 다운로드",
                data=open(tpl_file, "rb").read(),
                file_name="unit_price_update_template.xlsx",
                use_container_width=True
            )
        up_xlsx = st.file_uploader("수정된 단가표 (.xlsx) 업로드", type=["xlsx"])
        if up_xlsx is not None:
            if st.button("업로드 단가표 적용", type="primary", use_container_width=True):
                try:
                    with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tf:
                        tf.write(up_xlsx.getvalue())
                        tmp_up = tf.name
                    updated = import_price_template_xlsx(tmp_up, yaml_path=PRICE_YAML_PATH)
                    os.remove(tmp_up)
                    st.session_state["price_table"] = updated
                    st.success("업로드 단가표 반영 완료")
                    st.rerun()
                except Exception as e:
                    st.error(f"단가표 로드 실패: {e}")

    ov_rate = st.slider("간접공사비 제경비율 (%)", 15.0, 45.0, float(pt_cur["overhead"]["indirect_rate"]) * 100.0, 1.0)
    inc_vat = st.checkbox("부가가치세(10%) 총공사비 포함", value=bool(pt_cur["overhead"].get("include_vat", False)))
    price_table = copy.deepcopy(st.session_state["price_table"])
    price_table["overhead"]["indirect_rate"] = ov_rate / 100.0
    price_table["overhead"]["include_vat"] = inc_vat

wave = WaveCondition(Hs=Hs, Ts=Ts, wave_angle_deg=wave_angle, seabed_slope=seabed_slope)
armor = ArmorInput(hudson_kd=hudson_kd, slope_cot=armor_cot, permeability_P=vdm_P, damage_level_Sd=vdm_Sd)

# =========================================================
# 메인 탭 구성
# =========================================================
tab1, tab2 = st.tabs(["1. 단일 단면 설계 · 다층 지반 · 내역서 출력", "2. 최소 공사비 자동 최적화 (VE 파레토)"])

with tab1:
    c1, c2 = st.columns([1.05, 1.15])

    with c1:
        st.subheader("케이슨 및 마운드 제원 (DL 기준)")
        g1, g2, g3 = st.columns(3)
        caisson_width = g1.number_input("케이슨 폭 B (m)", min_value=4.0, value=16.0, step=0.5)
        crest_dl = g2.number_input("상치 마루고 (DL m)", value=8.5, step=0.5)
        caisson_base_dl = g3.number_input("케이슨 저면고 (DL m)", value=-10.0, step=0.5)

        g4, g5, g6 = st.columns(3)
        mound_top_dl = g4.number_input("피복 상단고 (DL m)", value=-8.5, step=0.5)
        seabed_dl = g5.number_input("해저면 (DL m)", value=-13.0, step=0.5)
        mound_berm = g6.number_input("전면 소단폭 Bm (m)", min_value=0.0, value=5.0, step=0.5)

        g7, g8, g9 = st.columns(3)
        mu = g7.number_input("저면 마찰계수 μ", min_value=0.4, max_value=0.8, value=0.6, step=0.05)
        qa = g8.number_input("마운드 허용지지력 (kPa)", min_value=200.0, value=500.0, step=50.0)
        rear_berm = g9.number_input("후면 소단폭 (m)", min_value=1.0, value=3.5, step=0.5)

        with st.expander("케이슨 상세 부재 두께 및 철근비 설정 (물량·자중·거치급수 산정)", expanded=False):
            s1, s2, s3 = st.columns(3)
            c_len = s1.number_input("1함 연장 Lc (m)", min_value=10.0, value=20.0, step=1.0)
            p_h = s2.number_input("상치콘크리트 높이 (m)", min_value=1.5, value=3.5, step=0.5)
            t_bot = s3.number_input("저판 두께 (m)", min_value=0.5, value=1.0, step=0.1)

            s4, s5, s6 = st.columns(3)
            t_fw = s4.number_input("전면 외벽 두께 (m)", min_value=0.35, value=0.60, step=0.05)
            t_iw = s5.number_input("내부 격벽 두께 (m)", min_value=0.25, value=0.35, step=0.05)
            rb_box = s6.number_input("구체 철근비 (kg/m³)", min_value=60.0, value=135.0, step=5.0)

        sec_detail = CaissonSectionDetail(
            caisson_length=c_len, parapet_height=p_h, t_bottom=t_bot,
            t_front_wall=t_fw, t_inner_wall=t_iw, rebar_kg_per_m3_box=rb_box
        )

        base_dummy = CaissonGeometry(
            crest_dl=crest_dl, caisson_base_dl=caisson_base_dl, caisson_width=caisson_width,
            mound_top_dl=mound_top_dl, mound_berm_width=mound_berm, seabed_dl=seabed_dl,
            friction_coeff=mu, allowable_mound_bearing=qa,
            total_air_weight=1000.0, buoyancy_at_wl=100.0,
            centroid_x_from_heel=caisson_width / 2.0, centroid_z_from_base=5.0
        )
        geom_auto, qty_auto = build_detailed_caisson(base_dummy, caisson_width, crest_dl, wl, sec_detail)

        auto_wt = st.checkbox("실제 벽체·저판 두께 기반 자중·부력 자동 산정 사용", value=True)
        if auto_wt:
            geom = geom_auto
            st.info(
                f"자동 산정: 공기중 {geom.total_air_weight:,.0f} kN/m | 부력 {geom.buoyancy_at_wl:,.0f} kN/m | "
                f"콘크리트비 {qty_auto['concrete_ratio_actual']*100:.1f}% | 1함 중량 {qty_auto['hull_weight_per_unit_ton']:,.0f} ton"
            )
        else:
            w1, w2 = st.columns(2)
            w_air = w1.number_input("공기중 총자중 (kN/m)", min_value=500.0, value=float(geom_auto.total_air_weight), step=100.0)
            u_b = w2.number_input("정수압 부력 (kN/m)", min_value=0.0, value=float(geom_auto.buoyancy_at_wl), step=50.0)
            geom = geom_auto.model_copy(update={"total_air_weight": w_air, "buoyancy_at_wl": u_b})

    with c2:
        st.subheader("다층 원지반 및 굴착치환 사석 설정 (DL 기준)")
        default_layers_df = pd.DataFrame([
            {"지층명": "상부 연약점토", "상단(DL)": seabed_dl, "하단(DL)": seabed_dl - 5.0, "γ'(kN/m³)": 6.5, "c0(kPa)": 30.0, "kc(kPa/m)": 1.5, "φ(deg)": 0.0},
            {"지층명": "하부 중간점토", "상단(DL)": seabed_dl - 5.0, "하단(DL)": seabed_dl - 11.0, "γ'(kN/m³)": 7.5, "c0(kPa)": 55.0, "kc(kPa/m)": 2.0, "φ(deg)": 0.0},
        ])
        layers_df = st.data_editor(default_layers_df, num_rows="dynamic", use_container_width=True)

        r1, r2, r3 = st.columns(3)
        use_rep = r1.checkbox("굴착치환 사석 적용", value=True)
        rep_bottom_dl = r2.number_input("치환 저면고 (DL m)", value=seabed_dl - 4.0, step=0.5, disabled=not use_rep)
        hard_layer_dl = r3.number_input("지지층 상단 (DL m)", value=seabed_dl - 11.0, step=1.0)

        r4, r5, r6 = st.columns(3)
        rep_front = r4.number_input("치환 전면 여유폭 (m)", value=4.0, step=0.5, disabled=not use_rep)
        rep_rear = r5.number_input("치환 후면 여유폭 (m)", value=6.0, step=0.5, disabled=not use_rep)
        fs_bishop_req = r6.number_input("비숍 허용안전율", min_value=0.8, value=1.0, step=0.1)

    soil_layers = [
        SoilLayer(
            name=str(row["지층명"]), top_dl=float(row["상단(DL)"]), bottom_dl=float(row["하단(DL)"]),
            gamma_sub=float(row["γ'(kN/m³)"]), c0=float(row["c0(kPa)"]),
            c_grad=float(row["kc(kPa/m)"]), phi_deg=float(row["φ(deg)"])
        )
        for _, row in layers_df.iterrows()
        if float(row["상단(DL)"]) > float(row["하단(DL)"])
    ]

    rep_dl_actual = rep_bottom_dl if (use_rep and rep_bottom_dl < seabed_dl) else seabed_dl
    soil_input = FoundationSoilInput(
        mound_gamma_sub=10.0, mound_c=20.0, mound_phi_deg=35.0,
        rear_berm_width=rear_berm, rear_slope_cot=2.0, spread_ratio=1.0,
        replacement=ReplacementZone(
            enabled=True, bottom_dl=rep_bottom_dl,
            front_bottom_offset=rep_front, rear_bottom_offset=rep_rear, slope_cot=1.5
        ) if (use_rep and rep_bottom_dl < seabed_dl) else None,
        layers=soil_layers,
        hard_layer_dl=hard_layer_dl,
    )

    if st.button("단일 단면 전체 검토 · 개략공사비 산정 · 납품 산출물 생성", type="primary", use_container_width=True):
        try:
            goda = calc_goda_wave_pressure(wave, geom, water_level=wl)
            over = calc_eurotop_overtopping(wave, geom, water_level=wl, eurotop_cfg=cfg["eurotop_2018"], q_allowable=q_allow)
            arm = compare_armor_weights(wave, armor)
            st_wave = evaluate_caisson_stability(geom, "wave", cfg["allowable_fs"], goda=goda)
            st_eq = evaluate_caisson_stability(geom, "seismic", cfg["allowable_fs"], kh=kh)
            h_res = evaluate_hansen_bearing(geom, st_wave, soil_input, fs_required=1.5)
            b_res = evaluate_bishop_bearing(geom, st_wave, soil_input, fs_required=fs_bishop_req)
            cost_res = calc_detailed_cost(geom, qty_auto, soil_input, rep_dl_actual, price_table, sec_detail, armor_res=arm)

            # 안정성 + 공사비 핵심 KPI
            m1, m2, m3, m4, m5, m6, m7 = st.columns(7)
            m1.metric("월파 (EurOtop)", f"{over.q_design:.4f}", over.status)
            m2.metric("파랑 활동", f"{st_wave.fs_sliding:.2f}", st_wave.sliding_status)
            m3.metric("파랑 전도", f"{st_wave.fs_overturning:.2f}", st_wave.overturning_status)
            m4.metric("파랑 단압(kPa)", f"{st_wave.q_max:.1f}", st_wave.bearing_status)
            m5.metric("지진 활동", f"{st_eq.fs_sliding:.2f}", st_eq.sliding_status)
            m6.metric("다층 비숍", f"{b_res.fs_min:.3f}", b_res.status)
            m7.metric("개략 총공사비", f"{cost_res.total_cost_krw/1e6:.2f} 백만/m", f"1함 {cost_res.hull_weight_per_unit_ton:,.0f}t")

            all_warns = goda.warnings + over.warnings + arm.warnings + st_wave.warnings + st_eq.warnings + h_res.warnings + b_res.warnings
            for w in all_warns:
                if w.severity == "CRITICAL":
                    st.error(f"[{w.standard_ref}] {w.message} → {w.recommendation}")
                elif w.severity == "WARNING":
                    st.warning(f"[{w.standard_ref}] {w.message} → {w.recommendation}")

            with st.expander(f"개략공사비 내역 요약 ({cost_res.install_tier_label} · 기준일 {cost_res.price_effective_date})", expanded=True):
                cost_df = pd.DataFrame([
                    {"공종": "콘크리트·철근·거푸집", "세부 물량": f"콘크리트 {cost_res.vol_total_concrete:.1f}m³ / 철근 {cost_res.rebar_ton:.2f}t / 거푸집 {cost_res.formwork_m2:.1f}m²", "직접비(백만원/m)": round(cost_res.cost_concrete_rebar_form/1e6, 2)},
                    {"공종": "제작·진수·예인·거치", "세부 물량": f"1함 {cost_res.hull_weight_per_unit_ton:,.0f}t ({cost_res.install_tier_label})", "직접비(백만원/m)": round(cost_res.cost_fab_install/1e6, 2)},
                    {"공종": "속채움재", "세부 물량": f"{cost_res.vol_fill:.1f} m³/m", "직접비(백만원/m)": round(cost_res.cost_fill/1e6, 2)},
                    {"공종": "사석 마운드·고르기", "세부 물량": f"기초 {cost_res.vol_core_stone:.1f}m³ / 피복 {cost_res.vol_armor_stone:.1f}m³ / 고르기 {cost_res.area_leveling_m2:.1f}m²", "직접비(백만원/m)": round(cost_res.cost_mound_total/1e6, 2)},
                    {"공종": "연약지반 굴착치환", "세부 물량": f"{cost_res.vol_replace:.1f} m³/m", "직접비(백만원/m)": round(cost_res.cost_replace_total/1e6, 2)},
                    {"공종": "순공사비 소계", "세부 물량": f"에스컬레이션 {cost_res.escalation_factor:.4f}배 반영", "직접비(백만원/m)": round(cost_res.direct_cost_krw/1e6, 2)},
                    {"공종": "제경비 및 부가세", "세부 물량": f"제경비 {ov_rate:.0f}% + VAT {'10%' if inc_vat else '0%'}", "직접비(백만원/m)": round((cost_res.indirect_cost_krw + cost_res.vat_krw)/1e6, 2)},
                    {"공종": "총 개략공사비", "세부 물량": "단위연장 1m 기준", "직접비(백만원/m)": round(cost_res.total_cost_krw/1e6, 2)},
                ])
                st.dataframe(cost_df, use_container_width=True, hide_index=True)

            with tempfile.TemporaryDirectory() as tmpdir:
                p_sec = plot_caisson_analysis(geom, goda, st_wave, st_eq, save_path=os.path.join(tmpdir, "01_section_DL.png"))
                p_geo = plot_bishop_slip_circle(geom, st_wave, soil_input, h_res, b_res, save_path=os.path.join(tmpdir, "02_geotech_DL.png"))
                p_docx = build_docx_report(
                    project_name, wave, geom, armor, goda, over, arm, st_wave, st_eq,
                    plot_path=p_sec, soil=soil_input, hansen=h_res, bishop=b_res, geotech_plot_path=p_geo,
                    cost_detail=cost_res, price_table=price_table, sec_detail=sec_detail,
                    save_path=os.path.join(tmpdir, "03_report_DL_cost.docx")
                )
                p_xlsx = build_verification_xlsx(
                    wave, geom, goda, st_wave, st_eq, kh=kh,
                    soil=soil_input, hansen=h_res, bishop=b_res,
                    cost_detail=cost_res, price_table=price_table, sec_detail=sec_detail,
                    save_path=os.path.join(tmpdir, "04_verification_DL_cost.xlsx")
                )
                p_zip = os.path.join(tmpdir, "port_design_full_package_DL.zip")
                with zipfile.ZipFile(p_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                    for fp in [p_sec, p_geo, p_docx, p_xlsx]:
                        zf.write(fp, arcname=os.path.basename(fp))

                st.image(p_sec, caption="Phase 1 케이슨 단면 · 고다 파압 · 저면단압 분포 (DL 기준)", use_container_width=True)
                st.image(p_geo, caption="Phase 2 다층 · 굴착치환 사석 임계활동원 (KDS 64 11 00 간편 비숍법)", use_container_width=True)

                d1, d2, d3 = st.columns(3)
                d1.download_button("Word 구조계산서+내역서 (.docx)", data=open(p_docx, "rb").read(),
                                   file_name="caisson_report_DL_cost.docx", use_container_width=True)
                d2.download_button("7시트 수식 검산 Excel (.xlsx)", data=open(p_xlsx, "rb").read(),
                                   file_name="caisson_verification_DL_cost.xlsx", use_container_width=True)
                d3.download_button("전체 납품 패키지 (.zip)", data=open(p_zip, "rb").read(),
                                   file_name="port_design_full_package_DL.zip", type="primary", use_container_width=True)

            st.caption(f"피복석 비교: KDS Hudson {arm.hudson_W_ton:.2f} ton vs CEM Van der Meer({arm.vdm_regime}) {arm.vdm_W_ton:.2f} ton ({arm.vdm_to_hudson_ratio:.2f}배)")
        except Exception as e:
            st.error(f"계산 중 오류 발생: {e}")

with tab2:
    st.subheader("실무형 공종 분리 단가 기반 최소 공사비 자동 최적화 (DL 기준)")
    st.caption(
        f"현재 적용 물가: {price_table['meta']['effective_date']} | 보정계수 {cur_esc:.4f}배 | "
        f"제경비 {ov_rate:.0f}% | 부가세 {'포함(10%)' if inc_vat else '미포함'} | 1함 연장 {sec_detail.caisson_length:.0f}m"
    )

    oc1, oc2, oc3 = st.columns(3)
    with oc1:
        b_min, b_max = st.slider("케이슨 폭 B 탐색범위 (m)", 8.0, 26.0, (13.0, 18.0), 1.0)
        b_step = st.selectbox("폭 간격 (m)", [0.5, 1.0, 2.0], index=1)
    with oc2:
        c_min, c_max = st.slider("마루고 탐색범위 (DL m)", 4.0, 14.0, (7.5, 9.0), 0.5)
        c_step = st.selectbox("마루고 간격 (m)", [0.5, 1.0], index=0)
    with oc3:
        max_avail_rep = max(1.0, seabed_dl - hard_layer_dl)
        rep_max_depth = st.slider("최대 치환깊이 (해저면 기준 m)", 0.0, max_avail_rep, min(6.0, max_avail_rep), 1.0)
        rep_step = st.selectbox("치환깊이 간격 (m)", [1.0, 2.0], index=0)

    if st.button("최소 공사비 단면 자동 최적화 실행", type="primary", use_container_width=True):
        w_list = [round(float(x), 2) for x in np.arange(b_min, b_max + 1e-6, b_step)]
        c_list = [round(float(x), 2) for x in np.arange(c_min, c_max + 1e-6, c_step)]
        r_depths = [0.0] + [float(d) for d in np.arange(rep_step, rep_max_depth + 1e-6, rep_step)]
        r_list = [round(seabed_dl - d, 2) for d in r_depths]

        with st.spinner(f"총 {len(w_list)*len(c_list)*len(r_list)}개 단면 조합 탐색 중 (장비 급수·최신 물가 연동)..."):
            summary = run_caisson_optimization(
                wave=wave, base_geom=geom, base_soil=soil_input,
                cfg=cfg, price_table=price_table,
                water_level=wl, kh=kh, q_allowable=q_allow, fs_bishop_req=fs_bishop_req,
                width_candidates=w_list, crest_dl_candidates=c_list, rep_bottom_dl_candidates=r_list,
                sec_detail=sec_detail, armor_input=armor
            )

        st.success(f"탐색 완료: 총 {summary.total_evaluated}개 조합 중 {summary.feasible_count}개 기준 만족 (파레토 대안 {len(summary.pareto_front)}개)")

        if summary.optimal:
            opt = summary.optimal
            cd = opt.cost_detail
            k1, k2, k3, k4, k5 = st.columns(5)
            k1.metric("최적 폭 B", f"{opt.B:.1f} m", f"콘크리트비 {cd.concrete_ratio_actual*100:.1f}%")
            k2.metric("최적 마루고", f"DL {opt.crest_dl:+.1f} m")
            k3.metric("최적 치환저면", f"DL {opt.rep_bottom_dl:+.1f} m", f"깊이 {opt.rep_depth:.1f} m")
            k4.metric("1함 중량 / 급수", f"{cd.hull_weight_per_unit_ton:,.0f} t", cd.install_tier_label.split("(")[0].strip())
            k5.metric("최소 총공사비", f"{cd.total_cost_krw/1e6:.2f} 백만/m", f"비숍 Fs {opt.fs_bishop:.3f}")

        with tempfile.TemporaryDirectory() as tmpdir:
            p_opt = plot_optimization_pareto(summary, save_path=os.path.join(tmpdir, "pareto.png"))
            st.image(p_opt, caption="공사비(장비 급수·제경비 반영) vs 최소 안전여유비 파레토 분석", use_container_width=True)

        df_opt = optimization_to_dataframe(summary)
        st.dataframe(df_opt, use_container_width=True, height=380)
        st.download_button(
            "최적화 비교표 CSV 다운로드",
            data=df_opt.to_csv(index=False).encode("utf-8-sig"),
            file_name="caisson_ve_optimization_results.csv",
            mime="text/csv"
        )

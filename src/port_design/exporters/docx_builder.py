import os
from datetime import datetime
from typing import List, Optional, Dict
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import qn, nsdecls
from ..schemas import (
    WaveCondition, CaissonGeometry, ArmorInput,
    GodaWaveResult, OvertoppingResult, ArmorCompareResult, StabilityCaseResult
)
from ..geotech import FoundationSoilInput, HansenResult, BishopBearingResult
from ..cost_engine import CaissonSectionDetail, DetailedCostBreakdown

NAVY = "1B365D"
LIGHT_BG = "F2F5F9"
SUB_BG = "EBF1F8"
WARN_BG = "FFF3CD"
CRIT_BG = "F8D7DA"

def _set_cell_shading(cell, color_hex: str):
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{color_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)

def _set_table_borders(table):
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="6" w:color="1B365D"/>'
        '<w:bottom w:val="single" w:sz="6" w:color="1B365D"/>'
        '<w:insideH w:val="single" w:sz="4" w:color="CBD5E1"/>'
        '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        '</w:tblBorders>'
    )
    table._tbl.tblPr.append(borders)

def _add_styled_table(doc: Document, headers: List[str], rows: List[List[str]], highlight_rows: Optional[set] = None):
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(table)
    highlight_rows = highlight_rows or set()

    for j, h_text in enumerate(headers):
        cell = table.rows[0].cells[j]
        _set_cell_shading(cell, NAVY)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(h_text)
        run.bold = True
        run.font.size = Pt(8.6)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    for i, row_vals in enumerate(rows):
        is_hl = i in highlight_rows
        for j, val in enumerate(row_vals):
            cell = table.rows[i + 1].cells[j]
            if is_hl:
                _set_cell_shading(cell, SUB_BG)
            elif i % 2 == 1:
                _set_cell_shading(cell, LIGHT_BG)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if j > 0 else WD_ALIGN_PARAGRAPH.LEFT
            run = p.add_run(str(val))
            run.font.size = Pt(8.3)
            if is_hl:
                run.bold = True
            if str(val) == "OK":
                run.bold = True
                run.font.color.rgb = RGBColor(0x1E, 0x84, 0x49)
            elif str(val) == "NG":
                run.bold = True
                run.font.color.rgb = RGBColor(0xC0, 0x39, 0x2B)
    doc.add_paragraph("")

def _get_install_tier_rate(hull_weight_ton: float, price_table: Dict) -> float:
    for tier in price_table["fabrication_install_tiers"]:
        if hull_weight_ton <= float(tier["max_hull_weight_ton"]):
            return float(tier["cost_per_ton"])
    return float(price_table["fabrication_install_tiers"][-1]["cost_per_ton"])

def build_docx_report(
    project_name: str,
    wave: WaveCondition,
    geom: CaissonGeometry,
    armor: ArmorInput,
    goda: GodaWaveResult,
    over: OvertoppingResult,
    arm: ArmorCompareResult,
    st_wave: StabilityCaseResult,
    st_eq: StabilityCaseResult,
    plot_path: Optional[str] = None,
    soil: Optional[FoundationSoilInput] = None,
    hansen: Optional[HansenResult] = None,
    bishop: Optional[BishopBearingResult] = None,
    geotech_plot_path: Optional[str] = None,
    cost_detail: Optional[DetailedCostBreakdown] = None,
    price_table: Optional[Dict] = None,
    sec_detail: Optional[CaissonSectionDetail] = None,
    save_path: str = "outputs/caisson_design_report_integrated_DL.docx",
) -> str:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "맑은 고딕"
    style.font.size = Pt(9.5)
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "맑은 고딕")

    title = doc.add_heading(f"{project_name} — 중력식 케이슨 구조계산서 (DL 기준)", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta = doc.add_paragraph(
        f"적용기준: KDS 64 10 20 · KDS 64 11 00 · KDS 64 45 10 · KDS 64 17 00 · EurOtop (2018) · CEM Part VI  |  "
        f"생성일시: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    )
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta.runs[0].font.size = Pt(8.2)
    meta.runs[0].font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    # 1. 기본 설계조건
    doc.add_heading("1. 기본 설계조건 및 케이슨 제원", level=1)
    _add_styled_table(doc, ["구분", "항목", "설계값", "단위"], [
        ["파랑조건", "유의파고 (Hs) / 유의파주기 (Ts)", f"{wave.Hs:.2f} / {wave.Ts:.2f}", "m / s"],
        ["파랑조건", "입사파각 (β) / 해저경사 (tanθ)", f"{wave.wave_angle_deg:.1f} / {wave.seabed_slope:.4f}", "deg / -"],
        ["수위·기준면(DL)", "설계수위 / 마루고 / 저면고 / 해저면",
         f"{goda.water_level:+.2f} / {geom.crest_dl:+.2f} / {geom.caisson_base_dl:+.2f} / {geom.seabed_dl:+.2f}", "DL (m)"],
        ["구조제원", "케이슨 폭 (B) / 소단폭 (Bm) / 마찰계수 (μ)",
         f"{geom.caisson_width:.2f} / {geom.mound_berm_width:.2f} / {geom.friction_coeff:.2f}", "m / m / -"],
        ["자중·허용력", "공기중 자중 / 정수압 부력 / 마운드 허용지지력",
         f"{geom.total_air_weight:,.1f} / {geom.buoyancy_at_wl:,.1f} / {geom.allowable_mound_bearing:,.1f}", "kN/m, kPa"],
    ])

    # 2. 파압·양압력
    doc.add_heading("2. 파압 및 저면 양압력 검토 (KDS 64 10 20 · CEM Part VI)", level=1)
    _add_styled_table(doc, ["항목", "기호", "산출값", "단위", "비고"], [
        ["파장 / 최고파고", "L / Hmax", f"{goda.wavelength_L:.2f} / {goda.H_max:.2f}", "m", "분산관계식 및 쇄파한계"],
        ["파압계수", "α1 / α2 / α3 / αI",
         f"{goda.alpha_1:.3f} / {goda.alpha_2:.3f} / {goda.alpha_3:.3f} / {goda.alpha_I:.3f}", "-",
         "충격쇄파 발생" if goda.is_impulsive else "비충격 영역"],
        ["파압강도", "p1 / p3 / p4 / pu",
         f"{goda.p1:.1f} / {goda.p3:.1f} / {goda.p4:.1f} / {goda.pu:.1f}", "kN/m²", "정수면/저면/마루/양압력"],
        ["수평파압 / 양압력", "P / U", f"{goda.P_total:,.1f} / {goda.U_total:,.1f}", "kN/m", "합력"],
        ["전도모멘트", "Mp / Mu", f"{goda.M_P:,.1f} / {goda.M_U:,.1f}", "kN·m/m", "후단 지점 기준"],
    ])

    # 3. 해외 기준 교차검증
    doc.add_heading("3. 월파량 및 피복재 교차검증 (EurOtop 2018 · CEM Part VI)", level=1)
    _add_styled_table(doc, ["검토항목", "적용 기준 / 영역", "산정 결과", "판정 / 비교"], [
        ["월파량 (평균 / 설계)", f"EurOtop 2018 ({over.regime})",
         f"q_mean={over.q_mean:.5f} / q_design={over.q_design:.5f} m³/s/m",
         f"허용 {over.q_allowable:.4f} -> {over.status}"],
        ["피복석 중량 (국내)", f"KDS 64 45 10 Hudson (KD={armor.hudson_kd})",
         f"W = {arm.hudson_W_ton:.2f} ton (Dn50 = {arm.hudson_Dn50:.2f} m)", "기준 (1.00x)"],
        ["피복석 중량 (해외)", f"CEM Van der Meer ({arm.vdm_regime})",
         f"W = {arm.vdm_W_ton:.2f} ton (Dn50 = {arm.vdm_Dn50:.2f} m)",
         f"Hudson 대비 {arm.vdm_to_hudson_ratio:.2f}배"],
    ])

    # 4. 외적 안정검토
    doc.add_heading("4. 중력식 케이슨 외적 안정검토 결과", level=1)
    _add_styled_table(doc, ["하중조건", "검토항목", "산출값", "허용기준", "판정"], [
        [st_wave.case_name, "활동 안전율 (Fs)", f"{st_wave.fs_sliding:.3f}", f">= {st_wave.fs_sliding_req:.2f}", st_wave.sliding_status],
        [st_wave.case_name, "전도 안전율 (Fs)", f"{st_wave.fs_overturning:.3f}", f">= {st_wave.fs_overturning_req:.2f}", st_wave.overturning_status],
        [st_wave.case_name, "저면 최대단압 (qmax)", f"{st_wave.q_max:.1f} kN/m²", f"<= {st_wave.q_allowable:.0f} kN/m²", st_wave.bearing_status],
        [st_eq.case_name, "활동 안전율 (Fs)", f"{st_eq.fs_sliding:.3f}", f">= {st_eq.fs_sliding_req:.2f}", st_eq.sliding_status],
        [st_eq.case_name, "전도 안전율 (Fs)", f"{st_eq.fs_overturning:.3f}", f">= {st_eq.fs_overturning_req:.2f}", st_eq.overturning_status],
        [st_eq.case_name, "저면 최대단압 (qmax)", f"{st_eq.q_max:.1f} kN/m²", f"<= {st_eq.q_allowable:.0f} kN/m²", st_eq.bearing_status],
    ])
    if plot_path and os.path.exists(plot_path):
        p_img = doc.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.add_run().add_picture(plot_path, width=Inches(6.2))

    sec_no = 5

    # 5. 기초지반 지지력 검토
    if soil is not None and hansen is not None and bishop is not None:
        doc.add_heading(f"{sec_no}. 기초지반 편심·경사 지지력 검토 (KDS 64 11 00 · 다층 및 굴착치환)", level=1)
        sec_no += 1

        soil_rows = [
            ["사석 마운드", f"DL {geom.caisson_base_dl:+.1f} ~ {geom.seabed_dl:+.1f} m",
             f"{soil.mound_gamma_sub:.1f}", f"{soil.mound_c:.1f}", f"{soil.mound_phi_deg:.1f}°", "KDS 64 11 00 표준"]
        ]
        if soil.replacement and soil.replacement.enabled:
            r = soil.replacement
            soil_rows.append([
                "굴착치환 사석", f"DL {geom.seabed_dl:+.1f} ~ {r.bottom_dl:+.1f} m",
                f"{r.gamma_sub:.1f}", f"{r.c:.1f}", f"{r.phi_deg:.1f}°",
                f"여유폭(전{r.front_bottom_offset:.1f}/후{r.rear_bottom_offset:.1f}m), 1:{r.slope_cot:.1f}"
            ])
        for lyr in soil.layers:
            c_txt = f"{lyr.c0:.1f} (+{lyr.c_grad:.1f}z)" if lyr.c_grad > 0 else f"{lyr.c0:.1f}"
            soil_rows.append([
                lyr.name, f"DL {lyr.top_dl:+.1f} ~ {lyr.bottom_dl:+.1f} m",
                f"{lyr.gamma_sub:.1f}", c_txt, f"{lyr.phi_deg:.1f}°", "원지반 지층"
            ])
        _add_styled_table(doc, ["구분 / 지층명", "DL 구간", "γ' (kN/m³)", "c (kN/m²)", "φ", "비고"], soil_rows)

        _add_styled_table(doc, ["검토 방법", "주요 산정 지표", "산출 안전율", "허용기준", "판정"], [
            ["Hansen 편심경사 지지력\n(마운드·치환 하중분산)",
             f"대상: {hansen.bearing_layer_name} (DL {hansen.bearing_dl:+.1f}m)\n"
             f"B'f={hansen.dispersed_width_ground:.2f}m, q={hansen.applied_stress_q:.1f} vs qu={hansen.ultimate_capacity_qu:.1f} kPa",
             f"{hansen.fs_bearing:.3f}", f">= {hansen.fs_required:.2f}", hansen.status],
            ["KDS 64 11 00 간편 비숍법\n(다층 원호활동 주판정)",
             f"중심({bishop.xc:.1f}, {bishop.zc:.1f}), R={bishop.radius:.1f}m, 최저 DL {bishop.z_tan:+.1f}m\n"
             f"구동={bishop.driving_V+bishop.driving_H:,.1f} vs 저항={bishop.resisting_total:,.1f} kN/m",
             f"{bishop.fs_min:.3f}", f">= {bishop.fs_required:.2f}", bishop.status],
        ])

        if geotech_plot_path and os.path.exists(geotech_plot_path):
            p_geo = doc.add_paragraph()
            p_geo.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_geo.add_run().add_picture(geotech_plot_path, width=Inches(6.2))

    # 6. 개략공사비 내역서 (실무형 공종 분리 + 최신 물가 보정 반영)
    if cost_detail is not None and price_table is not None:
        doc.add_heading(f"{sec_no}. 개략공사비 내역서 (단위연장 1m 기준)", level=1)
        sec_no += 1

        sec = sec_detail or CaissonSectionDetail()
        pm = price_table["meta"]
        cw = price_table["caisson_works"]
        mw = price_table["mound_works"]
        rw = price_table["replacement_works"]
        ov = price_table["overhead"]
        esc = cost_detail.escalation_factor
        tier_rate = _get_install_tier_rate(cost_detail.hull_weight_per_unit_ton, price_table)

        p_meta = doc.add_paragraph(
            f"• 단가 기준일: {pm['effective_date']}  |  출처: {pm['source']}\n"
            f"• 물가 보정(건설공사비지수): 기준 {pm['base_cost_index']} → 적용 {pm['current_cost_index']} (보정계수 {esc:.4f}배)\n"
            f"• 케이슨 제원: 1함 연장 {sec.caisson_length:.1f}m, 실제 콘크리트비 {cost_detail.concrete_ratio_actual*100:.1f}%, "
            f"1함 빈 함체 중량 {cost_detail.hull_weight_per_unit_ton:,.0f} ton ({cost_detail.install_tier_label})"
        )
        p_meta.runs[0].font.size = Pt(8.5)

        fab_qty = cost_detail.hull_weight_per_unit_ton / sec.caisson_length
        boq_items = [
            ("케이슨 본체", "해양 콘크리트 (구체+상치)", cost_detail.vol_total_concrete, "m³/m", cw["concrete_ready_mix_and_pour"] * esc),
            ("케이슨 본체", "철근 자재 및 가공조립", cost_detail.rebar_ton, "ton/m", cw["rebar_supply_and_place"] * esc),
            ("케이슨 본체", "거푸집 (슬립폼·갱폼)", cost_detail.formwork_m2, "m²/m", cw["formwork_slip_and_gang"] * esc),
            ("케이슨 본체", "속채움재 (사석·모래)", cost_detail.vol_fill, "m³/m", cw["fill_material"] * esc),
            ("제작·거치", f"제작·진수·예인·거치", fab_qty, "ton/m", tier_rate * esc),
            ("사석 마운드", "기초사석 투하", cost_detail.vol_core_stone, "m³/m", mw["core_stone"] * esc),
            ("사석 마운드", "피복석 거치", cost_detail.vol_armor_stone, "m³/m", mw["armor_stone"] * esc),
            ("사석 마운드", "수중 마운드 고르기", cost_detail.area_leveling_m2, "m²/m", mw["bed_leveling"] * esc),
            ("굴착치환", "연약지반 준설·굴착", cost_detail.vol_replace, "m³/m", rw["dredging_excavation"] * esc),
            ("굴착치환", "치환사석 투하", cost_detail.vol_replace, "m³/m", rw["replacement_stone"] * esc),
        ]

        cost_rows = []
        direct_base = max(cost_detail.direct_cost_krw, 1.0)
        for cat, item_name, q_val, unit, u_price in boq_items:
            amt = q_val * u_price
            ratio_pct = (amt / direct_base) * 100.0
            cost_rows.append([
                cat, item_name, f"{q_val:,.2f}", unit, f"{u_price:,.0f}", f"{amt:,.0f}", f"{ratio_pct:.1f}%"
            ])

        hl_idx = set()
        hl_idx.add(len(cost_rows))
        cost_rows.append(["소계", "순공사비 (직접공사비 합계)", "-", "-", "-", f"{cost_detail.direct_cost_krw:,.0f}", "100.0%"])
        cost_rows.append(["제경비", f"간접공사비 ({float(ov['indirect_rate'])*100:.1f}%)", "-", "-", "-", f"{cost_detail.indirect_cost_krw:,.0f}", "-"])
        if cost_detail.vat_krw > 0:
            cost_rows.append(["부가세", f"부가가치세 ({float(ov['vat_rate'])*100:.0f}%)", "-", "-", "-", f"{cost_detail.vat_krw:,.0f}", "-"])
        hl_idx.add(len(cost_rows))
        cost_rows.append([
            "총계", f"총 개략공사비 ({cost_detail.total_cost_krw/1e6:.2f} 백만원/m)", "-", "-", "-",
            f"{cost_detail.total_cost_krw:,.0f}", "-"
        ])

        _add_styled_table(
            doc,
            ["공종", "세부 항목", "수량", "단위", "보정단가(원)", "금액(원/m)", "직접비 비중"],
            cost_rows,
            highlight_rows=hl_idx
        )

    # 7. 산정 근거 및 경고
    doc.add_heading(f"{sec_no}. 주요 산정 근거 (Trace) 및 기준 유효범위 경고", level=1)
    all_traces = goda.traces + over.traces + arm.traces + st_wave.traces + st_eq.traces
    all_warnings = goda.warnings + over.warnings + arm.warnings + st_wave.warnings + st_eq.warnings
    if hansen:
        all_traces += hansen.traces
        all_warnings += hansen.warnings
    if bishop:
        all_traces += bishop.traces
        all_warnings += bishop.warnings

    _add_styled_table(
        doc, ["항목", "기준", "수식", "대입값", "결과"],
        [[t.item, t.standard_ref, t.formula, t.substitution, f"{t.value} {t.unit}".strip()] for t in all_traces]
    )

    if not all_warnings:
        doc.add_paragraph("• 모든 국내·해외 기준 유효범위 이내이며 특이 경고 사항이 없습니다.")
    else:
        for w in all_warnings:
            tbl = doc.add_table(rows=1, cols=1)
            cell = tbl.rows[0].cells[0]
            _set_cell_shading(cell, CRIT_BG if w.severity == "CRITICAL" else WARN_BG)
            p = cell.paragraphs[0]
            r1 = p.add_run(f"[{w.severity} | {w.standard_ref}] {w.message}\n")
            r1.bold = True; r1.font.size = Pt(8.8)
            r2 = p.add_run(f"권고사항: {w.recommendation}")
            r2.font.size = Pt(8.5)
            doc.add_paragraph("")

    abs_save = os.path.abspath(save_path)
    os.makedirs(os.path.dirname(abs_save), exist_ok=True)
    doc.save(abs_save)
    return abs_save

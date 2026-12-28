import os
from typing import Optional, Dict
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from ..schemas import WaveCondition, CaissonGeometry, GodaWaveResult, StabilityCaseResult
from ..geotech import FoundationSoilInput, HansenResult, BishopBearingResult
from ..cost_engine import CaissonSectionDetail, DetailedCostBreakdown

HDR_FILL = PatternFill("solid", fgColor="1B365D")
SUB_FILL = PatternFill("solid", fgColor="EBF1F8")
INP_FILL = PatternFill("solid", fgColor="FFFDE7")
HDR_FONT = Font(name="맑은 고딕", size=9.5, bold=True, color="FFFFFF")
BOLD_FONT = Font(name="맑은 고딕", size=9.2, bold=True)
NORM_FONT = Font(name="맑은 고딕", size=9.0)
THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"), right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"), bottom=Side(style="thin", color="CBD5E1"),
)

def _style_header(ws, row_idx: int, headers: list):
    for col_idx, text in enumerate(headers, start=1):
        c = ws.cell(row=row_idx, column=col_idx, value=text)
        c.fill = HDR_FILL
        c.font = HDR_FONT
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER

def _autofit(ws, widths: dict):
    for col_letter, w in widths.items():
        ws.column_dimensions[col_letter].width = w

def _get_install_tier_rate(hull_weight_ton: float, price_table: Dict) -> float:
    for tier in price_table["fabrication_install_tiers"]:
        if hull_weight_ton <= float(tier["max_hull_weight_ton"]):
            return float(tier["cost_per_ton"])
    return float(price_table["fabrication_install_tiers"][-1]["cost_per_ton"])

def build_verification_xlsx(
    wave: WaveCondition,
    geom: CaissonGeometry,
    goda: GodaWaveResult,
    st_wave: StabilityCaseResult,
    st_eq: StabilityCaseResult,
    kh: float,
    soil: Optional[FoundationSoilInput] = None,
    hansen: Optional[HansenResult] = None,
    bishop: Optional[BishopBearingResult] = None,
    cost_detail: Optional[DetailedCostBreakdown] = None,
    price_table: Optional[Dict] = None,
    sec_detail: Optional[CaissonSectionDetail] = None,
    gamma_w: float = 10.1,
    save_path: str = "outputs/caisson_verification_integrated_DL.xlsx",
) -> str:
    wb = Workbook()

    # =========================================================
    # Sheet 1: 01_Input (DL 기준, Row 4 ~ Row 23)
    # =========================================================
    ws1 = wb.active
    ws1.title = "01_Input"
    ws1["A1"] = "중력식 케이슨 설계 입력 제원 (SI 단위 · DL 기준)"
    ws1["A1"].font = Font(name="맑은 고딕", size=12, bold=True, color="1B365D")
    _style_header(ws1, 3, ["구분", "항목명", "입력값", "단위", "비고"])

    inputs = [
        ("파랑", "유의파고 Hs", wave.Hs, "m", "설계 유의파고"),
        ("파랑", "유의파주기 Ts", wave.Ts, "s", "설계 유의파주기"),
        ("파랑", "입사파각 β", wave.wave_angle_deg, "deg", "직각 입사 = 0"),
        ("지형", "해저경사 tan(θ)", wave.seabed_slope, "-", "예: 1/100 = 0.01"),
        ("수위", "설계수위 WL", goda.water_level, "DL (m)", "DL 기준"),
        ("기준면", "해저면(DL)", geom.seabed_dl, "DL (m)", "DL 기준"),
        ("기준면", "피복 상단고(DL)", geom.mound_top_dl, "DL (m)", "DL 기준"),
        ("기준면", "케이슨 저면고(DL)", geom.caisson_base_dl, "DL (m)", "DL 기준"),
        ("기준면", "상치 마루고(DL)", geom.crest_dl, "DL (m)", "DL 기준"),
        ("단면", "케이슨 폭 B", geom.caisson_width, "m", "저면 폭"),
        ("단면", "전면 소단폭 Bm", geom.mound_berm_width, "m", "충격쇄파 판별용"),
        ("물성", "해수 단위중량 γw", gamma_w, "kN/m³", "KDS 64 기준"),
        ("물성", "저면 마찰계수 μ", geom.friction_coeff, "-", "콘크리트-사석"),
        ("물성", "마운드 허용지지력 qa", geom.allowable_mound_bearing, "kN/m²", "사석 마운드"),
        ("자중", "공기중 총자중 W_air", geom.total_air_weight, "kN/m", "지진 관성력 기준"),
        ("자중", "정수압 부력 Ub", geom.buoyancy_at_wl, "kN/m", "설계수위 기준"),
        ("자중", "후단에서 자중 작용점 xw", geom.centroid_x_from_heel, "m", "전도축(후단) 기준"),
        ("자중", "저면에서 무게중심 높이 zw", geom.centroid_z_from_base, "m", "지진 관성력 팔길이"),
        ("지진", "설계수평진도 kh", kh, "-", "진도법"),
        ("파랑", "선형파 파장 L", goda.wavelength_L, "m", "분산관계식 수치해"),
    ]
    for idx, (cat, name, val, unit, note) in enumerate(inputs, start=4):
        for col_i, v in enumerate([cat, name, val, unit, note], start=1):
            c = ws1.cell(row=idx, column=col_i, value=v)
            c.font = BOLD_FONT if col_i == 3 else NORM_FONT
            c.border = THIN_BORDER
            if col_i == 3:
                c.fill = INP_FILL
                c.number_format = "#,##0.000" if abs(val) < 10 else "#,##0.00"
    _autofit(ws1, {"A": 10, "B": 28, "C": 15, "D": 11, "E": 26})

    # =========================================================
    # Sheet 2: 02_Goda (Live Formula)
    # =========================================================
    ws2 = wb.create_sheet("02_Goda")
    ws2["A1"] = "고다식 파압 및 양압력 검산 시트 (Live Formula)"
    ws2["A1"].font = Font(name="맑은 고딕", size=12, bold=True, color="1B365D")
    _style_header(ws2, 3, ["기호", "항목명", "엑셀 계산값", "단위", "적용 기준"])

    goda_rows = [
        ("h", "전면 수심", "='01_Input'!C8-'01_Input'!C9", "m", "WL - 해저면(DL)"),
        ("h'", "케이슨 저면 수심", "='01_Input'!C8-'01_Input'!C11", "m", "WL - 저면고(DL)"),
        ("d", "피복 상단 수심", "='01_Input'!C8-'01_Input'!C10", "m", "WL - 피복상단(DL)"),
        ("hc", "정수면 상부 마루높이", "='01_Input'!C12-'01_Input'!C8", "m", "마루고(DL) - WL"),
        ("L0", "심해 파장", "=9.81*'01_Input'!C5^2/(2*PI())", "m", "gT²/(2π)"),
        ("L", "설계 수심 파장", "='01_Input'!C23", "m", "분산관계식"),
        ("hb", "5Hs 전방 수심", "=C4+5*'01_Input'!C4*'01_Input'!C7", "m", "KDS 64 10 20"),
        ("Hb", "쇄파한계파고", "=0.17*C8*(1-EXP(-1.5*PI()*C10/C8*(1+15*'01_Input'!C7^(4/3))))", "m", "고다 쇄파식"),
        ("Hmax", "최고파고", "=MIN(1.8*'01_Input'!C4,C11)", "m", "min(1.8Hs, Hb)"),
        ("α1", "파압계수 α1", "=0.6+0.5*((MIN(4*PI()*C4/C9,100))/SINH(MIN(4*PI()*C4/C9,100)))^2", "-", "KDS 64 10 20"),
        ("α2", "파압계수 α2", "=MIN(((C10-C6)/(3*C10))*(C12/C6)^2,2*C6/C12)", "-", "KDS 64 10 20"),
        ("α3", "파압계수 α3", "=1-(C5/C4)*(1-1/COSH(MIN(2*PI()*C4/C9,100)))", "-", "KDS 64 10 20"),
        ("αI0", "충격파압 기본계수", "=MIN(C12/C6,2)", "-", "Takahashi / CEM"),
        ("δ11", "마운드 형상변수 δ11", "=0.93*('01_Input'!C14/C9-0.12)+0.36*((C4-C6)/C4-0.6)", "-", "Takahashi / CEM"),
        ("δ22", "마운드 형상변수 δ22", "=-0.36*('01_Input'!C14/C9-0.12)+0.93*((C4-C6)/C4-0.6)", "-", "Takahashi / CEM"),
        ("δ1", "감쇠변수 δ1", "=IF(C17<=0,20*C17,15*C17)", "-", "Takahashi / CEM"),
        ("δ2", "감쇠변수 δ2", "=IF(C18<=0,4.9*C18,3*C18)", "-", "Takahashi / CEM"),
        ("αI1", "충격파압 형상계수", "=IF(C20<=0,MAX(COS(C20)/COSH(MIN(ABS(C19),50)),0),1/(COSH(MIN(ABS(C19),50))*SQRT(COSH(MIN(C20,50)))))", "-", "Takahashi / CEM"),
        ("αI", "충격쇄파압 계수 αI", "=C16*C21", "-", "Takahashi / CEM"),
        ("α*", "적용 파압계수 α*", "=MAX(C14,C22)", "-", "max(α2, αI)"),
        ("β(rad)", "입사파각 (라디안)", "=RADIANS('01_Input'!C6)", "rad", "변환"),
        ("η*", "파압 작용높이", "=0.75*(1+COS(C24))*C12", "m", "KDS 64 10 20"),
        ("p1", "정수면 파압강도", "=0.5*(1+COS(C24))*(C13+C23*COS(C24)^2)*'01_Input'!C15*C12", "kN/m²", "KDS 64 10 20"),
        ("p2", "해저면 파압강도", "=C26/COSH(MIN(2*PI()*C4/C9,100))", "kN/m²", "KDS 64 10 20"),
        ("p3", "케이슨 저면 파압강도", "=C15*C26", "kN/m²", "KDS 64 10 20"),
        ("p4", "마루 파압강도", "=IF(C25>C7,C26*(1-C7/C25),0)", "kN/m²", "KDS 64 10 20"),
        ("hc*", "유효 상부 파압높이", "=MIN(C25,C7)", "m", "min(η*, hc)"),
        ("pu", "저면 선단 양압력", "=0.5*(1+COS(C24))*C13*C15*'01_Input'!C15*C12", "kN/m²", "KDS 64 10 20"),
        ("P_sub", "수중부 수평파력", "=0.5*(C26+C28)*C5", "kN/m", "사다리꼴 적분"),
        ("z_sub", "수중부 작용높이", "=(C5/3)*(2*C26+C28)/(C26+C28)", "m", "저면 기준"),
        ("P_sup", "수상부 수평파력", "=0.5*(C26+C29)*C30", "kN/m", "사다리꼴 적분"),
        ("z_sup", "수상부 작용높이", "=IF(C26+C29>0,C5+(C30/3)*(C26+2*C29)/(C26+C29),C5)", "m", "저면 기준"),
        ("P_total", "총 수평파압 합력", "=C32+C34", "kN/m", "P_sub + P_sup"),
        ("Mp", "수평파압 전도모멘트", "=C32*C33+C34*C35", "kN·m/m", "후단 지점 기준"),
        ("U_total", "총 저면 양압력", "=0.5*C31*'01_Input'!C13", "kN/m", "삼각형 분포"),
        ("Mu", "양압력 전도모멘트", "=C38*(2/3)*'01_Input'!C13", "kN·m/m", "팔길이 2/3 B"),
    ]
    for idx, row_data in enumerate(goda_rows, start=4):
        for col_i, v in enumerate(row_data, start=1):
            c = ws2.cell(row=idx, column=col_i, value=v)
            c.font = BOLD_FONT if idx in (26, 31, 36, 38) else NORM_FONT
            c.border = THIN_BORDER
            if col_i == 3:
                c.number_format = "#,##0.000"
    _autofit(ws2, {"A": 12, "B": 26, "C": 16, "D": 12, "E": 22})

    # =========================================================
    # Sheet 3: 03_Stability
    # =========================================================
    ws3 = wb.create_sheet("03_Stability")
    ws3["A1"] = "중력식 케이슨 외적 안정검토 (파랑 시 · 지진 시)"
    ws3["A1"].font = Font(name="맑은 고딕", size=12, bold=True, color="1B365D")
    _style_header(ws3, 3, ["항목", "파랑 시", "지진 시", "단위", "산식 / 기준"])

    stab_rows = [
        ("유효자중 (W_eff = W_air - Ub)", "='01_Input'!C18-'01_Input'!C19", "='01_Input'!C18-'01_Input'!C19", "kN/m", "부력 차감"),
        ("저항모멘트 (ΣMr)", "=B4*'01_Input'!C20", "=C4*'01_Input'!C20", "kN·m/m", "W_eff × xw"),
        ("유효연직력 (ΣV)", "=B4-'02_Goda'!C38", "=C4", "kN/m", "지진시 파랑양압력 제외"),
        ("수평외력 합 (ΣH)", "='02_Goda'!C36", "='01_Input'!C22*'01_Input'!C18", "kN/m", "파압 / 관성력"),
        ("전도모멘트 합 (ΣMo)", "='02_Goda'!C37+'02_Goda'!C39", "=C7*'01_Input'!C21", "kN·m/m", "후단 지점 기준"),
        ("활동 안전율 (Fs_slide)", "='01_Input'!C16*B6/B7", "='01_Input'!C16*C6/C7", "-", "μ·ΣV / ΣH"),
        ("활동 허용안전율", 1.20, 1.00, "-", "KDS 64 45 10 / 64 17 00"),
        ("활동 안정 판정", '=IF(B9>=B10,"OK","NG")', '=IF(C9>=C10,"OK","NG")', "-", "Fs >= 기준"),
        ("전도 안전율 (Fs_over)", "=B5/B8", "=C5/C8", "-", "ΣMr / ΣMo"),
        ("전도 허용안전율", 1.20, 1.10, "-", "KDS 64 45 10 / 64 17 00"),
        ("전도 안정 판정", '=IF(B12>=B13,"OK","NG")', '=IF(C12>=C13,"OK","NG")', "-", "Fs >= 기준"),
        ("합력 작용위치 (xR)", "=(B5-B8)/B6", "=(C5-C8)/C6", "m", "(ΣMr - ΣMo) / ΣV"),
        ("편심거리 (e)", "='01_Input'!C13/2-B15", "='01_Input'!C13/2-C15", "m", "B/2 - xR"),
        ("저면 최대단압 (qmax)",
         "=IF(B15<=0,99999,IF(ABS(B16)<='01_Input'!C13/6,(B6/'01_Input'!C13)*(1+6*ABS(B16)/'01_Input'!C13),(2*B6)/(3*B15)))",
         "=IF(C15<=0,99999,IF(ABS(C16)<='01_Input'!C13/6,(C6/'01_Input'!C13)*(1+6*ABS(C16)/'01_Input'!C13),(2*C6)/(3*C15)))",
         "kN/m²", "사다리꼴/삼각형 분기"),
        ("저면 최소단압 (qmin)",
         "=IF(B15<=0,0,IF(ABS(B16)<='01_Input'!C13/6,(B6/'01_Input'!C13)*(1-6*ABS(B16)/'01_Input'!C13),0))",
         "=IF(C15<=0,0,IF(ABS(C16)<='01_Input'!C13/6,(C6/'01_Input'!C13)*(1-6*ABS(C16)/'01_Input'!C13),0))",
         "kN/m²", "인장 미고려"),
        ("단압 안정 판정", '=IF(B17<=\'01_Input\'!C17,"OK","NG")', '=IF(C17<=\'01_Input\'!C17,"OK","NG")', "-", "qmax <= qa"),
    ]
    for idx, row_data in enumerate(stab_rows, start=4):
        for col_i, v in enumerate(row_data, start=1):
            c = ws3.cell(row=idx, column=col_i, value=v)
            c.font = BOLD_FONT if idx in (9, 11, 12, 14, 17, 19) else NORM_FONT
            c.border = THIN_BORDER
            if col_i in (2, 3) and idx not in (11, 14, 19):
                c.number_format = "#,##0.000" if idx in (9, 10, 12, 13, 15, 16) else "#,##0.0"
            if idx in (11, 14, 19) and col_i in (2, 3):
                c.fill = SUB_FILL
                c.alignment = Alignment(horizontal="center")
    _autofit(ws3, {"A": 28, "B": 16, "C": 16, "D": 10, "E": 28})

    # Sheet 4 예약 (하단에서 전체 시트 참조 교차검산 기입)
    ws4 = wb.create_sheet("04_CrossCheck")

    # =========================================================
    # Sheet 5: 05_Geotech_Hansen
    # =========================================================
    if soil is not None and hansen is not None:
        ws5 = wb.create_sheet("05_Geotech_Hansen")
        ws5["A1"] = f"기초지반 Hansen 편심·경사 지지력 검산 ({hansen.bearing_layer_name}, DL {hansen.bearing_dl:+.1f}m)"
        ws5["A1"].font = Font(name="맑은 고딕", size=12, bold=True, color="1B365D")
        _style_header(ws5, 3, ["기호", "항목명", "엑셀 계산값", "단위", "적용 기준 / 비고"])

        hansen_rows = [
            ("B", "케이슨 폭", "='01_Input'!C13", "m", "입력 참조"),
            ("ΣV", "유효연직력 (파랑 시)", "='03_Stability'!B6", "kN/m", "03_Stability 참조"),
            ("ΣH", "수평외력 (파랑 시)", "='03_Stability'!B7", "kN/m", "03_Stability 참조"),
            ("e", "편심거리", "='03_Stability'!B16", "m", "03_Stability 참조"),
            ("t_mound", "사석 마운드 두께", "=MAX('01_Input'!C11-'01_Input'!C9,0)", "m", "저면고(DL) - 해저면(DL)"),
            ("t_rep", "굴착치환 사석 두께", hansen.replacement_thickness, "m", "해저면(DL) - 치환저면(DL)"),
            ("t_total", "총 사석 하중분산 두께", "=C8+C9", "m", "t_mound + t_rep"),
            ("B'", "케이슨 저면 유효폭", "=MAX(C4-2*ABS(C7),0.1)", "m", "B - 2|e|"),
            ("ΔB_front", "전면 사석 하중분산폭", hansen.spread_front, "m", "여유폭 제한 반영"),
            ("ΔB_rear", "후면 사석 하중분산폭", hansen.spread_rear, "m", "여유폭 제한 반영"),
            ("B'_f", "지지층 상단 분산폭", "=C11+C12+C13", "m", "B' + ΔB_front + ΔB_rear"),
            ("q_app", "지지층 상단 작용응력", "=C5/C14", "kN/m²", "ΣV / B'_f"),
            ("c_rep", "지지층 대표 점착력", hansen.c_rep, "kN/m²", f"{hansen.bearing_layer_name}"),
            ("φ_s", "지지층 내부마찰각", hansen.bearing_phi_deg, "deg", "비배수 점토 = 0"),
            ("γ'_s", "지지층 수중단위중량", hansen.bearing_gamma_sub, "kN/m³", "지층 물성"),
            ("q0", "지지면 유효 상재압", hansen.surcharge_q0, "kN/m²", "치환심도 원지반 + 마운드 상재"),
            ("Nq", "지지력계수 Nq", "=IF(C17<0.0001,1,EXP(PI()*TAN(RADIANS(C17)))*(TAN(PI()/4+RADIANS(C17)/2))^2)", "-", "Hansen (1970)"),
            ("Nc", "지지력계수 Nc", "=IF(C17<0.0001,PI()+2,(C20-1)/TAN(RADIANS(C17)))", "-", "Hansen (1970)"),
            ("Nγ", "지지력계수 Nγ", "=IF(C17<0.0001,0,1.5*(C20-1)*TAN(RADIANS(C17)))", "-", "Hansen (1970)"),
            ("iq", "경사계수 iq", "=IF(C17<0.0001,1,MAX(1-0.5*C6/(C5+C14*C16/TAN(RADIANS(C17))),0)^5)", "-", "Hansen (1970)"),
            ("iγ", "경사계수 iγ", "=IF(C17<0.0001,1,MAX(1-0.7*C6/(C5+C14*C16/TAN(RADIANS(C17))),0)^5)", "-", "Hansen (1970)"),
            ("ic", "경사계수 ic", "=IF(C17<0.0001,IF(C6/(C14*MAX(C16,0.0001))>=1,0,0.5*(1+SQRT(1-C6/(C14*MAX(C16,0.0001))))),C23-(1-C23)/MAX(C20-1,0.0001))", "-", "Hansen (1970)"),
            ("qu", "극한지지력 qu", "=IF(C17<0.0001,C16*C21*C25+C19,C16*C21*C25+C19*C20*C23+0.5*C18*C14*C22*C24)", "kN/m²", "Hansen 극한지지력"),
            ("Fs_Hansen", "지지력 안전율", "=C26/C15", "-", "qu / q_app"),
            ("Fs_req", "허용안전율", hansen.fs_required, "-", "설계 기준"),
            ("판정", "Hansen 안정 판정", '=IF(C27>=C28,"OK","NG")', "-", "Fs >= 허용기준"),
        ]
        for idx, row_data in enumerate(hansen_rows, start=4):
            for col_i, v in enumerate(row_data, start=1):
                c = ws5.cell(row=idx, column=col_i, value=v)
                c.font = BOLD_FONT if idx in (14, 15, 26, 27, 29) else NORM_FONT
                c.border = THIN_BORDER
                if col_i == 3 and idx != 29:
                    c.number_format = "#,##0.000"
                if idx == 29 and col_i == 3:
                    c.fill = SUB_FILL
                    c.alignment = Alignment(horizontal="center")
        _autofit(ws5, {"A": 12, "B": 26, "C": 16, "D": 12, "E": 28})

    # =========================================================
    # Sheet 6: 06_Geotech_Bishop
    # =========================================================
    if soil is not None and bishop is not None and len(bishop.slices) > 0:
        ws6 = wb.create_sheet("06_Geotech_Bishop")
        ws6["A1"] = "KDS 64 11 00 다층·굴착치환 간편 비숍법 임계활동원 슬라이스 검산표 (DL 기준)"
        ws6["A1"].font = Font(name="맑은 고딕", size=12, bold=True, color="1B365D")
        _style_header(ws6, 3, ["파라미터", "값 / 수식", "단위", "비고"])

        n_sl = len(bishop.slices)
        start_r = 15
        end_r = start_r + n_sl - 1

        meta_rows = [
            ("임계원 중심 X (xc)", bishop.xc, "m", "케이슨 전면=0 기준"),
            ("임계원 중심 Z (zc)", bishop.zc, "DL (m)", "DL 기준"),
            ("임계원 반경 (R)", bishop.radius, "m", "접지시점 통과 원호"),
            ("수평력 작용 팔길이 (a = zc - z_base)", "=B5-'01_Input'!C11", "m", "저면 기준"),
            ("수평외력 (ΣH)", "='03_Stability'!B7", "kN/m", "파랑 시 수평파압"),
            ("수렴 기준 안전율 (Fs_iter)", round(bishop.fs_min, 6), "-", "순환참조 방지용 고정점 검증"),
            ("수평력 구동항 (a·ΣH / R)", "=B8*B7/B6", "kN/m", "모멘트/R"),
            ("엑셀 산정 안전율 (Fs_Bishop)", f"=SUM(N{start_r}:N{end_r})/(SUM(O{start_r}:O{end_r})+B10)", "-", "Σ저항 / (Σ연직구동 + 수평구동)"),
            ("고정점 수렴오차 |Fs - Fs_iter|", "=ABS(B11-B9)", "-", "0.0001 미만이면 수렴 증명"),
        ]
        for idx, (lbl, val, unit, note) in enumerate(meta_rows, start=4):
            for col_i, v in enumerate([lbl, val, unit, note], start=1):
                c = ws6.cell(row=idx, column=col_i, value=v)
                c.font = BOLD_FONT if idx in (11, 12) else NORM_FONT
                c.border = THIN_BORDER
                if col_i == 2:
                    c.number_format = "0.000000" if idx in (9, 11, 12) else "#,##0.000"
                    if idx == 11:
                        c.fill = SUB_FILL

        _style_header(ws6, 14, [
            "No.", "저면 지층", "x_mid(m)", "b_i(m)", "W_i(kN/m)", "Q_i(kN/m)", "P_i(kN/m)",
            "c_i(kPa)", "φ_i(deg)", "sin(α)", "cos(α)", "tan(φ)", "m_α", "저항항", "연직구동항"
        ])

        for i, sl in enumerate(bishop.slices):
            r = start_r + i
            vals = [
                sl.idx, sl.layer_name, sl.x_mid, sl.b_i, sl.W_i, sl.Q_i,
                f"=E{r}+F{r}", sl.c_i, sl.phi_deg,
                f"=($B$4-C{r})/$B$6",
                f"=SQRT(MAX(1-J{r}^2,0.000001))",
                f"=TAN(RADIANS(I{r}))",
                f"=K{r}+(J{r}*L{r})/$B$9",
                f"=(H{r}*D{r}+G{r}*L{r})/M{r}",
                f"=G{r}*J{r}",
            ]
            for col_i, v in enumerate(vals, start=1):
                c = ws6.cell(row=r, column=col_i, value=v)
                c.font = NORM_FONT
                c.border = THIN_BORDER
                if col_i >= 3:
                    c.number_format = "0.000" if col_i in (3, 4, 10, 11, 12, 13) else "#,##0.00"

        tot_r = end_r + 1
        ws6.cell(row=tot_r, column=1, value="합계").font = BOLD_FONT
        for col_letter, col_idx in [("E", 5), ("F", 6), ("G", 7), ("N", 14), ("O", 15)]:
            c = ws6.cell(row=tot_r, column=col_idx, value=f"=SUM({col_letter}{start_r}:{col_letter}{end_r})")
            c.font = BOLD_FONT
            c.fill = SUB_FILL
            c.border = THIN_BORDER
            c.number_format = "#,##0.00"

        _autofit(ws6, {
            "A": 6, "B": 18, "C": 10, "D": 9, "E": 12, "F": 12, "G": 12,
            "H": 10, "I": 9, "J": 9, "K": 9, "L": 9, "M": 9, "N": 13, "O": 13
        })

    # =========================================================
    # Sheet 7: 07_Cost_Estimate (개략공사비 내역서 실시간 수식)
    # =========================================================
    if cost_detail is not None and price_table is not None:
        ws7 = wb.create_sheet("07_Cost_Estimate")
        ws7["A1"] = "중력식 케이슨 개략공사비 내역서 (단위연장 1m 기준 · Live Formula)"
        ws7["A1"].font = Font(name="맑은 고딕", size=12, bold=True, color="1B365D")

        sec = sec_detail or CaissonSectionDetail()
        pm = price_table["meta"]
        cw = price_table["caisson_works"]
        mw = price_table["mound_works"]
        rw = price_table["replacement_works"]
        ov = price_table["overhead"]
        tier_rate = _get_install_tier_rate(cost_detail.hull_weight_per_unit_ton, price_table)
        vat_applied = float(ov["vat_rate"]) if ov.get("include_vat", False) else 0.0

        # 상단 물가·제원 파라미터 블록 (Row 4~8)
        _style_header(ws7, 3, ["물가·제비율 기준", "적용값", "비고", "케이슨 함체 제원", "적용값", "단위 / 비고"])
        meta_cost = [
            ("기준 건설공사비지수", float(pm["base_cost_index"]), "단가표 기준월", "케이슨 1함 연장", sec.caisson_length, "m"),
            ("적용 건설공사비지수", float(pm["current_cost_index"]), "최신 반영월", "1함 빈 함체 중량", cost_detail.hull_weight_per_unit_ton, "ton"),
            ("물가 보정계수 (에스컬레이션)", "=B5/B4", "적용지수 / 기준지수", "적용 장비 급수", cost_detail.install_tier_label, "계단식 거치단가"),
            ("간접공사비 제경비율", float(ov["indirect_rate"]), "순공사비 대비 비율", "단가 적용 기준일", str(pm["effective_date"]), "메타 스탬프"),
            ("부가가치세율 (미포함=0)", vat_applied, "include_vat 연동", "단가 출처", str(pm["source"]), "기준 근거"),
        ]
        for idx, (k1, v1, n1, k2, v2, n2) in enumerate(meta_cost, start=4):
            for col_i, val in enumerate([k1, v1, n1, k2, v2, n2], start=1):
                c = ws7.cell(row=idx, column=col_i, value=val)
                c.font = BOLD_FONT if col_i in (2, 5) else NORM_FONT
                c.border = THIN_BORDER
                if col_i == 2 and idx in (4, 5, 7, 8):
                    c.fill = INP_FILL
                if col_i == 2:
                    c.number_format = "0.0000" if idx == 6 else ("0.0%" if idx in (7, 8) else "#,##0.00")
                if col_i == 5 and idx in (4, 5):
                    c.number_format = "#,##0.0"

        # 공종별 내역 테이블 (Header Row 10, Items Row 11~20)
        _style_header(ws7, 10, [
            "공종", "세부 항목", "수량", "단위", "기준단가(원)", "보정단가(원)", "금액(원/m)", "직접비 비중"
        ])

        fab_qty = cost_detail.hull_weight_per_unit_ton / sec.caisson_length
        boq_rows = [
            ("케이슨 본체", "해양 콘크리트 (구체+상치)", cost_detail.vol_total_concrete, "m³/m", float(cw["concrete_ready_mix_and_pour"])),
            ("케이슨 본체", "철근 자재 및 가공조립", cost_detail.rebar_ton, "ton/m", float(cw["rebar_supply_and_place"])),
            ("케이슨 본체", "거푸집 (슬립폼·갱폼)", cost_detail.formwork_m2, "m²/m", float(cw["formwork_slip_and_gang"])),
            ("케이슨 본체", "속채움재 (사석·모래)", cost_detail.vol_fill, "m³/m", float(cw["fill_material"])),
            ("제작·거치", "제작·진수·예인·거치 (1함 급수별)", fab_qty, "ton/m", tier_rate),
            ("사석 마운드", "기초사석 투하", cost_detail.vol_core_stone, "m³/m", float(mw["core_stone"])),
            ("사석 마운드", "피복석 거치", cost_detail.vol_armor_stone, "m³/m", float(mw["armor_stone"])),
            ("사석 마운드", "수중 마운드 고르기", cost_detail.area_leveling_m2, "m²/m", float(mw["bed_leveling"])),
            ("굴착치환", "연약지반 준설·굴착", cost_detail.vol_replace, "m³/m", float(rw["dredging_excavation"])),
            ("굴착치환", "치환사석 투하", cost_detail.vol_replace, "m³/m", float(rw["replacement_stone"])),
        ]

        for i, (cat, name, q_val, unit, base_price) in enumerate(boq_rows, start=11):
            row_vals = [
                cat, name, q_val, unit, base_price,
                f"=E{i}*$B$6", f"=C{i}*F{i}", f"=IF($G$21>0,G{i}/$G$21,0)"
            ]
            for col_i, val in enumerate(row_vals, start=1):
                c = ws7.cell(row=i, column=col_i, value=val)
                c.font = NORM_FONT
                c.border = THIN_BORDER
                if col_i == 5:
                    c.fill = INP_FILL
                if col_i == 3:
                    c.number_format = "#,##0.00"
                elif col_i in (5, 6, 7):
                    c.number_format = "#,##0"
                elif col_i == 8:
                    c.number_format = "0.0%"

        # 집계 행 (Row 21 ~ Row 25)
        summary_rows = [
            (21, "소계", "순공사비 (직접공사비 합계)", "=SUM(G11:G20)", "100.0%", True, "#,##0"),
            (22, "제경비", "간접공사비 (순공사비 × 제경비율)", "=G21*$B$7", "-", False, "#,##0"),
            (23, "부가세", "부가가치세 (미포함 시 0)", "=(G21+G22)*$B$8", "-", False, "#,##0"),
            (24, "총계", "총 개략공사비 (원/m)", "=G21+G22+G23", "-", True, "#,##0"),
            (25, "환산", "총 개략공사비 (백만원/m)", "=G24/1000000", "-", True, "#,##0.00"),
        ]
        for r_idx, cat, name, formula, pct_txt, is_hl, num_fmt in summary_rows:
            vals = [cat, name, "", "", "", "", formula, pct_txt]
            for col_i, val in enumerate(vals, start=1):
                c = ws7.cell(row=r_idx, column=col_i, value=val)
                c.font = BOLD_FONT if is_hl else NORM_FONT
                c.border = THIN_BORDER
                if is_hl:
                    c.fill = SUB_FILL
                if col_i == 7:
                    c.number_format = num_fmt
                if col_i == 8:
                    c.alignment = Alignment(horizontal="center")

        _autofit(ws7, {"A": 22, "B": 30, "C": 13, "D": 18, "E": 18, "F": 24, "G": 18, "H": 13})

    # =========================================================
    # Sheet 4: 04_CrossCheck (Phase 1 + Phase 2 + 공사비 전 항목 대조)
    # =========================================================
    ws4["A1"] = "Python 계산 엔진 vs Excel 수식 교차검산 (Phase 1 + Phase 2 + 개략공사비)"
    ws4["A1"].font = Font(name="맑은 고딕", size=12, bold=True, color="1B365D")
    _style_header(ws4, 3, ["검산 항목", "Python 엔진값", "Excel 수식값", "절대 오차", "검산 판정"])

    checks = [
        ("고다 정수면 파압 p1 (kN/m²)", goda.p1, "='02_Goda'!C26"),
        ("고다 총 수평파압 P (kN/m)", goda.P_total, "='02_Goda'!C36"),
        ("고다 총 양압력 U (kN/m)", goda.U_total, "='02_Goda'!C38"),
        ("파랑 시 활동 안전율", st_wave.fs_sliding, "='03_Stability'!B9"),
        ("파랑 시 전도 안전율", st_wave.fs_overturning, "='03_Stability'!B12"),
        ("파랑 시 저면 최대단압 qmax", st_wave.q_max, "='03_Stability'!B17"),
        ("지진 시 활동 안전율", st_eq.fs_sliding, "='03_Stability'!C9"),
        ("지진 시 전도 안전율", st_eq.fs_overturning, "='03_Stability'!C12"),
        ("지진 시 저면 최대단압 qmax", st_eq.q_max, "='03_Stability'!C17"),
    ]
    if hansen is not None:
        checks.append(("Phase 2 Hansen 기초지반 지지력 Fs", hansen.fs_bearing, "='05_Geotech_Hansen'!C27"))
    if bishop is not None and len(bishop.slices) > 0:
        checks.append(("Phase 2 KDS 간편 비숍법 지지력 Fs", bishop.fs_min, "='06_Geotech_Bishop'!B11"))
    if cost_detail is not None and price_table is not None:
        checks.append(("개략 순공사비 (원/m)", cost_detail.direct_cost_krw, "='07_Cost_Estimate'!G21"))
        checks.append(("개략 총공사비 (원/m)", cost_detail.total_cost_krw, "='07_Cost_Estimate'!G24"))

    for idx, (label, py_val, xl_ref) in enumerate(checks, start=4):
        ws4.cell(row=idx, column=1, value=label).border = THIN_BORDER
        c_py = ws4.cell(row=idx, column=2, value=round(py_val, 6))
        c_xl = ws4.cell(row=idx, column=3, value=xl_ref)
        c_df = ws4.cell(row=idx, column=4, value=f"=ABS(B{idx}-C{idx})")
        c_ok = ws4.cell(row=idx, column=5, value=f'=IF(D{idx}<=MAX(0.001,ABS(B{idx})*0.00001),"PASS (일치)","CHECK")')
        for c in (c_py, c_xl, c_df, c_ok):
            c.font = NORM_FONT
            c.border = THIN_BORDER
        fmt = "#,##0" if "원/m" in label else "#,##0.0000"
        c_py.number_format = fmt
        c_xl.number_format = fmt
        c_df.number_format = "0.000000"
        c_ok.alignment = Alignment(horizontal="center")
        c_ok.font = BOLD_FONT
    _autofit(ws4, {"A": 36, "B": 18, "C": 18, "D": 14, "E": 16})

    abs_save = os.path.abspath(save_path)
    os.makedirs(os.path.dirname(abs_save), exist_ok=True)
    wb.save(abs_save)
    return abs_save

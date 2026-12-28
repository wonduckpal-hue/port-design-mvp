import os
from datetime import datetime
from typing import Dict, Optional, Tuple
import requests
import yaml
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

def save_unit_prices(price_table: Dict, yaml_path: str = "standards/unit_prices.yaml") -> str:
    abs_p = os.path.abspath(yaml_path)
    with open(abs_p, "w", encoding="utf-8") as f:
        yaml.safe_dump(price_table, f, allow_unicode=True, sort_keys=False)
    return abs_p

def fetch_kosis_cost_index(
    api_key: str,
    tbl_id: str = "DT_39701_A001",
    org_id: str = "397",
    item_id: str = "T10",
    obj_l1: str = "ALL",
    target_keyword: str = "토목",
) -> Tuple[str, float, str]:
    """
    KOSIS Open API로 한국건설기술연구원 건설공사비지수(기관ID 397) 최신월 조회.
    - KOSIS 포털(kosis.kr/openapi)에서 무료 인증키 발급 후 사용
    - 통계표 ID(tbl_id)는 KOSIS '건설공사비지수(2020년 기준)' URL 파라미터에 맞춰 조정 가능
    """
    url = "https://kosis.kr/openapi/Param/statisticsParameterData.do"
    params = {
        "method": "getList",
        "apiKey": api_key,
        "itmId": item_id,
        "objL1": obj_l1,
        "format": "json",
        "jsonVD": "Y",
        "prdSe": "M",
        "newEstPrdCnt": "3",
        "orgId": org_id,
        "tblId": tbl_id,
    }
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    if isinstance(data, dict) and "err" in data:
        raise RuntimeError(f"KOSIS API 오류({data.get('err')}): {data.get('errMsg')}")
    if not isinstance(data, list) or len(data) == 0:
        raise RuntimeError("KOSIS 응답 데이터가 비어 있습니다. tblId / objL1 코드를 확인하세요.")

    # '항만' 또는 '토목' 키워드 우선 필터링 후 최신 월(PRD_DE) 선택
    matched = [r for r in data if target_keyword in str(r.get("C1_NM", ""))] or data
    latest = max(matched, key=lambda r: str(r.get("PRD_DE", "")))

    prd_de = str(latest["PRD_DE"])
    val = float(latest["DT"])
    cat_name = str(latest.get("C1_NM", "건설공사비지수"))
    return prd_de, val, cat_name

def apply_cost_index_update(
    latest_index: float,
    period_label: str,
    source_note: str = "한국건설기술연구원 건설공사비지수(KOSIS)",
    yaml_path: str = "standards/unit_prices.yaml",
) -> Dict:
    """최신 건설공사비지수를 unit_prices.yaml에 반영하고 상승률(에스컬레이션) 반환"""
    with open(yaml_path, "r", encoding="utf-8") as f:
        pt = yaml.safe_load(f)

    pt["meta"]["current_cost_index"] = round(float(latest_index), 2)
    pt["meta"]["effective_date"] = period_label
    pt["meta"]["source"] = source_note
    pt["meta"]["last_updated_method"] = f"index_escalation ({datetime.now().strftime('%Y-%m-%d %H:%M')})"
    save_unit_prices(pt, yaml_path)
    return pt

def export_price_template_xlsx(
    yaml_path: str = "standards/unit_prices.yaml",
    save_path: str = "outputs/unit_price_update_template.xlsx",
) -> str:
    """조달청·사내 최신 물가정보를 입력해 업로드할 수 있는 표준 단가 템플릿(.xlsx) 생성"""
    with open(yaml_path, "r", encoding="utf-8") as f:
        pt = yaml.safe_load(f)

    wb = Workbook()
    ws = wb.active
    ws.title = "UnitPrices"
    ws.append(["section", "key", "항목명 (참고)", "단가 / 비율 (수정 셀)", "단위", "출처 / 비고"])

    hdr_fill = PatternFill("solid", fgColor="1B365D")
    hdr_font = Font(name="맑은 고딕", bold=True, color="FFFFFF")
    inp_fill = PatternFill("solid", fgColor="FFFDE7")
    for c in ws[1]:
        c.fill = hdr_fill
        c.font = hdr_font

    rows = [
        ("meta", "effective_date", "단가 적용 기준일", pt["meta"]["effective_date"], "YYYY-MM-DD", "조달청/물가정보 기준월"),
        ("meta", "source", "단가 출처 표기", pt["meta"]["source"], "텍스트", "계산서 각주용"),
        ("meta", "base_cost_index", "기준 건설공사비지수", pt["meta"]["base_cost_index"], "2020=100", "단가표 기준월 지수"),
        ("meta", "current_cost_index", "적용 건설공사비지수", pt["meta"]["current_cost_index"], "2020=100", "동일 시 1.0배"),
        ("caisson_works", "concrete_ready_mix_and_pour", "해양 콘크리트(자재+타설)", pt["caisson_works"]["concrete_ready_mix_and_pour"], "원/m³", "레미콘+타설"),
        ("caisson_works", "rebar_supply_and_place", "철근(자재+가공조립)", pt["caisson_works"]["rebar_supply_and_place"], "원/ton", "SD400/500"),
        ("caisson_works", "formwork_slip_and_gang", "거푸집(슬립폼·갱폼)", pt["caisson_works"]["formwork_slip_and_gang"], "원/m²", "구체+상치"),
        ("caisson_works", "fill_material", "속채움재", pt["caisson_works"]["fill_material"], "원/m³", "사석·모래"),
        ("mound_works", "core_stone", "기초사석 투하", pt["mound_works"]["core_stone"], "원/m³", "사석마운드"),
        ("mound_works", "armor_stone", "피복석 거치", pt["mound_works"]["armor_stone"], "원/m³", "경사면 피복"),
        ("mound_works", "bed_leveling", "수중 마운드 고르기", pt["mound_works"]["bed_leveling"], "원/m²", "잠수부 인건비 포함"),
        ("replacement_works", "dredging_excavation", "연약지반 준설·굴착", pt["replacement_works"]["dredging_excavation"], "원/m³", "운반·투기 포함"),
        ("replacement_works", "replacement_stone", "치환사석 투하", pt["replacement_works"]["replacement_stone"], "원/m³", "굴착치환"),
        ("overhead", "indirect_rate", "간접공사비 제경비율", pt["overhead"]["indirect_rate"], "비율(0.30=30%)", "조달청 제비율 참고"),
    ]
    for r in rows:
        ws.append(list(r))
        ws.cell(row=ws.max_row, column=4).fill = inp_fill

    for col, w in [("A", 20), ("B", 28), ("C", 26), ("D", 22), ("E", 16), ("F", 28)]:
        ws.column_dimensions[col].width = w

    abs_p = os.path.abspath(save_path)
    os.makedirs(os.path.dirname(abs_p), exist_ok=True)
    wb.save(abs_p)
    return abs_p

def import_price_template_xlsx(
    xlsx_path: str,
    yaml_path: str = "standards/unit_prices.yaml",
) -> Dict:
    """사용자가 최신 물가정보로 수정한 Excel 템플릿을 읽어 unit_prices.yaml 갱신"""
    with open(yaml_path, "r", encoding="utf-8") as f:
        pt = yaml.safe_load(f)

    wb = load_workbook(xlsx_path, data_only=True)
    ws = wb["UnitPrices"]

    for row in ws.iter_rows(min_row=2, values_only=True):
        sec, key, _, val, _, _ = row
        if not sec or not key or val is None:
            continue
        if sec in pt and key in pt[sec]:
            if isinstance(pt[sec][key], (int, float)):
                pt[sec][key] = float(val)
            else:
                pt[sec][key] = str(val)

    pt["meta"]["last_updated_method"] = f"excel_upload ({datetime.now().strftime('%Y-%m-%d %H:%M')})"
    save_unit_prices(pt, yaml_path)
    return pt

from typing import Literal, Optional, List
from pydantic import BaseModel, Field, model_validator

Severity = Literal["INFO", "WARNING", "CRITICAL"]
CheckStatus = Literal["OK", "NG", "CHECK_REQUIRED"]

class TraceStep(BaseModel):
    item: str
    symbol: str
    standard_ref: str
    formula: str
    substitution: str
    value: float
    unit: str = ""

class GuardrailWarning(BaseModel):
    code: str
    severity: Severity
    standard_ref: str
    message: str
    recommendation: str

class WaveCondition(BaseModel):
    Hs: float = Field(..., gt=0, description="유의파고 H_1/3 또는 H_m0 (m)")
    Ts: float = Field(..., gt=0, description="유의파주기 T_1/3 (s)")
    Tm_10: Optional[float] = Field(None, gt=0, description="EurOtop 스펙트럼 주기 T_m-1,0 (s)")
    Tm: Optional[float] = Field(None, gt=0, description="Van der Meer 평균주기 T_m (s)")
    wave_angle_deg: float = Field(0.0, ge=0, le=90, description="입사파각 β (deg)")
    seabed_slope: float = Field(0.01, ge=0, le=0.2, description="해저 경사 tan(θ)")
    storm_wave_count: int = Field(3000, ge=100, le=10000, description="폭풍 파랑수 N")

class CaissonGeometry(BaseModel):
    crest_dl: float = Field(..., description="상치 마루고(DL) (DL m)")
    caisson_base_dl: float = Field(..., description="케이슨 저면고(DL) (DL m)")
    caisson_width: float = Field(..., gt=0, description="케이슨 저면 폭 B (m)")
    mound_top_dl: float = Field(..., description="피복 상단고(DL) (DL m)")
    mound_berm_width: float = Field(..., ge=0, description="전면 소단 폭 B_m (m)")
    seabed_dl: float = Field(..., description="원지반 해저면(DL) (DL m)")
    friction_coeff: float = Field(0.6, ge=0.4, le=0.8)
    allowable_mound_bearing: float = Field(500.0, gt=0, description="마운드 허용지지력 (kN/m²)")
    # 지진 관성력(공기중 총중량)과 부력 차감 연직저항력(유효중량)을 명확히 분리
    total_air_weight: float = Field(..., gt=0, description="케이슨+속채움+상치 공기중 총자중 (kN/m)")
    buoyancy_at_wl: float = Field(..., ge=0, description="해당 설계수위에서의 정수압 부력 (kN/m)")
    centroid_x_from_heel: float = Field(..., gt=0, description="후단 지점(전도회전축)에서 자중 작용점 거리 (m)")
    centroid_z_from_base: float = Field(..., gt=0, description="저면에서 총자중 무게중심 높이 (m)")

    @model_validator(mode="after")
    def check_geometry(self) -> "CaissonGeometry":
        if self.crest_dl <= self.caisson_base_dl:
            raise ValueError("마루고(DL)는 케이슨 저면고(DL)보다 높아야 합니다.")
        if self.mound_top_dl < self.caisson_base_dl:
            raise ValueError("피복 상단고(DL)는 케이슨 저면고(DL) 이상이어야 합니다.")
        if self.caisson_base_dl < self.seabed_dl:
            raise ValueError("케이슨 저면고(DL)는 해저면(DL) 이상이어야 합니다.")
        return self

class ArmorInput(BaseModel):
    unit_weight_armor: float = Field(26.0, gt=20.0, description="피복석 단위중량 γ_r (kN/m³)")
    unit_weight_water: float = Field(10.1, gt=9.5, description="해수 단위중량 γ_w (kN/m³)")
    hudson_kd: float = Field(4.0, gt=0)
    slope_cot: float = Field(2.0, ge=1.2, le=6.0)
    permeability_P: float = Field(0.4, ge=0.1, le=0.6)
    damage_level_Sd: float = Field(2.0, ge=1.0, le=15.0)

class GodaWaveResult(BaseModel):
    water_level: float
    wavelength_L: float
    H_max: float
    eta_star: float
    alpha_1: float
    alpha_2: float
    alpha_3: float
    alpha_I: float
    is_impulsive: bool
    p1: float; p2: float; p3: float; p4: float; pu: float
    P_total: float
    U_total: float
    M_P: float
    M_U: float
    traces: List[TraceStep] = []
    warnings: List[GuardrailWarning] = []

class OvertoppingResult(BaseModel):
    freeboard_Rc: float
    regime: str
    q_mean: float
    q_design: float
    q_allowable: float
    status: CheckStatus
    traces: List[TraceStep] = []
    warnings: List[GuardrailWarning] = []

class ArmorCompareResult(BaseModel):
    hudson_W_kN: float
    hudson_W_ton: float
    hudson_Dn50: float
    vdm_regime: str
    vdm_W_kN: float
    vdm_W_ton: float
    vdm_Dn50: float
    vdm_to_hudson_ratio: float
    traces: List[TraceStep] = []
    warnings: List[GuardrailWarning] = []

class StabilityCaseResult(BaseModel):
    case_name: str
    sum_V: float
    sum_H: float
    sum_Mr: float
    sum_Mo: float
    fs_sliding: float; fs_sliding_req: float; sliding_status: CheckStatus
    fs_overturning: float; fs_overturning_req: float; overturning_status: CheckStatus
    eccentricity_e: float
    q_max: float; q_min: float; q_allowable: float; bearing_status: CheckStatus
    overall_status: CheckStatus
    traces: List[TraceStep] = []
    warnings: List[GuardrailWarning] = []

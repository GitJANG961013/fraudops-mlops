# 01 최초 학습 결과서 (FraudOps)

| 항목 | 내용 |
|---|---|
| 작성 | 서정길 (Initial Training / ML) |
| 일자 | 2026-12-11 |
| 코드 | `fraudops-mlops/ml/` (main, push 전) |
| 데이터 | IEEE-CIS train 590,540건 (사기 3.50%) |
| 결론 | **LightGBM을 v1(champion)으로 선정.** 검증 PR-AUC 0.666, 2위(PyTorch MLP 0.557)보다 0.11 높음 |

---

## 1. 팀장 흐름도 대비 변경 사항

| 구분 | 기존 (기획안 01) | 변경 | 이유 |
|---|---|---|---|
| 전처리 | "결측치·인코딩·불균형 처리" 한 박스 | **메달리온 Bronze → Silver → Gold + 공용 `features.py`** | 재학습(03)과 서빙(02)이 학습 때와 똑같은 변환을 써야 함 |
| 분할 | 시간순 (비율 예시) | **60/15/15/10을 실제 거래 수로 일차 환산** | 구간 경계를 팀 공통 숫자로 고정 |
| 후보 모델 | LR · DT · RF | **LR · DT · RF + LightGBM + PyTorch MLP** | 데이터 특성상 결측을 직접 다루는 모델 필요(2장), 강사님 요청으로 딥러닝 비교 |
| 비교 지표 | Precision · Recall · F1 | **PR-AUC로 1차 비교 → 임계값 결정 → P · R · F1** | P · R · F1은 임계값에 따라 바뀜. 임계값과 무관한 PR-AUC로 먼저 줄 세움 |
| 03 연결 | 없음 | **고정 검증셋 + 재학습 실행 조건 + 승인 기준 함수 제공** | 신경호님이 같은 기준으로 비교하도록 |

![01 수정 흐름도](../../ml/docs/img/01-initial-training-v2.png)

**분할 (실측)**

| 구간 | 일차 | 건수 | 비율 | 사기 % | 용도 |
|---|---|---|---|---|---|
| train | 1~101 | 356,216 | 60.3% | 3.38 | 학습 |
| valid | 102~130 | 88,957 | 15.1% | 4.04 | 모델 비교·임계값, **재학습 비교에도 고정** |
| sim | 131~161 | 86,636 | 14.7% | 3.26 | 02 운영 시뮬레이션 (isFraud 숨김 → 사후 공개) |
| final | 162~182 | 58,731 | 9.9% | 3.76 | 최종 테스트 (학습·튜닝 금지) |

---

## 2. 모델 선정 근거: 데이터 특성 → 필요한 성질 → 결과

| 데이터 특성 (실측) | 그래서 모델에 필요한 것 | 유리한 후보 |
|---|---|---|
| 결측 50% 넘는 칸 **214개**, 신원 정보는 거래의 **24.4%**에만 있음 | 결측을 채우지 않고 "비어 있음" 자체를 신호로 쓰기 (신원 있음 사기 7.85% vs 없음 2.09%) | LightGBM (결측 자동 분기). LR · DT · MLP는 중앙값 대체가 필요해 신호가 흐려짐 |
| 사기 **3.5%** (정상:사기 ≈ 28:1) | 사기 쪽 가중치, 정확도 대신 PR-AUC | 모든 후보에 가중치 적용 (`class_weight`, `scale_pos_weight` 28.6, `pos_weight`) |
| 칸 **470개** (Gold), 대부분 의미가 가려진 숫자 | 많은 칸 사이의 비선형 조합 자동 학습 | 트리 앙상블 (RF, LightGBM), MLP |
| 카드·주소 코드처럼 **범주 값 수천 종** | 범주를 숫자 코드·빈도로 바꿔도 잘 나누는 모델 | 트리 계열 |
| 고객 단위로 사기가 이어짐 (1위 팀 분석) | 고객 추정 ID(card1+addr1+D1) 집계 피처 | 피처로 해결, 모든 모델 공통 |

**검증셋 결과 (102~130일, 각 모델 Recall 0.70이 되도록 임계값 설정)**

| 모델 | PR-AUC | ROC-AUC | Precision | Recall | F1 | 학습 시간 |
|---|---|---|---|---|---|---|
| Logistic Regression | 0.488 | 0.871 | 0.198 | 0.700 | 0.309 | 72초 |
| Decision Tree | 0.443 | 0.851 | 0.124 | 0.769* | 0.213 | 37초 |
| Random Forest | 0.556 | 0.908 | 0.278 | 0.700 | 0.398 | 39초 |
| **LightGBM** | **0.666** | **0.929** | **0.418** | 0.700 | **0.524** | 91초 |
| PyTorch MLP | 0.557 | 0.900 | 0.272 | 0.700 | 0.392 | 23초 |

\* 결정트리는 점수가 계단식이라 정확히 0.70에 맞출 수 없어 그 위 첫 지점.

- **같은 Recall 0.70에서 LightGBM의 Precision이 0.42로 가장 높다.** 차단한 거래 10건 중 4건이 진짜 사기라는 뜻이고, RF·MLP(약 2.7건)보다 오차단이 훨씬 적다.
- 검증셋 기준 LightGBM은 사기 3,591건 중 2,514건을 잡고, 정상 85,366건 중 3,495건(4.1%)을 잘못 차단했다.
- PyTorch MLP는 RF와 거의 같은 수준이다. 표 데이터에서는 결측을 채워야 하는 신경망이 트리 부스팅보다 불리하다는 점을 실측으로 확인했다.

![모델 비교](../../ml/docs/img/01_model_comparison.png)

![PR 곡선](../../ml/docs/img/02_pr_curve.png)

---

## 3. 선정 모델(LightGBM) 상세

![혼동행렬](../../ml/docs/img/03_confusion_matrix.png)

![점수 분포](../../ml/docs/img/04_score_distribution.png)

![피처 중요도](../../ml/docs/img/05_feature_importance.png)

- 중요도 1위는 **`uid_C14_mean`(추정 고객별 C14 평균)**이다. 고객 단위 집계 피처가 효과적이라는 1위 팀의 분석과 같은 결과다.
- 상위권에 V308·V258(Vesta 가공), card1 빈도, 고객별 금액 평균·표준편차가 있다.

---

## 4. 구간별 성능과 한계 (재학습이 필요한 근거)

![구간별 성능](../../ml/docs/img/06_metrics_by_split.png)

| 구간 | PR-AUC | Precision | Recall | F1 |
|---|---|---|---|---|
| train (1~101) | 1.000 | 0.698 | 1.000 | 0.822 |
| valid (102~130) | 0.666 | 0.418 | 0.700 | 0.524 |
| sim (131~161) | 0.525 | 0.340 | 0.607 | 0.436 |
| final (162~182) | 0.529 | 0.349 | 0.582 | 0.436 |

- **과적합**: train PR-AUC가 1.000이다. 트리가 너무 깊고 많다(잎 127개, 트리 800개). v2에서는 조기 종료와 규제를 강화하면 개선될 여지가 있다.
- **시간이 지날수록 성능 하락**: 같은 임계값에서 Recall이 0.70(valid)에서 0.58(final)로 떨어진다. 새 고객이 늘어나는 등 분포가 바뀌기 때문이다. **03 재학습이 필요한 직접적인 근거다.**
- final 구간은 이번 한 번만 보고용으로 기록했고, 모델 선택이나 튜닝에는 쓰지 않았다.

---

## 5. 03 재학습 연결 기준 (제안, 신경호님과 합의 필요)

![03 연결 기준](../../ml/docs/img/03-link-criteria.png)

| 항목 | 제안 값 | 코드 위치 |
|---|---|---|
| 학습 라벨 | `fraud_labels.label_status = confirmed` 인 0·1만 (pending은 0이 아님) | Silver `label_status` |
| 실행 조건 | 신규 확정 라벨 1만 건 이상 + 사기 300건 이상 | `evaluate.should_retrain()` |
| 비교 데이터 | 고정 검증셋 valid(102~130일), 두 모델 모두 학습에 쓰지 않음 | `config.SPLITS` |
| 승인 기준 | PR-AUC +0.005 이상 AND Recall ≥ 0.70 AND Precision 하락 ≤ 0.02 | `evaluate.approve()` |
| 등록 | 통과 시 MLflow challenger → 배포 호출(04) → champion | MLflow alias |

- isFraud는 실운영에서 최대 120일 뒤 확정된다(1은 차지백 즉시, 0은 120일 후). 데모에서는 sim 구간 라벨을 일정 시점에 "공개"하는 방식으로 대신한다.
- 숫자는 모두 `ml/config.py` 한 곳에 있어서, 합의되면 그 값만 바꾸면 된다.

---

## 6. 산출물과 대시보드 연동

| 산출물 | 위치 | 받는 사람 |
|---|---|---|
| 모델 | MLflow `models:/fraud-model@champion` (v1) | 장기욱 (FastAPI) |
| 입력 칸 순서 | `ml/artifacts/feature_list.json` (470칸) | 장기욱 |
| 임계값·메타 | `ml/artifacts/meta.json` (차단 0.185, 추가 인증 0.30) | 장기욱 |
| 전처리 객체 | `ml/artifacts/feature_builder.pkl` / `preprocessing/features.py` | 장기욱 · 신경호 |
| 대시보드 지표 | `ml/artifacts/metrics.json` (후보 비교, 구간별 성능, 혼동행렬, 상위 피처) | 백선영 (React) |
| 그림 6종 | `ml/artifacts/figures/` + MLflow champion run의 `figures/` | 전체 |
| 평가·승인 함수 | `ml/training/evaluate.py` | 신경호 (Airflow) |

⚠️ 학습 점수 임계값 0.185는 차단 기준이다. 인터페이스 정의서 예시(0.3 / 0.7)와 다르므로, 판정 구간을 다시 맞춰야 한다. 차단 0.185 이상, 추가 인증은 그 아래 일정 구간으로 두는 안을 제안한다.

---

## 7. 재현 방법

```bat
cd fraudops-mlops\ml
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
set RAW_DIR=D:\workspace\mlo-02-p4\ieee-fraud-detection
python run_all.py
mlflow ui --backend-store-uri sqlite:///mlflow.db
```

- 실행 환경(검증): Python 3.13, pandas 3.1, scikit-learn 1.10, LightGBM 4.7, MLflow 3.18, PyTorch 2.15 (CPU), 메모리 15 GB, 전체 약 7분
- 메모리 8 GB 이상 권장. 3 GB 환경(Seo PC 작업 VM)에서는 Bronze 단계가 메모리 부족으로 실패한다.

## 8. 다음 할 일

1. LightGBM 과적합 완화(조기 종료, 잎 수 축소) → v2 후보
2. 판정 임계값 구간을 장기욱님과 재합의 (인터페이스 정의서 갱신)
3. 재학습 기준 숫자를 신경호님과 합의 → `config.py` 반영
4. `metrics.json` 화면 구성을 백선영님과 협의

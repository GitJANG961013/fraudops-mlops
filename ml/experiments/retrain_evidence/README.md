# 재학습 후보 비교 실험 (2026-12-14, 서정길)

결과서: [`docs/evaluation/02-retrain-model-evidence.md`](../../../docs/evaluation/02-retrain-model-evidence.md) · PDF [`02-retrain-model-evidence.pdf`](../../../docs/evaluation/02-retrain-model-evidence.pdf)

## 무엇을 하는 실험인가
현재 운영 모델 v1(MLflow `fraud-model` 버전 1, LightGBM, 1~101일 학습)과 재학습 후보들을
**같은 테스트 거래(162~182일, 58,731건)** 에서 채점하고 `ml/training/evaluate.py approve()` 로 판정한다.

| 구간 | 거래일 | 용도 |
|---|---|---|
| 학습 | 1~145 | 후보 학습 + FeatureBuilder fit |
| 선택 | 146~161 | 튜닝 설정 선택, 참고 지표 (테스트 미사용) |
| 테스트 | 162~182 | 최종 비교 (v1·후보 모두 처음 보는 기간) |

가정: 백테스트라 161일까지 라벨이 확정됐다고 본다 (운영은 최대 120일 지연).

## 파일
| 파일 | 내용 |
|---|---|
| `run_exp.py` | v1 + LightGBM 재학습·최근가중치 + PyTorch MLP + RF·LR·DT(mlcamp 방식) + 경호 ③ 구성(airflow 코드 그대로) |
| `run_xgb.py` | XGBoost (튜닝 전) |
| `run_tune.py` | LightGBM·XGBoost 같은 예산 튜닝 (8개씩, 146~161일 AP로 선택) → 시드 3개 테스트 |
| `score_tuned.py` | 튜닝 LightGBM 테스트 점수 저장 (대표 오류 사례용) |
| `plots.py` | 그래프 생성 |
| `results/results.json` | 전체 지표 (구간별 건수, policy_metrics, approve 사유, 튜닝 그리드) |

## 실행 (ml/requirements.txt + torch, xgboost)
```bash
# 인자: 저장소 루트, 원본 폴더(train_transaction.csv.gz, train_identity.csv), v1 묶음(fraudops-model-v1.zip 푼 폴더), 출력 폴더
python run_exp.py  <repo> <raw> <v1_bundle> <out>    # 약 19분 (4코어)
python run_xgb.py  <repo> <raw> <out>                 # 약 5분
python run_tune.py <repo> <raw> <out>                 # 약 75분
python plots.py    <out> <그림 폴더>
```
- 원본 CSV·점수 parquet 은 커밋하지 않는다 (`ml/.gitignore`).
- `run_exp.py` 는 시작 시 v1 검증 AP 0.6663 재현을 출력한다. 다르면 v1 묶음·라이브러리 버전을 먼저 확인.
- 검증 환경: Python 3.13, pandas 3.1.2, scikit-learn 1.10.0, LightGBM 4.7.0, torch 2.15.0, xgboost 3.4.1

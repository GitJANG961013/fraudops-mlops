# 최초 학습 예외처리 근거

담당은 서정길입니다. IEEE-CIS 원본 적재부터 LightGBM v1 산출물 검증까지 다룹니다.

| 상황 | 현재 처리 | 코드 근거 |
| --- | --- | --- |
| 필수 원본 파일 누락 | 거래·신원 파일 각각에 대해 `.csv`가 없으면 `.csv.gz`를 읽습니다. 두 형식 모두 없으면 읽기 오류가 발생하며, 이후 단계는 실행되지 않습니다. 원본을 준비하고 `RAW_DIR`을 확인한 뒤 다시 실행합니다. | [Bronze 원본 적재](../../ml/preprocessing/bronze.py) · [실행 순서](../../ml/run_all.py) |
| 신원 정보 결측 또는 거래 ID 중복 | 거래를 기준으로 왼쪽 조인해 신원 정보가 없는 거래를 유지하고 `has_identity=0`으로 표시합니다. 병합 결과의 `TransactionID`가 중복되면 중복 건수를 담은 `ValueError`로 중단합니다. | [Silver 병합 및 검증](../../ml/preprocessing/silver.py) |
| 검증·평가 구간에서 새로운 범주나 고객 등장 | 시간 순서로 구간을 나누고 학습 구간에서만 범주·빈도·고객 통계를 만듭니다. 이후 구간에서 범주 매핑에 없는 값은 `-1`로, 학습 통계에 없는 고객의 집계값은 결측으로 처리합니다. | [Gold 분할](../../ml/preprocessing/gold.py) · [공용 피처 변환](../../ml/preprocessing/features.py) |
| 모델 패키지 또는 입력이 계약을 위반 | 서빙 예측기는 패키지 폴더와 메타데이터 버전이 다르거나 샘플 점수가 허용 오차를 벗어나면 오류를 발생시킵니다. 필수 입력 누락, 정수 필드의 잘못된 값, 범위를 벗어난 점수도 오류로 처리합니다. | [서빙 검증 코드](../../ml/serving/predictor.py) · [모델 입력 계약](../../ml/docs/input-contract.md) |
| 후보 모델 하나의 학습 실패 | 실패한 후보와 오류 종류를 `meta.json`의 `failed_candidates`에 남기고 나머지 후보로 계속합니다. 모두 실패하면 중단합니다. 실패한 후보가 있으면 `champion`을 자동으로 지정하지 않습니다. | [학습](../../ml/training/train.py) |
| 서빙 묶음 생성 중 실패 | 임시 폴더에서 만들고 샘플 점수 검증을 통과한 뒤에만 버전 폴더를 교체합니다. 실패하면 이전 묶음과 `champion`을 그대로 둡니다. | [서빙 묶음](../../ml/training/package.py) |
| 운영 중인 `champion`이 이미 있음 | 새 버전은 등록만 하고 별칭은 바꾸지 않습니다. `--set-champion`을 줄 때만 바꿉니다. Registry 조회 오류는 "champion 없음"으로 보지 않고 중단합니다. | [별칭 지정](../../ml/training/package.py) |
| 서빙 묶음 파일 손상 | 신규 최초 학습·재학습 묶음에는 `manifest.json`이 포함됩니다. 기록된 파일이 누락됐거나 SHA-256이 다르면 `feature_builder.pkl`을 열기 전에 `ScoreError`로 중단합니다. 해시 목록이 없는 이전 묶음은 경고를 남기고 로드를 계속합니다. | [서빙 검증 코드](../../ml/serving/predictor.py) · [재학습 묶음 해시 기록](../evaluation/kyeongho-exception-handling-1221.md#추가-반영--초기-학습-예외처리04c5a5f-1586f00-대응) |
| 서빙 입력 변환 또는 예측 오류 | 입력 계약 위반과 예측 결과 오류는 `ScoreError`로 전달합니다. 파일·메모리 문제에 해당하는 `OSError`와 `MemoryError`는 호출자가 재시도 여부를 판단할 수 있도록 그대로 전달합니다. | [서빙 예측기](../../ml/serving/predictor.py) |

## 확인 자료

- 위 동작은 [최초 학습 예외처리 테스트](../../tests/test_initial_training.py)로 확인합니다.
- 원본 경로, 데이터 건수, 라벨과 시간 분할 기준은 [최초 학습 실행과 데이터 안내](../ml-initial-training.md)에서 확인할 수 있습니다.
- v1의 결측 처리, 검증 구간별 성능과 산출물은 [최초 학습 결과서](../evaluation/01-initial-training-report.md)에 기록돼 있습니다. 누락·중복으로 인한 중단 조건은 위 코드에 근거합니다.
- 기존 서빙 검증에서는 Silver 입력 3,000건과 원본 형식 500건의 단건 예측을 배치 예측과 대조했고, 최대 점수 차이는 0.0이었습니다. [서빙 연동 검증](../../ml/README.md#02-서빙-연동-장기욱님)

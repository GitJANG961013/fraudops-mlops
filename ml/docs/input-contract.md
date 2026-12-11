# 모델 입력 계약 (fraud-model v1)

작성: 서정길 · 2026-12-11 · 대상: 백엔드(FastAPI) 연동

## 한눈에
- 입력은 **Silver 형식 거래 1건 = JSON 객체 1개**다. 칸 이름·타입 전체 목록은 `input_schema.json`(428칸)이 기준이다.
- 모델 출력은 **원 확률 0~1** 하나다. 0~100점 변환과 51/71/81 판정은 백엔드 정책이 한다.
- 변환 코드: `ml/serving/predictor.py` 의 `to_frame()` → `FeatureBuilder.transform()` → 모델. 백엔드가 직접 구현할 경우 아래 규칙을 똑같이 따른다.

## 필수·선택 칸
| 구분 | 칸 | 규칙 |
|---|---|---|
| 필수 | `TransactionDT` | 기준 시각부터 지난 초(정수). 시간 특성은 여기서 만든다 |
| 필수 | `TransactionAmt` | API `amount` 값을 그대로 넣는다 (USD 기준 금액) |
| 필수 | `card1` | 정수. 고객 추정 키(uid)와 빈도 피처에 쓰인다 |
| 선택 | `TransactionID` | 피처 아님. 없으면 0. 백엔드 거래 ID(문자열)는 넣지 않아도 된다 |
| 선택 | 나머지 424칸 | 없거나 `null` 이면 결측(NaN)으로 처리 |
| 제외 | `isFraud`, `label_status` | 예측 요청에 넣지 않는다. 들어와도 버린다 |

## 자동으로 만드는 칸 (보내지 않아도 됨)
| 칸 | 만드는 법 |
|---|---|
| `day` | `TransactionDT // 86400` |
| `hour` | `(TransactionDT // 3600) % 24` |
| `dow` | `day % 7` |
| `has_identity` | `id_*`, `DeviceType`, `DeviceInfo` 중 값이 하나라도 있으면 1, 없으면 0 |

`day` 자체는 모델 피처에서 빠진다(절대 시점 제외). 고객 추정 키 `uid = card1_addr1_(day − D1)` 계산에만 쓰인다.

## 값 처리 규칙
| 항목 | 규칙 |
|---|---|
| 누락값 | 칸을 빼거나 `null`. 문자열 `"NaN"`, 빈 문자열은 쓰지 않는다 |
| 범주 칸 (20개) | 문자열 그대로. 학습 때 없던 값은 -1 로 바뀐다. 이메일 도메인은 소문자로 바꾼다 |
| `M1`~`M9` | `"T"`/`"F"` 또는 1/0 둘 다 가능. `M4` 는 `"M0"`/`"M1"`/`"M2"` 또는 0/1/2 |
| `id-01` 형식 | Kaggle test_identity 의 하이픈 이름도 받아서 `id_01` 로 바꾼다 |
| 숫자 칸 | 숫자 또는 숫자 문자열. 변환 실패 값은 결측 |
| 정수 칸 | `TransactionDT`, `card1` 은 결측이면 오류 (`ScoreError`) |

범주 칸: `ProductCD`, `card4`, `card6`, `P_emaildomain`, `R_emaildomain`, `id_12`, `id_15`, `id_16`, `id_28`, `id_29`, `id_30`, `id_31`, `id_33`, `id_34`, `id_35`, `id_36`, `id_37`, `id_38`, `DeviceType`, `DeviceInfo`

## 오류 (백엔드 정책: 결제 보류 + 실패 단계 기록)
| 상황 | 예외 |
|---|---|
| 필수 칸 누락·결측 | `ScoreError("필수 입력 누락: [...]")` |
| 정수 칸 값 오류 | `ScoreError("정수 칸 ... 에 결측/잘못된 값")` |
| 점수 NaN·범위 밖 | `ScoreError("점수가 0~1 범위를 벗어났거나 NaN")` |
| 버전 폴더와 meta 버전 불일치 | `ScoreError("산출물 버전 불일치 ...")` |

## 샘플 요청 (ml/serving/examples/)
| 파일 | 내용 | 기대 원점수 | 점수 |
|---|---|---|---|
| `request_with_identity.json` | 신원 정보 있는 정상 거래 (341칸) | 0.0011193219 | 0점 → 정상 |
| `request_no_identity.json` | 신원 정보 없는 정상 거래 (227칸, 결측 처리 확인) | 0.0003661218 | 0점 → 정상 |
| `request_high_risk.json` | 신원 정보 있는 사기 거래 (300칸) | 0.9997110153 | 99점 → 즉시 차단 |

허용 오차 1e-5 (같은 모델·전처리 파일이면 실제 차이 0). 확인: `python ml/serving/example_predict.py --version 1`

## 전체 칸 목록 (input_schema.json 요약)
| 칸 | 타입 |
|---|---|
| `TransactionID` | int32 |
| `TransactionDT` | int32 |
| `TransactionAmt` | float32 |
| `ProductCD` | str |
| `card1` | int16 |
| `card2` | float32 |
| `card3` | float32 |
| `card4` | str |
| `card5` | float32 |
| `card6` | str |
| `addr1` | float32 |
| `addr2` | float32 |
| `dist1` | float32 |
| `dist2` | float32 |
| `P_emaildomain` | str |
| `R_emaildomain` | str |
| `C1 ~ C14 (14칸)` | float32 |
| `D1 ~ D15 (15칸)` | float32 |
| `M1 ~ M9 (9칸)` | float32 |
| `V1 ~ V339 (339칸)` | float32 |
| `id_01 ~ id_32 (16칸)` | float32 |
| `id_12 ~ id_38 (13칸)` | str |
| `DeviceType` | str |
| `DeviceInfo` | str |
| `has_identity` | int8 |
| `day` | int16 |
| `hour` | int8 |
| `dow` | int8 |

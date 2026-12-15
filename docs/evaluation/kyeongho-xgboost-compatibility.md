# 신경호 — XGBoost 재학습·Registry 호환성 수정

무엇을 확인했는지 — 정길님의 0436cfe를 포함한 main에서 XGBoost 등록과 기준 모델 비교, 운영 후보 제한을 수정하고 두 알고리즘의 등록·재로드·다음 비교를 시험했다.

결과가 어땠는지 — 피처 계약 검사를 포함한 재학습 테스트 43개가 통과했다. 합성 Registry에서 등록 전후 피처 이름·순서를 확인했다. 이전 이미지 내부의 40개 시험은 기존 증빙으로 보존했다. LightGBM·XGBoost 모두 후보 재등록 시 버전을 재사용했고 기존 champion은 유지됐다.

그래서 어떤 결정을 했는지 — 운영 요청 후보는 LightGBM·XGBoost로 제한하고 PyTorch는 교육용으로 분리한다. 두 후보 통합 선정은 정길님의 공용 판정 함수·설정·메타데이터 규격을 받은 뒤 연결한다. 실제 운영 모델은 변경하지 않았다.

## 수정 범위

기준 main은 백엔드 변경 82d81ff이며 정길님의 0436cfe를 포함한다. ml/·backend/ 코드는 수정하지 않았다.

| 파일 | 변경 |
| --- | --- |
| airflow/dags/fraudops_retraining_registry.py | XGBoost의 sklearn flavor 등록에 serialization_format=cloudpickle 명시. LightGBM 등록 경로 유지. 운영 후보 외 모델 등록 거절 |
| airflow/dags/fraudops_retraining_contract.py | 운영 후보와 기준 모델 메타데이터 검사를 공통화 |
| airflow/dags/fraudops_retraining_team.py | LightGBM·XGBoost 기준 모델 로드와 같은 평가 거래 점수 추출. 공용 approve 사용 유지 |
| airflow/dags/fraudops_retraining_evaluation.py | 교육용 파일 비교에서도 XGBoost 기준 점수 메타데이터를 읽을 수 있게 확장 |
| airflow/dags/fraudops_retraining_admin.py / service.py | 명시적 pytorch_mlp 요청을 학습 전에 거절 |
| airflow/requirements-retraining.txt | xgboost-cpu==3.4.1로 고정 |

교육용 legacy_pytorch 파일 실행과 기존 회귀 시험은 유지했다. admin_request의 기존 파일 호환 경로와 실제 서비스용 service_request는 구분한다. 서비스 경로의 생략·집계·요청 ID·Run ID·최종 XCom 계약, 신규 확정 10,000·사기 300 기준과 approve 5개 조건은 바꾸지 않았다.

## 기준 모델 메타데이터 호환

- 기존 kind=mlflow_lightgbm과 verified_v1_export는 LightGBM으로 읽는다. 기존 파일에 algorithm이 없어도 호환된다.
- XGBoost의 새 kind는 mlflow_xgboost, algorithm은 xgboost다.
- 숫자 버전과 같은 평가 스냅샷의 해시·기준일을 검사한다. kind와 명시 algorithm이 다르면 거절한다.
- verified_v1_export는 기존 LightGBM 고정 URI 경로의 호환 이름이다. XGBoost 고정 URI도 mlflow_xgboost로 기록한다.
- 이 형식은 현재 Airflow reference.json의 확장이다. 정길님이 정할 최종 모델 meta.json 전체 규격을 대신 확정한 것이 아니다.

## 실행 환경과 재현

2026-12-15에 네트워크를 차단한 Docker 컨테이너에서 실행했다. 이미지 fraudops-retraining:xgb-compat-20261215는 기존 day04-1c9466e 위에 최신 DAG·공용 ML 런타임·재학습 테스트를 복사해 제작했다. 기반 이미지의 설치 환경은 다음과 같다.

| 항목 | 실제 버전 |
| --- | --- |
| Python | 3.12 |
| MLflow | 3.6.0 |
| scikit-learn | 1.7.2 |
| xgboost-cpu | 3.4.1 |
| LightGBM | 4.6.0 |

```text
docker run --rm --network none --entrypoint python -w /opt/fraudops fraudops-retraining:xgb-compat-20261215 -B -m unittest discover -s tests -p test_fraudops_retraining*.py -v
```

Registry 시험은 컨테이너 안의 /tmp에 임시 SQLite·아티팩트 디렉터리를 만들며 팀 서버에는 접속하지 않는다. PowerShell에서 이 보고서 폴더 또는 별도 결과 폴더를 /results에 연결해 실행한다.

```powershell
$resultDir = (Resolve-Path '.').Path
docker run --rm --network none --entrypoint python -v "${resultDir}:/results" -w /tmp fraudops-retraining:xgb-compat-20261215 -B /opt/fraudops/tests/retraining_registry_smoke.py --output /results/registry-result.json
```

## 결과

| 항목 | LightGBM | XGBoost |
| --- | --- | --- |
| 기준 모델 점수 추출 | 40건 | 40건 |
| 후보 등록·재로드 self_check | 5건, 최대 차이 0 | 5건, 최대 차이 약 1.11e-16 |
| 같은 후보 재등록 | 같은 버전 2 재사용 | 같은 버전 2 재사용 |
| champion 별칭 | 1 유지 | 1 유지 |
| challenger 별칭 | 2 | 2 |
| 등록된 후보를 다음 비교의 기준 모델로 사용 | 성공 | 성공 |
| 동일 성능 후보의 다음 승인 결과 | 미달·기존 유지 | 미달·기존 유지 |

7개 추가 단위 테스트는 기준 알고리즘·버전 검사, 이전 메타데이터 호환, XGBoost 기준 비교, 요청 후보 제한 등을 확인한다. 기존 33개를 포함한 총 40개가 통과했다. 새 이미지에서는 호스트 DAG·ML 소스를 마운트하지 않고 같은 테스트를 실행했다.

## 시험의 한계와 개발 중 발견한 사항

학습·선택·평가 각 40건의 합성 입력이며, approve 통과 경로를 확인하기 위해 기준 모델의 학습 정답을 의도적으로 뒤집었다. 작은 모델과 시험용 prepare_inputs 최소 건수를 사용했다. 실데이터 성능이나 운영 승격의 근거로 사용하지 않는다. 실제 학습 조건과 공용 config는 변경하지 않았다.

초기 Registry 시험에서 점수 파일을 추가하기 전의 스냅샷 해시를 사용해 기존 불변성 검사에 걸렸다. 시험 스크립트가 기준 점수 생성 후 해시를 다시 계산하도록 수정한 뒤 두 모델 시험을 통과했다. 보호 검사는 완화하지 않았다.

MLflow 3.18.1 환경의 실제 실행은 이번에 수행하지 않았다. 정길님이 요청한 명시적 cloudpickle 인자를 적용했고 현재 Airflow 3.6.0에서 실제 등록을 확인했다. 새 이미지 자체는 3.6.0을 유지한다. 백엔드의 3.18.1 환경에서는 패키지 추가·재빌드 후 실제 인수 점수 대조가 필요하다.

공유 Registry 등록, 실제 MySQL, FastAPI 적용·복귀, 실제 알림 수신은 이번 시험 범위가 아니다. service_request는 여전히 후보 한 종류의 비교 결과를 반환하며 자동 등록·운영 교체를 하지 않는다. 교육용 evaluation.py 경로의 이전 진단 지표는 운영 Gold 경로의 공용 approve 5조건을 대체하지 않는다.

## 근거

- [추가 테스트](../../tests/test_fraudops_retraining_xgboost.py)
- [합성 Registry 재현 코드](../../tests/retraining_registry_smoke.py)
- [이미지 내부 40개 테스트 로그](kyeongho-xgboost-evidence/image-unit-tests.txt)
- [이미지 내부 Registry 결과](kyeongho-xgboost-evidence/image-registry-smoke.json)
- [이미지 내부 Registry 로그](kyeongho-xgboost-evidence/image-registry-smoke.txt)

## 백엔드 피처 계약 추가 검증

82d81ff를 로컬 main에 반영했다. 등록 전 joblib 모델과 전처리의 피처 이름·순서를 검사하고, MLflow에서 재로드한 모델도 다시 검사한다. 이름 누락·순서 변경·중복은 거절하며 순서가 있는 목록의 SHA-256을 기록한다. 이 검사는 단순 피처 개수 비교와 다르다.

기존 40개에 정상 계약·순서 변경 거절·누락/중복 거절 검사 3개를 더한 총 43개가 통과했다. 합성 21피처의 두 알고리즘 모두 등록 전후 순서 해시가 6264083bda49c986641865eee2ec76d28fe52fdb56ec1ff5b6d525f59eb9aa08로 일치했다. XGBoost의 MLflow 메타데이터에서도 실제 serialization_format=cloudpickle을 확인했다. 합성 21피처 결과를 실제 데이터 470피처 후보 검증으로 해석하지 않는다.

- [43개 테스트 로그](kyeongho-xgboost-evidence/feature-contract-unit-tests.txt)
- [피처 계약·Registry 결과](kyeongho-xgboost-evidence/feature-contract-registry.json)
- [실행 로그](kyeongho-xgboost-evidence/feature-contract-registry.txt)
- [실제 후보 인수인계 정보표](kyeongho-candidate-handoff.md)

## 남은 연결 작업

1. 정길님의 두 후보 판정 함수·공용 하이퍼파라미터·meta.json 규격을 import한다.
2. 같은 데이터·분할로 두 후보를 실행하고, 선택 구간 순위와 후보별 approve 결과를 통합 반환한다. 현재 미구현이다.
3. 백엔드의 xgboost-cpu==3.4.1 설치와 모델·전처리 피처 이름·순서 검사는 원격 main 82d81ff에서 확인했다. 백엔드 담당자는 테스트 11개·이미지 빌드·합성 후보 및 기존 v1 점수 일치를 보고했다. 경호가 백엔드 시험을 독립 재실행한 것은 아니다. 실제 Airflow 후보의 재로드 후 피처 이름·순서, 원점수·결제 상태·model_version을 백엔드 환경에서 대조해야 한다.
4. 최신 이미지의 실제 DB 실행과 finalize_result 조회·화면 대조를 진행한다.


## 이번 제출 이미지와 인수인계

최신 피처 계약 검사를 포함한 이미지는 fraudops-retraining:xgb-contract-20261215다. 이전 xgb-compat-20261215의 40개 시험과 별개로, 최신 이미지 내부의 43개 시험과 합성 Registry 피처 계약 시험을 다시 실행했다. 호스트 DAG·ML 소스는 마운트하지 않았다.

- [최종 이미지의 43개 테스트](kyeongho-xgboost-evidence/contract-image-unit-tests.txt)
- [최종 이미지 Registry 결과](kyeongho-xgboost-evidence/contract-image-registry.json)
- [최종 이미지 Registry 로그](kyeongho-xgboost-evidence/contract-image-registry.txt)
- [인수인계 정보표](kyeongho-candidate-handoff.md)

대용량 이미지 TAR와 로컬 실행 환경은 Git 제출에서 제외한다. 실제 모델 버전·공유 MLflow·운영 복귀 버전은 정보표의 확인 대기를 실제 실행 후 채운다.

# 신경호 · Airflow 통합 테스트 인계

- **무엇을 확인했는지** — 두 후보 비교에 사용한 스냅샷과 라벨 출처, 운영 요청의 라벨 부족 처리, Airflow 재시도와 수동 재실행을 확인했다.
- **결과가 어땠는지** — 회귀 테스트 45개가 통과했다. 격리된 Airflow에서 조회 실패 후 한 번 재시도했고, 원인 조치 후 수동 재실행은 정상 종료했다. 동일 요청을 다시 보내면 기존 결과를 반환했다.
- **그래서 어떤 결정을 했는지** — 두 후보를 동일 데이터에서 비교하고, 학습 조건을 충족하지 못하면 사유를 반환한다. 첫 LightGBM 후보의 팀 테스트 MLflow 등록은 컨테이너 접속과 기준 모델 대조 후 진행한다.

## 실행 결과

[재학습 최종 자료 모음](kyeongho-final-evidence/README.md)에서 후보 비교 JSON, 복구 로그, MLflow 점수 대조와 교육 자료를 확인할 수 있다.

| 시나리오 | 범위 · 시각 | 결과 |
| --- | --- | --- |
| IEEE-CIS 고정 백테스트 | 12/16, DAG Run ID `manual__2026-12-16T00:14:26.806833+00:00` | 학습 1~145일 484,847건, 선택 146~161일 46,962건, 평가 162~182일 58,731건. `isFraud`와 120일 가상 지연 적용. 기준일 302, 이전 라벨 기준일 221. 신규 확정 128,631건, 사기 5,013건. 승인 조건 5개를 충족한 LightGBM 추천. |
| 실제 MySQL의 거래 4번 | 12/15 장기욱 실행, DAG Run ID `manual__2026-12-15T01:45:41.181372+00:00` | 검증용 기간·라벨 출처 설정. 거래 4번은 `label_pending`, 신규 확정·사기 각각 0건. `skipped_insufficient_labels` 확인. |
| Airflow 조회 장애 주입 | 12/17 12:45 KST, 격리 Docker, DAG Run ID `manual__2026-12-17T03:45:41.906268+00:00` | 동일 조회 오류를 두 차례 발생시켜 최초 시도와 자동 재시도 후 DAG의 최종 실패를 확인했다. 기본 60초 재시도 간격은 이 시험에서 0초로 줄였다. |
| 수동 재실행과 결과 재사용 | 12/17 12:45 KST, 재실행 `manual__2026-12-17T03:45:47.794201+00:00`, 중복 `manual__2026-12-17T03:45:54.908121+00:00` | 같은 요청과 별도 DAG Run ID로 재실행했다. 모의 거래 4번을 미확정으로 제외하고 `train_candidate` 생략, `finalize_result` 성공을 확인했다. 이후 동일 요청은 추가 DB 조회 없이 상태와 조회 해시를 재사용했다. |

백테스트 스냅샷의 `snapshot_audit.json` SHA-256은 `9cf1084d1f77e63b872260fca820bed61e86be807ee9ed4f744c5bfa7b166642`다. 평가 구간은 이전 후보 비교에도 사용했다. 실제 MySQL 결과는 백엔드 제공 실행 기록이며, 12/17 장애 시험에는 DB 오류와 응답을 주입했다.

## 통합 환경에서 재현

저장소 루트에서 `docker build -f airflow/Dockerfile.retraining -t fraudops-retraining:team-main airflow`로 빌드한다. DAG와 공용 `ml/` 코드를 같은 커밋으로 배치하고, Airflow 워커가 공유하는 출력 볼륨을 연결한다. [요청 JSON·환경 변수·재실행 절차](../../airflow/README-service-retraining.md)

```bash
PYTHONPATH=airflow/dags:ml python -m unittest discover -s tests -p 'test_fraudops_retraining*.py' -v
```

운영 요청은 `fraud_labels`의 `is_fraud`, `label_source`, `labeled_at`을 사용한다. 팀 환경에서는 허용 라벨 출처와 UTC 분할 경계를 설정한 뒤 요청한다. 거래 4번으로 생략 결과를 확인할 때는 DAG Run 상태와 `finalize_result` XCom을 함께 확인한다.

## 팀 환경 연동 대기

- Windows에서 팀 테스트 MLflow의 `fraud-model/1`을 조회했고, 서빙 파일 5개가 전달받은 ZIP과 일치했다. Airflow Docker에서는 조회 단계에서 `ConnectTimeout`이 발생했다.
- 전달받은 v1 점수 CSV와 팀 테스트 Registry에 등록한 v1의 모델 가중치 출처를 대조한다.
- 로컬 격리 Registry의 LightGBM 등록·재로드는 피처 470개 이름·순서와 샘플 5건 점수 확인을 통과했다. 최대 절대 차이는 `1.11e-16`, 허용 오차는 `1e-6`이었다. 팀 등록 후 숫자 버전과 URI, DAG·MLflow Run ID, `serving/` 경로, 샘플 결과, 후보 비교 JSON을 전달한다.

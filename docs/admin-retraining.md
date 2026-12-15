# 관리자 재학습 요청 연결 초안

작성 신경호(kyeongho) · 2026-12-14

백엔드가 확정한 서비스 ID·DB 필드를 사용하는 최신 연결 규격은 [서비스 거래 재학습 인수인계](../airflow/README-service-retraining.md)에 있다. 아래 admin_request는 기존 파일 스냅샷 모의 경로이며, 실제 관리자 웹 연동에는 service_request를 사용한다.

## 현재 구현 범위

기존 fraudops_retraining DAG에 선택적 admin_request 입력을 추가했다. 이 입력이 없는 기존 실행 경로는 유지한다. 관리자 요청에서는 준비된 학습 스냅샷에 있는 선택 거래의 확정 여부와 평가 구간 포함 여부를 확인하고, 학습 가능한 거래가 있으면 기존 전체 학습 스냅샷을 그대로 공용 학습·비교 코드에 전달한다. 선택 거래는 원래 학습 집합에 한 번만 포함되며 기존 신규 라벨 건수를 그대로 사용한다.

서비스 거래를 DB에서 새로 조회해 전처리·병합하는 단계는 연결 전이다. 학습 스냅샷에 없는 거래는 not_in_prepared_training_snapshot으로 제외한다. 최종 서비스 ID 규격과 실제 시각 변환은 백엔드와 합의 후 어댑터에 연결한다.

## 임시 입력 규격

기존 DAG conf에 다음을 추가한다. id_namespace는 현재 어댑터가 실제로 처리하는 ID 범위를 명시하기 위해 필수다. 백엔드 규격 확정 전의 로컬 검증용 계약이다.

```json
{
  "as_of_day": 122,
  "candidate_model": "lightgbm",
  "admin_request": {
    "request_id": "review-request-001",
    "id_namespace": "snapshot_transaction_id",
    "transaction_ids": ["거래ID1", "거래ID2"]
  }
}
```

- request_id는 공백이 아닌 128자 이내 문자열이다. 경로에는 해시만 사용한다.
- transaction_ids는 비어 있지 않은 문자열·정수 목록이다. 중복 ID는 한 번만 계산한다. 문자열의 앞자리 0은 보존한다.
- 서비스 MySQL ID가 snapshot TransactionID와 같다고 가정하지 않는다. service_transaction_id를 그대로 넘기면 명시적으로 거절한다.
- as_of_day는 기존 스냅샷의 상대 일차다. 실제 UTC 기준 시각을 상대 일차로 변환하는 규칙은 합의 전이다.
- 서버에서 설정한 FRAUDOPS_RETRAIN_SNAPSHOT을 읽는다. 요청으로 임의 파일 경로나 라벨 값을 지정할 수 없다.

## 선택 거래 판정

| 판정 | 의미 |
| --- | --- |
| included_ids | 학습 스냅샷에 있고 기준일까지 정답이 확정된 선택 거래 |
| held_out_transaction | 선택·평가 구간 거래이므로 학습 요청에서 제외 |
| not_in_prepared_training_snapshot | 준비된 학습 데이터에서 찾지 못함. DB 어댑터가 필요할 수 있음 |
| label_pending | 정답 미확정 |
| label_after_cutoff | 정답 확보일이 기준일 이후 |

잘못된 확정 정답이나 중복 학습 ID처럼 스냅샷 자체가 유효하지 않으면 실행을 실패시킨다. 선택 거래가 전부 제외되면 학습을 시작하지 않는다. 일부만 유효하면 유효 거래가 들어 있는 기존 전체 스냅샷으로 기존 건수 기준을 확인한다. 이 부분은 부분 포함 정책의 구현 초안이며 팀 합의 후 조정할 수 있다.

## 실행·중복 처리

기존 신규 확정 10,000건·신규 사기 300건과 공용 approve()를 사용한다. 관리자 선택이 조건을 우회하거나 기존 is_new 값을 증가시키지 않는다. 현재 후보의 성능 미달은 학습 작업 완료와 구분하여 comparison.approved=false로 기록한다.

동일 request_id·정규화한 ID 목록·기준일·모델 설정·스냅샷 해시의 재요청은 완료된 실행을 재사용한다. 같은 request_id로 입력을 바꾸면 오류다. 같은 요청의 동시 실행은 파일 잠금으로 막고 Airflow 재시도 대상으로 둔다. 실패 상태는 기록하며 같은 요청의 재시도를 허용한다. 후보 저장은 기존 원자적 결과 저장을 사용한다.

이 중복 방지는 동일 영속 출력 경로를 공유하는 프로세스에 적용된다. 여러 워커가 별도 로컬 디스크를 쓰는 팀 환경에는 공유 출력 볼륨 또는 별도 공용 요청 저장소가 필요하다.

## 상태와 결과 조회 위치

출력은 FRAUDOPS_RETRAIN_OUTPUT/admin-requests/<request_id 해시>/에 저장한다.

| 파일 | 내용 |
| --- | --- |
| request.json | 정규화 요청·입력 해시·기준일·후보 설정 |
| status.json | 요청 ID·연결된 DAG Run ID·처리 상태·선택 거래 포함/제외·결과 경로 |
| candidate/result.json | 기존 학습 상태·건수·평가 결과·승인 사유. 학습 조건 확인까지 진행한 요청에 생성 |

status.json은 원자적으로 갱신한다. state는 running, completed, skipped, failed다. completed는 학습·비교 처리가 끝났다는 뜻이며 승인·배포 성공을 뜻하지 않는다. 실패 기록의 error_type과 Airflow 태스크 로그를 함께 확인한다. 입력 검증 자체가 실패한 경우에는 Airflow 실패 상태·로그에서 확인한다.

학습 생략 사유는 no_eligible_selected_transactions 또는 skipped_insufficient_labels다. 후보 비교 상태는 기존 not_evaluated, rejected_metrics, serving_review_required를 그대로 사용한다. 데이터의 피처 전체나 비밀번호를 상태 파일에 저장하지 않는다. 선택 거래 ID가 포함되므로 상태 조회는 백엔드의 관리자 권한을 적용해야 한다.

백엔드는 Airflow DAG Run 상태와 finalize_result 태스크 return_value XCom의 request_id·status_path·result_path를 연결한다. 2026-12-15의 태스크 분리 이후 학습 생략 시 train_candidate는 skipped이므로 finalize_result를 공통 조회 지점으로 사용한다. 상태 파일의 HTTP 제공과 공유 결과 경로는 백엔드와 연결하며 대기·큐잉 상태는 Airflow에서 확인한다.

## 테스트 방법

현재 DAG 디렉터리와 ml/을 마운트하고 filelock 의존성이 있는 재학습 환경에서 실행한다. requirements-retraining.txt에 명시적으로 추가했다. 기존 이미지에 코드를 마운트해 검증했으며 이번 변경으로 새 이미지를 빌드하지는 않았다.

```text
python -m unittest discover -s tests -p "test_fraudops_retraining*.py" -v
```

실제 로컬 DAG 모의 실행의 입력·명령·결과는 [검증 기록](evaluation/kyeongho-admin-retraining.md)에 연결했다.

## 백엔드와 먼저 합의할 항목

1. 서비스 거래 ID와 스냅샷 ID 매핑, 실제 UTC 시각과 상대 일차 변환.
2. 확정 라벨 조회 API 또는 읽기 전용 DB와 입력 피처·정답 출처의 규격.
3. 부분 포함과 전부 제외 요청을 화면에서 표시하는 방식, 조건 부족 시 생략·대기 정책.
4. 공유 출력 경로 및 관리자 상태·결과 조회 API.
5. 백엔드 요청 ID 생성 규칙과 Airflow 트리거·인증 방식.

위 정보 수신 후 DB에서 선택 거래를 가져와 학습 구간으로만 병합하고 전처리를 다시 적합하는 실제 스냅샷 생성 경로를 연결한다. 평가 거래를 학습으로 옮길 때는 독립 평가 구간을 함께 재설정해야 한다.

# 결제 임계값 정책 검증 기록

캠퍼스 저장소 `main`의 `f996f0b`를 기준으로 백엔드 API와 MySQL `015` 마이그레이션을 검증했습니다. 테스트는 임시 SQLite 및 별도 MySQL 8.4.13 컨테이너에서 실행했습니다. [API 계약 및 배포 순서](score-policy.md)

## 백엔드 회귀 테스트

```text
30 passed, 3 warnings in 7.19s
```

[백엔드 정책 테스트](../../tests/test_admin_score_policy.py)를 포함해 관리자 세션, 이메일 OTP, 패스키, 재학습·드리프트 조회 API, 모델 전환, 거래 검토 신호 및 SMTP의 기존 테스트를 실행했습니다.

| 항목 | 확인한 결과 |
| --- | --- |
| 초기 경계값 | 50·51·70·71·80·81점에서 기존의 진행, 신호 기록, 추가 인증, 즉시 차단 결과와 일치 |
| 정책 변경 | `v1-51-71-81`에서 `v2-51-66-81` 저장 후, 같은 DB를 사용하는 두 번째 API 인스턴스에서도 다음 66점 거래에 추가 인증 적용 |
| 기존 거래 보호 | 동일 결제 키의 최초 판정과 정책 버전 유지. 이전 정책에서 시작한 인증을 완료해도 같은 거래 ID가 `PROCEED`로 바뀌고 `v1-51-71-81` 유지 |
| 복구 | 이전 점수를 다시 저장해 `v3-51-71-81` 생성. 다음 66점 거래가 정상 진행하며 세 정책 이력 보존 |
| 접근 및 검증 | 비로그인 `401`, 미허용 출처 `403`, 동시 변경과 키 재사용 충돌 `409`, 범위·순서·빈 사유·동일 값 `422` |
| 정책 미확보 | 활성 행이 없으면 신규 결제와 준비 상태 조회에 `503`. 기존 거래 재요청에는 기존 판정 반환 |

## MySQL 8.4.13 실측

```text
PASS 015 applied twice, one seeded policy
PASS concurrent writes: HTTP 200 / 409 with SELECT and INSERT role
PASS restore appends a new version, idempotent replay and migration rerun preserve history
```

빈 `fraudops` 데이터베이스에 [015 마이그레이션](../../database/015_score_policies.sql)을 두 번 실행해 초기 정책 행이 한 건인지 확인했습니다. `score_policies`에 `SELECT`, `INSERT`만 가진 테스트 역할로 같은 이전 버전에서 두 변경을 동시에 요청해 한 건만 저장되는 것을 확인했습니다. 이전 점수를 새 버전으로 복구하고 마이그레이션을 다시 실행한 뒤에도 세 건의 이력이 유지됐습니다. 테스트 컨테이너는 종료했습니다.

공용 테스트 DB 적용, 관리자 화면의 저장 버튼, Airflow의 정책 조회는 후속 통합 시연에서 확인할 항목입니다.

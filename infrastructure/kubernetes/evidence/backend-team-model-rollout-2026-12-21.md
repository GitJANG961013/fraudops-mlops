# 팀 Registry LightGBM v2 승격 및 v1 복구 검증

2026-12-21 16:59~17:01 KST에 팀 테스트 환경 `docker-desktop/fraudops-local`에서 실제 후보 LightGBM v2를 승격하고 v1으로 복구했습니다. 관리자 세션으로 `POST /admin/models/transitions`를 호출했고, 각 전환의 `applied` 상태를 관리자 이력 API에서 확인했습니다. [API 응답 요약 JSON](backend-team-model-rollout-2026-12-21.json)

## 후보와 실행 연결

- 후보 평가 Airflow Run `manual__2026-12-16T00:14:26.806833+00:00`. 동일 평가 거래 58,731건에서 LightGBM이 승인 조건 5개를 충족했습니다. [후보 평가표](../../../docs/evaluation/kyeongho-final-evidence/two-candidate/verification.md#전체-스냅샷-실행-결과)
- 팀 MLflow Registry의 `fraud-model@challenger` v2, 등록 MLflow Run `94f7a6f28d1e4a2cb0f60647da94afb3`. [후보 등록과 샘플 검증](backend-challenger-registration.md)

## 시연 결과

| 단계 | 관리자 요청 ID | Registry `champion` | 파드별 `/health/model` | 결제 판정 API |
| --- | --- | --- | --- | --- |
| 승격 전 | — | v1 | 두 파드 v1, 각 샘플 5건 일치 | 거래 #124, v1, 0.0366121점, `PROCEED`, 248.55ms |
| v2 승격 완료 | `957b878d2f484b5b84a8601247d3d619` | v2 | 두 파드 v2, 각 샘플 5건, 최대 점수 차이 `1.11×10⁻¹⁶` | 거래 #125, v2, 0.0081885점, `PROCEED`, 137.06ms |
| v1 복구 완료 | `27a4299011534a2cb970222aea006ff3` | v1 | 두 파드 v1, 각 샘플 5건 일치 | 거래 #126, v1, 0.0366121점, `PROCEED`, 230.27ms |

대표 결제는 같은 입력과 서로 다른 요청 키로 전송했습니다. 표의 시간은 결제 API 개별 요청을 시연 호스트에서 측정한 값입니다. 배포 초기에 v1만 내려받는 구버전 초기화 스크립트 때문에 첫 v2 파드가 준비되지 않았습니다. 클러스터의 초기화 설정을 저장소 버전으로 갱신한 뒤 같은 승격 요청이 완료됐고, v1 복구까지 확인했습니다.

관리자 API로 전환을 요청한 뒤 모델 관리 화면에서도 v2 승격과 v1 복구의 완료 상태를 확인했습니다. 화면 캡처의 완료 시각은 위 API 이력과 일치합니다. [관리자 화면 증빙](../../../frontend/docs/evaluation/feedback-round-1/README.md#확인-완료)

같은 인계 스냅샷으로 18:02 KST에 시작한 팀 재학습 비교 Run은 관리자 요청 목록과 상세 API에서 확인했습니다. 두 후보의 지표와 DB 점수 정책을 Airflow 결과와 대조했으며, 비교 Run의 화면 캡처를 대조할 수 있도록 응답을 저장했습니다. [팀 재학습 후보 비교 증빙](backend-team-airflow-feedback-2026-12-21.md#4번--재학습-후보-비교)

재발 방지를 위해 로컬 배포 스크립트가 초기화 설정을 먼저 반영하도록 순서를 바꿨습니다. 명령 호출을 대체한 점검에서 ConfigMap과 연결 Secret이 워크로드보다 먼저 적용되는 것을 확인했고, 모델 전환·관리자 세션·임계값·이메일 인증 회귀 테스트 28개가 통과했습니다.

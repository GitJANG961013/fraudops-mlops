# 1차 피드백 · 프론트 화면 확인 기록

확인일: 2026-12-21 (한국시간). 팀 시연 환경의 관리자 화면에서 확인했다. 이메일 인증 시험은 별도로 [기존 검증 기록](../README.md#19-2026-12-21-이메일-인증-재확인)에 정리했다.

## 확인 완료

| 항목 | 화면에서 확인한 결과 | 캡처 |
| --- | --- | --- |
| 고위험 거래와 알림 | 거래 #28: 97점, 고위험 즉시 차단, 모델 버전 1. 거래 상세의 연결된 알림에 #30 표시. | [거래 #28과 알림 #30](captures/transaction-28-alert-30.png) |
| 현재 운영 모델 | 모델 관리 화면에서 Registry champion v1과 응답 인스턴스의 실제 서빙 v1을 확인했다. 한 응답 인스턴스 기준이며 두 파드 전체를 확인한 것은 아니다. | 화면 확인, 캡처 정리 대기 |
| 모델 승격·복구 이력 | 전환 이력 API 연결 화면에서 v1 → v2 승격과 v2 → v1 복구가 모두 적용 완료로 표시됐다. 승격 완료 17:00:40, 복구 완료 17:01:18 (한국시간). | [승격·복구 이력](captures/model-v2-promotion-v1-rollback.png) · [백엔드 두 파드·결제 응답 검증](../../../../infrastructure/kubernetes/evidence/backend-team-model-rollout-2026-12-21.md) |
| 드리프트 감시 결과 | 감시 Run `manual__runtime-9255239-20261221T092629Z`의 API 응답(200 OK)과 드리프트 화면 값이 같다. 거래 금액 PSI 0.871158(화면 0.8712), 위험 점수 PSI 3.366078(화면 3.3661). 표본이 적어(기준 16건, 비교 107건) 분포는 `판정 보류`, 확정 라벨이 없어 재현율은 `라벨 대기`다. 대시보드의 감시 칸에도 같은 Run ID가 표시된다. | [화면과 200 OK](captures/drift-screen-api-200.png) · [화면과 응답 값](captures/drift-screen-api-response.png) · [대시보드](captures/dashboard-drift-run-id.png) |
| 7일 드리프트 감시 결과 | 백선영이 Run `manual__runtime-8150732-20261221T094916Z`의 비교 기간 7일과 거래 금액 `0.8712`, 위험 점수 `3.3661`, 결제 단계(`decision_band`) `0.5590`이 화면에 표시된다고 공유했다. 세 값은 같은 Run의 API 응답을 소수점 네 자리로 반올림한 값과 같으며, 표본 부족으로 `판정 보류`가 표시됐다. | [7일 비교 화면](captures/drift-7day-8150732.png) · [7일 Run API 응답과 Airflow 결과](../../../../infrastructure/kubernetes/evidence/backend-team-drift-seven-day-2026-12-21.json) |
| 재학습 후보 비교 | 재학습 Run `fraudops-review-861eb9ad5b9d8466868a08e4bc121f95`의 화면 값이 [저장된 API 응답](../../../../infrastructure/kubernetes/evidence/backend-team-retraining-2026-12-21.json)과 같다. 평가 58,731건, 확정 사기 2,209건, 후보별 AP·미탐·정상 차단·추가 인증, 81점 기준 혼동행렬, 승인 조건 5개, 추천 후보 LightGBM을 대조했다. | [후보 비교표](captures/retraining-comparison.png) · [혼동행렬과 선정 근거](captures/retraining-selection.png) |

## 범위와 남은 확인

- **재학습:** 위 Run은 비교만 했고 모델을 등록하지 않았다. 승격한 v2의 근거인 12-16 Run과의 연결은 [후보 비교 대조 문서](../../../../docs/evaluation/feedback-round-1/retraining-comparison/README.md)에 있다.
- **현재 운영 모델:** 화면은 확인했고 캡처는 정리 대기다.

메일 주소·인증번호·비밀번호는 증빙에 포함하지 않는다.

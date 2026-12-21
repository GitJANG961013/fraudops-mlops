# 강사 피드백 4번 · 후보 평가 Run과 등록 버전 연결 (신경호, 2026-12-21)

**결론**: 12-21 팀 Airflow에서 다시 실행한 재학습 Run이 v2 인계의 근거였던 12-16 Run의 후보 비교를 그대로 다시 만들었습니다. 대조한 25개 항목이 모두 같고, 23개는 완전히 같습니다. 남은 2개는 LightGBM의 AP 값이며 차이가 0.000003 이하라 순위와 승인 판단에 영향이 없습니다. 관리자 API의 비교 결과는 Airflow 최종 결과(XCom)와 같습니다(장기욱 확인).

## 1. 연결 고리

| 순서 | 무엇 | 식별자 | 근거 |
| --- | --- | --- | --- |
| 1 | 12-16 로컬 재학습 Run (후보 비교) | `manual__2026-12-16T00:14:26.806833+00:00` | [비교 결과](../../kyeongho-final-evidence/two-candidate/result.json) · [검증 기록](../../kyeongho-final-evidence/two-candidate/verification.md) |
| 2 | LightGBM 후보 인계 (ZIP과 체크섬) | `challenger-lightgbm.zip` SHA-256 | [인계 문서](../../kyeongho-challenger-monitoring/README.md) · [체크섬](../../kyeongho-challenger-monitoring/SHA256SUMS.txt) |
| 3 | 12-18 팀 Airflow 등록 | MLflow Run `94f7a6f28d1e4a2cb0f60647da94afb3` → `fraud-model` 버전 `2` (`@challenger`) | [등록 기록 (장기욱)](../../../../infrastructure/kubernetes/evidence/backend-challenger-registration.md) |
| 4 | 12-21 팀 Airflow 재실행 (비교만, 등록 없음) | `fraudops-review-861eb9ad5b9d8466868a08e4bc121f95` | [팀 검증 (장기욱)](../../../../infrastructure/kubernetes/evidence/backend-team-airflow-feedback-2026-12-21.md) · [API 응답과 XCom](../../../../infrastructure/kubernetes/evidence/backend-team-retraining-2026-12-21.json) |
| 5 | 1번과 4번 대조 | 이 문서 | [대조 스크립트](compare_with_handoff.py) → [결과 JSON](handoff-vs-team-run.json) |

4번 Run은 12월 18일 인계 스냅샷(체크섬 10개 일치), 가상 기준일 302, `candidate_model=both`로 실행했고 18:02:22~18:17:27 KST에 성공했습니다. 실행 후 MLflow 별칭은 `champion` v1, `challenger` v2, 서빙 버전은 v1이었습니다.

## 2. 대조 결과

평가 거래 58,731건(확정 사기 2,209건) 기준입니다.

| 항목 | 12-16 Run | 12-21 팀 Run | 판정 |
| --- | --- | --- | --- |
| 결정·추천 후보·순위 | `propose`, LightGBM, LightGBM→XGBoost | 같음 | 완전히 같음 |
| 기준 모델 | v1, 평가 AP 0.528750 | 같음 | 완전히 같음 |
| 기준 모델 71점 미만 미탐 / 81점 이상 정상 차단 / 71~80점 추가 인증 | 1,334 / 170 / 147 | 같음 | 완전히 같음 |
| LightGBM 미탐 / 정상 차단 / 추가 인증 | 1,278 / 96 / 109 | 같음 | 완전히 같음 |
| XGBoost 미탐 / 정상 차단 / 추가 인증 | 1,354 / 81 / 105 | 같음 | 완전히 같음 |
| 승인 조건 5개 통과 여부 | LightGBM 모두 통과, XGBoost 미달 | 같음 | 완전히 같음 |
| XGBoost 선택 AP / 평가 AP | 0.689491 / 0.613510 | 같음 | 완전히 같음 |
| LightGBM 선택 AP | 0.6903452 | 0.6903424 | 차이 2.83e-6 |
| LightGBM 평가 AP | 0.61331815 | 0.61331814 | 차이 1.34e-8 |

**LightGBM AP 차이**: 같은 데이터와 설정으로 다른 실행 환경에서 다시 학습해 생긴 부동소수점 차이로 보입니다(원인은 확인하지 않은 추정). XGBoost는 완전히 같습니다. 판단에 쓰는 정수 결과(미탐·차단·인증 건수, 승인 조건)는 모두 같습니다. 실수 항목은 차이가 1e-5 미만이면 같은 것으로 봤습니다. 이 값은 두 후보의 선택 AP 차이 0.000852보다 약 85배, 승인 조건의 최소 AP 향상 0.005보다 500배 작습니다. 실제 최대 차이 2.83e-6은 후보 간 차이의 약 300분의 1입니다.

## 3. 점수 기준

12-16 Run은 고정 기준 51·71·81(`backend-draft-2026-12-11`)을 썼습니다. 12-21 Run은 DB 정책을 읽어 `v1-51-71-81`, 출처 `database`(정책 id 1)를 결과에 남겼습니다. 점수 기준이 같아 건수도 같습니다. 서정길님이 요청한 "배포 후 재학습 결과에 `v1-51-71-81`과 `source: database`가 남는지"는 이 Run으로 확인했습니다.

## 4. 남은 확인과 한계

- **관리자 화면 대조**: 같은 Run ID, 평가 건수, 후보별 지표, 추천 후보가 관리자 화면에 API와 같게 보이는지 캡처로 대조합니다(백선영).
- **MLflow 태그**: 버전 2의 MLflow 태그에는 Airflow Run ID가 없습니다. 그래서 1번 Run과 버전 2의 연결은 인계 ZIP 체크섬과 12-18 등록 기록으로 확인합니다.

## 5. 다시 실행하기

저장소 루트에서 실행합니다. 저장소 안의 두 JSON만 읽습니다. 모두 같으면 종료 코드 0입니다.

```bash
python docs/evaluation/feedback-round-1/retraining-comparison/compare_with_handoff.py docs/evaluation/feedback-round-1/retraining-comparison/handoff-vs-team-run.json
```

2026-12-21 KST 실행 결과: `same 25/25 (exact 23), largest float diff 2.83e-06, selection AP margin 0.000852, api_equals_xcom True`

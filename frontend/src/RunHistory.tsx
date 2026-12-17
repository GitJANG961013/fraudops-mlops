/** 재학습 실행 이력 (R02·BE-07 시안) / Retraining run history
 * 예시 데이터. 실행 상태 조회 API가 생기면 request_id, dag_run_id, trigger, status, stage,
 * new_labeled_count, new_fraud_count, error_message, recommended_candidate, rerun_of 값으로 바꿈. */
import type { ReactNode } from 'react';

type Status = '대기' | '진행' | '완료' | '생략' | '실패';
type Run = { req: string; run: string; trigger: string; at: string; by: string; reason: string; status: Status; result: ReactNode };

const MIN_LABELED = 10000, MIN_FRAUD = 300;

function Short({ n, goal, label }: { n: number; goal: number; label: string }) {
  return <span className="o-run-short">{label}<i><b style={{ width: `${Math.min(n / goal, 1) * 100}%` }} /></i>{n.toLocaleString()} / {goal.toLocaleString()} <em>−{(goal - n).toLocaleString()}</em></span>;
}

const RUNS: Run[] = [
  { req: 'REQ-0006', run: '—', trigger: '관리자 요청', at: '12-18 10:52', by: 'fraudops', reason: '추가 확정 거래 18건', status: '대기', result: '앞선 실행(REQ-0005) 끝나면 시작' },
  { req: 'REQ-0005', run: 'manual__2026-12-18T10:40', trigger: '관리자 요청', at: '12-18 10:40', by: 'fraudops', reason: 'REQ-0004 재실행 · MLflow 복구 확인', status: '진행', result: <>학습 중 · 3/5 단계 (데이터 → 검증 → <b>학습</b> → 평가 → 등록)</> },
  { req: 'REQ-0004', run: 'manual__2026-12-18T09:12', trigger: '관리자 요청', at: '12-18 09:12', by: 'fraudops', reason: '새 브라우저 값 거래 42건 확정', status: '실패', result: <>평가 단계 · MLflow 연결 시간 초과 → <b>재실행 REQ-0005</b></> },
  { req: '—', run: 'scheduled__2026-12-18T02:00', trigger: '일간 자동 (드리프트+라벨)', at: '12-18 02:00', by: '시스템', reason: 'PSI 0.27 (기준 0.2 초과)', status: '생략', result: <><Short label="신규 확정" n={6420} goal={MIN_LABELED} /><br /><Short label="사기" n={212} goal={MIN_FRAUD} /></> },
  { req: 'REQ-0003', run: 'manual__2026-12-17T16:30', trigger: '관리자 요청', at: '12-17 16:30', by: 'fraudops', reason: '오탐 늘어난 카드 그룹 확인', status: '완료', result: <>추천 <b>LightGBM 튜닝</b> · 교체 조건 5/5 통과 → 승격 대기</> },
  { req: '—', run: 'scheduled__2026-12-01T03:00', trigger: '월간 자동 (라벨)', at: '12-01 03:00', by: '시스템', reason: '월간 정기', status: '완료', result: '추천 없음 · 교체 조건 3/5 → 현재 모델 유지' },
];

const TONE: Record<Status, string> = { 대기: 'wait', 진행: 'run', 완료: 'ok', 생략: 'skip', 실패: 'fail' };

export function RunHistory({ tags }: { tags: ReactNode }) {
  return <section className="o-card o-runs">
    <div className="o-hd"><h2>재학습 실행 이력 · 요청 ID ↔ Run ID</h2><span>{tags}</span></div>
    <p className="o-muted">상태: 대기 · 진행 · 완료 · 생략 · 실패 | 생략 기준: 신규 확정 {MIN_LABELED.toLocaleString()}건, 사기 {MIN_FRAUD}건 | 자동 실행: 일간(드리프트+라벨) · 월간(라벨)</p>
    <div className="o-table"><table><thead><tr><th>요청 ID · Run ID</th><th>실행 구분 · 시각</th><th>요청 사유</th><th>상태</th><th>결과 · 생략/실패 사유</th></tr></thead>
      <tbody>{RUNS.map(r => <tr key={r.run + r.req}>
        <td><b>{r.req}</b><br /><code>{r.run}</code></td>
        <td>{r.trigger}<br /><span className="o-muted">{r.at} · {r.by}</span></td>
        <td>{r.reason}</td>
        <td><span className={`o-run-st ${TONE[r.status]}`}>{r.status}</span></td>
        <td>{r.result}</td>
      </tr>)}</tbody></table></div>
    <div className="o-actions"><span className="o-muted" style={{ marginRight: 'auto' }}>실패한 실행은 사유를 적고 재실행 → 새 요청 ID로 이어서 표시 (원래 실행 → 재실행 사유 → 새 실행 결과)</span><button className="secondary" disabled title="재실행 API가 생기면 켜짐">REQ-0004 재실행 (API 연결 전)</button></div>
    <p className="o-muted o-src">출처 · 예시 데이터. 실행 상태 조회 API가 생기면 실제 값으로 바뀝니다.</p>
  </section>;
}

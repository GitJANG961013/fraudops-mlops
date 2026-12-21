/**
 * 통합본 화면 묶음 / Combined console views
 * - 대시보드 위 할 일 배너·ML 단계 상태 줄, 재학습 검토, 모델 관리, 드리프트, 시스템 상태·뉴스줄
 * - 딱지: 연결됨(서버 응답) · 예시(문서 숫자, 출처 표시) · 미연동
 * - 예시 숫자 출처: docs/evaluation/seo-data-model.md (서정길), docs/evaluation/kyeongho-comparison-review.md (신경호)
 *   백엔드 검토 전이므로 화면에서 "예시"로만 보여 줌. Document numbers are shown as examples only.
 */
/// <reference types="vite/client" />
import { stages, metricFor, type Metric, type Stage } from './pipeline';
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ModelEvidence } from './ModelEvidence';
import { ModelCharts } from './ModelCharts';
import { ConfusionCard } from './ModelErrors';
import { evaluation, days, driftBacktest, type Evidence } from './backtestResults';
import { LiveComparison, type CurrentModel, type RetrainingRun } from './LiveModelMetrics';
import { ArrowRight, RefreshCw } from 'lucide-react';
import type { Alert, Page, Transaction } from './api';

type Api = <T>(path: string, init?: RequestInit) => Promise<T>;
export type TagKind = 'live' | 'example' | 'backend' | 'backtest' | 'sim' | 'assume';
const TAG_TEXT: Record<TagKind, string> = { live: '연결됨', example: '예시', backend: '미연동', backtest: '백테스트', sim: '시뮬레이션', assume: '비용 가정' };

/** 데이터 출처 딱지 / Data source tag */
export function Tag({ kind, title }: { kind: TagKind; title?: string }) {
  return <span className={'o-tag ' + kind} title={title}>{TAG_TEXT[kind]}</span>;
}

/** 출처 줄 / Source line under an example panel */
function Source({ children }: { children: ReactNode }) { return <p className="o-source">출처 · {children}</p>; }

/** 대시보드 맨 위 할 일 배너 / To-do banner */
export function TodoBanner({ demo, api, alerts }: { demo: boolean; api: Api; alerts: Alert[] }) {
  const [review, setReview] = useState<number | null>(null);
  useEffect(() => {
    if (demo) { setReview(null); return; }
    let on = true;
    api<Page<Transaction>>('/admin/transactions?limit=25&review_only=true').then(r => { if (on) setReview(r.items.filter(t => t.label_status !== 'confirmed').length); }).catch(() => { if (on) setReview(null); });
    return () => { on = false; };
  }, [demo, api]);
  const unread = alerts.filter(a => !a.read_at).length;
  const items = [
    { n: unread, text: '확인 안 한 고위험 알림', to: '/admin/alerts', tone: 'red' },
    { n: review, text: '새 패턴 검토 대상 (미확정)', to: '/admin/review', tone: 'purple' },
  ];
  return <div className="o-todo"><b>오늘 할 일</b>{items.map(i => <Link key={i.to} to={i.to} className={'o-todo-item ' + i.tone}><strong>{i.n === null ? '—' : i.n}</strong>{i.text}<ArrowRight size={14} /></Link>)}<Tag kind="live" title="관리자 API 응답 기준" /></div>;
}

/** ML 단계 상태 줄: 데이터 → 모델 → 기록 → 서빙 → 감시 → 재학습 → 배포 / ML pipeline status strip */
const defaultFeed = '/pipeline.json';
const feed = import.meta.env.VITE_PIPELINE_URL?.trim() || defaultFeed;
const seconds = Number(import.meta.env.VITE_PIPELINE_REFRESH_SECONDS);
const interval = Number.isInteger(seconds) && seconds >= 5 && seconds <= 3600 ? seconds : 30;

export function PipelineStrip({status,demo}:{status:SystemStatus;demo:boolean}) {
  const url = demo ? defaultFeed : feed;
  const [result,setResult] = useState<{url:string;data:unknown;at:number;failed:boolean}>();
  const [refresh,reload] = useState(0);
  useEffect(()=>{
    const controller = new AbortController();
    let timer:ReturnType<typeof setTimeout>;
    async function update(){
      try {
        const endpoint=new URL(url,location.origin);
        if(endpoint.origin!==location.origin) throw Error('Invalid feed origin');
        const response=await fetch(endpoint,{cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(8000)])});
        if(!response.ok) throw Error('Unavailable');
        const data:unknown=await response.json();
        if(!data || typeof data!=='object' || Array.isArray(data)) throw Error('Invalid feed');
        if(!controller.signal.aborted) setResult({url,data,at:Date.now(),failed:false});
      } catch {
        if(!controller.signal.aborted) setResult({url,data:null,at:Date.now(),failed:true});
      } finally {
        if(!controller.signal.aborted) timer=setTimeout(update,interval*1000);
      }
    }
    void update();
    return ()=>{controller.abort();clearTimeout(timer)};
  },[url,refresh]);
  const current=result?.url===url?result:undefined;
  const server=status.checks.find(check=>check.key==='server');
  const connected=server?.state==='ok'||server?.state==='warn';
  const serving:Metric={
    tool:'FastAPI',state:server?.state??'idle',source:demo?'샘플 모드에서 조회하지 않음':server?.api??'확인 전',
    kind:demo?'example':connected?'live':'unknown',
    value:demo?'샘플 모드':server?.value??'확인 중',
    note:demo?'서버 조회 안 함':server?.ms!=null?server.ms+'ms · '+fmtAgo(status.checkedAt):fmtAgo(status.checkedAt)
  };
  const cards=(Object.keys(stages) as Stage[]).map(id=>{
    const item:Metric=id==='serving'?serving:current?.data?metricFor(id,current.data,!demo && url!==defaultFeed):
      {kind:'unknown',state:'idle',tool:'—',value:current?'조회 실패':'확인 중',note:'',source:'조회 전 또는 응답 없음'};
    return {...item,id,name:stages[id]};
  });
  return <section className="o-card o-pipe">
    <div className="o-hd"><h2>모델 운영 단계</h2><small>
      {current?.failed?'자료 조회 실패 · 자동 재시도':current?'자료 조회 '+new Date(current.at).toLocaleTimeString('ko-KR'):'자료 조회 중'} · {interval}초 간격
      <button className="pipe-refresh" onClick={()=>reload(r=>r+1)}>자료 갱신</button>
    </small></div>
    <ol>{cards.map(s=><li key={s.id} className={s.state}>
      <div className="o-pipe-top"><span className="o-dot"/><b>{s.name}</b>
        {s.kind==='pending'||s.kind==='unknown'?<span className="o-tag backend">{s.kind==='pending'?'미연동':'미확인'}</span>:<Tag kind={s.kind} title={s.source}/>}
      </div><small>{s.tool}</small><strong>{s.value}</strong><em>{s.note}</em>
    </li>)}</ol>
    <details className="o-source"><summary>단계별 출처와 근거</summary>
      {cards.map(s=><div key={s.id}><b>{s.name}</b>　{s.source}</div>)}
    </details>
  </section>;
}

/** 모델 관리 (M04 시안을 앱으로) / Model management */
type ModelViewProps = { username: string; api: Api; demo: boolean; model?: CurrentModel; run?: RetrainingRun; message: string };
export function ModelView(p: ModelViewProps) {
  const [params] = useSearchParams();
  const evidence = params.get('view') === 'evidence';
  return <>
    <div className="o-top"><div><h1>모델 관리</h1><p className="o-sub">운영 모델과 후보의 성능, 비용, 승인 결과를 비교합니다.</p></div></div>
    <div className="evidence-tabs" role="group" aria-label="모델 관리 화면">
      <Link to="/admin/models" aria-current={!evidence ? 'page' : undefined}>운영 현황</Link>
      <Link to="?view=evidence" aria-current={evidence ? 'page' : undefined}>선정 근거</Link>
    </div>
    {evidence ? <>{p.run && <LiveComparison run={p.run} view="evidence" />}<ModelEvidence /></> : <ModelOverview {...p} />}
  </>;
}

function ModelOverview({ username, api, demo, model, run, message }: ModelViewProps) {
  const [open, setOpen] = useState<false | 'approve' | 'rollback'>(false), [reason, setReason] = useState(''), [checked, setChecked] = useState(false);
  const history: [string, string, string, string, string][] = [
    ['2026-12-15 10:20', '전환', 'v1 → v2 (LightGBM 후보)', 'fraudops', '드리프트로 재현율 하락, 후보 AP 개선'],
    ['2026-12-16 15:05', '복구', 'v2 → v1', 'fraudops', '오탐 늘어 원래 모델로 되돌림'],
    ['2026-12-11 14:02', '첫 배포', 'v1', 'fraudops', '첫 배포'],
  ];
  // [항목, v1, LightGBM 튜닝, XGBoost 튜닝, 낮을수록 좋음] · 시드 평균, 값은 backtestResults.ts의 evaluation
  const [v1m, lgm, xgm] = evaluation.evidence, TEST = days(evaluation.test.days);
  const metric = (label: string, get: (e: Evidence) => number, low: boolean, f: (v: number) => string, short: string): [string, number, number, number, boolean, (v: number) => string, string] =>
    [label, get(v1m), get(lgm), get(xgm), low, f, short];
  const rows = [
    metric(`선택 구간 AP (${days(evaluation.selectionDays)}일차(거래일) · 후보 선정 기준)`, e => e.selectionAp ?? NaN, false, v => v.toFixed(3), 'AP'),
    metric(`테스트 AP (${TEST}일차(거래일))`, e => e.ap, false, v => v.toFixed(3), 'AP'),
    metric('그냥 통과한 사기 (71점 미만)', e => e.missed, true, v => v.toLocaleString('en-US') + '건', '놓친 사기 건수'),
    metric('그냥 통과한 사기 금액', e => e.amount, true, v => '$' + v.toLocaleString('en-US'), '놓친 사기 금액'),
    metric('막힌 정상 결제 (81점 이상)', e => e.blocked, true, v => v + '건', '정상 차단'),
    metric('본인 확인 요청 (71~80점)', e => e.challenges, true, v => v + '건', '추가 인증'),
    metric('81점 이상 재현율', e => e.recall, false, v => v.toFixed(1) + '%', '재현율'),
    metric('81점 이상 정밀도', e => e.precision, false, v => v.toFixed(1) + '%', '정밀도'),
  ];
  // 각 줄에서 두 후보 중 나은 쪽 · 표 아래 문장도 이 결과로 만듦 (숫자가 바뀌면 문장도 같이 바뀜)
  const winner = ([, , lg, xg, low]: (typeof rows)[number]) => Number.isNaN(lg) || Number.isNaN(xg) || lg === xg ? '' : (low ? lg < xg : lg > xg) ? 'LightGBM 튜닝' : 'XGBoost 튜닝';
  const winsOf = (m: string) => [...new Set(rows.filter(r => winner(r) === m).map(r => r[6]))].join('·') || '없음';
  const [pick, setPick] = useState<'LightGBM 튜닝' | 'XGBoost 튜닝'>('LightGBM 튜닝');
  const bands = [['0~50', '정상 진행', 'ok'], ['51~70', '위험 신호 (진행)', 'sig'], ['71~80', '추가 본인 확인 (이메일 6자리)', 'auth'], ['81~100', '즉시 차단', 'blk']];
  return <>
    <DesignNote id="models" />
    <div className="o-grid2">
      {!demo ? <CurrentModelCard model={model} /> : <section className="o-card"><div className="o-hd"><h2>현재 운영 모델</h2><Tag kind="example" /></div>
        <dl className="o-dl"><dt>이름</dt><dd>fraud-model</dd><dt>버전</dt><dd>v1 · @champion</dd><dt>알고리즘</dt><dd>LightGBM · 피처 470개</dd><dt>학습일</dt><dd>2026-12-11</dd><dt>검증 AP</dt><dd>0.666 (102~130일차(거래일))</dd><dt>전환 담당자</dt><dd><span className="o-who-chip"><i>F</i>fraudops (관리자)</span></dd><dt>전환 사유</dt><dd>첫 배포</dd></dl>
        <Source>docs/evaluation/seo-data-model.md 머리 표</Source></section>}
      <section className="o-card"><div className="o-hd"><h2>점수 정책</h2><Tag kind="live" title="백엔드 choose_action 기준" /></div>
        <ul className="o-bands">{bands.map(([r, t, c]) => <li key={r} className={c}><b>{r}</b>{t}</li>)}</ul>
        <p className="o-muted">정책 draft-v1-block-81 (백엔드 초안 · 재합의되면 반영)</p></section>
    </div>
    {run ? <LiveComparison run={run} /> : !demo && <p className="o-note">{message} · 아래는 고정 백테스트 자료입니다.</p>}
    <ModelCharts tag={<Tag kind="example" />} />
    <ConfusionCard />
    <section className="o-card"><div className="o-hd"><h2>후보 모델 비교 · 같은 거래 {TEST}일차(거래일) {evaluation.test.total.toLocaleString('en-US')}건</h2><Tag kind="example" /></div>
      <div className="o-table"><table className="o-cmp"><thead><tr><th>항목</th><th>v1 (현재)</th>{(['LightGBM 튜닝', 'XGBoost 튜닝'] as const).map(m => <th key={m} className={pick === m ? 'on' : ''}><label><input type="radio" name="cand" checked={pick === m} onChange={() => setPick(m)} />{m}</label></th>)}</tr></thead>
        <tbody>{rows.map(([k, v1, lg, xg, low, f]) => { const win = low ? Math.min(lg, xg) : Math.max(lg, xg); return <tr key={k}><td>{k}</td><td>{Number.isNaN(v1) ? '—' : f(v1)}</td>
          {[[lg, 'LightGBM 튜닝'], [xg, 'XGBoost 튜닝']].map(([v, m]) => <td key={m as string} className={(pick === m ? 'on ' : '') + (v === win && lg !== xg ? 'o-win' : '')}>{f(v as number)}</td>)}</tr>; })}</tbody></table></div>
      <p className="o-muted">굵은 초록 = 두 후보 중 나은 쪽. LightGBM은 {winsOf('LightGBM 튜닝')}에서, XGBoost는 {winsOf('XGBoost 튜닝')}에서 조금 앞섭니다. 팀은 선택 구간 AP({lgm.selectionAp?.toFixed(3)} &gt; {xgm.selectionAp?.toFixed(3)})로 LightGBM을 1순위로 정했습니다. 추론 속도·메모리는 아직 측정 전입니다.</p>
      <div className="o-diff"><b>확인 중 · 결과가 서로 다름</b><p>12/16 Airflow 재학습 검증(같은 평가 거래 {evaluation.test.total.toLocaleString('en-US')}건, 로컬 실행·깃 반영 전)에서는 LightGBM은 교체 조건 5개를 통과했고, <b>XGBoost는 71점·81점 재현율 조건에 미달</b>했습니다. 위 표(커밋된 백테스트 문서)에서는 둘 다 통과라서, ML 쪽 확인이 끝나면 이 표를 맞춥니다. 적용 검토 대상은 양쪽 모두 LightGBM입니다.</p></div>
      <div className="o-actions"><span className="o-pass">교체 조건 5가지 통과 (시드 3개 모두)</span><button className="secondary" onClick={() => setOpen('approve')}>{pick} 승격 승인 요청</button><button className="secondary" onClick={() => setOpen('rollback')}>이전 버전으로 복구</button><Tag kind="backend" title="승격 승인·복구 API가 아직 없음" /></div>
      {open && <div className="o-modal" role="dialog" aria-label={open === 'rollback' ? '이전 버전 복구 확인' : '승격 승인 확인'}>{open === 'rollback' ? <><b>이전 운영 버전으로 복구할까요?</b><p className="o-muted">복구 대상: 직전 운영 버전 (지금 v1 운영 중이라 실제로는 v2 배포 뒤에 쓰는 버튼) · 복구도 같은 자동 파이프라인이 처리합니다. 담당자 판단으로 바로 요청할 수 있고, 사유가 이력에 남습니다.</p></> : <><b>{pick} 후보 승격을 승인할까요?</b><p className="o-muted">교체 조건 5가지 통과 (시드 3개 모두) · 승인하면 자동 파이프라인(Airflow → 배포 스크립트 → K8s)이 교체합니다. 사람이 직접 모델 파일을 바꾸지 않습니다. 지금 코드는 후보를 MLflow @challenger로 등록하는 데까지만 있고, 운영 모델(@champion)을 바꾸는 승격 기능은 백엔드 연결 후 동작합니다.</p></>}
        <label className="o-field">담당자<input value={`${username} (로그인한 관리자, 자동)`} readOnly /></label>
        <label className="o-field">{open === 'rollback' ? '복구 사유 (필수)' : '승인 사유 (필수)'}<textarea rows={2} value={reason} onChange={e => setReason(e.target.value)} placeholder={open === 'rollback' ? '예: 배포 뒤 오탐(막힌 정상 결제)이 늘어 직전 버전으로 되돌림' : '예: 드리프트로 81점 재현율 하락, 후보 AP 개선'} /></label>
        {open === 'approve' && <label className="o-check"><input type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)} />되돌리기(복구) 방법을 확인했습니다</label>}
        <div className="o-actions"><span className="o-muted" style={{ marginRight: 'auto' }}>승인·복구 API가 생기면 버튼이 켜집니다. 승인·복구 모두 담당자·사유·시각이 이력에 남습니다.</span><button className="secondary" onClick={() => setOpen(false)}>취소</button><button className="primary" disabled title={open === 'rollback' ? '복구 API가 아직 없음' : '승격 승인 API가 아직 없음'}>{open === 'rollback' ? '복구 요청' : '승인'}</button></div></div>}
      <Source>docs/evaluation/02-retrain-model-evidence.md · 02-retrain-seed-results.md (시드 3개 평균)</Source></section>
    <section className="o-card"><div className="o-hd"><h2>전환 · 복구 이력</h2><span><Tag kind="example" /> <Tag kind="backend" title="모델 전환 기록 API가 아직 없음" /></span></div>
      <div className="o-table"><table><thead><tr><th>시각</th><th>구분</th><th>버전</th><th>담당자</th><th>사유</th></tr></thead><tbody>{history.map(h => <tr key={h[0]}><td>{h[0]}</td><td><span className={'o-pill ' + (h[1] === '복구' ? 'back' : 'ok')}>{h[1]}</span></td><td>{h[2]}</td><td><span className="o-who-chip"><i>{h[3].slice(0, 1).toUpperCase()}</i>{h[3]}</span></td><td>{h[4]}</td></tr>)}</tbody></table></div>
      <Source>예시 이력 · 전환 이력 연동 후 담당자, 사유, 시각을 확인할 수 있습니다.</Source></section>
  </>;
}

/** 운영 모델 카드: Registry champion과 실제 서빙 버전을 따로 표시 / Current model: registry champion vs serving version */
function CurrentModelCard({ model }: { model?: CurrentModel }) {
  const serving = model?.serving;
  const mismatch = !!(model?.registry_version && serving && serving.version !== model.registry_version);
  return <section className="o-card"><div className="o-hd"><h2>현재 운영 모델</h2><Tag kind={serving || model?.registry_version ? 'live' : 'backend'} title="관리자 모델 조회 API" /></div>
    <dl className="o-dl"><dt>Registry 모델</dt><dd>{model?.model_name ?? '미확인'}</dd>
      <dt>Registry champion</dt><dd>{model?.registry_version ? `v${model.registry_version}` : '미확인'}</dd>
      <dt>실제 서빙 버전</dt><dd>{serving ? `v${serving.version}` : '미확인'}{mismatch && <b className="o-warn-text"> · champion과 다름</b>}</dd>
      <dt>응답 인스턴스</dt><dd>{serving?.instance ?? '미확인'}</dd>
      <dt>알고리즘 · 피처</dt><dd>{serving ? `${serving.algorithm ?? '미확인'} · ${serving.feature_count}개` : '미확인'}</dd>
      <dt>학습일</dt><dd>{serving?.trained_at ? serving.trained_at.slice(0, 10) : '미확인'}</dd>
      <dt>검증 AP</dt><dd>{serving?.validation_ap == null ? '미확인' : `${serving.validation_ap.toFixed(3)}${serving.validation_period ? ` (${serving.validation_period}일차(거래일))` : ''}`}</dd></dl>
    <Source>관리자 모델 조회 API · 서빙 정보는 이 요청에 응답한 인스턴스 기준</Source></section>;
}

/** 드리프트 (재현율 하락) / Drift view */
export function DriftView() {
  const periods = [
    { name: 'valid', days: '102~130일차(거래일)', recall: 46.9, precision: 89.8 },
    { name: 'sim', days: '131~161일차(거래일)', recall: 35.1, precision: 81.8 },
    { name: 'final', days: '162~182일차(거래일)', recall: 36.9, precision: 82.7 },
  ];
  const split = [['train', '1~101', '356,216', '3.38%', '학습'], ['valid', '102~130', '88,957', '4.04%', '모델 선택'], ['sim', '131~161', '86,636', '3.26%', '운영 시뮬레이션'], ['final', '162~182', '58,731', '3.76%', '최종 테스트']];
  return <>
    <div className="o-top"><div><h1>드리프트</h1><p className="o-sub">시간이 지나며 모델이 잡는 사기가 줄어드는지 봅니다. 줄어들면 재학습 근거가 됩니다.</p></div></div>
    <DesignNote id="drift" />
    <section className="o-card"><div className="o-hd"><h2>81점 기준 재현율 · 정밀도 (v1)</h2><Tag kind="example" /></div>
      <div className="o-bars">{periods.map(p => <div key={p.name} className="o-bar"><small>{p.name} · {p.days}</small><div className="o-bar-row"><span>재현율</span><i style={{ width: p.recall + '%' }} className="r" /><b>{p.recall}%</b></div><div className="o-bar-row"><span>정밀도</span><i style={{ width: p.precision + '%' }} className="p" /><b>{p.precision}%</b></div></div>)}</div>
      <p className="o-note">재현율 46.9% → 36.9%: 시간이 지나며 놓치는 사기가 늘었습니다. v1 학습 때 정한 임계값 0.185도 이 기간엔 재현율 58%밖에 안 됩니다.</p>
      <Source>docs/evaluation/seo-data-model.md §2, §3-3-1</Source></section>
    <section className="o-card"><div className="o-hd"><h2>데이터 구간 (시간순)</h2><Tag kind="example" /></div>
      <div className="o-table"><table><thead><tr><th>구간</th><th>일차</th><th>건수</th><th>사기율</th><th>용도</th></tr></thead><tbody>{split.map(r => <tr key={r[0]}>{r.map((c, i) => <td key={i}>{c}</td>)}</tr>)}</tbody></table></div>
      <Source>docs/evaluation/seo-data-model.md §1-2</Source></section>
    <section className="o-card"><div className="o-hd"><h2>주간 분포 변화 · 라벨 전 지표 (v1 고정 백테스트)</h2><Tag kind="example" title="고정 백테스트 · 운영 DB 아님" /></div>
      <p className="o-muted">기준 {driftBacktest.baselineDays[0]}~{driftBacktest.baselineDays[1]}일차(거래일) {driftBacktest.baselineRows.toLocaleString('en-US')}건과 7일 단위로 비교 · 같은 v1 점수라 모델 교체 영향 없이 기간 변화만 봅니다 · 경보 임계값 {driftBacktest.alertThreshold ?? '미설정'}</p>
      <div className="o-table"><table><thead><tr><th>기간</th><th>거래 수</th><th>거래 금액 PSI</th><th>v1 점수 PSI</th></tr></thead>
        <tbody>{driftBacktest.windows.map(w => <tr key={w.days[0]}><td>{w.days[0]}~{w.days[1]}일차</td><td>{w.rows.toLocaleString('en-US')}</td><td>{w.amountPsi == null ? '제외 (3일 구간)' : w.amountPsi.toFixed(4)}</td><td>{w.scorePsi == null ? '제외 (3일 구간)' : w.scorePsi.toFixed(4)}</td></tr>)}</tbody></table></div>
      <p className="o-note">모든 주의 PSI가 0.012 이하로, 이 기간 입력·점수 분포는 거의 그대로입니다. 그런데도 아래 재현율은 검증 구간보다 낮습니다. 분포만 보면 놓치는 성능 저하가 있어서, 라벨이 확정된 뒤의 재현율을 따로 봅니다.</p>
      <Source>docs/evaluation/kyeongho-challenger-monitoring/drift-backtest.json (신경호, 487d1e4)</Source></section>
    <section className="o-card"><div className="o-hd"><h2>주간 재현율 · 라벨 확정 후 지표 (v1 고정 백테스트)</h2><Tag kind="example" title="IEEE-CIS 역사 라벨 · 운영 DB 아님" /></div>
      <div className="o-table"><table><thead><tr><th>기간</th><th>거래 수</th><th>실제 사기</th><th>71점 이상 재현율</th><th>81점 이상 재현율</th></tr></thead>
        <tbody>{driftBacktest.windows.filter(w => w.recall81 != null).map(w => <tr key={w.days[0]}><td>{w.days[0]}~{w.days[1]}일차</td><td>{w.rows.toLocaleString('en-US')}</td><td>{w.fraud?.toLocaleString('en-US')}</td><td>{w.recall71}%</td><td>{w.recall81}%</td></tr>)}</tbody></table></div>
      <Source>같은 파일 · 162~182일차 저장된 v1 점수와 역사 라벨 연결</Source></section>
    <section className="o-card"><div className="o-hd"><h2>운영 감시 결과</h2><Tag kind="backend" title="감시 결과 조회 API가 아직 없음" /></div>
      <div className="o-empty">예시 · 감시 결과 연동 전. 연동되면 입력·점수 분포 변화와 확정 라벨 기반 재현율을 따로 보여 주고, 라벨이 부족한 기간은 "라벨 대기"로 표시합니다. 지금 팀 테스트 DB는 확정 라벨 0건이라 재현율은 라벨 대기입니다.</div></section>
  </>;
}

/** 연결 점검: 화면별 API와 상태 / Connection check */
/* ───────── 시스템 상태 (연결 점검 개편) / System status ─────────
 * 이미 있는 API만 30초마다 불러 정상·주의·중단을 판정한다. 새 백엔드 API 없음.
 * Polls existing APIs every 30s; no new backend endpoints. */
export type CheckState = 'ok' | 'warn' | 'down' | 'idle';
export type Check = { key: string; name: string; desc: string; api: string; state: CheckState; value: string; ms: number | null; downSince: number | null };
export type SystemStatus = { checks: Check[]; busy: boolean; checkedAt: number | null; recovered: string; run: () => Promise<void> };
const SLOW_MS = 2000;
const CHECK_DEFS: { key: string; name: string; desc: string; api: string; path: string; read: (j: unknown) => string }[] = [
  { key: 'server', name: '결제 서버', desc: 'FastAPI · 결제 받고 판정 돌려줌', api: 'GET /health', path: '/health', read: j => {
    if ((j as {status?:string} | null)?.status !== 'ok') throw new Error('Health check failed');
    return '응답 정상';
  } },
  { key: 'db', name: 'DB', desc: 'MySQL · 거래·알림·인증 기록', api: 'GET /health/ready', path: '/health/ready', read: () => '준비 완료' },
  { key: 'model', name: '위험 점수 모델', desc: 'LightGBM · 판정에 쓰는 모델', api: '최근 거래의 model_version', path: '/admin/transactions?limit=1', read: j => { const t = (j as Page<Transaction>).items[0]; return t ? `${t.model_version || '버전 미확인'} · ${t.policy_version || '정책 미확인'}` : '아직 판정 없음'; } },
  { key: 'login', name: '관리자 로그인', desc: '세션 · 60분 뒤 만료', api: 'GET /admin/me', path: '/admin/me', read: j => `${(j as { username?: string }).username || '관리자'} 로그인 중` },
  { key: 'data', name: '거래 · 알림 조회', desc: '대시보드 · 거래 내역 · 알림', api: 'GET /admin/dashboard', path: '/admin/dashboard', read: j => { const d = j as { risk_detected_count?: number; unread_alert_count?: number }; return `위험 감지 ${d.risk_detected_count ?? 0} · 미확인 알림 ${d.unread_alert_count ?? 0}`; } },
  { key: 'review', name: '재학습 검토 대상', desc: '처음 보는 값이 들어온 거래', api: 'GET /admin/transactions?review_only=true', path: '/admin/transactions?limit=25&review_only=true', read: j => `검토 대상 ${(j as Page<Transaction>).items.length}건 (미확정)` },
];
const PENDING_DEFS: { key: string; name: string; desc: string; value: string }[] = [
  { key: 'mail', name: '이메일 발송', desc: 'SMTP · 발송 상태 조회 미연동', value: '발송 가능 여부 미확인' },
  { key: 'mlflow', name: 'MLflow', desc: '모델 기록 · @champion', value: '—' },
  { key: 'airflow', name: 'Airflow', desc: '재학습 · 감시 DAG 실행', value: '—' },
  { key: 'evidently', name: 'Evidently', desc: '드리프트 감시 결과', value: '—' },
];

/** 콘솔 전체에서 한 번만 돌리는 상태 검사 / Shared status polling for the console */
export function useSystemStatus(demo: boolean, api: Api): SystemStatus {
  const [checks, setChecks] = useState<Check[]>(() => CHECK_DEFS.map(d => ({ key: d.key, name: d.name, desc: d.desc, api: d.api, state: 'idle', value: '확인 중…', ms: null, downSince: null })));
  const [busy, setBusy] = useState(false), [checkedAt, setCheckedAt] = useState<number | null>(null), [recovered, setRecovered] = useState('');
  const prev = useRef<Check[]>([]);
  const run = useCallback(async () => {
    setBusy(true);
    const out = await Promise.all(CHECK_DEFS.map(async (d): Promise<Check> => {
      const base = { key: d.key, name: d.name, desc: d.desc, api: d.api };
      const old = prev.current.find(c => c.key === d.key);
      if (demo) return { ...base, state: 'idle', value: '샘플 모드 (서버 없음)', ms: null, downSince: null };
      const t0 = performance.now();
      try {
        const j = await api<unknown>(d.path); const ms = Math.round(performance.now() - t0);
        return { ...base, state: ms > SLOW_MS ? 'warn' : 'ok', value: d.read(j), ms, downSince: null };
      } catch (e) {
        const st = (e as { status?: number }).status;
        return { ...base, state: 'down', value: st ? `${st} 오류` : e instanceof Error && e.message==='Health check failed' ? '정상 상태 미확인' : '응답 없음', ms: null, downSince: old?.downSince ?? Date.now() };
      }
    }));
    const back = out.filter(c => c.state === 'ok' && prev.current.find(o => o.key === c.key)?.state === 'down').map(c => { const o = prev.current.find(x => x.key === c.key)!; return `${c.name} 복구됨 (중단 ${fmtDur(Date.now() - (o.downSince ?? Date.now()))})`; });
    setRecovered(back.join(' · '));
    prev.current = out; setChecks(out); setCheckedAt(Date.now()); setBusy(false);
  }, [demo, api]);
  useEffect(() => { let stop = false, timer: ReturnType<typeof setTimeout>; const loop = async () => { await run(); if (!stop) timer = setTimeout(loop, 30000); }; void loop(); return () => { stop = true; clearTimeout(timer); }; }, [run]);
  return { checks, busy, checkedAt, recovered, run };
}
function fmtDur(ms: number) { const s = Math.max(1, Math.round(ms / 1000)); return s < 60 ? `${s}초` : `${Math.round(s / 60)}분`; }
function fmtAgo(t: number | null) { if (!t) return '확인 전'; const s = Math.round((Date.now() - t) / 1000); return s < 5 ? '방금 확인' : s < 60 ? `${s}초 전 확인` : `${Math.round(s / 60)}분 전 확인`; }
const STATE_TEXT: Record<CheckState, string> = { ok: '● 정상', warn: '● 주의', down: '● 중단', idle: '○ 확인 전' };
function counts(checks: Check[]) { return { ok: checks.filter(c => c.state === 'ok').length, warn: checks.filter(c => c.state === 'warn').length, down: checks.filter(c => c.state === 'down').length }; }

/** 모든 화면 맨 아래 뉴스줄 / Bottom ticker on every console screen */
export function StatusTicker({ status }: { status: SystemStatus }) {
  const c = counts(status.checks), bad = status.checks.filter(x => x.state === 'down' || x.state === 'warn');
  const items = status.checks.map(x => <span key={x.key} className={'o-tk-i ' + x.state}><b>{x.state === 'idle' ? '○' : '●'}</b>{x.name} {x.state === 'ok' ? '정상' : x.value}{x.ms != null && ` ${x.ms}ms`}</span>);
  const tail = [<span key="p" className="o-tk-i idle"><b>○</b>MLflow · Airflow · Evidently · 메일 연결 전</span>, <span key="t" className="o-tk-i idle">{fmtAgo(status.checkedAt)} · 30초마다</span>];
  return <div className={'o-ticker' + (bad.length ? ' alert' : '')} role="status" aria-live="polite">
    <div className="o-tk-lab"><b className={c.down ? 'down' : c.warn ? 'warn' : 'ok'}>●</b>정상 {c.ok}{c.warn > 0 && ` · 주의 ${c.warn}`}{c.down > 0 && ` · 중단 ${c.down}`} · 연결 전 {PENDING_DEFS.length}</div>
    <div className="o-tk-win">{bad.length
      ? <div className="o-tk-fix">{bad.map(x => <span key={x.key} className={'o-tk-i ' + x.state}><b>●</b>{x.name} {x.value}{x.downSince && ` · ${fmtDur(Date.now() - x.downSince)}째`}{x.state === 'warn' && x.ms != null && ` · 응답 ${x.ms}ms (느림)`}</span>)}<button className="o-tk-btn" disabled={status.busy} onClick={() => void status.run()}>다시 확인</button></div>
      : status.recovered ? <div className="o-tk-fix"><span className="o-tk-i ok"><b>●</b>{status.recovered}</span></div>
      : <div className="o-tk-run">{items}{tail}{items}{tail}</div>}</div>
    <Link className="o-tk-go" to="/admin/connections">시스템 상태 <ArrowRight size={13} /></Link>
  </div>;
}

/** 시스템 상태 페이지 / System status page (기존 연결 점검 자리) */
export function ConnectionView({ status }: { status: SystemStatus }) {
  const [showApi, setShowApi] = useState(false);
  const c = counts(status.checks);
  const screens: [string, string, TagKind, string][] = [
    ['대시보드 숫자 카드', 'GET /admin/dashboard', 'live', ''],
    ['거래 내역 · 상세', 'GET /admin/transactions, /admin/transactions/{id}', 'live', ''],
    ['고위험 알림 · 읽음', 'GET /admin/alerts, POST /admin/alerts/{id}/read', 'live', ''],
    ['재학습 검토 대상', 'GET /admin/transactions?review_only=true', 'live', ''],
    ['모의 결제 · 이메일 인증', 'POST /transactions, /email/send·verify·retry', 'live', '결제 테스트 키는 개발 서버가 붙임'],
    ['재학습 요청', 'GET · POST /admin/retraining/requests', 'live', '백엔드에 Airflow 연결 설정 필요'],
    ['모델 전환 · 복구 (담당자 기록)', '없음', 'backend', '전환·이력 API 필요 (담당자·사유·시각 저장)'],
    ['모델 성능 · 후보 비교', '없음', 'example', 'MLflow 조회 API 생기면 교체'],
    ['드리프트 감시', '없음', 'example', '감시 DAG 결과 API 필요'],
    ['비밀번호 변경', '없음', 'backend', 'E03 · 화면은 준비됨'],
  ];
  const dot = (k: string) => { const x = status.checks.find(y => y.key === k); return x ? x.state : 'idle'; };
  const flow: [string, string][] = [['결제 요청', 'server'], ['결제 서버 (FastAPI)', 'server'], ['위험 점수 (모델)', 'model'], ['DB (MySQL)', 'db'], ['관리자 화면', 'data']];
  return <div className={showApi ? 'o-sys api-on' : 'o-sys'}>
    <div className="o-top"><div><h1>시스템 상태</h1><p className="o-sub">결제가 들어와서 판정·저장·관리자 화면까지 가는 각 단계가 정상인지 봅니다. 30초마다 새로 고칩니다 · {fmtAgo(status.checkedAt)}.</p></div>
      <div className="o-sys-tools"><span className="o-sys-cnt"><b className="ok">정상 {c.ok}</b><b className="warn">주의 {c.warn}</b><b className="down">중단 {c.down}</b><b className="idle">연결 전 {PENDING_DEFS.length}</b></span>
        <label className="o-switch"><input type="checkbox" checked={showApi} onChange={e => setShowApi(e.target.checked)} /><i />API 보기</label>
        <button className="secondary" disabled={status.busy} onClick={() => void status.run()}><RefreshCw size={15} />다시 확인</button></div></div>
    <DesignNote id="status" />
    <div className="o-flow">{flow.map(([n, k], i) => <span key={n}>{i > 0 && <em>→</em>}<span className="o-flow-i"><b className={dot(k)} />{n}</span></span>)}<em>·</em><span className="o-flow-i"><b className="idle" />MLflow · Airflow · Evidently <small>(연결 전)</small></span></div>
    <div className="o-cards">
      {status.checks.map(x => <div key={x.key} className={'o-sc ' + x.state}><div className="o-sc-hd"><b>{x.name}</b><span className={'o-st ' + x.state}>{STATE_TEXT[x.state]}</span></div><small>{x.desc}</small><strong>{x.value}</strong><code className="o-api">{x.api}</code><span className="o-meta">{x.ms != null ? `응답 ${x.ms}ms · ` : ''}{x.state === 'down' && x.downSince ? `${fmtDur(Date.now() - x.downSince)}째 중단` : fmtAgo(status.checkedAt)}</span></div>)}
      {PENDING_DEFS.map(x => <div key={x.key} className="o-sc idle"><div className="o-sc-hd"><b>{x.name}</b><span className="o-st idle">○ 연결 전</span></div><small>{x.desc}</small><strong>{x.value}</strong><code className="o-api">없음</code><span className="o-meta"><Tag kind="backend" /></span></div>)}
    </div>
    <section className="o-card"><div className="o-hd"><h2>화면별 연결 상태</h2><small>회의에서 "왜 안 돼요?"가 나오면 이 표를 보세요</small></div>
      <div className="o-table"><table><thead><tr><th>화면</th><th className="o-apicol">API</th><th>상태</th><th>필요한 것</th></tr></thead><tbody>{screens.map(s => <tr key={s[0]}><td>{s[0]}</td><td className={'o-apicol ' + (s[1] === '없음' ? 'o-muted' : 'mono')}>{s[1]}</td><td><Tag kind={s[2]} /></td><td className="o-muted">{s[3] || '—'}</td></tr>)}</tbody></table></div></section>
  </div>;
}

/* ───────── 설계 메모 (아키텍처 그림과 다른 곳) / Design notes where screens differ from the architecture diagrams ───────── */
const NOTE_KEY = 'fraudops-design-notes';
function readNotes(): Record<string, boolean> { try { return {all:false,...JSON.parse(localStorage.getItem(NOTE_KEY) || '{}')}; } catch { return {all:false}; } }
function writeNotes(v: Record<string, boolean>) { try { localStorage.setItem(NOTE_KEY, JSON.stringify(v)); } catch { /* 메모 상태는 이 페이지에서만 유지 */ } window.dispatchEvent(new Event(NOTE_KEY)); }
function useNotes() { const [v, setV] = useState(readNotes); useEffect(() => { const on = () => setV(readNotes()); window.addEventListener(NOTE_KEY, on); return () => window.removeEventListener(NOTE_KEY, on); }, []); return v; }
const NOTES: Record<string, { tag: string; title: string; body: string; why: string[] }> = {
  drift: { tag: '그림과 다름', title: '드리프트', body: '아키텍처 그림에는 없는 화면이에요. 그림에서 재학습을 시작하는 기준은 "실제 정답 충분"(신규 확정 10,000건·사기 300건) 하나뿐이에요.', why: ['왜 넣었나: 재학습이 왜 필요한지 재현율 하락(46.9→36.9)으로 보여 주려고', '숫자는 신경호님 문서의 예시'] },
  models: { tag: '설계 바뀜', title: '승격 승인 · 복구', body: '기본적으로 모델은 성능 지표(교체 조건 5가지)를 바탕으로 자동 교체돼요 (재학습 → 평가 → 등록 → Airflow → 배포 스크립트 → K8s). 필요한 경우 담당자가 비교표를 보고 "승격 승인 요청"을 누르면 같은 파이프라인이 교체하고, 문제가 생기면 담당자 판단으로 "이전 버전으로 복구"를 요청해요.', why: ['왜 꺼져 있나: 승인·복구 API가 아직 없음', '켜지려면 (백엔드): 승인·복구 요청 API + 이력 조회 API (담당자·사유·시각 저장)', '비교표 숫자는 백테스트 (docs/evaluation/02-retrain-model-evidence.md)', '평가표: 사람이 직접 교체하면 \'미흡\'이라 자동 파이프라인 + 승인 구조로 바꿈', '아직 정할 것 (12/16 재학습 검증에서 나옴): 승인 후 적용·복구 담당, 최종 실패 알림 받는 사람, 중복 학습 판정 기준, 라벨 기준 시각 갱신 시점', '후보별 지표·승인 사유는 Airflow finalize_result에서 조회 가능 → 이 화면 연결 후보', '지금 코드 (12/18 확인): 재학습은 정답 확정된 거래만 쓰고, 관리자 요청으로만 시작(자동 시간표 없음), 결과 후보는 MLflow @challenger 등록까지만 함. @champion 변경 코드는 처음 학습 스크립트에만 있음'] },
  dash: { tag: '임시 집계', title: '거래 대응 현황', body: '날짜별 판정 분포를 주는 API가 없어서, 거래 목록 최신 100건으로 진행·추가 인증·차단·보류를 셉니다.', why: ['제대로 하려면 (백엔드): /admin/dashboard 응답에 상태별 건수 추가', '위쪽 "운영 모델 성능" 줄은 서버 값이 아니라 백테스트 숫자', '숫자 카드·최근 거래·알림은 20초마다 자동 갱신'] },
  replay: { tag: '시연용', title: 'IEEE 재생 → 결제 API', body: '캐글 IEEE-CIS 131~161일차 86,636건을 시간순으로 결제 API에 보내서, 서버 판정 → DB → 대시보드가 실제로 움직이게 합니다.', why: ['원본 CSV는 각자 PC의 ieee-fraud-detection 폴더 (깃에 없음)', '개발 서버(npm run dev)에서만 동작. 배포 서버용은 같은 일을 하는 파이썬 스크립트가 필요 (프론트)', '"사기 섞기"는 같은 기간 실제 사기 거래를 끼워 넣음. 이때 사기 비율·성능은 운영 수치 아님', '연결 서버가 모의 점수면 노란 경고가 뜸. 실제 모델 서버로 다시 보내야 함'] },
  errors: { tag: '백테스트', title: '성능·비용 분석', body: '확정 정답과 시드 42 예측을 비교합니다. 비용은 화면에서 바꿀 수 있는 가정입니다.', why: ['71점 이상에서 81점 이상을 빼면 인증 대상입니다.', '인증 사기 방지율은 실측값이 아닙니다.', '거래일 +120일은 라벨 지연 시연용 설정입니다.'] },
  review: { tag: '운영 흐름', title: '재학습 요청', body: '관리자가 확정 거래와 요청 사유를 제출하면 FastAPI가 Airflow에 실행을 등록합니다.', why: ['확정 거래만 선택할 수 있습니다.', '신규 확정 거래 1만 건과 학습셋 확정 사기 300건 기준을 Airflow에서 확인합니다.', '실행 이력에서 최종 상태와 생략·실패 사유를 확인합니다.'] },
  status: { tag: '그림에 없음', title: '시스템 상태', body: '새 화면이지만, 04 배포 그림의 "Readiness 확인"(/health, /health/ready)을 화면에 보여 주는 거예요.', why: ['왜 넣었나: 회의에서 "왜 안 돼요?"를 바로 확인하려고', 'Evidently 카드는 그림에 없음 (드리프트 화면과 같은 이유)'] },
};
/** 화면 오른쪽 위 노란 메모지 / Sticky note */
export function DesignNote({ id }: { id: keyof typeof NOTES }) {
  const v = useNotes(), n = NOTES[id];
  if (v.all === false || v[id] === false) return null;
  return <div role="note" className="o-memo" aria-label={`설계 메모: ${n.title}`}><button className="o-memo-x" title="메모 접기" aria-label="메모 접기" onClick={() => writeNotes({ ...readNotes(), [id]: false })}>✕</button>
    <b>{n.tag} · {n.title}</b><p>{n.body}</p><ul>{n.why.map(w => <li key={w}>{w}</li>)}</ul></div>;
}
/** 왼쪽 메뉴 아래 메모 켜기/끄기 / Sidebar toggle */
export function NoteToggle() {
  const v = useNotes(), hidden = v.all === false || Object.keys(NOTES).every(k => v[k] === false);
  return <button className="o-memo-toggle" onClick={() => writeNotes(hidden ? {} : { all: false })}>{hidden ? '설계 메모 보기' : '설계 메모 숨기기'}</button>;
}

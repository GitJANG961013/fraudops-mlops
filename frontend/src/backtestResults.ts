// Fixed backtest, 3b23127 · 02-retrain-model-evidence.md and 02-retrain-seed-results.md.
// Rounded summary metrics. Each checks row follows approve() order for seeds 42, 11, 101 or one run.
export type Evidence = {
  name: string; ap: number; missed: number; amount: number; blocked: number;
  challenges: number; recall: number; precision: number; checks: boolean[][];
}

export const evidence: Evidence[] = [
  { name: 'LightGBM v1', ap: 0.529, missed: 1334, amount: 261764, blocked: 170, challenges: 147, recall: 36.9, precision: 82.7,
    checks: [] },
  { name: 'LightGBM 튜닝', ap: 0.607, missed: 1210, amount: 249033, blocked: 136, challenges: 117, recall: 42.4, precision: 87.3,
    checks: [[true,true,true,true,true], [true,true,true,true,true], [true,true,true,true,true]] },
  { name: 'XGBoost 튜닝', ap: 0.595, missed: 1203, amount: 249322, blocked: 152, challenges: 144, recall: 42.6, precision: 86.1,
    checks: [[true,true,true,true,true], [true,true,true,true,true], [true,true,true,true,true]] },
  { name: 'LightGBM 재학습 (v1 설정)', ap: 0.588, missed: 1142, amount: 239794, blocked: 199, challenges: 257, recall: 44, precision: 83,
    checks: [[true,true,true,true,true], [true,true,true,true,true], [true,true,true,true,true]] },
  { name: 'LightGBM + 최근가중치', ap: 0.589, missed: 1158, amount: 243520, blocked: 188, challenges: 228, recall: 43.5, precision: 83.7,
    checks: [[true,true,true,true,true], [true,true,true,true,true], [true,true,true,true,true]] },
  { name: 'XGBoost (튜닝 전)', ap: 0.566, missed: 1132, amount: 239038, blocked: 262, challenges: 343, recall: 43.9, precision: 78.8,
    checks: [[true,true,true,false,true], [true,true,true,false,true], [true,true,true,false,true]] },
  { name: 'PyTorch MLP (Gold 470)', ap: 0.515, missed: 865, amount: 157781, blocked: 1516, challenges: 1233, recall: 53, precision: 43.8,
    checks: [[false,true,true,false,false], [false,true,true,false,false], [false,true,true,false,false]] },
  { name: '랜덤포레스트 (mlcamp)', ap: 0.509, missed: 1399, amount: 280666, blocked: 136, challenges: 298, recall: 30.4, precision: 83.2,
    checks: [[false,false,false,true,true]] },
  { name: '결정나무 (mlcamp)', ap: 0.357, missed: 888, amount: 155319, blocked: 3296, challenges: 2344, recall: 50.1, precision: 25.1,
    checks: [[false,true,true,false,false]] },
  { name: '로지스틱 회귀 (mlcamp)', ap: 0.166, missed: 1046, amount: 192354, blocked: 2976, challenges: 1612, recall: 43.1, precision: 24.3,
    checks: [[false,true,true,false,false]] },
  { name: '원천 6피처', ap: 0.254, missed: 2128, amount: 337370, blocked: 3, challenges: 23, recall: 2.8, precision: 95.4,
    checks: [[false,false,false,true,false]] },
]

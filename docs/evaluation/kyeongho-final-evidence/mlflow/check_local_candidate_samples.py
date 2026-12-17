"""Record the local LightGBM registry round-trip without exposing transaction inputs."""

import json
from serving.predictor import FraudPredictor


tolerance = 1e-6
predictor = FraudPredictor.load('1', artifacts_root='/proof/serving-models')
summary = predictor.self_check(tolerance)
actual_scores = predictor.score([sample['input'] for sample in predictor.samples])
rows = []
for index, (sample, actual) in enumerate(zip(predictor.samples, actual_scores, strict=True), start=1):
    expected = sample['expected_score']
    rows.append({'sample': index, 'expected_score': expected, 'actual_score': float(actual),
                 'absolute_difference': abs(float(actual) - expected)})
print(json.dumps({'registry': 'isolated-local-sqlite', 'absolute_tolerance': tolerance,
                  **summary, 'samples': rows}, indent=2))

"""PyTorch MLP 후보 (교보재용 비교 모델).

scikit-learn 과 같은 fit / predict_proba 모양으로 감싸서 train.py 의 다른 후보와 똑같이 비교·등록한다.
표 데이터라 트리 모델보다 불리할 수 있다는 점을 확인하는 것도 목적.
"""
import numpy as np
import torch
from sklearn.base import BaseEstimator, ClassifierMixin
from torch import nn


class TorchMLPClassifier(BaseEstimator, ClassifierMixin):
    def __init__(self, hidden=(256, 128), dropout=0.2, lr=1e-3, epochs=8, batch_size=2048,
                 pos_weight=1.0, seed=42):
        self.hidden, self.dropout, self.lr, self.epochs = hidden, dropout, lr, epochs
        self.batch_size, self.pos_weight, self.seed = batch_size, pos_weight, seed

    # 결측 중앙값 대체 + 표준화 + 극단값 자르기 (신경망은 NaN 을 못 받는다)
    def _prep(self, X, fit=False):
        X = np.asarray(X, dtype=np.float32)
        if fit:
            self.median_ = np.nanmedian(X, axis=0)
            self.median_ = np.where(np.isnan(self.median_), 0, self.median_).astype(np.float32)
        X = np.where(np.isnan(X), self.median_, X)
        if fit:
            self.mean_, self.std_ = X.mean(0), X.std(0) + 1e-6
        return np.clip((X - self.mean_) / self.std_, -5, 5).astype(np.float32)

    def _net(self, d):
        layers, prev = [], d
        for h in self.hidden:
            layers += [nn.Linear(prev, h), nn.BatchNorm1d(h), nn.ReLU(), nn.Dropout(self.dropout)]
            prev = h
        layers.append(nn.Linear(prev, 1))
        return nn.Sequential(*layers)

    def fit(self, X, y):
        torch.manual_seed(self.seed)
        Xt = torch.from_numpy(self._prep(X, fit=True))
        yt = torch.from_numpy(np.asarray(y, dtype=np.float32))
        self.model_ = self._net(Xt.shape[1])
        opt = torch.optim.Adam(self.model_.parameters(), lr=self.lr)
        loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(self.pos_weight))
        self.loss_history_ = []
        for _ in range(self.epochs):
            self.model_.train()
            perm, total = torch.randperm(len(Xt)), 0.0
            for i in range(0, len(Xt), self.batch_size):
                idx = perm[i:i + self.batch_size]
                opt.zero_grad()
                loss = loss_fn(self.model_(Xt[idx]).squeeze(1), yt[idx])
                loss.backward(); opt.step()
                total += loss.item() * len(idx)
            self.loss_history_.append(total / len(Xt))
        self.classes_ = np.array([0, 1])
        return self

    def predict_proba(self, X):
        self.model_.eval()
        with torch.no_grad():
            p = torch.sigmoid(self.model_(torch.from_numpy(self._prep(X))).squeeze(1)).numpy()
        return np.column_stack([1 - p, p])

    def predict(self, X):
        return (self.predict_proba(X)[:, 1] >= 0.5).astype(int)

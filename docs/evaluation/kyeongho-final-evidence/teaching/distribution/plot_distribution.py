import hashlib
import json
from pathlib import Path
import zipfile

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager, ticker
import numpy as np
import pandas as pd

OUT = Path('/out')
SOURCE = Path('/data/ieee-fraud-detection.zip')
font_manager.fontManager.addfont('/font/malgun.ttf')
font_manager.fontManager.addfont('/font/malgunbd.ttf')
plt.rcParams.update({'font.family': 'Malgun Gothic', 'axes.unicode_minus': False,
                     'font.size': 12, 'axes.spines.top': False, 'axes.spines.right': False,
                     'figure.facecolor': '#f8fafc', 'axes.facecolor': '#ffffff'})
blue, red = '#2563eb', '#e25555'
parts = []
with zipfile.ZipFile(SOURCE) as archive:
    with archive.open('train_transaction.csv') as stream:
        for batch in pd.read_csv(stream, usecols=['TransactionID', 'TransactionDT', 'isFraud'], chunksize=100000):
            batch['day'] = (batch.TransactionDT // 86400).astype(int)
            parts.append(batch.groupby('day').agg(transactions=('TransactionID', 'size'), fraud=('isFraud', 'sum')))
    test_rows = 0
    with archive.open('test_transaction.csv') as stream:
        for batch in pd.read_csv(stream, usecols=['TransactionID'], chunksize=100000):
            test_rows += len(batch)
daily = pd.concat(parts).groupby(level=0).sum().sort_index().astype(int)
daily = daily.reindex(range(daily.index.min(), daily.index.max()+1), fill_value=0)
daily.index.name = 'day'
daily['normal'] = daily.transactions - daily.fraud
daily['fraud_rate_pct'] = daily.fraud.div(daily.transactions.replace(0, np.nan)) * 100
daily['rolling7_rate_pct'] = daily.fraud.rolling(7, min_periods=1).sum().div(daily.transactions.rolling(7, min_periods=1).sum()) * 100
daily.to_csv(OUT/'daily-distribution.csv')
total, fraud = int(daily.transactions.sum()), int(daily.fraud.sum())
summary = {'source': SOURCE.name, 'source_sha256': hashlib.file_digest(SOURCE.open('rb'),'sha256').hexdigest(),
           'labeled_train_rows': total, 'normal_rows': total-fraud, 'fraud_rows': fraud,
           'fraud_rate_pct': fraud/total*100, 'unlabeled_test_rows': test_rows,
           'day_min': int(daily.index.min()), 'day_max': int(daily.index.max()),
           'time_definition': 'TransactionDT // 86400, relative day, not calendar date', 'splits': {}}
for name, left, right in [('학습',1,145),('선택',146,161),('평가',162,182)]:
    sub=daily.loc[left:right]
    n, f = int(sub.transactions.sum()), int(sub.fraud.sum())
    summary['splits'][name] = {'days':[left,right], 'transactions':n, 'fraud':f, 'fraud_rate_pct':f/n*100}
(OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')

def time_axis(ax):
    ax.set_xlim(daily.index.min(),daily.index.max())
    ax.set_xlabel('데이터 기준 상대 일차')
    ax.grid(axis='y',alpha=.16)
    ax.axvspan(145.5,161.5,color='#f59e0b',alpha=.12)
    ax.axvspan(161.5,182.5,color='#8b5cf6',alpha=.10)
    for x in [145.5,161.5]:
        ax.axvline(x,color='#64748b',ls='--',lw=1)

fig, axes = plt.subplots(2,2,figsize=(16,10.5),layout='constrained')
fig.suptitle('IEEE-CIS 금융 데이터 분포와 시간에 따른 변화',fontsize=22,fontweight='bold')
ax=axes[0,0]
ax.pie([total-fraud,fraud],colors=[blue,red],startangle=90,counterclock=False,
       wedgeprops={'width':.32,'edgecolor':'white'},autopct=lambda p:f'{p:.2f}%',pctdistance=.78)
ax.text(0,.08,f'{total:,}건',ha='center',fontsize=21,fontweight='bold')
ax.text(0,-.19,'정답이 있는 전체 거래',ha='center',fontsize=12)
ax.legend([f'정상 {total-fraud:,}건',f'사기 {fraud:,}건'],loc='lower center',bbox_to_anchor=(.5,-.07),frameon=False)
ax.set_title('전체 정상·사기 비율',loc='left',fontweight='bold')
ax=axes[0,1]
ax.plot(daily.index,daily.transactions,color=blue,lw=1.3)
ax.fill_between(daily.index,daily.transactions,color=blue,alpha=.12)
ax.set_title('일차별 전체 거래량',loc='left',fontweight='bold')
ax.set_ylabel('전체 거래 건수');ax.yaxis.set_major_formatter(ticker.StrMethodFormatter('{x:,.0f}'));time_axis(ax)
ax=axes[1,0]
ax.plot(daily.index,daily.fraud,color=red,lw=1.3)
ax.set_title('일차별 사기 거래 건수',loc='left',fontweight='bold')
ax.set_ylabel('사기 건수');ax.set_ylim(bottom=0);time_axis(ax)
ax=axes[1,1]
ax.plot(daily.index,daily.fraud_rate_pct,color=red,alpha=.35,lw=1,label='일별 사기 비율')
ax.plot(daily.index,daily.rolling7_rate_pct,color=red,lw=2,label='최근 최대 7일 거래 기준 비율')
ax.axhline(fraud/total*100,color='#334155',ls=':',label=f'전체 {fraud/total*100:.2f}%')
ax.set_title('일차별 사기 비율',loc='left',fontweight='bold')
ax.set_ylabel('전체 거래 중 사기 비율 (%)');ax.set_ylim(bottom=0);time_axis(ax);ax.legend(frameon=False,fontsize=10)
fig.get_layout_engine().set(rect=(0,.05,1,.95))
fig.text(.03,.018,'대상은 정답이 있는 train 거래 전체. 주황 영역은 선택 146~161일, 보라 영역은 평가 162~182일.\n일차는 실제 달력 날짜가 아닌 TransactionDT 기반 상대 시간. test의 사기 여부는 공개되지 않아 비율 집계에서 제외.',fontsize=10,color='#475569')
fig.savefig(OUT/'fraud-distribution.png',dpi=150)
fig.savefig(OUT/'fraud-distribution.pdf')
plt.close(fig)
print(json.dumps(summary,ensure_ascii=False,indent=2))

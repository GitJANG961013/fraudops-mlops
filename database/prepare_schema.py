"""Generate MySQL schema and five-row smoke data from unchanged CSV headers."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def comment(c, submission=False):
    known = {
        'TransactionID': '원본 거래 식별자. 기본키이며 거래와 신원 정보의 연결 키',
        'TransactionAmt': '원본 거래 금액. 통화는 데이터만으로 확정하지 않음',
        'TransactionDT': '원본 상대 거래 시간. 실제 날짜로 임의 변환하지 않음',
        'isFraud': '제출 예시 예측값. 실제 정답이 아님' if submission else '학습 평가용 실제 정답. 결제 시점 모델 입력에서 제외',
        'ProductCD': '원본 상품 코드. 코드별 업무 의미 미확정',
        'P_emaildomain': '구매자 이메일 도메인 원본',
        'R_emaildomain': '수신자 이메일 도메인 원본',
        'DeviceType': '원본 장치 유형', 'DeviceInfo': '원본 장치 정보',
    }
    if c in known:
        return known[c]
    return f'{c}: 원본 익명화 특성. 상세 업무 의미 미확정, 이름과 값을 유지'


def dtype(c, submission=False):
    if c == 'TransactionID':
        return 'BIGINT UNSIGNED NOT NULL'
    if c == 'isFraud':
        return 'DECIMAL(20,18) NULL' if submission else 'TINYINT UNSIGNED NULL'
    if c == 'TransactionDT':
        return 'BIGINT NULL'
    if c == 'TransactionAmt':
        return 'DECIMAL(20,6) NULL'
    # Exact decimal storage avoids float rounding. Full-file import needs range validation.
    if c.startswith(('C', 'D', 'V')) and c[1:].isdigit():
        return 'DECIMAL(38,18) NULL'
    return 'TEXT NULL'


def literal(value):
    # Hex UTF-8 literals do not depend on NO_BACKSLASH_ESCAPES or SQL quoting modes.
    return 'NULL' if value == '' else "CONVERT(X'" + value.encode().hex() + "' USING utf8mb4)"


def main():
    ddl = ['-- MySQL 8.4. Original CSV files are never modified.',
           '-- Existing tables are not replaced. Compare metadata before reapplying.',
           'SET NAMES utf8mb4;', 'USE fraudops;']
    dictionary = ['# CSV 컬럼 사전', '', '각 CSV 헤더를 그대로 보존합니다. 익명화 컬럼의 상세 의미는 추정하지 않습니다.',
                  '빈 값은 SQL NULL로 저장합니다. CSV 파일 자체는 수정하지 않습니다.',
                  '수치 특성은 DECIMAL, 코드와 신원 정보는 TEXT입니다. 전체 적재 전 범위 검증이 필요합니다.', '']
    meta = {}
    for name in ['train_transaction', 'test_transaction', 'train_identity', 'test_identity', 'sample_submission']:
        with (ROOT / f'{name}.csv').open(encoding='utf-8-sig', newline='') as f:
            reader = csv.reader(f)
            header = next(reader)
            rows = [next(reader) for _ in range(5)]
        table = 'raw_' + name
        sub = name == 'sample_submission'
        desc = f'{name}.csv 원본 컬럼 저장. 전처리 전 데이터' if not sub else '제출 형식 예시. 정답이나 실제 모델 예측으로 사용 금지'
        fields = [f"  `{c}` {dtype(c, sub)} COMMENT '{comment(c, sub)}'" for c in header]
        fields.append('  PRIMARY KEY (`TransactionID`)')
        ddl.append(f'CREATE TABLE IF NOT EXISTS `{table}` (\n' + ',\n'.join(fields) + f"\n) ENGINE=InnoDB ROW_FORMAT=DYNAMIC DEFAULT CHARSET=utf8mb4 COMMENT='{desc}';")
        dictionary += [f'## {table} ({len(header)}컬럼)', '', '| 컬럼 | SQL 자료형 | 설명 |', '|---|---|---|']
        dictionary += [f'| `{c}` | {dtype(c, sub)} | {comment(c, sub)} |' for c in header]
        dictionary.append('')
        meta[table] = len(header)
        if name == 'train_transaction':
            sample = ['SET NAMES utf8mb4;', 'USE fraudops;', 'START TRANSACTION;']
            cols = ', '.join(f'`{c}`' for c in header)
            for row in rows:
                values = ', '.join(literal(v) for v in row)
                sample.append(f'INSERT INTO `{table}` ({cols}) SELECT {values} WHERE NOT EXISTS (SELECT 1 FROM `{table}` WHERE TransactionID = {int(row[0])});')
            sample += ['COMMIT;', 'SELECT TransactionID, TransactionAmt, isFraud FROM raw_train_transaction WHERE TransactionID BETWEEN 2987000 AND 2987004 ORDER BY TransactionID;']
            (ROOT / '002_sample_5.sql').write_text('\n\n'.join(sample) + '\n', encoding='utf-8')
    (ROOT / '001_raw_schema.sql').write_text('\n\n'.join(ddl) + '\n', encoding='utf-8')
    (ROOT / 'COLUMN_DICTIONARY.md').write_text('\n'.join(dictionary), encoding='utf-8')
    (ROOT / 'expected_columns.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    print(json.dumps(meta, indent=2))


if __name__ == '__main__':
    main()

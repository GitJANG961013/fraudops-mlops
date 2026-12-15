# 결제 API 오류·중복·보류 처리를 한 번에 확인한다. (P05 중복 요청, P06 키·입력 오류, P07 KRW 보류)
# Checks duplicate, key/input error and unsupported-currency handling of the payment API in one run.
# - 입력 / Input: samples\request_with_identity.json (정상 원본 3350152), 결제 테스트 키(실행 시 직접 입력, 저장 안 함 / typed at runtime, never saved)
# - 출력 / Output: 11-payment-checks-<시각>.json (요청별 기대값·실제 HTTP 상태·응답)
# - 선택 / Option: -Fill 21  정상 결제를 N건 더 보내 거래 목록 2페이지(26건 이상)를 만든다 (D07)
# 실행 / Run: powershell -ExecutionPolicy Bypass -File .\send_payment_checks.ps1 [-Fill 21]
param([int]$Fill = 0)
$ErrorActionPreference = 'Stop'
$api = if ($env:FRAUDOPS_API_ORIGIN) { $env:FRAUDOPS_API_ORIGIN } else { Read-Host 'API 주소 / API address (예: http://<팀 LAN 테스트 서버>:8000)' }
$sec = Read-Host '결제 테스트 키' -AsSecureString
$key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'

$row = Get-Content -Raw -Encoding UTF8 (Join-Path $PSScriptRoot 'samples\request_with_identity.json') | ConvertFrom-Json
$features = [ordered]@{}
foreach ($p in $row.PSObject.Properties) {
    if ($p.Name -notin @('TransactionID', 'TransactionAmt', 'isFraud', 'label_status')) { $features[$p.Name] = $p.Value }
}
$amount = [math]::Round([double]$row.TransactionAmt, 6)

function New-Body($amt, $cur, $feat) { @{ amount = $amt; currency = $cur; features = $feat } | ConvertTo-Json -Depth 5 -Compress }

# 요청 하나를 보내고 HTTP 상태와 응답을 돌려준다. 오류 응답도 그대로 기록한다.
# Sends one request and returns its HTTP status and body, including error responses.
function Send-Payment($headers, $body) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Method Post -Uri "$api/transactions" -Headers $headers -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
        return @{ status = [int]$r.StatusCode; body = ($r.Content | ConvertFrom-Json) }
    } catch [System.Net.WebException] {
        $resp = $_.Exception.Response
        if ($null -eq $resp) { return @{ status = 0; body = $_.Exception.Message } }
        $text = (New-Object IO.StreamReader($resp.GetResponseStream(), [Text.Encoding]::UTF8)).ReadToEnd()
        try { $parsed = $text | ConvertFrom-Json } catch { $parsed = $text }
        return @{ status = [int]$resp.StatusCode; body = $parsed }
    }
}

$normal = New-Body $amount 'USD' $features
$idem = [guid]::NewGuid().ToString()
$badFeatures = [ordered]@{}; foreach ($k in $features.Keys) { $badFeatures[$k] = $features[$k] }; $badFeatures['isFraud'] = 0

$cases = @(
    @{ id = 'P05-1'; what = '첫 요청 / first request';                          expect = '200, 새 거래';           headers = @{ 'X-API-Key' = $key; 'Idempotency-Key' = $idem }; body = $normal },
    @{ id = 'P05-2'; what = '같은 키·같은 본문 재요청 / same key, same body';   expect = '200, P05-1과 같은 거래 ID'; headers = @{ 'X-API-Key' = $key; 'Idempotency-Key' = $idem }; body = $normal },
    @{ id = 'P06-1'; what = '같은 키·다른 본문 / same key, different body';     expect = '409';                  headers = @{ 'X-API-Key' = $key; 'Idempotency-Key' = $idem }; body = (New-Body ($amount + 1) 'USD' $features) },
    @{ id = 'P06-2'; what = '결제 키 없음 / no API key';                         expect = '401';                  headers = @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }; body = $normal },
    @{ id = 'P06-3'; what = '잘못된 결제 키 / wrong API key';                    expect = '401';                  headers = @{ 'X-API-Key' = 'wrong-key'; 'Idempotency-Key' = [guid]::NewGuid().ToString() }; body = $normal },
    @{ id = 'P06-4'; what = '중복 방지 키 없음 / no Idempotency-Key';            expect = '4xx (400 또는 422)';    headers = @{ 'X-API-Key' = $key }; body = $normal },
    @{ id = 'P06-5'; what = '통화 형식 오류 usd / bad currency format';          expect = '422';                  headers = @{ 'X-API-Key' = $key; 'Idempotency-Key' = [guid]::NewGuid().ToString() }; body = (New-Body $amount 'usd' $features) },
    @{ id = 'P06-6'; what = 'features에 isFraud 포함 / label in features';      expect = '422';                  headers = @{ 'X-API-Key' = $key; 'Idempotency-Key' = [guid]::NewGuid().ToString() }; body = (New-Body $amount 'USD' $badFeatures) },
    @{ id = 'P07';   what = '지원하지 않는 통화 KRW / unsupported currency';    expect = '200, HELD, 점수 없음';   headers = @{ 'X-API-Key' = $key; 'Idempotency-Key' = [guid]::NewGuid().ToString() }; body = (New-Body $amount 'KRW' $features) }
)

$results = @()
foreach ($c in $cases) {
    $r = Send-Payment $c.headers $c.body
    $txid = if ($r.body -and $r.body.PSObject.Properties['transaction_id']) { $r.body.transaction_id } else { '' }
    $st = if ($r.body -and $r.body.PSObject.Properties['status']) { $r.body.status } else { '' }
    Write-Output ("[{0}] {1} | 기대 {2} | 실제 HTTP {3} {4} {5}" -f $c.id, $c.what, $c.expect, $r.status, $txid, $st)
    $results += [ordered]@{ id = $c.id; case = $c.what; expected = $c.expect; http_status = $r.status; response = $r.body; sent_at = (Get-Date).ToString('o') }
}

if ($Fill -gt 0) {
    $ids = @()
    for ($i = 1; $i -le $Fill; $i++) {
        $r = Send-Payment @{ 'X-API-Key' = $key; 'Idempotency-Key' = [guid]::NewGuid().ToString() } $normal
        $ids += $r.body.transaction_id
    }
    Write-Output ("[D07] 정상 결제 {0}건 추가 / added: 거래 {1} ~ {2}" -f $Fill, $ids[0], $ids[-1])
    $results += [ordered]@{ id = 'D07'; case = "정상 결제 $Fill 건 추가"; transaction_ids = $ids; sent_at = (Get-Date).ToString('o') }
}

$path = Join-Path $PSScriptRoot "11-payment-checks-$stamp.json"
[IO.File]::WriteAllText($path, ($results | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding $false))
Write-Output "저장 / saved: $path"

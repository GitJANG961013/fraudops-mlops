# 정상 샘플(원본 3350152)과 고위험 샘플(원본 3343244)을 결제 API로 한 건씩 보낸다.
# Sends one normal (source 3350152) and one high-risk (source 3343244) sample to the payment API.
# - 입력 / Input: samples\*.json, API 주소(환경변수 FRAUDOPS_API_ORIGIN 또는 입력), 결제 테스트 키(실행 시 입력, 저장 안 함 / typed at runtime, never saved)
# - 출력 / Output: 08-payment-<이름>-<시각>.json
# 실행 / Run: powershell -ExecutionPolicy Bypass -File .\send_payment_samples.ps1
$ErrorActionPreference = 'Stop'
$api = if ($env:FRAUDOPS_API_ORIGIN) { $env:FRAUDOPS_API_ORIGIN } else { Read-Host 'API 주소 / API address (예: http://<팀 LAN 테스트 서버>:8000)' }
$sec = Read-Host '결제 테스트 키' -AsSecureString
$key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
foreach ($s in @(@{ name = 'normal'; file = 'request_with_identity.json' }, @{ name = 'high-risk'; file = 'request_high_risk.json' })) {
    $row = Get-Content -Raw -Encoding UTF8 (Join-Path $PSScriptRoot "samples\$($s.file)") | ConvertFrom-Json
    $features = @{}
    foreach ($p in $row.PSObject.Properties) {
        if ($p.Name -notin @('TransactionID', 'TransactionAmt', 'isFraud', 'label_status')) { $features[$p.Name] = $p.Value }
    }
    $body = @{ amount = [math]::Round([double]$row.TransactionAmt, 6); currency = 'USD'; features = $features } | ConvertTo-Json -Depth 5 -Compress
    $headers = @{ 'X-API-Key' = $key; 'Idempotency-Key' = [guid]::NewGuid().ToString() }
    try {
        $r = Invoke-RestMethod -Method Post -Uri "$api/transactions" -Headers $headers -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
        $out = [ordered]@{ sent_at = (Get-Date).ToString('o'); sample = $s.name; source_transaction_id = $row.TransactionID; api = "$api/transactions"; response = $r }
        $json = $out | ConvertTo-Json -Depth 6
        $path = Join-Path $PSScriptRoot "08-payment-$($s.name)-$stamp.json"
        [IO.File]::WriteAllText($path, $json, (New-Object Text.UTF8Encoding $false))
        Write-Output "[$($s.name)] 원본 $($row.TransactionID) -> transaction_id $($r.transaction_id), status $($r.status), score $($r.risk_score)"
    } catch {
        Write-Output "[$($s.name)] 실패: $($_.Exception.Message)"
    }
}

<#
개발 서버 실행: 관리자 API·결제 API 주소와 키를 묻고 npm run dev 실행 / Start the dev server with API addresses and keys
- 입력 / Input: 관리자 API 주소, 결제 API 주소, 결제 테스트 키, 모의 인증 시연 키, 이메일 시연 토큰 (키는 화면에 안 보임)
- 출력 / Output: http://localhost:5173 개발 서버. 키는 이 창의 환경변수에만 있고 파일·브라우저에 남지 않음
실행 / Run: powershell -ExecutionPolicy Bypass -File .\run-dev.ps1
#>
function Read-Secret([string]$label) {
  $s = Read-Host -AsSecureString $label
  $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
  try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
}
$admin = Read-Host '관리자 API 주소 / Admin API (예: http://<팀 LAN 테스트 서버>:8000)'
$pay = Read-Host '결제 API 주소 / Payment API (비우면 관리자 주소와 같음, 모의 점수 서버는 :8010)'
$env:FRAUDOPS_API_ORIGIN = $admin
$env:FRAUDOPS_PAY_ORIGIN = if ($pay) { $pay } else { $admin }
$env:FRAUDOPS_PG_KEY = Read-Secret '결제 테스트 키 / Payment test key (비우면 결제 화면 사용 안 함)'
$env:FRAUDOPS_PASS_DEMO_KEY = Read-Secret '모의 인증 시연 키 / PASS demo key (비우면 인증 결과 버튼 사용 안 함)'
$env:FRAUDOPS_EMAIL_DEMO_TOKEN = Read-Secret '이메일 시연 토큰 / Email demo token (이메일 인증 서버가 아니면 비움)'
Set-Location $PSScriptRoot
npm run dev

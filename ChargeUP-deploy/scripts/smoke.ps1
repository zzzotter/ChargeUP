param(
    [string]$BaseUrl = "http://127.0.0.1:8080"
)

$ErrorActionPreference = "Stop"
$failed = 0

function Check([string]$Name, [scriptblock]$Action) {
    try {
        $result = & $Action
        Write-Host ("[PASS] {0} {1}" -f $Name, $result) -ForegroundColor Green
    } catch {
        $failed++
        Write-Host ("[FAIL] {0} -> {1}" -f $Name, $_.Exception.Message) -ForegroundColor Red
    }
}

Check "web 首页" {
    $r = Invoke-WebRequest -UseBasicParsing "$BaseUrl/" -TimeoutSec 15
    if ($r.StatusCode -ne 200) { throw "HTTP $($r.StatusCode)" }
    if ($r.Content -notmatch "ledger-guard") { throw "首页内容异常" }
    "HTTP 200"
}

Check "health" {
    $r = Invoke-RestMethod "$BaseUrl/api/v1/health" -TimeoutSec 10
    if ($r.status -ne "ok") { throw "status=$($r.status)" }
    "status=ok timezone=$($r.timezone)"
}

Check "分类列表" {
    $r = Invoke-RestMethod "$BaseUrl/api/v1/categories" -TimeoutSec 10
    if ($null -eq $r.Count -and $null -eq $r) { throw "返回为空" }
    "count=$($r.Count)"
}

foreach ($path in @("/transactions?page=1&pageSize=1", "/wardrobe-items?page=1&pageSize=1", "/purchase-intents?page=1&pageSize=1")) {
    Check "API $path" {
        $r = Invoke-RestMethod "$BaseUrl/api/v1$path" -TimeoutSec 10
        if ($null -eq $r.total) { throw "缺少 total" }
        "total=$($r.total)"
    }
}

Check "settings.modules" {
    $r = Invoke-RestMethod "$BaseUrl/api/v1/settings" -TimeoutSec 10
    if ($null -eq $r.modules) { throw "缺少 modules" }
    "wardrobe=$($r.modules.wardrobe) intents=$($r.modules.intents) feedback=$($r.modules.feedback)"
}

if ($failed -gt 0) {
    Write-Host "`n$failed 项失败，请查看 README §3 排查。" -ForegroundColor Red
    exit 1
}

Write-Host "`n全部通过：$BaseUrl" -ForegroundColor Green
exit 0
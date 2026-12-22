#Requires -Version 5.1
<#
.SYNOPSIS
  在当前用户 Startup 目录写入 ecommerce-center-8768.cmd。默认不执行。

.DESCRIPTION
  本脚本只安装启动项，不会改数据库。生产若要把 SHOP_INTEL_DB_PATH 指向正式库，
  必须另开变更并由人工确认。示例默认指向说明文字，不自动改正式库。

.PARAMETER DbPath
  可选。写入启动命令的 SHOP_INTEL_DB_PATH。留空则启动脚本只提示人工确认，不写死正式库路径。

.PARAMETER DisableWorker
  若指定，启动时设置 SHOP_INTEL_DISABLE_WORKER=1。
#>
param(
  [string]$DbPath = "",
  [switch]$DisableWorker
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$startup = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup"
$target = Join-Path $startup "ecommerce-center-8768.cmd"

if (-not (Test-Path $startup)) {
  throw "Startup folder not found: $startup"
}

$dbLine = if ($DbPath) {
  "set SHOP_INTEL_DB_PATH=$DbPath"
} else {
  "REM 请人工确认 SHOP_INTEL_DB_PATH。验收与日常重启应指向拷贝库，不要默默指向 data\shop_intel.sqlite3"
}

$workerLine = if ($DisableWorker) { "set SHOP_INTEL_DISABLE_WORKER=1" } else { "REM set SHOP_INTEL_DISABLE_WORKER=1" }

@"
@echo off
cd /d "$root"
$dbLine
$workerLine
python -m app.main
"@ | Set-Content -Path $target -Encoding ASCII

Write-Host "Wrote $target"
Write-Host "未自动启动服务。确认库路径后再登录或手动运行该 cmd。"

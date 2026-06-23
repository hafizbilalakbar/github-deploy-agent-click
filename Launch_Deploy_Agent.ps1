#Requires -Version 5.0
# GitHub Deployment Agent v2.0 - Web UI Launcher

$Host.UI.RawUI.WindowTitle = "GitHub Deployment Agent v2.0"
$Host.UI.RawUI.BackgroundColor = "Black"
$Host.UI.RawUI.ForegroundColor = "Green"
Clear-Host

Write-Host ""
Write-Host "  ╔══════════════════════════════════════════════╗" -ForegroundColor Cyan
Write-Host "  ║                                              ║" -ForegroundColor Cyan
Write-Host "  ║     GITHUB DEPLOYMENT AGENT v2.0             ║" -ForegroundColor Cyan
Write-Host "  ║     Standalone Web UI — No Backend Needed    ║" -ForegroundColor Cyan
Write-Host "  ║                                              ║" -ForegroundColor Cyan
Write-Host "  ╚══════════════════════════════════════════════╝" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Opening GitHub Deployment Agent in your browser..." -ForegroundColor Green
Write-Host ""
Write-Host "  Requirements:" -ForegroundColor Yellow
Write-Host "    - Google Chrome, Firefox, or Edge" -ForegroundColor White
Write-Host "    - A GitHub Personal Access Token (classic)" -ForegroundColor White
Write-Host "      with repo, workflow scopes" -ForegroundColor White
Write-Host "    - Your project folder ready to deploy" -ForegroundColor White
Write-Host ""
Write-Host "  This is a 100% client-side application." -ForegroundColor Cyan
Write-Host "  Your token is sent only to api.github.com over HTTPS." -ForegroundColor Cyan
Write-Host ""

$htmlPath = Join-Path -Path $PSScriptRoot -ChildPath "github_deploy_agent.html"
Start-Process $htmlPath

Write-Host "  If the browser didn't open, navigate to:" -ForegroundColor Yellow
Write-Host "  $htmlPath" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Press any key to exit..." -ForegroundColor DarkGray
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")

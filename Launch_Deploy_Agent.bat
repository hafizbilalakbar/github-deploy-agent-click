@echo off
title GitHub Deployment Agent v2.0 — Web UI
cd /d "F:\Agent"
color 0A
cls
echo.
echo   ╔══════════════════════════════════════════════╗
echo   ║                                              ║
echo   ║     GITHUB DEPLOYMENT AGENT v2.0             ║
echo   ║     Standalone Web UI — No Backend Needed    ║
echo   ║                                              ║
echo   ╚══════════════════════════════════════════════╝
echo.
echo   Opening GitHub Deployment Agent in your browser...
echo.
echo   Requirements:
echo     - Google Chrome, Firefox, or Edge
echo     - A GitHub Personal Access Token (classic)
echo       with repo, workflow scopes
echo     - Your project folder ready to deploy
echo.
echo   This is a 100%% client-side app.
echo   Your token is sent only to api.github.com over HTTPS.
echo.
start "" "github_deploy_agent.html"
echo.
echo   If the browser didn't open, navigate to:
echo   F:\Agent\github_deploy_agent.html
echo.
echo   Press any key to exit...
pause >nul

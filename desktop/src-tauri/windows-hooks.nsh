; After installing or upgrading: if this PC was already set up (state.json exists), keep "mine at sign-in"
; pointing at the installed app. A GUI upgrade runs the old uninstaller first, which removed that entry.
; Up to 2.1.5 the personal build ran a copy at %LOCALAPPDATA%\SIWORLD Miner\SIWORLD-Nancy.exe. An update started
; from that copy would start the copy again (old code) and keep the old version running. So: end and delete the
; copy here and start the installed app instead (only the window/tray app; mining runs in WSL and is not touched).
!macro NSIS_HOOK_POSTINSTALL
  ${If} ${FileExists} "$LOCALAPPDATA\SIWORLD Miner\state.json"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "SIWORLD Miner" '"$INSTDIR\${MAINBINARYNAME}.exe" --background'
  ${EndIf}
  ${If} ${FileExists} "$LOCALAPPDATA\SIWORLD Miner\SIWORLD-Nancy.exe"
    nsExec::Exec 'taskkill /F /IM SIWORLD-Nancy.exe'
    Pop $0
    Sleep 1000
    Delete "$LOCALAPPDATA\SIWORLD Miner\SIWORLD-Nancy.exe"
    ${If} ${Silent}
      Exec '"$INSTDIR\${MAINBINARYNAME}.exe" --background'
    ${EndIf}
  ${EndIf}
!macroend

; Removing the app also removes its sign-in entry and the old personal-build copy (SIWORLD-Nancy.exe, used
; up to 2.1.5). Mining data and the wallet backup folder are kept. To stop mining, use "移除" inside the app.
!macro NSIS_HOOK_PREUNINSTALL
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "SIWORLD Miner"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\RunOnce" "SIWORLD Miner Setup"
  nsExec::Exec 'taskkill /F /IM SIWORLD-Nancy.exe'
  Pop $0
  Delete "$LOCALAPPDATA\SIWORLD Miner\SIWORLD-Nancy.exe"
!macroend

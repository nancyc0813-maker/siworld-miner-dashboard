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
; up to 2.1.5). A real uninstall (Settings -> Apps) then runs the app once with --uninstall, the same clean-up as
; "移除" inside the app: stop mining, remove the CPU temperature component (one administrator prompt; a "No" does not
; stop the uninstall, the app then tells the user how to remove it later) and give .wslconfig back. Mining data and
; the wallet backup folder are kept.
; NOT when an upgrade replaces this version: the new installer runs this uninstaller in place (from $INSTDIR, with
; /UPDATE when it was started with /UPDATE); a real uninstall runs from a copy in the temp folder.
!macro NSIS_HOOK_PREUNINSTALL
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "SIWORLD Miner"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\RunOnce" "SIWORLD Miner Setup"
  nsExec::Exec 'taskkill /F /IM SIWORLD-Nancy.exe'
  Pop $0
  Delete "$LOCALAPPDATA\SIWORLD Miner\SIWORLD-Nancy.exe"
  ${If} $UpdateMode <> 1
  ${AndIf} $EXEDIR != $INSTDIR
  ${AndIf} ${FileExists} "$INSTDIR\${MAINBINARYNAME}.exe"
    ; an update check left armed (update-guard.ps1 ended early, e.g. killed) would start PowerShell at the next sign-in
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\RunOnce" "SIWORLD Miner Update Check"
    ; the running window/tray app would otherwise keep WSL busy or start the miner again
    nsExec::Exec 'taskkill /F /IM ${MAINBINARYNAME}.exe'
    Pop $0
    StrCpy $1 ""
    ${If} ${Silent}
      StrCpy $1 " --quiet"
    ${EndIf}
    ExecWait '"$INSTDIR\${MAINBINARYNAME}.exe" --uninstall$1'
  ${EndIf}
!macroend

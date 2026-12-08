; Removing the app also removes its sign-in entry. Mining data and the wallet backup folder are kept.
!macro NSIS_HOOK_PREUNINSTALL
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "SIWORLD Miner"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\RunOnce" "SIWORLD Miner Setup"
!macroend

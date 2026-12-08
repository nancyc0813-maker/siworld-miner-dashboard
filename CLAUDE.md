# CLAUDE.md

Read and follow [AGENTS.md](AGENTS.md) literally. In particular: never read, print or handle wallet files, recovery words, passwords or keys
yourself; only the public `sivf1…` address may be used by you, and only if the human provides it; ask before admin/root/reboot; verify every
SHA-256 and abort on mismatch.

Product decision by the owner (2026-12-07): the **desktop app** (`desktop/`) creates the user's wallet automatically on the user's own PC with
the official, integrity-checked SIWORLD wallet engine, and saves the words, password and encrypted backup to `%USERPROFILE%/SIWORLD 錢包備份` (not the OneDrive-synced Documents)
for the user. That is app code running for the user; it does not change the rules above for AI agents. Never add any code that sends those
files or values anywhere, and never preset a payout address in public builds.

## 擁有者 Nancy 的工作規則（每個任務開工前先讀，每則回覆送出前逐條對照）

1. **數字和狀態當下查**：寫進回覆的數字、設定、狀態，一律當場重查（她電腦的儀表板 `/api/snapshot`、官方 API、原始碼），不用之前查過的舊值或印象。
2. **說完成要附證據**：「好了、修好、沒問題」前要實際跑過、看到結果；沒試的直接寫「還沒試」，別人轉述的寫「未驗證（轉述）」。
3. **動她的東西先問**：刪檔、改設定、停或重啟礦工、發布、花錢之前，先問她、等她說好。
4. **查到問題當下就說**：檢查時看到任何不合理的數字（例如執行緒遠低於建議值），立刻提出，不能看到不講。
5. **回覆短**：繁體中文，先講結果，3～5 行；最後一行附「提示檢查」：這次有沒有做到 1～4 條，沒做到就寫出來。

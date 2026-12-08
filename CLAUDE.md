# CLAUDE.md

Read and follow [AGENTS.md](AGENTS.md) literally. In particular: never read, print or handle wallet files, recovery words, passwords or keys
yourself; only the public `sivf1…` address may be used by you, and only if the human provides it; ask before admin/root/reboot; verify every
SHA-256 and abort on mismatch.

Product decision by the owner (2026-12-07): the **desktop app** (`desktop/`) creates the user's wallet automatically on the user's own PC with
the official, integrity-checked SIWORLD wallet engine, and saves the words, password and encrypted backup to `%USERPROFILE%/SIWORLD 錢包備份` (not the OneDrive-synced Documents)
for the user. That is app code running for the user; it does not change the rules above for AI agents. Never add any code that sends those
files or values anywhere, and never preset a payout address in public builds.

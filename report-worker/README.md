# Problem-report receiver

Cloudflare Worker (`worker.js`) + D1 database (`schema.sql`) on the project owner's Cloudflare account
(nancy.c0813@gmail.com). It receives the anonymous problem reports described in `siwdash/report.py` and
answers with the report interval (Worker variable `INTERVAL`, seconds).

* Worker name: `siwdash-report`, D1 binding `DB` -> database `siwdash-reports`, variable `INTERVAL=300`,
  cron trigger once a day (cleanup: 14 days of history, installs silent for 30 days).
* No IP address is stored. Body size is capped at 4 KB. One write per report, a history row only on a
  problem or once an hour.
* Read the data in the Cloudflare dashboard: D1 -> siwdash-reports -> Console, e.g.
  `SELECT dash, count(*), sum(bad) FROM latest WHERE ts > unixepoch() - 86400 GROUP BY dash;`

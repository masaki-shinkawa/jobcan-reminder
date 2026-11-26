# Jobcan reminder

- Purpose: remind one user about missing attendance punches on their private LAN/VPN.
- Linux owns Jobcan credentials, attendance reads, workday decisions and FCM sends.
- Mac/Android call the API; offline failures are silent, never queue missed actions.
- All times are Asia/Tokyo. Defaults: 09:55, 10:05, 16:55, 17:05; weekdays excluding Japanese holidays and approved full-day leave.
- Notification delivery is at most once per device and slot, retained in SQLite.
- Never infer selectors or attendance from page-wide substring matches. Verify today's date, workday/leave designation, and exact current-state text. Unknown data suppresses notification.
- This version reads attendance and opens Jobcan for manual punching. Do not add automatic punching without a separate explicit requirement.
- Do not log credentials, raw browser exceptions, FCM tokens or authenticated HTML. Do not commit .env, service account keys, config/jobcan.json, or google-services.json.
- Run `python3 -m unittest discover -s tests -v` after behavior changes. Test against fakes/local fixtures, never real punches.
- Deploy one Uvicorn worker; SQLite is durable. Linux Compose uses host networking, binds a selected LAN address, and ignores proxy headers.
- Mac and Android native runtime behavior requires actual-device verification. Never report it as verified based only on server tests.

# ジョブカン打刻忘れ通知 0.1.0

Ubuntuで打刻状況を確認し、MacとAndroidへ通知する個人用アプリです。
Mac/AndroidにはジョブカンのID・パスワードを持たせず、LinuxのAPIを利用します。

## 今回の実装と現在地

| 項目 | 状況 |
|---|---|
| Linux API・認証・接続元CIDR制限 | 実装、APIテスト済み |
| 土日祝・休暇・打刻済み・不明状態の通知抑止 | 実装、判定テスト済み |
| 端末ごとの重複防止、再起動後も履歴保持 | SQLiteで実装、テスト済み |
| Macのログイン時自動起動・通知 | ソース作成、Mac実機未確認 |
| Androidの登録画面・FCM受信・通知タップでジョブカンを開く | ソース作成、APKビルド・実機未確認 |
| FCM送信 | 実装、送信失敗時の再送抑止を偽物の送信器で検証。実配信未確認 |
| ジョブカンのログイン・打刻状態取得 | Playwright接続アダプター作成。実画面のセレクター設定・接続検証が必要 |
| Ubuntuへの設置 | 未実施。Docker環境はこの作成環境になくビルド未確認 |

**初期状態では実際の打刻状況を取得せず、通知も送りません。**
`JOBCAN_PROVIDER=unconfigured` から実画面設定後に切り替えます。
通知後の打刻はジョブカン画面で行います。NFC打刻、全アプリ終了時の退勤候補検知は今後の対応です。

## 通知ルール

- 日本時間の9:55・10:05：未出勤なら出勤通知。
- 16:55・17:05：勤務中なら退勤通知。
- 同じ端末・同じ時刻枠の通知は一度だけ。前後の時刻枠は別の確認です。
- 土日、日本の祝日、終日休暇、`config/schedule.json` の `days_off` は通知しません。
- 当日の日付・勤務日区分・現在の状態を確認できない場合も通知しません。半休など未対応の区分は不明扱いです。
- 時刻枠は各時刻から60秒間のみ。再接続や再起動後に過去の通知を出しません。
- Macは20秒間隔で問い合わせ。AndroidはFCM受信後にLAN APIでその時点の条件を確認します。VPN未接続時は無反応です。
- API失敗時の要求保留・失敗した通知イベントの自動再送は行いません。後の時刻枠の確認は独立して動きます。
- 状態キャッシュは最大8秒。読み取り中の追加要求は待機せず503です。ジョブカンの応答遅延やOSの通知制限により通知が届かない場合があります。

## Ubuntuサーバーの準備

Python 3.12以上、Docker EngineとComposeプラグインを使用します。
展開した `jobcan-reminder` ディレクトリで実行してください。

```bash
python3 configure.py --lan-ip 192.168.1.100 --allow-cidr 192.168.1.0/24
docker compose up -d --build
```

IPは設置するUbuntuの実際のアドレスに合わせます。上記は例です。
`.env` はランダムAPIトークン付きで生成され、既存ファイルを上書きしません。
Mac/Androidの登録には同ファイルの `API_TOKEN` を使います。

Linuxのhost networkingを利用して接続元IPを保持し、指定したLANアドレスだけで待ち受けます。
ルーターで8080番をポート転送せず、Ubuntuのファイアウォールでも許可するLAN/VPN範囲だけを通してください。
VPNから使う場合は、そのVPNのプライベートアドレス範囲を `ALLOWED_CIDRS` にカンマ区切りで追加します。
公開IP、`0.0.0.0/0`、IPv6全体の許可は設定エラーになります。リバースプロキシは前提にしていません。
HTTP接続はLAN/VPN内に限定しています。APIトークンもLAN内を通るため、信頼できるネットワークで利用してください。

## ジョブカン実画面への接続

1. `config/jobcan.example.json` を `config/jobcan.json` にコピーします。
2. ご自身の画面でログイン入力欄・ログインボタン・認証後の目印・勤怠ページURL・当日の日付・勤務日/休暇区分・勤務状態の要素を確認し、全ての `REPLACE` 値を置き換えます。
3. `state_text` と `day_type_text` を画面に表示される文字列に完全一致させます。`date_format` には年を含む日付書式を指定します。
4. `.env` に `JOBCAN_EMAIL`・`JOBCAN_PASSWORD` を設定し、`JOBCAN_PROVIDER=playwright` に変更します。会社IDなどが必要なログイン方式なら `login_fields` に追加し、参照する環境変数も設定します。
5. `docker compose up -d --force-recreate` で設定を反映します。
6. `/v1/status` で実際の勤務状態・当日の日付と一致することを確認してから常用します。

セレクターは推測値を同梱していません。ジョブカンは契約・管理者設定によって打刻画面が異なるため、利用中のページでの確認が必要です。
勤務状態だけでは有給休暇を判定できない場合に備え、当日の勤務日/休暇区分の要素も必須です。
両方を同じページで取得できない画面構成では、アダプターの画面移動処理を追加してください。
毎回新しいブラウザーコンテキストでログインし、Cookieや認証HTMLは保存しません。
MFAや追加の認証画面が必要な場合は、この版のログイン処理を調整する必要があります。

## Macへの導入

MacにPython 3.12以上をインストールして、展開したソースで実行します。

```bash
python3 clients/macos/install.py
```

API URLとAPI_TOKENを入力します。トークンはMacのキーチェーンに保存します。
LaunchAgentを登録してすぐ起動し、次回以降のユーザーログイン時にも起動します。
通知が表示されない場合はmacOSの通知設定・集中モードを確認してください。
この版のMac通知は確認を促す通知です。ブラウザーのジョブカン画面から打刻してください。

停止と削除：

```bash
launchctl bootout gui/$(id -u) "$HOME/Library/LaunchAgents/jp.local.jobcan-reminder.plist"
rm "$HOME/Library/LaunchAgents/jp.local.jobcan-reminder.plist"
```

## Android・FCMの準備

1. Firebaseでプロジェクトを作り、Androidアプリ `jp.local.jobcanreminder` を登録します。
2. `google-services.json` を `clients/android/app/` に置きます。
3. Android Studioで `clients/android` を開きます。JDK17・Android SDK35・Gradle8.11.1を使用します。Gradleのwrapperバイナリは同梱していないため、必要なら `gradle wrapper --gradle-version 8.11.1` で生成します。
4. アプリをビルドして端末へインストールし、通知を許可します。
5. LAN/VPN接続中にアプリへAPI URL・API_TOKENを入力して「保存して端末登録」を押します。
6. Firebaseのサービスアカウント鍵をサーバーの `secrets/firebase-service-account.json` に置き、適切なファイル権限を設定します。コンテナーのUID10001が読み取れる必要があります。
7. 同じFirebaseプロジェクトでFCM HTTP v1を有効化し、`.env` を `FCM_ENABLED=true` に変更してサービスを再作成します。

FCMは表示用のnotification payloadを送らず、TTL=0のdataメッセージでイベントIDだけを送ります。
受信アプリがAPIへ接続でき、通知枠が有効で、未打刻が確認できた場合だけローカル通知を表示します。
オフライン時のFCMイベントは保管されず、アプリ側も後から再取得しません。
FCMトークン更新時に端末登録を一度試みます。VPN未接続などで失敗した場合は、接続後に登録ボタンを押してください。

## デモと検証

実サイトに接続しない確認には `.env` に以下を設定します。

```dotenv
JOBCAN_PROVIDER=demo
DEMO_STATE=not_started
```

通知時刻を `config/schedule.json` で近い時刻に変更してサービスを再作成すると、対象の平日に「デモ」表記で確認できます。
退勤確認のデモでは `DEMO_STATE=working` を使います。確認後は実設定へ戻してください。
祝日判定は `jpholiday` を使います。長期運用では公式祝日の公表・制度変更に合わせて依存パッケージを見直してください。

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python3 -m unittest discover -s tests -v
```

今回の作成環境ではPython 3.12.14で29件のテストが成功しました。
Uvicornの実プロセスをループバックで起動し、認証付きhealth・未設定時のunknown応答も確認しました。
初回設定ファイルの権限0600、トークンの非表示、既存設定の上書き拒否も確認しています。
実ジョブカン・Firebase実配信・Mac実機・Androidビルド/実機・Dockerビルドは未検証です。

## API

全APIに `Authorization: Bearer <API_TOKEN>` が必要です。許可CIDR以外は403です。

| メソッド | パス | 内容 |
|---|---|---|
| GET | `/health` | 稼働・接続モード |
| GET | `/v1/status` | 当日の打刻状態 |
| POST | `/v1/devices` | `device_id`, `platform`, Androidのみ `fcm_token` を登録 |
| DELETE | `/v1/devices/{device_id}` | 端末削除 |
| POST | `/v1/reminders/claim` | `device_id`, 任意の `event_id`。通知対象なら200、対象外/取得済みなら204 |

通知履歴は受け取りを確定する時点で記録します。受信直後の端末停止などで表示されなかった場合も再送しません。
履歴・端末情報はDockerの `state` ボリュームに保存します。`docker compose down -v` はそれらを削除するため、通常停止には `docker compose down` を使います。

## 参照した公式情報

- [ジョブカン PCマイページの打刻方法](https://jobcan.zendesk.com/hc/ja/articles/201204675)
- [Playwright Python Locator](https://playwright.dev/python/docs/api/class-locator)
- [Firebase Python Admin SDK](https://firebase.google.com/docs/reference/admin/python/firebase_admin.messaging)
- [AndroidのFCM受信](https://firebase.google.com/docs/cloud-messaging/android/receive-messages)
- [AGP 8.9の対応Gradle・JDK](https://developer.android.com/build/releases/agp-8-9-0-release-notes)
- [jpholiday](https://github.com/Lalcs/jpholiday)

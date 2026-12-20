# DOLPHIN｜Meta公式APIでフィードを投稿する

**状態：公開サイトとは分離した導入用コードです。認証未設定・自動実行無効。Instagram／Facebookには一度も送信していません。**

## 対象と費用

- 確認済みの公演告知を DOLPHIN の Instagram フィード（dolphin_kanazawa）と Facebook ページ（586660311198862）に、JPEG 1枚と承認された文面で掲載します。ストーリーズ、広告、未承認の告知、公開済み投稿の削除は対象外です。
- Meta公式APIを使用し、Metricoolや有料の中継サービスは不要です。GitHub Actionsを使う場合はGitHub Free の既存無料枠内だけで実行します。実際の残り枠を確認し、利用上限を0円に設定・維持できない場合は定期実行を有効にしません。枠が尽きると処理が停止する運用です。
- GitHub Actionsは正確な時刻を保証しません。毎時13分の定期処理例を用意していますが、既定ではコメントアウトしています。設定された時刻より前に投稿せず、遅れて起動して期限を過ぎた告知も投稿しません。厳密な定刻が必要な場合は別途、無料枠と実際に使える起動手段を確認します。

## 一度だけ行う設定

1. DOLPHINが所有する**非公開**GitHubリポジトリに、このフォルダーを `ops/meta-feed/` として配置してください。公開ホームページのリポジトリには未発表の文面・キュー・認証情報を置きません。`workflow.template.yml` を非公開リポジトリの `.github/workflows/dolphin-meta-feed.yml` にコピーします。
2. Meta for Developers で Instagram API with Facebook Login と Facebook Pages API を使える自社アプリを設定してください。FacebookページとInstagramプロアカウントを連携し、各アカウントへのアクセス、アプリの役割と公開状態、必要なアクセスレベルをMetaの画面で確認します。代表的な許可は `pages_show_list`（取得時）、`pages_read_engagement`、`pages_manage_posts`、`instagram_basic`、`instagram_content_publish`。実際に許可できるかは対象アプリの画面が正です。
3. 自社ページ用の **Page Access Token** を取得し、非公開GitHubリポジトリの Settings → Secrets and variables → Actions → Secrets に `META_PAGE_ACCESS_TOKEN` として保存してください。**チャット、コミット、実行時の入力、スクリーンショットにトークンを載せないでください。** Actions の Variables に `META_IG_USER_ID` と、アプリが対応する `META_GRAPH_VERSION`（Meta公式資料の例は `v27.0`）を設定します。最初の確認が済むまで `META_PUBLISH_ENABLED` は未設定にします。
4. 非公開リポジトリに `meta-feed-journal` ブランチを一度だけ作り、以降は削除・巻き戻しをしないでください。`queue/` とは別です。APIがリポジトリの非公開状態とブランチを確認できない場合、投稿を停止します。起動ユーザーのメタ情報や未発表文面を実行ログに出しません。

## 最初の1公演を試す

1. 公式イベントURL、公開可能なサイト上のJPEG画像（差し替えないファイル名、8MB以下）、最終文面、配信先、公開可能な日時、公開期限を照合します。画像のSHA-256を算出して、承認された版だけを送信します（例：`sha256sum flyer.jpg`）。公開ページのURLとJPEGの内容を配信直前にも確認します。JPEGとイベントページをライブ検証できない場合は止まります。
2. `queue.example.json` を参考に、承認の記録があるものだけ `queue/<ファイル名>.json` に保存します。`approvalRef` は確定版を承認したメッセージ等の参照で、`approved` を `true` に変更できるのは承認確認後だけです。日時は `+09:00` を付け、期限は公演終了日を待たず当日の開演前などに設定します。通常告知は `announcement`、別途承認された訂正・再告知だけ `correction-1` のような別枠にします。既存投稿を最初に各SNSで確認し、既に公開された同一告知はこのキューに入れません。
3. Actionsの「DOLPHIN Meta feed publisher」から `dry_run` とキューファイル名を指定します。ファイル名だけが起動入力です。文面やトークンは入力しません。`dry_run` はMetaに一切アクセスしません。`publish` の前に請求設定、アカウント、承認を確認して `META_PUBLISH_ENABLED=yes` を設定します。**時刻が来ており、期限前で、既存投稿なしと確認できた同じ1公演だけ**を `publish` で検証し、両チャネルの投稿URLを確認します。
4. 1公演の実運用まで確認後、使える無料枠を確認して毎時処理のコメントを外せます。その後はDot側で個々の承認済みキューファイルを書くだけで、PCを触らず次の実行で処理します。**現在のGitHubコネクターには手動起動機能がないため、自動起動にはこの定期設定が必要です。** プライベートリポジトリへの接続と実運用の通知設定はまだ行っていません。GitHubの失敗通知、またはDotが実行結果を確認する仕組みは有効化時に合わせて確認します。

## 再実行と復旧

- 投稿ごと・配信先ごとの送信前記録を、既存SHAによる競合チェック付きで別ブランチに保存します。状態は `in_flight` → `accepted`（Meta ID取得）→ `verified`（Metaで投稿URL確認）です。一度開始した配信先は、応答が途切れても自動再投稿しません。他の配信先は独立です。
- `accepted` でURLが未確認の場合は、同じファイルを `verify_only` で開けば、再投稿せず確認だけを行います。`in_flight` の場合は、先にInstagram／Facebookの自社フィードで対象がすでに公開されていないか確認します。公開された場合は新しいキューを作らず、承認版と一致するMeta IDを担当者が証跡と一緒に照合してください。未公開と確定した場合も、元記録を消すことはせず、再送は別の訂正枠として明示的に承認し直します。障害が起きたらまず `META_PUBLISH_ENABLED` を `no` にできます。
- 期限後の公開は行いません。普通の再実行は、成功済みのURLを返すか、確認の必要を知らせるだけです。予約ツールで既に予約した同一告知を並行実行しないでください。

## テスト

`node --test ops/meta-feed/publisher.test.mjs`（Node.js 20以降）。権限認証・公開・失効トークンの実機確認は未実施。擬似応答で媒体ごとの送信、重複抑止、期限、対象アカウント照合、障害復旧などを確認します。

公式資料：[Meta Instagram API（Facebook Login）](https://www.postman.com/meta/instagram/documentation/6yqw8pt/instagram-api)・[Meta Page Photos](https://developers.facebook.com/docs/graph-api/reference/page/photos/)・[GitHub Actionsの費用](https://docs.github.com/en/billing/managing-billing-for-your-products/managing-billing-for-github-actions/about-billing-for-github-actions)・[実行時刻の制約](https://docs.github.com/en/actions/using-workflows/events-that-trigger-workflows#schedule)

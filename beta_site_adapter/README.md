# BetaSiteAdapter

既存のついたて将棋サンプルbotを `https://beta.tsuitate.info` のランダムマッチへ接続する、ローカル常駐用のadapterです。

adapter自体はローカルで動作します。指し手生成は次のどちらかを選択できます。

- `local`: このリポジトリの `app/lambda_bot/strategy.py` を直接呼ぶ
- `lambda`: AWS Lambdaへデプロイ済みの既存WebhookをHMAC署名付きで呼ぶ

## セットアップ

リポジトリルートで仮想環境を作成します。

```bash
python3.12 -m venv .venv-adapter
source .venv-adapter/bin/activate
pip install -r beta_site_adapter/requirements.txt
```

`local` モードでは、同じ仮想環境へOS・CPUに合う `tsuitate_bindings` もインストールしてください。ビルド方法はルートの `README.md` を参照してください。

環境変数例は `.env.example` にあります。APIトークンやWebhook Secretをファイルへ保存する場合は、Git管理対象にしないでください。

## localモード

```bash
export TSUITATE_BOT_TOKEN='tsb_...'
export TSUITATE_STRATEGY_MODE='local'
python -m beta_site_adapter
```

`app/lambda_bot/strategy.py` と最適化済み設定ファイルを直接読み込みます。Lambdaは不要です。

## lambdaモード

```bash
export TSUITATE_BOT_TOKEN='tsb_...'
export TSUITATE_STRATEGY_MODE='lambda'
export TSUITATE_LAMBDA_ENDPOINT='https://...cloudfront.net/webhook/...'
export TSUITATE_LAMBDA_WEBHOOK_SECRET='...'
export TSUITATE_LAMBDA_BOT_ID='登録したbotId'
python -m beta_site_adapter
```

`TSUITATE_LAMBDA_WEBHOOK_SECRET` には、Lambdaの `WEBHOOK_SECRET` と同じ値を指定します。`TSUITATE_LAMBDA_BOT_ID` はLambdaがDynamoDBの対局状態を識別するために必須です。adapterは現行dispatcherと同じ `timestamp + "." + rawBody` のHMAC-SHA256署名を付けます。

## 動作

- 接続後、自動でランダムマッチのキューへ参加します。
- `PlayerView` からSFENと局面履歴を組み立てます。`local` モードでは毎回すべての局面履歴と `game` を戦略へ渡します。`lambda` モードでは初回は全履歴と `game`、2回目以降は `basePly` と追加局面だけを渡します。
- 指し手生成の入力は標準出力ではなく、対局ごとに
  `beta_site_adapter/logs/<gameId>.jsonl` へ記録します。先頭行には
  `gameId`、`color`、`number`、`game` を、その後の各行には手順の数値順に
  並べた `positions` の前回保存時からの差分だけを記録します。`local` モードで
  戦略へ全履歴を渡す場合も、ログには未保存の手数だけを書き込みます。
- 既存戦略のCSA指し手をUSIへ変換して送信します。
- 反則ackを履歴へ追加し、同じ反則手を避けて再思考します。
- 切断後はSocket.IOで再接続し、`game:sync` で局面を取り直します。
- 終局後は20秒待って再びキューへ参加します。
- Ctrl-Cを押した時点で対局中の場合は、新しい対局への参加だけを停止します。
  現在の対局では、それまでどおり相手の着手を受け取り、botの思考と指し手送信を
  継続し、`game:end` を確認した時点で終了します。対局中でなければそのまま
  終了します。

対局中の履歴はメモリ上に保持します。同じプロセスでのSocket.IO再接続時は `game:sync` で継続できます。adapterプロセス自体を対局中に終了すると、保持していた `gameId` と履歴を失うため、その対局への自動復帰はできません。

# ついたて将棋 サンプル bot on AWS Lambda

ついたて将棋ビューワーの bot を AWS CloudFront + WAF + Lambda として実装する最小テンプレートです。

Lambda は dispatcher から `your_turn` リクエストを受け取り、HMAC 署名を検証してから、bot の指し手を `move` として返します。
現在の局面は `positions` の最新 SFEN から取得します。

## 準備

Python 3.12 のほか、AWS CDK、AWS CLI、Node.js/npm が必要です。  
AWSアカウントの認証設定、cdk bootstrap などを事前に行う必要があります（[参考](https://dev.classmethod.jp/articles/aws-cdk-environment-setup-for-beginners/)）。  
この README に記載しているコマンドは、主に macOS / Linux 向けです。Windows の方は適宜読み替えてください。

このサンプルでは、ついたて将棋のエンジンとして[こちら](https://github.com/tsuboshun/tsuitate-shogi-crates)のライブラリを使用しています。Lambda Linux/arm64 向けの wheel は上記レポジトリの `scripts/build_py_game_lambda_wheel.sh` により作成できます。作成された `target` フォルダをこちらのルートフォルダ直下に配置してください。

Lambda に deploy する wheel と、ローカルでテストを実行する wheel は別物です。

- deploy 用: Lambda と同じ Linux/arm64 / Python 3.12 向け wheel が必要です。macOS / Windows / x86_64 Linux で作った通常の wheel は Lambda arm64 では動きません。
- ローカルテスト用: 自分の PC の OS / CPU / Python に合う wheel をインストールします。`tests/unit/test_strategy.py` は `tsuitate_bindings` を import するため、未インストールだと失敗します。

ローカルで `tsuitate_bindings` を使う場合は、`tsuitate-shogi-crates/tsuitate_bindings/` フォルダで以下を実行してください。

```bash
pip install maturin
python -m maturin develop
```

## デプロイ方法

ルートフォルダ直下 `target/wheels` に Lambda と同じ CPU architecture / Linux 向けの `tsuitate_bindings` wheel を配置してから deploy します。この CDK Stack は、`arm64` / Python 3.12 の Lambda 実行環境向けに作成しています。

配置例:

```text
tsuitate_sample_bot/
  target/
    wheels/
      tsuitate_bindings-...-linux_aarch64.whl
  app/
    app.py
    cdk.json
```

```bash
cd app
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`WebhookPath` は Webhook Secret とは別のランダムな値にしてください。macOS / Linux では以下のように生成できます。

```bash
openssl rand -hex 16
```

`WebhookSecret` は必須パラメータです。ついたて将棋ビューワーへの登録前は本物の Secret がまだないため、初回 deploy では仮の値を使います。このとき、あとで使い続ける `WebhookPath` も同時に指定してください。

```bash
cdk deploy \
  --parameters WebhookSecret=temporary-secret-before-registration \
  --parameters WebhookPath=/webhook/<上で生成したランダム値>
```

deploy 後に出力される `BotEndpointUrl` を bot の `endpoint` として、[こちら](https://tsuitateviewer.web.app/bot)のページからついたて将棋ビューワーに登録します。

登録時に表示される Webhook Secret を使用して、同じ `WebhookPath` のまま再度 deploy します。Webhook Secret はあとから再表示できないので、安全な場所に控えてください。

```bash
cdk deploy \
  --parameters WebhookSecret=<ついたて将棋ビューワーで返されたwebhookSecret> \
  --parameters WebhookPath=/webhook/<初回deployと同じランダム値>
```

以下は必須ではないですが、セキュリティを高めるための推奨手順です。

deploy 後、AWS のコンソール上 CloudFront から `BotCloudFrontDomainName` の distribution を Free plan (CloudFront Free flat-rate plan) に紐づけます。

Free plan 紐づけ後、plan 側で関連付けられた AWS WAF WebACL に以下の rule を設定してください。  
CDK で独自 WebACL を作ると Free plan に紐づけられないため、これらの rule は AWS コンソール上の plan 側 WebACL で管理します。

| Name | Action | 条件 |
| --- | --- | --- |
| `RateLimitByIp` | Block | Rate-based rule。Aggregate は Source IP、5 分間あたり `1000` requests。 |

AWSリソースを一通り削除するには、以下のコマンドを実行します。

```bash
cdk destroy
```

Free plan への紐づけを行った場合は、エラーになる場合があります。  
そのときは、AWS コンソールの CloudFormation のページから再度スタックの削除をお願いします。

## テスト

CDK template のテストのみ実行する場合:

```bash
cd app
pip install pytest
pytest tests/unit/test_app_stack.py
```

bot の指し手生成も含めてテストする場合は、ローカル環境に合う `tsuitate_bindings` wheel を先にインストールしてから実行してください。

```bash
cd app
pip install pytest
pytest
```

## パラメータ

- `WEBHOOK_SECRET`: ついたて将棋ビューワーで一度だけ返されるシークレット。CDK の `WebhookSecret` パラメータから設定されます。
- `MAX_BODY_BYTES`: 受け付ける request body の最大バイト数。未指定時は `128 * 1024`。
- `WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS`: HMAC timestamp の許容秒数。未指定時は `300`。
- `ReservedConcurrency`: Lambda の同時実行数上限。未指定時は `2`。非常時は `0` に変更すると停止できます。
- `WebhookPath`: bot 登録に使う webhook path。HMAC secret とは別のランダム値を指定してください。Free plan 側 WebACL でも同じ path だけを許可してください。

## dispatcher からのリクエストモデル

Headers:

```http
Content-Type: application/json
X-Tsuitate-Bot-Id: {botId}
X-Tsuitate-Timestamp: {unixSeconds}
X-Tsuitate-Signature: sha256={hexHmac}
x-amz-content-sha256: {hexSha256OfBody}
```

Body:

```ts
type BotTurnRequest = {
  type: "your_turn";
  requestId: string;
  gameId: string;
  color: "b" | "w";
  number: number;
  ply: number;
  deadlineMs: number;
  positions: Record<string, {
    sfen: string;
    fouls?: { b: number; w: number };
    times?: { b: number; w: number };
    byoyomiActive?: { b: boolean; w: boolean };
    lastMove?: string;
    lastInfo?: number;
    lastCapture?: string;
    wasPromotion?: boolean;
  }>;
  game: {
    type: string;
    param: string;
    requiredPlayers: { b: number; w: number };
  };
};
```

パラメータの意味:
- `number`: 同じ色の中で何番目の参加者かを表す 0 始まりの番号。リレー形式の場合のみ 1 以上になり得る。
- `ply`: 初期盤面を 0 とした手数。反則手も手数に含める。
- `deadlineMs`: 何ミリ秒以内にレスポンスを返す必要があるか。これを超えると投了したとみなされる。
- `positions`: `ply` 文字列をキーにした局面履歴
- `sfen`: そのレコード時点で bot から見えている局面
- `fouls`: 残り反則数
- `times`: 残り時間
- `byoyomiActive`: 秒読みに入ったか
- `lastMove`: 直前手。CSA 形式。
  - 例: `+7776FU`
  - 相手の `lastMove` はマスクされたものが送られる。基本は `+0000ZZ` / `-0000ZZ` で、`lastCapture` がある場合のみ `+0076ZZ` のように移動先のマスが開示される。
- `lastCapture`: 直前手で獲得した駒。CSA 形式。例: `FU`
- `lastInfo`: 直前手の情報。王手・反則判定に使う。値の意味は以下の通り。

```text
INFO_NONE = 0
INFO_FOUL = 1
INFO_FOUL_UNDER_CHECK = 2
INFO_CHECK = 3
INFO_CHECKMATE = 4
```

- game.type: `ついたて` | `ついたて5五` | `ついたてリレー` | `カスタム` のいずれか
- game.param: ゲームのパラメータ。`game.type` が `カスタム` のときはここから初期盤面などの設定を読み取る必要がある。パラメータの記法は、ついたて将棋ビューワーを参照のこと。
- game.requiredPlayers: プレイヤー数。リレー形式の場合のみ 2 以上になり得る。

## 検証とレスポンス

- HMAC署名を検証する。
- timestampが5分以上ずれているリクエストを拒否する。
- `positions` などを読む。
- 指し手を `move` として返す。

### bot のレスポンス例

```json
{
  "move": "+7776FU"
}
```

### HMAC検証手順

1. raw request bodyを取得する。
2. `X-Tsuitate-Timestamp` を取得する。
3. 現在のtimestampと `WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS` 以上ずれている場合は拒否する。
4. `timestamp + "." + rawBody` に対してHMAC-SHA256を計算する。
5. `X-Tsuitate-Signature` と定数時間比較する。
6. 検証に失敗したらHTTP 401または403を返す。

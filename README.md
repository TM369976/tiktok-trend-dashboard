# TikTok Trend Radar 📈

FastAPI + WebSocket + SQLite + APScheduler で作る、TikTokトレンドリサーチの
リアルタイムダッシュボード（ダミーデータ版）。

## 機能

- **リアルタイム更新** — WebSocket で全クライアントへスナップショットをプッシュ
- **SQLite 履歴管理** — トレンド動画 / ハッシュタグ / 楽曲をスナップショット単位で保存
- **自動更新** — APScheduler が 15 分ごとにダミーデータを生成・配信
- **美しい UI** — ダークテーマ、ランク変動（▲▼）アニメーション、ライブ接続インジケータ
- **REST API**

| メソッド | パス | 説明 |
|---|---|---|
| GET  | `/api/videos`                  | トレンド動画一覧（最新スナップショット） |
| GET  | `/api/hashtags`                | トレンドハッシュタグ一覧 |
| GET  | `/api/sounds`                  | トレンド楽曲一覧 |
| GET  | `/api/hashtags/{name}/history` | あるハッシュタグの推移履歴 |
| GET  | `/api/stats`                   | 集計値（最終更新・累計再生・スナップショット数） |
| POST | `/api/refresh`                 | 手動で即時更新 |
| WS   | `/ws`                          | リアルタイム配信 |

すべてのリスト系エンドポイントは `?limit=N` に対応。

## セットアップ

```bash
cd tiktok-trend-dashboard
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

ブラウザで http://127.0.0.1:8000 を開く。

## 実データ（TikTokAPI.store）に切り替える

日本・商用OK・申請不要の非公式API [TikTokAPI.store](https://tiktokapi.store/) を使います。
無料枠（100 req/日）で実質$0から運用できます。

```bash
cp .env.example .env
# .env に TIKTOK_API_KEY=sk_live_... を記入
source .venv/bin/activate
python tiktok_client.py    # ← まずキー単体でレスポンスを確認（推奨）
uvicorn main:app --reload
```

- `.env` に **TIKTOK_API_KEY** があると、起動時・スケジューラ更新時に実データを取得します
  （画面右上のバッジが `LIVE · TikTok API` に変化）。
- キーが無い／API失敗時は自動でデモデータにフォールバック（アプリは止まりません）。
- 動画行クリックで **実際のTikTok動画が埋め込み再生**されます（ライブ時のみ）。

### セットアップ手順
1. [tiktokapi.store](https://tiktokapi.store/) でサインアップ（無料・カード不要）
2. ダッシュボードで **API キー（`sk_live_...`）** を発行し `.env` に貼り付け
3. `python tiktok_client.py` で疎通確認（`TIKTOK_DEBUG=1` でレスポンス構造を出力）

> エンドポイントは `/api/v1/feed`（`region` / `count` パラメータ）で検証済み。
> 仕様変更時は `.env` の `TIKTOK_TRENDING_PATH` で差し替え可能。

### 仕組みと設計方針
非公式APIはレスポンス形が変わりやすいので、**1つのトレンドエンドポイントだけに依存**し、
取得した動画から以下をローカル集計して導出します:
- 再生数でランキング → トレンド動画
- ハッシュタグ（`text_extra` / `challenges` / `hashtag_names`）を集計 → トレンドハッシュタグ
- `music` を集計 → トレンド楽曲（曲名・アーティスト付き）

> パーサは TikTok生JSON（aweme形式）とフラット形式の両方に対応する防御的実装。
> 万一フィールド名が違っても `TIKTOK_DEBUG=1` で実際のキー名を確認して `tiktok_client.py`
> の `_pick(...)` に追記すれば対応できます。
>
> ⚠️ TikTokAPI.store は**非公式スクレイパー**です。TikTok規約上はグレーで、
> 仕様変更・ブロックのリスクがあります。規約クリーンを最優先するなら公式 Creative Center を検討してください。

### コスト感（このアプリの使用量）
15分更新＝96回/日と軽量なため:
- **無料枠（100 req/日）にほぼ収まる → 実質 $0**
- 超える場合も無制限プラン **$29/月** で足ります

## 構成

```
tiktok-trend-dashboard/
├── main.py            # FastAPI アプリ / WebSocket / スケジューラ / REST
├── database.py        # SQLite スキーマ・クエリ（スナップショット履歴）
├── data_generator.py  # ドリフトするダミーデータ生成（フォールバック用）
├── tiktok_client.py   # TikTokAPI.store クライアント（実データ取得・防御的パーサ）
├── static/index.html  # WebSocket フロントエンド（動画埋め込み再生対応）
├── .env.example       # APIキー設定テンプレート
├── requirements.txt
└── trends.db          # 初回起動時に自動生成
```

## 動作の仕組み

1. 起動時に DB を初期化し、最初のスナップショットを生成（画面が空にならないよう）。
2. APScheduler が 15 分間隔で `scheduled_refresh()` を実行。
3. 新スナップショットを SQLite に追加 → 接続中の全 WebSocket へ配信。
4. フロントは前回ランクと比較し、▲▼ の変動バッジとフラッシュ表示を更新。

> 本物の TikTok API は使用していません。`data_generator.py` を実 API 呼び出しに
> 差し替えれば、そのまま本番データ化できます。

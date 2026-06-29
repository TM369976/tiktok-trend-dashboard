# Railway デプロイ手順

このアプリは常時起動プロセス（WebSocket + APScheduler）なので Railway で全機能そのまま動きます。
リポジトリ・設定ファイルは準備済みです。以下のどちらかで進めてください。

---

## 設定する環境変数（共通・必須）

Railway の **Variables** に以下を設定します（`.env` はリポジトリに含まれないため、ここで設定）。

| 変数 | 値 | 用途 |
|---|---|---|
| `TIKTOK_API_KEY` | `sk_live_...`（あなたのキー） | TikTokAPI.store 認証 |
| `TIKTOK_REGION` | `JP` | 対象国 |
| `TIKTOK_COUNT` | `30` | 取得件数 |
| `TIKTOK_TRENDING_PATH` | `feed` | エンドポイント |
| `DB_PATH` | `/data/trends.db` | ※Volume使用時のみ（履歴永続化） |

> `PORT` は Railway が自動で渡すので設定不要。

---

## 方法A: GitHub + ダッシュボード（CLI不要・推奨）

1. GitHub で空のリポジトリを作成（例: `tiktok-trend-dashboard`）
2. このフォルダから push:
   ```bash
   cd /Users/user/tiktok-trend-dashboard
   git remote add origin https://github.com/<あなた>/tiktok-trend-dashboard.git
   git push -u origin main
   ```
3. [railway.app](https://railway.app/) → **New Project** → **Deploy from GitHub repo** → このリポジトリを選択
4. **Variables** に上表の環境変数を追加
5. （任意・履歴を残すなら）**Data** → **Add Volume** → Mount path を `/data` に設定し、`DB_PATH=/data/trends.db` を追加
6. **Settings** → **Networking** → **Generate Domain** で公開URLを発行
7. 完了。`https://<生成されたドメイン>` で開く

---

## 方法B: Railway CLI

1. CLI をインストール（このMacには未導入）:
   ```bash
   bash <(curl -fsSL https://railway.com/install.sh)
   ```
2. ログイン（ブラウザが開く・あなたのアカウントで認証）:
   ```bash
   railway login
   ```
3. プロジェクト作成 & デプロイ:
   ```bash
   cd /Users/user/tiktok-trend-dashboard
   railway init          # 新規プロジェクト名を入力
   railway up            # このフォルダをそのままデプロイ
   ```
4. 環境変数を設定:
   ```bash
   railway variables --set "TIKTOK_API_KEY=あなたのキー" \
                     --set "TIKTOK_REGION=JP" \
                     --set "TIKTOK_COUNT=30" \
                     --set "TIKTOK_TRENDING_PATH=feed"
   ```
5. （任意）Volume を追加して履歴を永続化:
   ```bash
   railway volume add --mount-path /data
   railway variables --set "DB_PATH=/data/trends.db"
   ```
6. 公開ドメインを発行:
   ```bash
   railway domain
   ```

---

## 注意点

- **レプリカは1のまま**（`railway.json` で `numReplicas: 1`）。APScheduler はプロセス内常駐なので、
  複数レプリカにすると更新ジョブが多重実行されます。
- **Volume 未設定でも動きます**が、再デプロイ毎に SQLite がリセットされ履歴が消えます。
  履歴を残したいなら Volume + `DB_PATH` を設定してください。
- **公開URLは誰でもアクセス可能** → あなたの API キー枠（100 req/日）を他人が消費し得ます。
  限定公開にしたい場合は簡易認証を追加できます（別途対応可）。
- WebSocket は Railway が HTTPS/wss を自動対応するので、フロント側の変更は不要です。

## Backend Server

### SSLでWebSocketサーバーを起動するための準備

**Homebrewでmkcertをインストール**

```bash
brew install mkcert
```

**公開鍵と秘密鍵作成**

```bash
mkdir config
mkdir config/ssl
mkcert -key-file config/ssl/key.pem -cert-file config/ssl/cert.pem localhost 127.0.0.1 ::1
```


**Windowsに証明書を読み込ませる**
```powershell
certutil.exe -user -addstore root "$(wslpath -w "$(mkcert -CAROOT)/rootCA.pem")"
```
※wslpathなどが解決できない場合は直接WSLのディレクトリを指定してもよい

### 起動

- 起動コマンド例:

```bash
uv run uvicorn main:app --port 8080 --ssl-keyfile config/ssl/key.pem --ssl-certfile config/ssl/cert.pem
```

- デフォルトで `0.0.0.0:8080` で FastAPI + WebSocket サーバーが立ち上がります。
- サーバー側で 60 FPS のゲームループを持ち、受信したキー入力状態からプレイヤー位置を更新します。

- 必要に応じてポートを変更したい場合は環境変数 `PORT` を指定した `uvicorn` 実行などで上書きしてください。


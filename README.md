# いえみちAIチャット

富樫家通との対話を通じて地域の歴史を学ぶWebアプリの公開用ソースです。Reactで会話とふりがなを表示し、PythonサーバーがSQLiteの資料検索とSarashinaへの問い合わせを担当します。

## このリポジトリに含むもの

- `togashi-talk/` に画面、配信サーバー、ランキング、知略タクティクス、刹那の居合勝負があります。
- `Togashi-LLM/` に資料の登録・検索、回答生成、出典確認の処理があります。
- `examples/demo.json` は検索の動作確認用に創作した架空の展示室の案内です。歴史資料は同梱していません。

実際の書籍・Web資料・OCR本文、画像、索引、資料に固有の引用文照合ルール、授業の検証記録は公開版の対象外です。元の実験環境と同じ回答は再現できません。人物の立ち絵やモデルは同梱せず、代わりに図案を表示します。専用音声と3Dゲーム「加賀の陣」も既定で無効です。

## 資料検索だけを試す

WindowsのPowerShell 7で、リポジトリのルートから実行します。動作確認環境はPython 3.13、Node.js 24です。SQLiteのFTS5が必要です。

```powershell
python -B -X utf8 prepare_demo.py
python -B -X utf8 .\Togashi-LLM\main.py find "星あかり文庫"
```

最初のコマンドは、空の `Togashi-LLM/data/` にサンプルと索引を一度だけ作成します。すでに資料がある場合は上書きしません。2番目のコマンドで「青い風車」を含む案内が見つかれば、APIキーなしで検索できています。

自分の資料を使う場合は、利用できる範囲を確認した文章を、サンプルと同じ項目で `Togashi-LLM/data/knowledge.jsonl` にUTF-8で保存します。各行にJSONオブジェクトを1件ずつ書き、idは重複させません。更新後は `python -B -X utf8 .\Togashi-LLM\main.py build` で索引を作り直してください。PDFやWeb資料の取り込みには `python -m pip install -r .\Togashi-LLM\requirements.txt` で追加のライブラリを用意します。

## チャットを起動する

1. 上記の手順で検索データを用意します。
2. `Togashi-LLM/env.local.example` を同じフォルダの `env.local` にコピーし、コピー先の `SARASHINA_API_KEY=` の右側に自分のキーを設定します。見本は空欄のままにしてください。
3. 次のコマンドを実行し、[ローカルのチャット](http://127.0.0.1:8767/) を開きます。終了は Ctrl+C です。

```powershell
Set-Location .\togashi-talk
npm ci
$env:TOGASHI_WEB_SEARCH = '0'
.\start-rag.ps1 -NoVerification
```

質問・履歴や検索結果の一部は回答生成のため外部AIサービスに送られます。上の設定では一般質問のWeb検索を無効にしています。外部サービスに送信できない資料や個人情報は入力しないでください。

## テスト

`togashi-talk/` で依存パッケージを用意してから実行します。

```powershell
npm test -- --watchAll=false --runInBand
python -B -X utf8 -m unittest discover -s server
python -B -X utf8 -m unittest discover -s ../Togashi-LLM/tests
```

## 公開前の確認

`.gitignore` は公開対象のソースと設定のみを許可します。追加したファイルが表示されないときは `git check-ignore -v -- ファイル名` でルールを確認してください。資料、APIキー、生成物を強制追加しないでください。

```powershell
git diff --cached --stat
python -B check_public.py
git diff --cached
```

リポジトリのルートで実行します。検査対象は次のコミットに入るファイルです。除外対象の混入、空欄以外のキー設定、秘密情報らしき文字列などを検出します。著作権や再配布の許可、過去のコミットは判定しません。コード内の引用、テストデータ、追加素材は差分でも確認してください。

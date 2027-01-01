# いえみちAIチャット

石川県野々市市にゆかりのある武将、富樫家通（とがし いえみち）と会話ができるWebアプリです。

若い世代にも富樫家のことを楽しみながら知ってもらいたいと思い、大学の授業でチームを組んで制作しました。

## Sarashinaについて

家通との会話には、SB Intuitionsが開発している日本語の大規模言語モデル（LLM）[Sarashina](https://www.sbintuitions.co.jp/blog/entry/2024/07/26/150005)を使用しています。簡単にいうと、皆さんが入力した質問を読んで、家通の返事を考えてくれるAIです。

例えば「家通のお父さんはどんな人？」と質問すると、まずアプリが登録済みの資料から家通の父親について書かれている部分を探します。次に、その文章と質問を一緒にSarashinaに送り、回答を作ってもらいます。このように、質問に関係する資料を探し、その内容をもとにAIが回答する仕組みをRAGといいます。

回答を作った後は、資料の内容と合っているかどうかをSarashinaで一文ずつ確認しています。回答の下にある「調べた本や資料を見る」から、どの資料のどの部分を参考にしたのかも確認できます。

また、せっかく家通と会話ができるので、[話し方](Togashi-LLM/persona.py)も少し工夫しました。一人称は「僕」にして、先ほどの質問であれば「僕のお父さんはね……」といった感じで、家通本人が目の前の小学生に話しかけるように設定しています。

### Sarashinaのモデルの使い分け

このアプリでは、家通と会話をする際に、Sarashinaのモデルを3つ使い分けています。

例えば、先ほどの質問に対して、家通が「僕のお父さんは優しい人だったよ」と答えたとします。会話としては自然ですが、仮に資料にお父さんの名前しか書かれていなければ、優しい人だったかどうかまでは分かりません。

そこで、資料をもとに回答の下書きを作るモデルと、その内容を資料と照らし合わせるモデルを分けました。

| モデル名 | このアプリでの使い方 |
| --- | --- |
| `sarashina3-nano` | 質問に関係する資料を読んで、回答の下書きを作ります。資料を調べる必要がある質問かどうかの判断にも使っています。 |
| `sarashina3.2-mini-thinking` | 下書きを一文ずつ資料と照らし合わせ、確認できた内容を家通の口調に直します。雑談のときの返事もこのモデルが考えています。 |
| `sarashina3-guard` | 皆さんが入力した質問や家通の返事に、有害な表現が含まれていないかを確認します。 |

このほかに、[main.py](Togashi-LLM/main.py) からコマンドで資料を検索する場合は、以下の2つも使えます。

- `sarashina3-embedding` は、質問と資料の文章を数値に変換し、使っている言葉が違っても意味が近い文章を探せるようにします（`prepare` で資料を数値化した後、`ask` に `--semantic` を付けます）。
- `sarashina3-rerank` は、検索で見つかった資料を読み比べ、質問に関係の深いものから順に並べ直します（`ask` に `--rerank` を付けます）。

「プロジェクトの始め方」の手順では、パソコン内のデータベースをそのまま検索するので、この2つは使用しません。

## GitHubで公開しているものについて

**著作権や素材の再配布条件の関係で、実際にアプリで使用しているデータの一部はGitHubにpushしていません。**

- RAGで使用した書籍やWebサイトの資料、そこから読み取った文章、検索用のデータベース
- 富樫家通の立ち絵、2.5D・3Dモデル、テクスチャなどの画像
- 家通の声を再現するための音声データや音声合成モデル

そのため、公開版では家通の代わりにマークが表示されます。家通の声での読み上げと、3Dゲーム「加賀の陣」も無効にしています。「知略タクティクス」と「刹那の居合勝負」は遊べます。

資料検索の仕組みを試せるように、架空の展示室「星あかり文庫」の案内を[サンプル](examples/demo.json)として用意しました。富樫家に関する資料や、その資料の記述を照合する処理の一部は含めていないため、授業で使用したときと同じ回答は再現できません。

## プロジェクトの始め方

WindowsのPowerShell 7での手順です。動作確認にはPython 3.13とNode.js 24を使用しました。

- **資料検索だけ試したい方**は、手順2まで進めてください。必要なのはPython（SQLiteのFTS5対応）のみです。
- **家通とチャットしたい方**は、Pythonに加えてNode.jsとSarashinaのAPIキーを用意し、手順4まで進めてください。

### 1. プロジェクトをダウンロードする

GitHubの「Code」から「Download ZIP」を選択し、ダウンロードしたZIPファイルを展開してください。展開後、`README.md` と `prepare_demo.py` があるフォルダをPowerShell 7で開きます。

Gitを使う場合は、以下のコマンドでもダウンロードできます。

```powershell
git clone https://github.com/SlytherinMiffy/iemichi-ai-chat.git
cd iemichi-ai-chat
```

ここからは、すべて同じフォルダで実行してください。

### 2. サンプルの資料を検索してみる（APIキー不要）

まずは、資料を登録して検索用のデータベースを作成します。初回のみ実行してください。

```powershell
python -B -X utf8 prepare_demo.py
```

次に、「星あかり文庫」で検索してみます。

```powershell
python -B -X utf8 .\Togashi-LLM\main.py find "星あかり文庫"
```

検索結果に以下の文章が表示されれば成功です。

> 星あかり文庫は、検索の動作を確認するための架空の展示室です。入口の合言葉は「青い風車」です。

すでに `Togashi-LLM/data/` にファイルがある場合は、上書きを防ぐためにサンプルの作成が中止されます。以前サンプルを作成した方は、検索のコマンドから試してください。

### 3. SarashinaのAPIキーを設定する

まだAPIキーをお持ちでない方は、[Sarashinaの公式ガイド](https://docs.sarashina.ai/introduction)の「1. API キーの取得」を参考に、APIキーを発行してください。

以下のコマンドで設定ファイルの見本をコピーし、メモ帳で開きます。すでに `env.local` がある場合は、そのまま開きます。

```powershell
if (!(Test-Path .\Togashi-LLM\env.local)) {
    Copy-Item .\Togashi-LLM\env.local.example .\Togashi-LLM\env.local
}
notepad .\Togashi-LLM\env.local
```

`SARASHINA_API_KEY=` の右側にご自身のAPIキーを貼り付けて保存してください。APIキーは1つあれば動作するので、2つ目以降は空欄のままで大丈夫です。

> APIキーを書き込むのは `env.local` だけです。`env.local.example` はGitHubに公開されるので、空欄のままにしてください。

### 4. アプリを起動する

```powershell
$env:TOGASHI_WEB_SEARCH = '0'
.\togashi-talk\start-rag.ps1 -NoVerification
```

初回は必要なパッケージのインストールと画面のビルドを行うため、少し時間がかかります。PowerShellにURLが表示されたら、ブラウザで [http://127.0.0.1:8767/](http://127.0.0.1:8767/) を開いてください。

ニックネームを入力し、「チャットを始める」を押すと家通と会話ができます。アプリを終了するときは、PowerShellで `Ctrl + C` を押してください。

> この手順ではWeb検索をオフにしています。回答を生成する際は、質問や会話履歴、検索した資料の一部がSarashinaに送信されます。個人情報や外部に送信できない資料は使用しないでください。

### 2回目以降の起動方法

画面のプログラムを変更していなければ、`README.md` があるフォルダで以下のコマンドを実行するだけで起動できます。

```powershell
$env:TOGASHI_WEB_SEARCH = '0'
.\togashi-talk\start-rag.ps1 -NoVerification -SkipBuild
```

画面を変更した場合は、手順4のコマンドでビルドし直してください。

## 自分の資料を使う場合

ご自身で用意した資料を使う場合は、AIサービスへの送信も含め、利用できる範囲を事前に確認してください。

[サンプル](examples/demo.json)と同じ項目を用意し、`Togashi-LLM/data/knowledge.jsonl` にUTF-8で保存してください。サンプルのJSONは読みやすいように改行していますが、`knowledge.jsonl` では**資料1件につき1行**で記載します。

```json
{"id":"demo-002","title":"星あかり文庫の開館日","kind":"利用案内","text":"星あかり文庫は毎週土曜日に開館します。","source_title":"動作確認用の架空の案内"}
```

資料ごとに異なる `id` を付け、追加・変更後に以下のコマンドで検索用のデータベースを更新します。

```powershell
python -B -X utf8 .\Togashi-LLM\main.py build
```

PDFやWebサイトから資料を取り込む場合は、以下のコマンドで必要なライブラリをインストールしてください。

```powershell
python -m pip install -r .\Togashi-LLM\requirements.txt
```

## プロジェクト構成

| フォルダ | 内容 |
| --- | --- |
| [togashi-talk](togashi-talk/) | Reactで作成したチャット画面、ふりがな、ミニゲーム、ランキング、配信サーバー |
| [Togashi-LLM](Togashi-LLM/) | Pythonで作成した資料の登録・検索、Sarashinaを使った回答の生成、出典の確認 |
| [examples](examples/) | 資料検索を試すためのサンプル |

## 開発する方へ

<details>
<summary>テストの実行方法</summary>

手順4の初回ビルドが完了したら、以下のコマンドで画面、配信サーバー、回答生成・資料検索の順にテストできます。

```powershell
Push-Location .\togashi-talk
npm.cmd test -- --watchAll=false --runInBand
python -B -X utf8 -m unittest discover -s server
python -B -X utf8 -m unittest discover -s ..\Togashi-LLM\tests
Pop-Location
```

</details>

<details>
<summary>GitHubにpushする前に</summary>

`.gitignore` で資料やAPIキーなどを除外しています。ファイルをステージングした後に、以下のコマンドでコミットする内容を確認してください。

```powershell
git diff --cached --stat
python -B check_public.py
git diff --cached
```

`check_public.py` は、除外対象のファイルやAPIキーらしき文字列などが含まれていないかを確認します。過去のコミットは検査しません。コードやテストに引用した文章、画像などを公開してよいかどうかは、別途確認してください。

追加したファイルがGitに表示されない場合は、`git check-ignore -v -- ファイル名` で除外された理由を確認できます。

</details>

# 生成AIアプリ開発入門 ～OpenAI API活用～

OpenAI APIでできることを、Google Colabで実行しながら試す教材です。Pythonの基本文法が分かれば、入力・API呼び出し・結果の表示を順に追える構成にしています。

| 教材 | 試せること | 使用モデル |
| --- | --- | --- |
| 第2章 Chat Completions | 質問、指示の変更、要約、会話履歴、トークン、チャットアプリ | `gpt-6-luna` |
| 第3章 画像生成_GPTImage | 日本語からの画像生成、保存、マスク編集 | `gpt-image-2.6-flare` |
| 第3章 Text-to-speech | 文章の読み上げ、要約の読み上げ | `gpt-realtime-2.1-mini` |
| 第4章 Embedding | 意味の近い文章の検索、グループ分け、分類、レシピ検索 | `text-embedding-3-small`など |

## Colabでの使い方

1. GitHubで各ノートブックを開き、先頭の「Open In Colab」を押します。
2. Colabの左側の鍵マークから、シークレット`OPENAI_API_KEY`を登録してアクセスを許可します。
3. 上から順に実行します。必要なパッケージは最初のセルでインストールし、必要なデータはその場でGitHubからダウンロードします。
4. 入力文、モデル名、プロンプトを変えて結果を比べてみてください。APIの利用には料金がかかります。
5. 演習では`TODO`の行を完成させます。対応する解答・参考ノートブックで完成例を確認できます。

各ノートブックは単独で実行できます。第2章の「履歴の参照」は、同じノートブックの「履歴の保存」を実行してから試してください。

## コードの構成

- 各ノートブックに、認証・API呼び出し・結果の表示を直接記載しています。
- APIキーはColab Secretsから読み込み、環境変数を通じてアプリにも渡します。
- モデル名はAPI呼び出しに直接記載しています。文章生成はChat Completions APIです。
- 例外処理、独自の設定管理、ローカル環境との切り替え、リトライ、データのハッシュ検査などは省いています。
- トークンの例では、短い入力文を`tiktoken`で概算します。実際のAPI利用量は応答の`usage`で確認します。
- 音声だけは受信の手順が複数あるため、ノートブック内のセルで`speech.py`を作成します。関数の全コードをその場で確認できます。

## Streamlitアプリ

`%%writefile app.py`のセルでアプリを保存し、その直後の起動セルでColab内に表示します。アプリを書き換えたら起動セルを再実行してください。起動セルはそのまま使う準備用コードです。

Colabの[ポート表示機能](https://github.com/googlecolab/colabtools/blob/main/google/colab/output/_util.py)を使用します。画面が空白の場合は、起動セルを再実行してください。起動ログは`/content/streamlit.log`にあります。

## データと作成したファイル

配布データはリポジトリの`data/`にまとめています。

```text
data/
  走れメロス(青空文庫).txt
  images/                         # 編集する画像とマスク
  embeddings_data/
    fine_food_reviews_1k.csv
    fine_food_reviews_with_embeddings_1k.csv
    157recipes.csv
    157recipes_embedding.csv
```

レビューの埋め込みCSVは`data/embeddings_data/fine_food_reviews_with_embeddings_1k.csv`に配置しています。ノートブックでは`reviews.csv`という短い名前でダウンロードします。

ダウンロードしたデータ、`app.py`、会話履歴、生成画像、音声、レシピの埋め込みは、Colabの`/content`に保存します。必要なファイルはColabの左側のファイル一覧からダウンロードできます。ランタイムを削除すると作成したファイルも消えます。

配布済みの埋め込みと検索文には同じモデルを使用します。レビューCSVにはモデル名がないため、第4章では先頭行の再計算でモデルを照合します。レシピ演習ではその場で`text-embedding-3-small`の埋め込みを作ります。

## 音声について

現行モデルに合わせてRealtime APIを使います。少しずつ届く音声をつなぎ、WAVファイルに保存して再生します。アプリにはAI生成の音声であることを表示します。生成モデルのため、読み上げは原文と完全一致するとは限りません。短い文章から試してください。

## 教材の検証

Colab用コードをローカルで検証するためのテストを`tests/`に置いています。

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

テストではAPIとColabの機能を模擬します。実APIでの生成やColabのブラウザー表示の確認は含みません。

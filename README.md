# 📸 CV-Tool（画像・動画前処理CLIツール）

## 📝 概要

画像・動画の前処理を **YAMLで一括管理して自動実行できるCLIツール**です。    
データセット作成やCV学習用の前処理を効率化します。  

### ✨ 主な機能

* ✂️ Crop（切り抜き）
* 📐 Resize（解像度変更）
* 💡 Brightness（明るさ調整）
* 🎨 Saturation（彩度調整）
* 🔄 Rotate 90°（回転）
* ↔️ Flip（水平・垂直反転）

👉 すべての処理は `config.yaml` でON/OFF管理可能    

---

## 💻 動作環境

* Python 3.11.x
* Python 3.12.x
* Python 3.13.x
* Python 3.14.x
* Python 3.15.x

---

## 🚀 インストール

### 1. 📦 リポジトリ取得

```bash
git clone https://github.com/milkyikevia/cv-tool.git
cd cv-tool
git checkout 1.x
```

### 2. 🧪 仮想環境作成（Conda）

```bash
conda create -n cv-tool python=3.14
conda activate cv-tool
```

### 3. 📚 依存関係インストール

```bash
pip install -r requirements.txt
```

開発（テスト・lint・セキュリティチェック）を行う場合は、開発用の依存関係も入れます。    

```bash
pip install -r requirements-dev.txt
```

---

## 🛠️ 使用方法

本ツールは以下2つのモードをサポートしています：    

* CLIモード（コマンド実行）
* インタラクティブモード（対話式）

---

# 💻 CLIモード

```bash
python main.py [-t {image,i,video,v}] [-p PATH] [-c CONFIG] [-o OUTPUT]
```

### ⚙️ オプション

| オプション | 内容            | デフォルト         |
| ----- | ------------- | ------------- |
| `-t`  | image / video | image         |
| `-p`  | 入力パス          | ./assets      |
| `-c`  | configファイル    | ./config.yaml |
| `-o`  | 出力先           | ./result      |

---

### ▶️ 実行例

#### 画像（単体）

```bash
python main.py -t image -p ./assets/teddybear.jpeg -c config.yaml -o ./result
```

#### 画像（ディレクトリ）

```bash
python main.py -t image -p ./assets/ -c config.yaml -o ./result
```

#### 動画

```bash
python main.py -t video -p ./assets/asakusa.mp4 -c config.yaml -o ./result
```

### 🚦 終了コード

| コード | 意味 |
| --- | --- |
| `0` | すべてのファイルの処理に成功 |
| `1` | 処理に失敗したファイルがある / 対象ファイルが無い / 設定ファイルが不正 / 入力フォルダが出力フォルダと同じ（または中にある） |
| `2` | 入力パスまたは設定ファイルが見つからない / 出力先がフォルダではない |

👉 一部のファイルが失敗しても、残りのファイルは処理されます    

---

# 🖥️ インタラクティブモード

```bash
python main.py --interactive
```

### ⚙️ コマンド一覧

| コマンド                | 説明       |          |
| ------------------- | -------- | -------- |
| `set type <image    | video>`  | データタイプ指定 |
| `set path <path>`   | 入力パス指定   |          |
| `set config <path>` | config指定 |          |
| `set output <path>` | 出力先指定    |          |
| `run`               | 前処理実行    |          |
| `show`              | 設定表示     |          |
| `help`              | ヘルプ      |          |
| `exit`              | 終了       |          |

---

### ▶️ 使用例

```bash
> set type image
> set path ./assets/teddybear.jpeg
> run
> exit
```

* ↑↓キーで過去のコマンドを呼び出せます（履歴は `~/.cv_tool_history` に保存され、次回起動時も使えます）    
* Tabキーでコマンド・オプション・パスを補完できます    

---

## ⚙️ config.yaml（設定例）

各処理は `enabled` でON/OFF制御できます。    

```yaml
image_settings:
  crop:
    enabled: true
    coordinates: [200, 1000, 1600, 2000]  # [左, 上, 右, 下]
  resize:
    enabled: true
    output_size: [1920, 1080]  # [幅, 高さ]
  brightness:
    enabled: false
    factor: 1.2  # > 1: 明るく、< 1: 暗く

video_settings:
  preview: false    # 処理中のプレビュー表示（'q'キーで中断）
  save_video: true  # 処理済み動画を保存
  save_image: true  # フレーム画像を保存
  resize:
    enabled: true
    output_size: [640, 480]
```

👉 有効な処理のみ順番に実行されます（全項目は `config.yaml` を参照）    
👉 処理中は進捗バーが表示されます    

---

## 🔁 処理フロー

基本の実行順：    

```
Crop → Resize → Brightness → Saturation → Rotate → Flip
```

---

## 📂 出力仕様

### 🖼️ 画像

```
photo.jpg → photo_processed.jpg
重複時 → photo_processed_001.jpg
```

* 出力は常に RGB（3チャンネル）で、元の画像と同じ形式で保存します    
* 透過 PNG などの透明な部分は白で塗ってから処理します    
* スマホ写真の向き（EXIF）は反映してから処理します    

### 🎞️ 動画

```
video.mp4 →
video_processed/
├── video_processed.mp4
└── frames/
```

---

## 🧪 テスト

```bash
PYTHONPATH=. python -m pytest test/ -v
```

テストは機能ごとにファイルを分けています。各テストの docstring がテストシナリオ（何を確認しているか）です。    
シナリオの一覧は次のコマンドで表示できます（テストは実行しません）。    

```bash
make scenarios
```

| ファイル | 機能 |
| --- | --- |
| `test/test_effects.py` | 加工（Crop / Resize / Brightness / Saturation / Rotate / Flip） |
| `test/test_config.py` | 設定ファイル（読み込み・値のチェック・知らない項目の警告） |
| `test/test_processing.py` | 画像・動画の処理（ファイル集め・保存・出力名・対応フォーマット） |
| `test/test_run.py` | 実行と結果の判定（成功・失敗の判断） |
| `test/test_cli.py` | コマンドライン（引数・終了コード） |
| `test/test_interactive.py` | 対話式モード（コマンド・Tab 補完・履歴） |
| `test/test_logging.py` | ログ |

---

## 🔍 品質チェック

```bash
make all       # lint + テスト
make coverage  # テストのカバレッジ（どの行がテストされていないか）
make format    # コード整形
make security  # bandit（コードの静的解析）+ pip-audit（依存パッケージの脆弱性）
```

---

## 📏 開発ルール

### 🌱 ブランチ命名

```
種別/Issue番号-内容
```

* feature/ : 機能追加
* fix/ : バグ修正
* hotfix/ : 緊急対応

---

## 🚀 まとめ

* YAMLで前処理を一括管理
* 画像・動画どちらも対応
* CLI / インタラクティブ両対応
* CVデータセット作成を効率化
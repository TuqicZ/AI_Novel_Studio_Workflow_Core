<h1 align="center"><img src="docs/assets/brand-lockup.svg" alt="AI Novel Studio Workflow Core" width="620"></h1>

<p align="center"><strong>小説を、確認しながら制作できる映像ストーリーへ。</strong><br>TXT → Story Bible → ショット構成 → 画像 / 動画 → 音声 → 編集</p>

<p align="center"><a href="README.md">简体中文</a> · <a href="README.en.md">English</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-TW.md">繁體中文</a></p>

<p align="center"><a href="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/stargazers"><img src="https://img.shields.io/github/stars/TuqicZ/AI_Novel_Studio_Workflow_Core?style=social" alt="GitHub stars"></a> <a href="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/actions/workflows/offline-tests.yml"><img src="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/actions/workflows/offline-tests.yml/badge.svg?branch=main" alt="Offline regression tests"></a></p>

<p align="center"><a href="#クイックスタート">クイックスタート</a> · <a href="#デモ素材">デモ素材</a> · <a href="使用手册.md">セットアップ手順</a> · <a href="tests/README.md">テスト</a> · <a href="CONTRIBUTING.md">コントリビュート</a></p>

TXT 形式の小説から、章データ、Story Bible、エピソード脚本、ショットリストを作成し、必要なメディア環境があれば音声付き MP4 まで生成する、ローカルで実行するワークフローです。テキストの整理には GPU は不要です。既存の映像生成設定は主に Windows と AMD/ROCm を想定していますが、実際の動作は GPU、ドライバー、推論環境に依存します。

![小説の整理、演出、メディア生成の流れ](docs/assets/workflow.svg)

## デモ素材

以下はテキストから画像、画像から動画、音声と編集、全工程の動画を掲載するための空き枠です。**実際の生成結果を装った画像は掲載していません。** 対象環境で実行・録画できた後に差し替えてください。

![実際の画像・動画・音声および全工程デモの予約枠](docs/assets/demo-slots.svg)

公開時はプロンプト、モデル/提供元、解像度、GPU、処理時間を併記してください。小説の抜粋やオンライン TTS を含める場合は、権利とデータ送信先を事前に確認してください。

> **ローカルで処理を管理することと、全工程がオフラインで動くことは異なります。** MiniMax と edge-tts はどちらもネットワーク接続が必要です。モデルの初回ダウンロードも同様です。オフラインでテキストを整理する場合は、実行前に `config/settings.json` の `ollama.enabled=false` を設定してください。オフライン回帰テストは実モデルではなく、テスト用の代替実装を使用します。

詳細なセットアップとテスト手順は現在、簡体字中国語のガイドを参照してください。

## 主な機能

- UTF-8、GB18030、BIG5 のテキストを読み込み、主に中国語小説向けの規則で章を分割します。
- ローカルルールで人物、出来事、伏線を抽出し、必要に応じて Ollama で要約を補強します。
- 人物や時系列をまとめた Story Bible とエピソード JSON を出力します。エピソード JSON は `schema_version` を持ち、旧ファイルは読み込み時に正規化され、未対応の新しい版は拒否されます。設定の整合性は利用者による確認が必要です。
- 演出段階でショット、プロンプト、話者、感情、台詞、長さを作成します。
- 別途設定した推論用 Python で SDXL の画像と SVD の動画クリップを生成します。
- MiniMax で音声を合成し、失敗時はオンラインサービスの edge-tts を試します。書籍ごとの音声割り当てを永続化し、手動上書きと CLI の `--voice-override SPEAKER=PROVIDER:VOICE` に対応します。
- FFmpeg で映像と字幕を合成します。CLI と FastAPI の Web 画面を利用できます。
- 生成前に絵コンテを検証し、各段階の状態とフォールバック理由を構造化して返します。フォールバック許可と厳格失敗のポリシーを切り替えられます。

生成器プロトコル、検証、フォールバックの詳細は[動画契約ガイド（簡体字中国語）](docs/video.md)を、静的リソースとルーティング構成は[Web 構成ガイド（簡体字中国語）](docs/web.md)を、設定の読み込みと検証は[設定ガイド（簡体字中国語）](docs/settings.md)を参照してください。

README の翻訳は、画面や章解析の多言語対応を意味しません。日本語を含む中国語以外の小説は、章の認識結果を検証してから利用してください。

## 必要な環境

| 目的 | 必要なもの |
| --- | --- |
| テキスト整理 | Python 3.11 以上、アプリケーション依存パッケージ。Ollama は任意 |
| オフライン回帰テスト | 開発用依存パッケージ。GPU、モデル、FFmpeg は不要 |
| 映像生成 | FFmpeg、モデルと推論環境。オンライン音声サービスは任意 |

既存の SDXL/SVD 連携は ComfyUI ポータブル環境の `python_embeded` を利用します。torch、ROCm/CUDA、diffusers とドライバーの互換性を確認してください。「ポータブル版」という名称だけでは互換性を保証できません。サンプルの Windows パスは、そのままでは他の環境に適用できません。

## クイックスタート

リポジトリのルートで実行します。今回のリファクタリングは開発ブランチにあります。

```bash
git clone https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core.git
cd AI_Novel_Studio_Workflow_Core
git switch ft_20260221_devlop_branch
```

### Windows

```powershell
.\install\01_install_windows.bat
.\start_windows.bat
```

ブラウザーで `http://127.0.0.1:8000` を開きます。インストーラーは `.venv`、アプリの依存パッケージ、SQLite を準備します。GPU ドライバーや全モデルを自動導入するものではありません。

CLI のみを利用する場合：

```powershell
.\.venv\Scripts\python.exe run_workflow.py --input novels/input/demo_novel.txt --episodes 2
.\.venv\Scripts\python.exe run_video.py --episode episodes/book_1_EP001.json
# キャッシュを無視してすべて再生成する場合は --regenerate を追加
```

エピソードには実際に出力されたパスを指定してください。`book_1_EP001.json` は例です。テキスト整理の CLI は `--book-name` と `--author` にも対応します。

### Linux：テキスト整理と開発

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_workflow.py --input novels/input/demo_novel.txt --episodes 2
.venv/bin/python -m uvicorn backend.web.app:app --host 127.0.0.1 --port 8000
```

Ollama を利用しない場合は、実行前に `ollama.enabled` を無効にしてください。CLI のみなら Web サーバーは不要です。この手順は Linux での GPU 映像生成を保証するものではなく、推論環境は別途設定・検証が必要です。

## 設定

実行前に `config/settings.json` を編集してください。実際の認証情報は Git に登録しないでください。

| キー | 内容 |
| --- | --- |
| `ollama.enabled / model` | Ollama による要約の有効化とモデル選択 |
| `workflow.episode_chapters` | 1 エピソードあたりの章数 |
| `tasks.max_workers` | プロジェクトの実行スレッド数。1–8、既定値 1 |
| `tasks.max_queued` | 追加の受付枠。0–128、既定値 16 |
| `tasks.history_limit` | 起動時に保持する終了済みタスク数。0–100000、既定値 500、0 で自動削除なし |
| `video.resolution / fps` | 出力解像度とフレームレート |
| `video.policy` | `degrade`（フォールバック許可）または `strict`（段階が劣化したら失敗） |
| `video.subtitle` | 字幕の描画 |
| `svd.python_path` | GPU 推論用の Python |
| `svd.model_path` | SVD モデルのディレクトリ。通常は `models/svd` |
| `sdxl.checkpoint` | SDXL チェックポイントの場所 |
| `tts.provider` | 主な音声提供元：`minimax` または `edge` |
| `tts.fallback` | フォールバック順（カンマ区切りまたは配列）。既定は `edge`、`null` で無効 |
| `tts.voice_pool / emotion_speed` | 声の候補（書籍単位の割り当てを優先）と感情に応じた速度 |
| `tts.minimax.api_key / group_id` | MiniMax の認証情報 |
| `ffmpeg.binary` | FFmpeg の実行ファイル名またはパス |

`tts.fallback` は提供元のフォールバック順を制御し、設定した順に音声合成を試します。モデルが利用できない場合は代替画像や静止画になることがあり、音声の失敗時は無音になることがあります。映像合成には FFmpeg が必要です。代替処理による出力を、完全なアニメーション生成の成功と混同しないでください。

## 出力とコード構成

| 場所 | 内容 |
| --- | --- |
| `database/studio.db` | 実行時の SQLite データ |
| `database/tasks.db` | タスクの入力参照、状態、時刻、結果 |
| `story_bible/book_<id>.json` | Story Bible |
| `episodes/book_<id>_EP<no>.json` | エピソード脚本 |
| `output/book_<id>/EP<no>/script.json` | ショットリスト |
| `output/book_<id>/EP<no>/frames/` | 画像 |
| `output/book_<id>/EP<no>/clips/` | 動画クリップ |
| `output/book_<id>/EP<no>/audio/` | 音声 |
| `output/book_<id>/EP<no>/EP<no>.mp4` | 合成映像 |

`backend/workflow/` はテキスト整理、`backend/video/` はメディア生成、`backend/web/app.py` は Web 画面を担当します。`database/` に SQLite のヘルパーとスキーマがあります。モデルの重みや生成映像は同梱していません。

## テストとトラブルシューティング

仮想環境を有効にして実行します。

```bash
python -m pip install -r requirements-dev.txt
python tests/run_offline.py
```

依存パッケージのインストールには配布元への接続、または事前に用意したキャッシュが必要です。テスト実行時はネットワーク接続と外部プロセスを制限します。CI は Ubuntu/Windows と Python 3.11/3.12 を対象とします。各環境の合否は最新の Actions を確認してください。実モデルのテストは前提条件を満たした環境で明示的に実行します。

- Ollama がない場合：ルール処理を利用するか、設定したモデルとサービスを準備します。
- 画像・動画が出ない場合：推論用 Python、モデルパス、GPU の利用可否を確認します。
- 音声が出ない場合：ネットワーク、MiniMax の認証情報、edge-tts の利用可否を確認します。
- 合成に失敗する場合：アプリの環境で FFmpeg が実行できるか確認します。

## 現在の制限と貢献

Web タスク履歴は `database/tasks.db` に永続化され、`/api/tasks?limit=20` またはタスク ID で照会できます。`/api/tasks/summary` は状態別件数と容量を返します。画面の「タスク履歴」パネルでは最近の記録を確認し、待機中タスクの取り消しや終了済みタスクの削除ができます（API: `POST /api/task/{id}/cancel`、`DELETE /api/task/{id}`）。起動時には `tasks.history_limit` の範囲で最新の終了記録だけを保持します。起動時に残っている待機中・実行中のタスクは `interrupted` と記録し、自動で再実行しません。旧バージョンのメモリ内履歴は移行できません。API は従来の `status=done/error` を維持し、正式な状態を示す `state` を追加します。

プロジェクトごとに Web プロセスを 1 つだけ起動してください。実行スレッドと受付枠には上限があり、満杯なら 429、同一エピソードの活動中タスクとの重複なら 409 を返します。別プロセスが同じタスク DB を引き継いで実行することはできません。詳細は[タスク運用ガイド（簡体字中国語）](docs/tasks.md)を参照してください。

エピソード保護は Web 実行器と CLI の直接実行の両方で排他ロックにより行われます。再実行は既定で中間ディレクトリを保持し、入力指紋が変わらない成功段階を `manifest.json` で再利用し、合成成功後に最終動画を原子的に置き換えます。`regenerate=True` のときだけ明示的に再生成します。声の割り当ては `config/voices_book_<id>.json` に書籍単位で保存され、無効な上書きや提供方の音色不足は `voice_warnings` で可視化されます。アップロード入力の自動削除機能はなく、利用者が保存期間を管理します。Web 画面にはユーザー認証がないため、信頼できるローカルアドレスにのみバインドし、インターネットへ直接公開しないでください。

[貢献ガイド](CONTRIBUTING.md)を読み、既存 Issue で変更範囲を相談し、再現可能な検証結果を添えてください。非公開の小説、認証情報、モデル、生成メディアを投稿しないでください。原作とモデルの権利・ライセンスを尊重してください。リポジトリが公開されていること自体は、明示的なプロジェクトライセンスの代わりにはなりません。
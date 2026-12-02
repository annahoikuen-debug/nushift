# AGENTS.md (NuShift / shiftai)

このリポジトリは、保育所等の職員配置基準連動型シフト自動作成エンジン **NuShift (`shiftai`)** です。
スタンドアロンアプリ（Streamlit UI / FastAPI + SPA）および `open-hoikuict`（`E:\openict\open-hoikuict`）の最適化バックエンドとして動作します。

## 1. 主な構成

- `src/shiftai/`: Python コア（数理最適化ソルバ、法令チェック `statutory_rules.py`、FastAPI `api` 等）
- `crates/nushift-core/`: Rust 計算・検証コア（未ビルド時は Python へフォールバック）
- `frontend/`: SPA 月間シフトエディタ
- `streamlit_app.py`: Streamlit UI エントリポイント
- `tests/`: pytest テストスイート
- `docs/`: 開発ガイド・データ仕様等のドキュメント

## 2. よく使うコマンド（Windows PowerShell）

Windows ネイティブ環境には `make` が無いため、仮想環境（`.venv`）の Python を直接使います。

- **高速テスト**（`slow` マーカーを除外）:
  ```powershell
  .venv\Scripts\python -m pytest -m "not slow"
  ```
- **全テスト**:
  ```powershell
  .venv\Scripts\python -m pytest
  ```
- **Lint チェック**:
  ```powershell
  .venv\Scripts\python -m ruff check .
  ```
- **アプリ起動**: `run_app.bat` を使用

## 3. 保護エリア・確認必須ルール

- **法令・配置基準ロジック**: `statutory_rules.py` や `crates/nushift-core/` の配置基準・労基法判定ルールを変える場合は、変更前後の違いを具体的な数字や例で説明し、ユーザーの合意を取ってから実装する。また Python 側と Rust 側で矛盾させないこと。
- **`open-hoikuict` との連携互換性**: 公開 API や出力データ形式を変える場合は、`E:\openict\open-hoikuict` 側への影響有無を必ず確認・報告し、必要に応じて ICT 側のテストも確認する。
- **保護対象**: `.streamlit/secrets.toml` や `out/`・`sample/` 等の作業データを誤って消さない・上書きしない。

## 4. 作業・完了報告ルール

- **お掃除提案**: 作業が1つ終わったら、`TODO.md` の更新と一時ファイルの片付けをユーザーに提案する。
- **完了報告の3点セット**: 専門用語は平易に言い換え、完了時は必ず「①何が変わったか（動作・画面の違い） ②自分で確認する方法 ③テスト・Lint の結果」を報告する。

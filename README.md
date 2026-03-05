# ワンコンシェルジュ

家族で愛犬の健康ログを記録する Streamlit アプリです。

## 機能
- 日付、散歩時間、食事量、体調メモ、写真アップロードの記録
- 保存形式の切替（CSV / JSON）
- 記録一覧（新しい順）
- CSV / JSON ダウンロード
- スマホでも使いやすい中央レイアウト

## 必要環境
- Python 3.10+

## セットアップ
```bash
pip install -r requirements.txt
```

## 起動
```bash
streamlit run app.py
```

## 保存先
- CSV: `data/dog_health_logs.csv`
- JSON: `data/dog_health_logs.json`
- 写真: `uploads/`

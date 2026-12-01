## Summary / 概要

<!-- What and why. / 何を、なぜ -->

## Type / 種類

- [ ] feat — new check or feature / 新しい検査・機能
- [ ] fix — bug or false positive / バグ・誤検知の修正
- [ ] ioc — IOC / allowlist update / IOC・許可リストの更新
- [ ] docs — documentation / ドキュメント
- [ ] chore / refactor / test

## Checklist

- [ ] Tests added or updated (detecting **and** non-detecting cases for new patterns) / テストを追加・更新した（新パターンは検出と非検出の両方）
- [ ] `pytest` passes locally / ローカルで `pytest` が通る
- [ ] No runtime dependency added (stdlib only) / 実行時の依存を増やしていない
- [ ] Still read-only (no delete / kill / write) / 読み取り専用のまま
- [ ] `docs/en` and `docs/ja` both updated if behavior or check IDs changed / 動作や check ID を変えたら日英の docs を更新した
- [ ] `CHANGELOG.md` updated under `[Unreleased]` / `CHANGELOG.md` の `[Unreleased]` に追記した
- [ ] No live malware in the diff / 差分に本物のマルウェアを含めていない

## Test results / テスト結果

```text

```

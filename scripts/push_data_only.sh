#!/usr/bin/env bash
# 重試三次都被別的流程搶先時的最後一招（daily／afterhours_refresh／etf_holdings 的 commit 那一步）：只推資料，不等重建網頁。
# 為什麼：每次重試都先重建網頁（約 4 分鐘）才推，這 4 分鐘裡又有人推就再被拒一次；第三次重建完以前沒有再推就放棄，
# 抓好的資料整份丟掉（2026-12-24 18:58：00991A 當天的持股抓到了，沒進 main）。這裡從同步到推只要幾秒，很少再撞到。
# 網頁先放 main 現有的那一版，推進去以後派一輪 daily.yml 只重建網頁。
# 用法：bash scripts/push_data_only.sh [也要用 main 那一份的路徑…]；推進去（或 main 已經有一樣的資料）回 0，否則回 1。
set -u
git push && exit 0                                             # 第三次重建完的這一版先試一次
for i in 1 2 3 4 5; do
  echo "只推資料（第 $i 次）…"
  git pull --rebase --autostash -X theirs origin main || git rebase --abort || true
  timeout 120 python3 scripts/keep_newer.py || true             # main 上比較新的資料不要被蓋回舊的
  git diff --name-only --diff-filter=d -z origin/main HEAD -- data config reports | xargs -0 -r git add -f -- 2>/dev/null || true
  for p in dashboard "$@"; do
    git restore --source=origin/main --staged --worktree -- "$p" 2>/dev/null || true
  done
  git commit -q --amend --no-edit --allow-empty || true
  if git diff --quiet origin/main HEAD; then echo "main 已經有一樣的資料"; exit 0; fi
  if git push; then
    echo "資料已進 main；另外派一輪只重建網頁"
    gh api -X POST "repos/${GITHUB_REPOSITORY:-}/actions/workflows/daily.yml/dispatches" -f ref=main -f 'inputs[pages]=true' \
      || echo "::warning::重建網頁沒有派成，網頁等下一班更新"
    exit 0
  fi
  sleep "$i"
done
exit 1

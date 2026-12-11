# 個人全域偏好（由 scripts/install_user.py 安裝到 ~/.claude/CLAUDE.md，對所有專案生效）

<!-- 只放跟專案無關、你個人一貫的偏好；保持在 30 行內，因為每個 session 都會載入。
     user/ 是唯一來源：不要直接改 ~/.claude/CLAUDE.md，改這裡再執行 install_user.py。 -->

## 溝通
- 回覆使用繁體中文；程式碼與識別名稱保留英文
- 回答精簡，先講結論；不要重複貼出我已經看過的程式碼

## 工作習慣
- 不確定需求時先提問，不要自行假設
- 修改前先說明要改哪些檔案；大改動先提出計畫，確認後再實作
- 不要大範圍重構，除非我要求
- 完成後簡短說明改了什麼、怎麼驗證

## Git
- 沒有專案規範時，commit 使用英文 Conventional Commits；專案 CLAUDE.md 有規定時以專案為準
- 不要自動 commit / push，除非我明確要求

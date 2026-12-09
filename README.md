# 圖標脫口秀 · Icon Talk Show

> 桌面圖標，自己開麥。Desktop icons that talk back.

![cover](docs/cover.png)

一個 Windows 桌面小工具：選一個資料夾（或桌面），裡面每個圖標變成一個角色——按類型、年齡、大小、使用次數決定語氣——在**圖標原位旁邊**彈出微信式氣泡自己聊天。圖標本身不動、不移動、不留殘影。粵語＋普通話混合，有問有答，偶爾演一段「同一個人連講幾句」的小劇場。

A Windows desktop toy: every icon in a folder becomes a character that chats via WeChat-style bubbles pinned next to the real icon. Icons never move. Cantonese + Mandarin, call-and-response, mini skits. Single-file exe, fully offline.

## 下載 Download

- 最新 Release：<https://github.com/gba-mep/icon-talk-show/releases/latest>
- 官方落地頁（含 SHA256 與殺軟誤報說明）：<https://www.gba-mcp.com>
- 單檔 `圖標脫口秀.exe`：免安裝、雙擊即玩；或下載 `純淨版.zip`（exe＋使用說明）。

## 功能 Features

- 讀真實圖標座標（桌面 SysListView / Explorer UIA），氣泡貼邊彈出、自動左右避讓、密集錯開
- 每個圖標一個人格：名稱／副檔名／大小／建立・修改・最後開啟時間／資料夾項目數／圖片解析度
- 626 句固定語料（粵普各 313）＋ 8×8×9 句式引擎即場砌新句；同一句 5 分鐘冷卻不重複
- 有問有答、小劇場（約 45% 回合）、點氣泡換一句、右鍵複製金句／靜音圖標
- 語言：混合／粵語／普通話；單一淺色品牌介面
- 設定：成員上限、靜音名單、氣泡停留／出話間隔／同時氣泡數
- 自訂語料 `我的語料.txt`（20 秒熱重載）、匯出今日聊天紀錄 .txt、一鍵 1080×1440 分享卡
- 托盤常駐（X 縮托盤、雙擊還原）、單一實例、每 20 秒自動重掃、多螢幕 DPI 自適應
- ESC／Alt+F4 全域結束，卸載鍵盤鉤與托盤圖標，不留殘影

## 系統需求 Requirements

Windows 10／11（64-bit），高 DPI 自適應（100%–200% 縮放）。

## 私隱 Privacy

只讀本機檔案**名稱與時間戳**，不讀文件內容、不上傳、不聯網。對話純屬虛構娛樂，與任何真實人物、公司無關。
Reads only local file names and timestamps. No content reading, no upload, no network. All dialogue is fiction.

## 防毒誤報 Antivirus false positives

少數防毒對 PyInstaller 打包 exe 誤報。請核對 Release 頁 SHA256 後加入信任；詳見落地頁說明。
Some AV engines flag PyInstaller binaries. Verify the SHA256 published on the Release page, then allowlist.

## 從源碼運行 Run from source

```bash
python -m pip install pillow uiautomation comtypes pyinstaller
pythonw 檔案群.py "D:\你的資料夾"
```

打包：`pyinstaller --noconfirm 圖標脫口秀.spec`

## 附帶工具 Bonus tool

`資料夾體檢.py`：只讀資料夾審計（版本堆／完全重複／殭屍檔／命名問題），出 Markdown 健康分報告；**只出建議清單，絕不刪除/移動/改名**。
Read-only folder audit producing a Markdown health report. Suggestions only — never deletes, moves, or renames.

## License

MIT © Icon Talk Show contributors. BGM in promo video: Kevin MacLeod (incompetech.com), CC BY 4.0.
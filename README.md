<p align="center"><img src="icon_public.png" width="160" alt="SilverPalace 自动助手图标"></p>

<h1 align="center">SilverPalace 白银之城自动助手</h1>

一个窗口管两个活动脚本：

| 活动 | 脚本 | 做什么 |
|---|---|---|
| 竞秘 · 红藤秘弈 | `campaign.py` → `pilot.py` | 自动打完每个角色的三个难度，3/3 后切到下一个角色；输了直接重新挑战；从不点「红藤尽头」；体力够才领奖励 |
| 咖啡工坊 | `coffee/coffee.py` | 日常营业：自动打所有未通关关卡并领奖；峰值营业：只跑一局 |

## 下载即用（不用装 Python）

到 [Releases](https://github.com/Gloaming02/silverpalace-auto/releases) 下载 `SilverPalace-*-win64.zip`，解压后双击 `SilverPalace\SilverPalace.exe`。再点一次快捷方式只会把已开的窗口调到前面，不会开第二个。

自己打包：`powershell -ExecutionPolicy Bypass -File build.ps1`

## 从源码启动

双击桌面「SilverPalace 自动助手」，或：

```
pythonw -I -X utf8 app.pyw
```

- 竞秘需要管理员权限的点击助手 `clicker.py`（界面右上角显示状态，没启动时点一下会弹 UAC）。
- 咖啡脚本每次开始都会弹一次 UAC（游戏以管理员运行，按键必须来自管理员进程）。
- 两个脚本不能同时跑。F8 随时停止。

## 依赖

Python 3.11，`pip install rapidocr_onnxruntime opencv-python numpy pillow mss`

游戏窗口要求：中文界面、1920×1080 客户区。

## 主要文件

- `app.pyw` 界面
- `campaign.py` 菜单流程（开局、结算、领奖、换角色）
- `pilot.py` 局内循环（出牌、弃牌、商店）
- `strategy.py` / `advise.py` / `market.py` / `score.py` 决策和计分
- `look.py` 文字识别（RapidOCR，Windows OCR 兜底）、`capture.py` 后台截图、`recog.py` 手牌识别
- `clicker.py` 管理员点击助手（127.0.0.1:47321）
- `HANDOFF.md` 机制、攻略和交接说明

## 声明

非官方的个人自动化工具，与游戏开发商无关。使用前请确认符合游戏规则，风险自负。MIT 许可。

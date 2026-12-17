# 交接：商店研究与模拟器校准

## 在哪里

- worktree：`E:\piastech\silverpalace-auto\shop-research`，分支 `claude/shop-research`，从 `codex/offline-mc-eval`（c66866d）分出。只有本地提交，没有推送，也没有开 PR。
- 主报告：`SHOP_RESEARCH.md`，其中有已确认、推测、未知三类机制清单，以及补采方案。
- 数据和脚本：`research/`；结果 CSV：`research/results/`。

## 文件

| 文件 | 作用 |
|---|---|
| research/names.py | 商品分类（拉格、印章、知情者、稀有度标签）和 OCR 别名表 |
| research/build_dataset.py | auto.log → 清洗后的 CSV，遮蔽 UID |
| research/parse_fulltext.py | 整屏 OCR → 价格、属性、宿命；afu2 坐标 → 格位 |
| research/fit_params.py | 打印全部证据表，生成 research/shop_params.json |
| research/validate_shop.py | 比较旧模型、结构化模型生成的商店与实机分布 |
| shop_model.py | `StructuredShop`，可调参数见 docstring |
| simulate.py | 新增 `cfg.shop_model` 和 `cfg.reroll_step`；不设置时行为与原来相同 |
| research/experiments.py | 配对实验框架：预设 × 商店变体 × 策略 |
| research/value_policy.py | 价值型购买策略；POLICIES 中有各个变体 |
| research/compare.py | 汇总胜率、失败回合、由负转胜/由胜转负、持卡数、金币 |

## 关键结论（详见报告）

- 商店布局固定：上排两格随机（知情者约 66%），左下拉格，右下印章。刷新价 4、5、6 递增，刷新换掉全部 4 格。已持有的知情者不再出现。价格 = 基础价 + 属性加价（2、3、5）。
- 旧模拟器约 50% 的知情者带属性且不加价，实机约 7%。这一项就让阿芙的模拟胜率高出 30 多个百分点。
- 校准后，基线策略在阿芙 III 上约 24–28%，红蔷薇 VIII 约 62–66%。value_h6r25 在验证集上为 40.8% 和 76.0%。

## 注意事项

- 改 `research/shop_params.json` 时不要同时跑实验：worker 会读到写了一半的文件（已改成每个进程只读一次，但运行中改动仍会造成新旧参数混用）。
- 结构化商店里的卡名频率是样本内拟合，不能当作对卡名频率的独立验证。
- `value_policy` 只会买 `advise.evaluate` 能评估的知情者（列表在 MODELED）。
- 卖卡假设「非宿命卡卖 ⌊买价/2⌋」，只有两笔实证。卖价按 0 计算时结果几乎不变（见报告第 6 节），说明作用来自腾格子。
- 出牌决策一律使用 `evaluate_mc.plan`（离线蒙特卡洛），慢局约 3–6 秒。600 对 × 2 角色 × 1 策略在 30 进程下约 5 分钟。

## 建议的下一步

1. 先做实机补采（报告第 7 节）：整屏 OCR 连坐标写入 jsonl，约 10 局，用来定准属性率。之后重跑 `fit_params.py` 和敏感性实验。
2. 在 `advise` 中用 `offline` 开关加入简单知情者的效果（三位之冠：包含三方类型时 +80 传闻；众者之冠：包含三方类型时 +12 可信度；挑剔：弃牌 +1），并加入 MODELED。
3. 让 value 策略的保留线随剩余回合递减；逐个检查由胜转负的种子（用 compare.py 找出基线赢、新策略输的种子，再加 `--seeds s:s+1` 单独复现）。
4. 评估印章价值（改花色、加印记），目前机器人从不购买。
5. 达到稳定提升后，再考虑把价值函数移植到 `pilot.shop`。实机上线前，需要先在实机做小样本 A/B 测试。

---

## 2026-12-16 第二轮（实机采集 + 重新校准）交接

先读 `SHOP_RESEARCH_LIVE.md`，其中附录 A 是用户想法的评估；再读 `research/PLAY_THRIFT_FINDINGS.md`。

**状态**
- 提交 261fa57、c928c21 在本地分支 `claude/shop-research`，未推送。安装版未改动。
- `research/shop_params.json` 已用实机数据重拟合：附加属性 22.8%（恐惧 16.3、狡猾 4.3、愉悦 2.2）、宿命 23.9%。v1 参数保存在 `shop_params_v1_logs.json`。
- 独立种子（20000–20599）上的结果：阿芙 III prod 38.2%、value_h6r25+thrift 61.8%；红蔷薇 VIII prod 74.7%、value_h6r25+thrift 85.0%。

**怎么接着跑实机采集**
- 游戏开着、clicker 在运行（`python act.py ping` 返回 ok）时，在 `C:\Users\huz\Documents` 下执行：
  `python E:/piastech/silverpalace-auto/shop-research/research/live/collect.py --runs N`
- 中途被打断时，用 `--resume <run_id>` 续写同一局。
- 打完第 N 局后干净停止：`sh research/live/stop_after.sh N`。
- 用户动鼠标会导致点击被拒，采集程序会自动等待重试。请用户采集时别碰电脑。
- `start_run` 目前只认"难度Ⅲ"和 14 回合，用于红蔷薇 VIII 之前要先参数化。

**建议的下一步（按优先级）**
1. 把省出牌规划器（`research/thrift.py`）接到实机 wrapper 上，先试 3 局，重点看多出来的弃牌和点击有没有引入识别错误。需要用户同意。
2. 实机买卡规则：
   - 最小改动：`prod@lagsel`（只升主打牌型的拉格），加上"利息满 25 后用余钱刷新"（A5，还没测）。
   - 更大改动：直接用 `value_policy`（value_h6r25），它需要 MODELED 列表里卡的效果模型。
3. 逐局分析反而输的局：红蔷薇 thrift 反而输 40 局，主要在第 11–14 回合；`thrift.LAM / MU / TOL` 是手工设定的，要做敏感度测试。
4. "只在第 1–4 回合激进买"（A3 的折中方案）还没测。
5. 采集红蔷薇 VIII 3–4 局，看属性率是否随角色变化；从现有 hand 事件验证跨回合牌组是否重置。

**注意**
- `experiments.py` 的策略名语法：`采购策略[@拉格模式][+thrift]`，例如 `prod@lagsel+thrift`、`value_h6r25+thrift`。
- 不要在实验运行时重写 `shop_params.json`（每个进程只读取一次，但仍有读到半截文件的风险）。
- 不要用 `&` 在 Bash 工具里起后台任务：曾有两个进程同时写同一个 CSV，导致文件损坏。

### 审核后（thrift v3）
- 推荐组合：`value_h6r25+thrift_cap`，在全新种子 30000–30599 上阿芙 61.2%、红蔷薇 88.0%。最小改动方案：`livefull+thrift_cap`，阿芙 46.3%、红蔷薇 80.5%。
- 实机对照基线一律用 `livefull`（复刻 live_full），不要用 `prod`。
- 种子 10000–10299 用于训练，20000–20599 已用过两次，30000–30599 已用于这次最终测试。下一轮请用 40000 以后的种子。
- 待做：
  1. 逐局分析回退（阿芙 36 局，红蔷薇 24 局）；
  2. 价值策略改成"同一牌序下比较实际过关数和所需出牌数"；
  3. 白银生长卖出时扣除未来收入；
  4. 实机接入 thrift 需要读余额（`game.money()`）并写入 `st['money']`；
  5. 实机试跑前需要用户同意。

## 2026-12-17 成长卡研究（A–F 阶段）交接

- **报告**：`research/FINAL_REPORT_GROWTH.md`，包括对五个问题的回答、策略回退、平均通关时间、模拟器可信度，以及实机采集计划。
- **汇总表**：`research/results/growth_report.txt`，由 `python research/growth_report.py` 生成，会读取所有现有的 CSV。
- **原始逐局数据**：

  | 文件 | 种子 |
  |---|---|
  | `growth_e1_part1_valid.csv`、`growth_e1_A.csv`、`growth_e1_C.csv` | 50000–50599 |
  | `growth_e2.csv`、`growth_e2_C.csv`、`growth_e2_D.csv` | 51000–53999 |
  | `growth_sens.csv` | 54000–54599 |
  | `growth_rules*.csv` | 55000–55599 |

  - `growth_rules_inj_ss_part2.csv` 是中断后补跑的部分。
  - `growth_e1_oldprice_INVALID.csv` 用的是错误价格，不要使用。
- **复现**：完整命令行在 `run_growth_v2.sh`、`run_growth_d.sh`、`run_growth_e.sh`、`run_growth_f.sh`。
- **未使用的种子**：70000 及以后，留给将来的验证。
- **已知问题**：
  - `value_policy.py` 的 `room` 判断在 `sell=False` 且满槽时会禁止刷新，所以"禁卖"实验混入了"满槽不刷新"这个因素，详见报告第 6 节。
  - 机器人的成长值估计不会用实际得分校正，详见报告第 5.2 节。
- **建议的下一步**：
  1. 先在实机核对饱和集的规则。
  2. 测试危险门控（GATE）。
  3. 补一组"禁卖但满槽仍可刷新"的对照。
  4. 正式版分两步接入：先接入 value_h6r25 买牌加核心卡必买，再接入 thrift。

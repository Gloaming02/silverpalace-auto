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

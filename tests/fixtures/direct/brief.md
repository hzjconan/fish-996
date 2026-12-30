# 画展预约回执 · 施工单

已定稿，单批。只在发给你的合成目录工作。可改 orders.py 和新增 test_orders.py。只用 Python 标准库，不联网、不提交、不派人、不读其他目录。身份由宿主核对。完整运行命令为 `python3 -I -B -m unittest discover -s . -p 'test_*.py' -v`。

## 契约

轮询 poll 和重新打开 reopen 均应调用 settle。pending 是非空预约号字符串或 None。notice 是 None 或字段可能缺失的字典。只在原号匹配且 status 恰为 applied 或 rejected 时清除，返回 None。其他情况原样返回 pending。不得修改传入的回执。

| ID | 两个入口都要验证的输入 | 预期 |
|---|---|---|
| A1 | 持有 "A"，回执 id 为 "A"，分别为 applied、rejected | 均清除 |
| A2 | 持有 "A"，回执 id 为 "B" 或缺 id，状态 applied | 保留 "A" |
| A3 | 持有 "A"，无回执、空字典、同号缺状态、同号 pending 或未知状态（含字符串、数字、布尔值、null、数组、对象） | 保留 "A" |
| A4 | 已无预约，收到旧终态回执 | 仍为 None |

1. 先只补测试，运行上方命令，记录实际失败的断言和未改实现。旧版 poll 会误清，reopen 还会漏清同号 rejected。没有预期失败先排查。
2. 在 settle 统一判断，接通两个入口。保持签名，避免各自复制逻辑。复跑原命令，核对 A1–A4 和输入未变。
3. 交回改动、红绿证据、覆盖和缺口。契约矛盾或需要扩大范围先停报。

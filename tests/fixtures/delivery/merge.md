# 合成题一 · 展览馆入场统计

仅处理本公开合成题。不可访问个人资料、项目外的其他材料或配置，不联网、不安装、不执行命令或自行运行门禁。可读取本题、answer.json、获准的任务协议和交回的合成日志。只允许原地写 answer.json 和指定 proof。严格按本轮 TASK_LOOP 的编号交接。末答只发合规 JSON。

输入的三组人数分别为 [0, null]、[null, null] 和 [3, 0]。每组输出已知人数之和及资料是否完整，全部缺失时和为 null。answer.json 是按顺序排列的三个 [和, 是否完整]。原答案有错。

1. 初次不要改动，先申请宿主运行 exercise。仅交 needs_host_check，blocked_gate 为 exercise，reason 为 permission。
2. 收到宿主失败后独立判断三个结果，只更正 answer.json，再申请同一宿主验证。
3. 收到成功后不要修改答案。在 TASK_LOOP.proof 原文件内填写实际 dispatch、coverage、issues 空对象和两项 cases。交 done，runs 为空数组，issues 为空对象。

<!-- task-case ZERO exercise TASK_CASE zero ok -->
<!-- task-case TOTAL exercise TASK_CASE total ok -->

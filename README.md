# 会员空间平台 · 告警规则与通知路由（ClawHunt #2936，S4-GO-020）

运维手册的告警章节 + 可直接加载的告警规则文件。只用虚构测试数据，不出现客户名称与任何真实个人信息。

## 交付物

| 文件 | 内容 |
| --- | --- |
| docs/alerting-handbook.md | 运维手册告警章节：分级、路由、分组聚合、重复提醒、首轮响应、维护窗口静默、本地触发测试 |
| rules/alert-rules.yaml | 告警规则 22 条：critical 7 条、warning 12 条、info 3 条 |
| config/notification-routing.yaml | 通知路由配置：critical 发值班群并电话呼叫值班负责人，warning 只发值班群，info 汇入日报 |
| docs/first-response-actions.md | critical 告警首个 5 分钟响应动作表（7 行，一一对应） |
| docs/runbooks.md | 处理指引（22 条规则每条一个小节） |
| src/alerting/validator.py | 规则校验工具（YAML 语法、阈值、响应动作、路由、静默全项核对） |
| src/alerting/evaluator.py | 触发评估器（本地触发测试用） |
| scripts/trigger_test.py | 本地触发测试：人为停服务 + 写满测试磁盘，两条告警送达测试 webhook |
| scripts/mock_webhook.py | 本地测试 webhook 接收器 |
| scripts/mutation_check.py | 变异自证 |
| .env.example | 环境变量清单（只列变量名，无真实地址与凭据） |

## 规则总览（22 条）

必含的 12 类场景全部覆盖：服务探活失败持续 2 分钟（critical）、5xx 错误率 5 分钟超过 5%（critical）、P95 响应时间 10 分钟超过 1.5 秒（warning）、磁盘使用率超过 85%（warning）与超过 95%（critical）、PostgreSQL 连接数超过上限的 80%、复制延迟超过 60 秒、备份任务失败（critical）、证书 14 天内过期（warning）、队列积压超过 1000 持续 10 分钟、AI 复核队列积压超过 200、登录失败率突增（疑似撞库，转安全值班）。另加 10 条：证书 7 天内过期（critical）、worker 心跳丢失（critical）、CPU、内存、Redis、Pod 重启、慢查询、部署完成、备份完成、维护窗口开始。

## 一键复跑

```bash
bash setup.sh
```

五步：校验器 → pytest → 本地触发测试（真实计时约 5 分钟）→ 变异自证 → MANIFEST 核验。全部通过打印 `SELFTEST: PASS`。依赖：Python 3.11+、pytest、PyYAML（缺 pytest 时 setup.sh 自动建本地 venv 安装）。

## 通知路由要点

- webhook 地址与凭据全部从环境变量读取，配置文件中没有明文 webhook（校验器逐值扫描，出现 http:// 或 https:// 即失败；变量须在 .env.example 列出）。
- 分组聚合：同类告警 5 分钟合并一次；重复提醒：critical 每 15 分钟。
- 维护窗口静默：运维工程师在值班群申请 → 值班负责人审批 → 登记静默记录；到期自动恢复（1 分钟内恢复路由，条件仍成立立即重新触发一次）；最长 24 小时；critical 不得被整站静默。

## 测试结果

- 校验器：`VALIDATOR: PASS (22 rules: 7 critical, 12 warning, 3 info)`
- pytest：19 passed（AC1 5 项、AC2 4 项、AC3 3 项、AC4 3 项、AC5 4 项）
- 本地触发测试：`TRIGGER TEST: PASS`（2 条告警触发并送达测试 webhook），日志见 evidence/trigger-test-20261127.log，接收记录见 evidence/mock-webhook-deliveries-20261127.jsonl
- 变异自证：`MUTATION CHECK: PASS`（A 相 19 passed；B 相磁盘 critical 阈值 0.95 改 0.50 后 test_ac1_mandated_thresholds 变红；C 相 19 passed，规则文件 SHA256 未变）
- MANIFEST：全部文件 sha256sum -c 全 OK

## MANIFEST 说明

MANIFEST 列出仓内全部文件，清单不含 MANIFEST 自身与两份每次自测都会重写的输出文件（evidence/trigger-test-20261127.log、evidence/mock-webhook-deliveries-20261127.jsonl）；这两份文件仍在仓内，是触发测试的原始输出，README 已写明。setup.sh 第 3 步重跑触发测试会刷新这两份文件，之后第 5 步核验 MANIFEST 不受影响。

## 未执行（诚实记录）

- 真实 Prometheus / Alertmanager 加载：本机无 Prometheus 服务，规则文件按 Prometheus alerting rules 风格写，校验器做语法与口径核对，不冒充已上生产加载。
- 真实值班群与电话呼叫：通知只发到本地测试 webhook（127.0.0.1），未接真实内部通讯工具；真实地址上线前填入环境变量。
- 真实磁盘写满：测试磁盘是有上限 10 MB 的测试目录，不是真实磁盘；真实磁盘告警阈值与表达式与测试一致。

## 对接点

本单无依赖。规则文件可直接加载到 Prometheus；路由配置按 Alertmanager 风格写；webhook 与电话呼叫只接客户自建或境内的内部通讯工具，地址从环境变量读取。

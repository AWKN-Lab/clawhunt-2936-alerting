# 运维手册 · 告警章节

本章是会员空间平台运维手册的告警章节。规则文件见 rules/alert-rules.yaml（22 条），路由配置见 config/notification-routing.yaml，critical 首个 5 分钟响应动作见 docs/first-response-actions.md，处理指引见 docs/runbooks.md。只用虚构测试数据。

## 1. 告警分级

| 级别 | 对应问题分级 | 含义 | 通知方式 |
| --- | --- | --- | --- |
| critical | P0 | 服务不可用、数据有丢失风险、安全事件 | 发值班群并电话呼叫当班值班负责人角色 |
| warning | P1 | 性能劣化、容量将满、需要排期处理 | 只发值班群 |
| info | P2 | 例行事件（部署完成、备份完成、维护窗口开始） | 汇入日报，不即时打扰 |

规则总数 22 条：critical 7 条、warning 12 条、info 3 条。每条规则写明名称、表达式、持续时间、级别、通知对象角色、处理指引链接，见 rules/alert-rules.yaml。

必须覆盖的 12 类场景（与任务范围逐项对应）：服务探活失败持续 2 分钟（critical）、5xx 错误率 5 分钟超过 5%（critical）、P95 响应时间 10 分钟超过 1.5 秒（warning）、磁盘使用率超过 85%（warning）与超过 95%（critical）、PostgreSQL 连接数超过上限的 80%、复制延迟超过 60 秒、备份任务失败（critical）、证书 14 天内过期（warning）、队列积压超过 1000 持续 10 分钟、AI 复核队列积压超过 200、登录失败率突增（疑似撞库，转安全值班）。

## 2. 通知路由

- critical：发值班群并电话呼叫当班值班负责人角色。
- warning：只发值班群。
- info：汇入日报。
- webhook 地址从环境变量读取，只使用客户自建或境内的内部通讯工具；配置文件中没有明文 webhook。变量清单见 .env.example，校验器逐行扫描配置文件，出现 http:// 或 https:// 即失败。

## 3. 分组聚合与重复提醒

- 分组聚合：同类告警 5 分钟合并一次（group_interval: 5m）。同组判定键：alertname + severity + service。
- 重复提醒间隔：critical 每 15 分钟；warning 每 4 小时；info 每天随日报发一次。
- 抑制：同服务已出 critical 时，压住同服务的 warning，避免重复打扰。

## 4. 首轮响应动作

每条 critical 告警都有首个 5 分钟响应动作，见 docs/first-response-actions.md。三段：0–1 分钟确认、1–3 分钟止血、3–5 分钟通报与升级；5 分钟未恢复由值班负责人升级为 P0 事故（登录失败率突增升级为安全事件）。

## 5. 维护窗口静默

申请流程：

1. 申请人（运维工程师）在值班群提交静默申请：范围（告警名或服务）、开始时间、结束时间、原因、回滚人。
2. 值班负责人审批通过后，运维工程师登记静默记录（含到期时间）。
3. 静默只在窗口内生效，窗口外告警照常触发；静默期间仍写日志，不丢事件。

到期自动恢复规则：

1. 静默记录带 expires_at，到期由静默看守进程自动删除，无须人工操作。
2. 到期后 1 分钟内恢复全部路由；恢复后若告警条件仍成立，立即按正常路由重新触发一次（不等待下一个 group_interval）。
3. 静默最长 24 小时；超过 24 小时须重新申请，值班负责人重新审批。
4. 任何 critical 告警不得被整站静默；整站静默申请直接驳回。

## 6. 本地触发测试

本地触发测试见 scripts/trigger_test.py：人为停止测试服务（探活失败）并写满测试磁盘（有上限的测试目录），两条告警在设定时间内触发并送达测试 webhook，日志见 evidence/trigger-test-20261127.log 与 evidence/mock-webhook-deliveries-20261127.jsonl。

## 7. 对接点

本单无依赖。规则文件按 Prometheus alerting rules 风格写，可直接加载；通知路由按 Alertmanager 风格写；webhook 与电话呼叫只接客户自建或境内的内部通讯工具，地址从环境变量读取。

# 验收证据（ClawHunt #2936，S4-GO-020）

本文件记录五条验收标准的实测证据原文。测试环境：Python 3.12.3，pytest 9.2.0，PyYAML 6.0.1，纯 Python，无数据库、无真实接口。只用虚构测试数据。

## AC1：告警规则不少于 20 条，规则文件经规则校验工具检查无语法错误（附输出）

校验器输出原文：

```text
VALIDATOR: PASS (22 rules: 7 critical, 12 warning, 3 info)
```

复跑命令：`PYTHONPATH=src python -m alerting`。校验器核对：YAML 语法、规则数、每条规则的表达式与持续时间、级别与问题分级对应（critical=P0、warning=P1、info=P2）、12 类必含场景的阈值、每条 critical 的首个 5 分钟响应动作行、runbook 锚点、路由配置无明文 webhook、分组聚合 5 分钟、critical 重复提醒 15 分钟、维护窗口静默规则。

## AC2：本地环境中人为停止服务并写满测试磁盘，两条告警在设定时间内触发并送达测试 webhook（附日志）

触发测试输出原文（见 evidence/trigger-test-20261127.log 全文）：

```text
TRIGGER TEST: PASS（2 条告警触发并送达测试 webhook）
```

关键日志行：测试服务启动后探活成功；测试磁盘写满至使用率 100.0%（上限 10 MB）；人为停止测试服务后每 5 秒探活一次；t+120s 触发 service_probe_failed；t+300s 触发 disk_usage_critical；两条告警逐条 POST 到本地测试 webhook，HTTP 200；接收记录与触发列表逐项一致。

webhook 接收记录见 evidence/mock-webhook-deliveries-20261127.jsonl，两条记录的 alert 字段分别为 service_probe_failed 与 disk_usage_critical。

复跑命令：`python3 scripts/trigger_test.py`（真实计时约 5 分钟）。

## AC3：每条 critical 告警都写有首个 5 分钟的响应动作

7 条 critical 规则（service_probe_failed、http_5xx_rate_high、disk_usage_critical、backup_job_failed、cert_expiry_critical、login_failure_spike、worker_heartbeat_lost）在 docs/first-response-actions.md 各有一行，分 0–1 分钟确认、1–3 分钟止血、3–5 分钟通报与升级三段；5 分钟未恢复由值班负责人升级为 P0 事故（login_failure_spike 升级为安全事件）。测试 test_ac3_every_critical_has_first_response_row 逐项核对，login_failure_spike 一行写明“转安全值班”。

## AC4：写明维护窗口静默的申请流程与到期自动恢复规则

docs/alerting-handbook.md 第 5 节：申请流程（运维工程师在值班群申请 → 值班负责人审批 → 登记静默记录）；到期自动恢复规则（到期后 1 分钟内恢复全部路由，条件仍成立立即重新触发一次；最长 24 小时；critical 不得被整站静默）。config/notification-routing.yaml 的 silence 一节与手册逐字一致，测试 test_ac4_silence_rules_in_routing 与 test_ac4_handbook_documents_application_and_auto_restore 逐项核对。

## AC5：通知地址与凭据全部从环境变量读取，配置文件中没有明文 webhook

config/notification-routing.yaml 全部接收方地址都是 ${VAR} 形式占位符（ALERT_WEBHOOK_DUTY_GROUP、ALERT_WEBHOOK_DAILY_DIGEST、ALERT_PHONE_CALL_API_URL、ALERT_PHONE_CALL_API_TOKEN），变量清单在 .env.example；校验器逐值扫描，含 http:// 或 https:// 即失败，本次输出 VALIDATOR: PASS。测试 test_ac5_no_plaintext_webhook_in_config、test_ac5_all_receivers_use_env_placeholders、test_ac5_env_vars_listed_in_example、test_ac5_routing_by_severity 四项通过。

## pytest 与变异自证

- pytest：19 passed（AC1 5 项、AC2 4 项、AC3 3 项、AC4 3 项、AC5 4 项）。
- 变异自证：MUTATION CHECK: PASS（A 相 19 passed；B 相磁盘 critical 阈值 0.95 改 0.50 后 test_ac1_mandated_thresholds 变红；C 相 19 passed，规则文件 SHA256 未变）。
- 一键复跑：bash setup.sh，输出 SELFTEST: PASS。

## 未执行（诚实记录）

- 真实 Prometheus / Alertmanager 加载：本机无 Prometheus 服务，规则文件按 Prometheus alerting rules 风格写，校验器做语法与口径核对，不冒充已上生产加载。
- 真实值班群与电话呼叫：通知只发到本地测试 webhook（127.0.0.1），未接真实内部通讯工具；真实地址上线前填入环境变量。
- 真实磁盘写满：测试磁盘是有上限 10 MB 的测试目录，不是真实磁盘；真实磁盘告警阈值与表达式与测试一致。

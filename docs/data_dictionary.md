# 数据字典

观察范围：2026-01-01 至 2026-06-30 注册的新增用户约 12 万人，每人观察注册后 90 天。
表结构按数仓明细层设计（`dim_` 维表，`fact_` 事实表）。

| 表 | 行数（约） | 粒度 | 说明 |
|---|---|---|---|
| `dim_user` | 12 万 | 1 行 / 用户 | 新增用户维表 |
| `dim_channel` | 6 | 1 行 / 渠道 | 获客渠道维表 |
| `fact_event` | 700 万 | 1 行 / 行为事件 | App 埋点行为日志（含开户各步骤） |
| `fact_account_open` | 3 万 | 1 行 / 开户 | 证券账户开立记录 |
| `fact_fund_transfer` | 5.3 万 | 1 行 / 转账 | 银证转账（入金 / 出金） |
| `fact_trade` | 18 万 | 1 行 / 成交 | 交易成交记录 |
| `fact_channel_cost` | 36 | 1 行 / 月 × 渠道 | 渠道投放费用 |
| `exp_assignment` | 2.8 万 | 1 行 / 实验用户 | A/B 实验分组 |
| `fact_touch` | 4.2 万 | 1 行 / 触达 | 实验组触达记录 |
| `user_feedback` | 7,800 | 1 行 / 反馈 | 脱敏用户反馈文本 |
| `feedback_label_sample` | 600 | 1 行 / 反馈 | 人工标注抽样，用于检验 LLM 分类 |

---

### dim_user
| 字段 | 类型 | 说明 |
|---|---|---|
| user_id | str | 用户 ID |
| register_time | timestamp | 注册时间 |
| channel_code | str | 获客渠道，关联 `dim_channel` |
| age_band | str | 年龄段：18-24 / 25-30 / 31-40 / 41-50 / 50+ |
| city_tier | str | 城市等级 |
| os | str | iOS / Android |

### dim_channel
| 字段 | 说明 |
|---|---|
| channel_code | organic_store / content / referral / bank / feed_ads / short_video |
| channel_name | 应用商店自然下载 / 资讯内容社区 / 老带新 / 银行合作 / 信息流广告 / 短视频/KOL投放 |
| channel_type | 自然 / 裂变 / 合作 / 付费 |

### fact_event
| 字段 | 说明 |
|---|---|
| event_id | 事件 ID |
| user_id | 用户 ID |
| event_time | 事件时间 |
| event_type | 见下表 |
| page | 页面：home / quote / search / watchlist / news / kyc / account / settings |

| event_type | 含义 |
|---|---|
| app_launch | 启动 App（按天去重即为活跃天） |
| quote_view | 行情浏览 |
| stock_search | 个股搜索 |
| watchlist_add | 添加自选股 |
| news_read | 资讯阅读 |
| kyc_start | 开始开户 |
| kyc_id_upload | 开户步骤 1：身份证上传 |
| kyc_video_verify | 开户步骤 2：视频认证 / 人脸识别 |
| kyc_risk_assess | 开户步骤 3：风险测评（适当性） |
| kyc_bank_bind | 开户步骤 4：绑定三方存管银行卡 |
| kyc_submit | 开户步骤 5：提交申请 |
| account_opened | 开户成功 |
| push_disable | 关闭推送（实验护栏指标） |

### fact_account_open
| 字段 | 说明 |
|---|---|
| user_id / account_id | 用户 ID / 资金账号 |
| open_time | 开户成功时间 |
| open_type | 线上开户 / 银行网点引导 |

### fact_fund_transfer
| 字段 | 说明 |
|---|---|
| transfer_id | 流水号 |
| user_id | 用户 ID |
| transfer_time | 转账时间 |
| direction | in = 入金（银行→证券），out = 出金 |
| amount | 金额（元） |
| bank | 存管银行 |

### fact_trade
| 字段 | 说明 |
|---|---|
| trade_id | 成交编号 |
| user_id | 用户 ID |
| trade_time | 成交时间 |
| security_type | A股 / ETF / 场外基金 / 可转债 |
| side | buy / sell |
| amount | 成交金额（元） |
| commission | 佣金收入（元）；场外基金按 0 计 |

### fact_channel_cost
| 字段 | 说明 |
|---|---|
| month | 投放月份（yyyy-mm），对应当月注册用户 |
| channel_code | 渠道 |
| spend | 当月该渠道投放费用（元）；老带新为奖励成本，银行合作为合作费用，自然渠道为 0 |

### exp_assignment
| 字段 | 说明 |
|---|---|
| exp_id | 实验 ID：`EXP_2605_HI_NUDGE`（高意向未转化用户分层触达） |
| user_id | 用户 ID |
| group_name | treatment / control |
| assign_time | 进组时间（注册后第 14 天 09:00） |
| entry_stage | 进组时卡点：kyc_stuck = 已开始开户未完成；opened = 已开户但未成为有效户；browse_only = 仅浏览 |

### fact_touch
| 字段 | 说明 |
|---|---|
| user_id | 用户 ID（仅实验组） |
| touch_time | 触达时间 |
| touch_channel | push / sms / in_app |
| content | 触达内容：开户断点续办提醒 / 新客交易权益包 / 新手投教 |
| clicked | 是否点击（1/0） |

### user_feedback
| 字段 | 说明 |
|---|---|
| feedback_id | 反馈 ID |
| user_id | 用户 ID |
| created_time | 反馈时间 |
| source | App内反馈 / 在线客服 / 应用商店评论 |
| text | 反馈原文（已脱敏） |

### feedback_label_sample
| 字段 | 说明 |
|---|---|
| feedback_id | 反馈 ID |
| human_label | 人工标注主题，共 8 类：开户-身份/视频认证、开户-资料与风险测评、银证转账与入金、产品与操作理解、费用与佣金、系统性能与稳定性、营销触达打扰、其他/表扬 |

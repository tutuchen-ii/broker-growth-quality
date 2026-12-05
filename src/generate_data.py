"""
生成项目数据：证券 App 新增客户增长质量诊断与分层运营

按券商互联网平台的业务逻辑重新构建数据（不含任何真实客户信息），
表结构模拟数仓里的明细层：用户维表、行为日志、开户、出入金、交易、渠道费用、
实验分组、触达记录、用户反馈。

用法:  python src/generate_data.py          # 输出到 data/
"""
from pathlib import Path
import numpy as np
import pandas as pd

SEED = 2026
N_DAYS = 90                       # 每个用户观察注册后 90 天
OUT = Path(__file__).resolve().parents[1] / "data"
rng = np.random.default_rng(SEED)


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


# ---------------------------------------------------------------------------
# 1. 渠道与用户
# ---------------------------------------------------------------------------
CHANNELS = pd.DataFrame([
    # code,          名称,             类型,  单用户获客成本(元)
    ("organic_store", "应用商店自然下载", "自然", 0),
    ("content",       "资讯内容社区",     "自然", 0),
    ("referral",      "老带新",          "裂变", 35),
    ("bank",          "银行合作",        "合作", 45),
    ("feed_ads",      "信息流广告",      "付费", 88),
    ("short_video",   "短视频/KOL投放",  "付费", 72),
], columns=["channel_code", "channel_name", "channel_type", "cac"])

# 各环节的渠道修正（logit 尺度）：付费渠道靠"开户福利"拉来，开户意愿不低，但入金、交易和留存差
#                 意向均值  开户启动  入金   金额   首交   留存
CH_ADJ = {
    "organic_store": (0.30,  0.00,  0.00,  0.00,  0.00,  0.00),
    "content":       (0.20, -0.10,  0.00,  0.00,  0.15,  0.20),
    "referral":      (0.50,  0.20,  0.30,  0.10,  0.30,  0.30),
    "bank":          (0.35, -0.20,  0.35,  0.55, -0.10,  0.10),
    "feed_ads":      (-0.45, 1.25, -0.55, -0.30, -0.20, -0.50),
    "short_video":   (-0.35, 1.00, -0.40, -0.55,  0.00, -0.30),
}

# 月度新增：付费渠道从 3 月开始放量（"规模快速增长"）
MONTHS = pd.period_range("2026-01", "2026-06", freq="M")
MONTH_TOTAL = np.array([14_000, 12_500, 18_000, 22_500, 25_500, 27_500])
PAID_SHARE = np.array([0.30, 0.31, 0.42, 0.50, 0.54, 0.56])
PAID_SPLIT = {"feed_ads": 0.56, "short_video": 0.44}
FREE_SPLIT = {"organic_store": 0.45, "content": 0.20, "referral": 0.18, "bank": 0.17}

AGE_BANDS = ["18-24", "25-30", "31-40", "41-50", "50+"]
AGE_P = {  # 各渠道的年龄结构
    "default":     [0.16, 0.27, 0.31, 0.17, 0.09],
    "short_video": [0.34, 0.33, 0.21, 0.08, 0.04],
    "feed_ads":    [0.22, 0.30, 0.28, 0.13, 0.07],
    "bank":        [0.06, 0.18, 0.32, 0.26, 0.18],
}
AGE_ADJ = {"18-24": (-0.35, -0.45), "25-30": (0.0, -0.1), "31-40": (0.15, 0.15),
           "41-50": (0.10, 0.35), "50+": (-0.05, 0.40)}  # (意向, 入金金额)

rows = []
for m, total, ps in zip(MONTHS, MONTH_TOTAL, PAID_SHARE):
    n_paid = int(round(total * ps))
    alloc = {k: int(round(n_paid * v)) for k, v in PAID_SPLIT.items()}
    alloc.update({k: int(round((total - n_paid) * v)) for k, v in FREE_SPLIT.items()})
    for ch, n in alloc.items():
        rows.append(pd.DataFrame({"reg_month": str(m), "channel_code": [ch] * n}))
users = pd.concat(rows, ignore_index=True)
N = len(users)

# 注册时间：月内均匀分布，08:00–23:59
month_start = pd.to_datetime(users["reg_month"])
days_in_month = month_start.dt.days_in_month.to_numpy()
day_off = (rng.random(N) * days_in_month).astype(int)
sec_off = rng.integers(8 * 3600, 24 * 3600, N)
users["register_time"] = month_start + pd.to_timedelta(day_off, "D") + pd.to_timedelta(sec_off, "s")
users = users.sort_values("register_time").reset_index(drop=True)
users["user_id"] = [f"U{100000 + i}" for i in range(N)]

ch = users["channel_code"].to_numpy()
age = np.empty(N, dtype=object)
for c in CHANNELS.channel_code:
    idx = np.where(ch == c)[0]
    p = AGE_P.get(c, AGE_P["default"])
    age[idx] = rng.choice(AGE_BANDS, size=len(idx), p=p)
users["age_band"] = age
users["city_tier"] = rng.choice(["一线", "新一线", "二线", "三线及以下"], N, p=[0.24, 0.27, 0.24, 0.25])
users["os"] = rng.choice(["iOS", "Android"], N, p=[0.38, 0.62])

adj = np.array([CH_ADJ[c] for c in ch])              # N x 6
age_adj = np.array([AGE_ADJ[a] for a in age])         # N x 2
z = rng.normal(adj[:, 0] + age_adj[:, 0], 1.0)        # 潜在投资意向（不对外输出）

# ---------------------------------------------------------------------------
# 2. 自然转化路径（以"注册后天数"表示，NaN=未发生）
# ---------------------------------------------------------------------------
def delay(scale, size):
    return rng.exponential(scale, size)

nan = np.full(N, np.nan)
t_kyc_start = np.where(rng.random(N) < sigmoid(-0.25 + 1.0 * z + adj[:, 1]),
                       delay(2.5 * np.exp(-0.3 * z), N), np.nan)

KYC_STEPS = ["kyc_id_upload", "kyc_video_verify", "kyc_risk_assess", "kyc_bank_bind", "kyc_submit"]
STEP_LOGIT = [2.2, 0.55, 1.6, 1.3, 2.6]               # 视频认证是最大断点
step_times = {}
t_prev = t_kyc_start.copy()
alive = ~np.isnan(t_kyc_start)
for step, a in zip(KYC_STEPS, STEP_LOGIT):
    first_try = alive & (rng.random(N) < sigmoid(a + 0.45 * z))
    retry = alive & ~first_try & (rng.random(N) < 0.13)                       # 卡住后隔一段时间自行重试成功
    passed = first_try | retry
    gap = np.where(rng.random(N) < 0.85, rng.uniform(0.002, 0.03, N), delay(1.5, N))  # 多数几分钟内完成
    gap = np.where(retry, 1 + delay(9.0, N), gap)
    t_step = np.where(passed, t_prev + gap, np.nan)
    step_times[step] = t_step
    t_prev, alive = t_step, passed

t_open = step_times["kyc_submit"] + np.where(alive, rng.uniform(0.05, 1.2, N), np.nan)
opened = ~np.isnan(t_open)

t_dep = np.where(opened & (rng.random(N) < sigmoid(0.25 + 0.85 * z + adj[:, 2])),
                 t_open + delay(4.0 * np.exp(-0.3 * z), N), np.nan)
dep_amt = np.round(np.exp(rng.normal(np.log(4500) + 0.45 * z + adj[:, 3] + age_adj[:, 1], 1.15)), -2)
dep_amt = np.clip(dep_amt, 100, 2_000_000)
deposited = ~np.isnan(t_dep)

t_trade = np.where(deposited & (rng.random(N) < sigmoid(0.85 + 0.7 * z + adj[:, 4])),
                   t_dep + delay(3.0, N), np.nan)

# 截断到观察窗
for arr in [t_kyc_start, t_open, t_dep, t_trade, *step_times.values()]:
    arr[arr >= N_DAYS] = np.nan


def effective_by(day, t_open_, t_dep_, t_trade_, amt_):
    return (t_open_ < day) & (t_dep_ < day) & (t_trade_ < day) & (amt_ >= 1000)

# ---------------------------------------------------------------------------
# 3. 活跃天 + 浏览行为（先生成 0–13 天，用于实验圈人）
# ---------------------------------------------------------------------------
U = rng.random((N, N_DAYS))
churn_gap = rng.exponential(20 * np.exp(0.35 * z + 0.9 * adj[:, 5]))   # 交易用户的活跃持续期
day_idx = np.arange(N_DAYS)


def active_matrix(t_open_, t_trade_, d_from, d_to, extra_logit=0.0):
    d = day_idx[d_from:d_to]
    op = (np.nan_to_num(t_open_, nan=1e9)[:, None] <= d)
    tr = (np.nan_to_num(t_trade_, nan=1e9)[:, None] <= d)
    dormant = (np.nan_to_num(t_trade_, nan=1e9) + churn_gap)[:, None] <= d     # 首交后进入沉默期
    logit = (-0.35 + 0.8 * z[:, None] + 0.6 * op + 0.5 * tr + adj[:, 5][:, None]
             - np.where(tr, 0.02, 0.075) * d - 2.2 * dormant + extra_logit)
    return U[:, d_from:d_to] < sigmoid(logit)


def milestone_days(*arrs):
    """所有里程碑发生的那天必须是活跃天"""
    out = []
    for a in arrs:
        ok = ~np.isnan(a)
        out.append((np.where(ok)[0], np.floor(a[ok]).astype(int)))
    return out

# ---------------------------------------------------------------------------
# 4. 实验：高意向未转化用户的分层触达（5–6 月注册用户，注册第 14 天进组）
# ---------------------------------------------------------------------------
A_early = active_matrix(t_open, t_trade, 0, 14)
A_early[:, 0] = True
for ui, di in milestone_days(t_kyc_start, t_open, t_dep, t_trade):
    m = di < 14
    A_early[ui[m], di[m]] = True

lam_search = np.exp(-0.45 + 0.45 * z)
lam_watch = np.exp(-1.25 + 0.55 * z)
early_search = rng.poisson(lam_search[:, None] * A_early).sum(1)
early_watch = rng.poisson(lam_watch[:, None] * A_early).sum(1)

reg_mm = users["reg_month"].to_numpy()
in_exp_cohort = np.isin(reg_mm, ["2026-05", "2026-06"])
kyc_stuck = (t_kyc_start < 14) & ~(t_open < 14)
high_intent = (early_watch >= 3) | (early_search >= 5) | kyc_stuck
eligible = in_exp_cohort & high_intent & ~effective_by(14, t_open, t_dep, t_trade, dep_amt)
# 按 user_id 哈希分桶 50/50（这里用随机排列近似）
group = np.full(N, None, dtype=object)
_e = rng.permutation(np.where(eligible)[0])
group[_e[: len(_e) // 2]] = "treatment"
group[_e[len(_e) // 2:]] = "control"
treat = group == "treatment"

# 处理效应：对"到第 44 天仍不会自然成为有效户"的实验组用户，按卡点阶段补转化
nat_eff44 = effective_by(44, t_open, t_dep, t_trade, dep_amt)
stage14 = np.select([kyc_stuck, (t_open < 14)], ["kyc_stuck", "opened"], "browse_only")
q = np.select([stage14 == "kyc_stuck", stage14 == "opened"], [0.065, 0.075], 0.02)
flip = treat & ~nat_eff44 & (rng.random(N) < q)

base = 14 + rng.exponential(2.0, N)
fi = np.where(flip)[0]
need_kyc = flip & ~(t_open < 14)
# 未开户的：重新走开户流程
for k, s in enumerate(KYC_STEPS):
    st = step_times[s]
    st[need_kyc] = np.where(np.isnan(st[need_kyc]) | (st[need_kyc] >= 14),
                            base[need_kyc] + 0.01 * (k + 1), st[need_kyc])
m_ks = need_kyc & (np.isnan(t_kyc_start) | (t_kyc_start >= 14))
t_kyc_start[m_ks] = base[m_ks] - 0.01
t_open[need_kyc] = step_times["kyc_submit"][need_kyc] + rng.uniform(0.05, 1.0, need_kyc.sum())
t_dep[flip] = np.where(t_dep[flip] < 14, t_dep[flip], t_open[flip].clip(14) + rng.exponential(2.0, len(fi)))
dep_amt[flip] = np.maximum(dep_amt[flip], np.round(rng.uniform(1000, 8000, len(fi)), -2))
t_trade[flip] = np.maximum(t_dep[flip], 14) + rng.exponential(2.0, len(fi))
# 确保落在 30 天实验窗内
for arr in (t_open, t_dep, t_trade):
    arr[flip] = np.minimum(arr[flip], 43.5)
t_trade[flip] = np.maximum(t_trade[flip], t_dep[flip] + 0.01)

# ---------------------------------------------------------------------------
# 5. 14–89 天活跃（基于最终状态；实验组触达带来少量额外活跃）
# ---------------------------------------------------------------------------
touch_boost = np.where(treat, 0.05, 0.0)[:, None]
A_late = active_matrix(t_open, t_trade, 14, N_DAYS, extra_logit=touch_boost)
A = np.concatenate([A_early, A_late], axis=1)
for ui, di in milestone_days(t_kyc_start, t_open, t_dep, t_trade, *step_times.values()):
    A[ui, di] = True

# ---------------------------------------------------------------------------
# 6. 行为日志
# ---------------------------------------------------------------------------
reg_time = users["register_time"].to_numpy()
reg_day = users["register_time"].dt.normalize().to_numpy()
reg_sec_of_day = (reg_time - reg_day) / np.timedelta64(1, "s")

ui, di = np.nonzero(A)
early = di < 14
LAMBDA = {
    "app_launch": 0.3 + 0.0 * z,
    "quote_view": np.exp(0.1 + 0.35 * z),
    "stock_search": lam_search,
    "watchlist_add": lam_watch,
    "news_read": np.exp(-0.8 + 0.2 * z),
}
ev_u, ev_d, ev_t = [], [], []
for et, lam in LAMBDA.items():
    l = lam[ui] * (np.where(early, 1.0, 0.45) if et == "watchlist_add" else 1.0)
    cnt = rng.poisson(l) + (1 if et == "app_launch" else 0)
    ev_u.append(np.repeat(ui, cnt)); ev_d.append(np.repeat(di, cnt)); ev_t.append(np.full(cnt.sum(), et))
ev_u = np.concatenate(ev_u); ev_d = np.concatenate(ev_d); ev_t = np.concatenate(ev_t)

# 当天内随机时刻（第 0 天须晚于注册时刻）
lo = np.where(ev_d == 0, reg_sec_of_day[ev_u], 7 * 3600)
sec = lo + rng.random(len(ev_u)) * (86399 - lo)
ev_time = reg_day[ev_u] + (ev_d * 86400 + sec).astype("timedelta64[s]")

# 里程碑事件
def ms_events(t, name, idx=None):
    ok = ~np.isnan(t)
    u = np.where(ok)[0]
    return pd.DataFrame({"user_id_idx": u, "event_type": name,
                         "event_time": reg_time[u] + (t[ok] * 86400).astype("timedelta64[s]")})

ms = [ms_events(t_kyc_start, "kyc_start")] + [ms_events(step_times[s], s) for s in KYC_STEPS]
ms.append(ms_events(t_open, "account_opened"))

events = pd.concat([pd.DataFrame({"user_id_idx": ev_u, "event_type": ev_t, "event_time": ev_time}), *ms],
                   ignore_index=True)

# 推送关闭（护栏指标）
p_disable = np.where(treat, 0.035, np.where(group == "control", 0.012, 0.01))
dis = np.where(rng.random(N) < p_disable)[0]
events = pd.concat([events, pd.DataFrame({
    "user_id_idx": dis, "event_type": "push_disable",
    "event_time": reg_time[dis] + (rng.uniform(14, 44, len(dis)) * 86400).astype("timedelta64[s]")})],
    ignore_index=True)

events["user_id"] = users["user_id"].to_numpy()[events["user_id_idx"]]
events = events.drop(columns="user_id_idx").sort_values(["user_id", "event_time"]).reset_index(drop=True)
events.insert(0, "event_id", np.arange(1, len(events) + 1))
events["event_time"] = events["event_time"].dt.floor("s")
PAGE = {"app_launch": "home", "quote_view": "quote", "stock_search": "search", "watchlist_add": "watchlist",
        "news_read": "news", "push_disable": "settings", "account_opened": "account"}
events["page"] = events["event_type"].map(PAGE).fillna("kyc")
events = events[["event_id", "user_id", "event_time", "event_type", "page"]]

# ---------------------------------------------------------------------------
# 7. 开户、出入金、交易
# ---------------------------------------------------------------------------
uid = users["user_id"].to_numpy()
o = ~np.isnan(t_open)
account_open = pd.DataFrame({
    "user_id": uid[o],
    "account_id": [f"A{8800000 + i}" for i in range(o.sum())],
    "open_time": pd.to_datetime(reg_time[o] + (t_open[o] * 86400).astype("timedelta64[s]")).floor("s"),
    "open_type": rng.choice(["线上开户", "线上开户", "线上开户", "银行网点引导"], o.sum()),
})

# 入金：首笔 + 之后活跃天上的追加入金 / 出金
transfers = []
d_ok = ~np.isnan(t_dep)
transfers.append(pd.DataFrame({"u": np.where(d_ok)[0], "t": t_dep[d_ok], "direction": "in",
                               "amount": dep_amt[d_ok]}))
au, ad = np.nonzero(A)
after_dep = d_ok[au] & (ad > np.nan_to_num(t_dep, nan=1e9)[au])
p_more = sigmoid(-3.3 + 0.4 * z[au])
m_in = after_dep & (rng.random(len(au)) < p_more)
transfers.append(pd.DataFrame({"u": au[m_in], "t": ad[m_in] + rng.uniform(0.3, 0.95, m_in.sum()), "direction": "in",
                               "amount": np.round(np.exp(rng.normal(np.log(3000) + 0.3 * z[au[m_in]], 1.0)), -2)}))
m_out = after_dep & ~m_in & (rng.random(len(au)) < 0.008)
transfers.append(pd.DataFrame({"u": au[m_out], "t": ad[m_out] + rng.uniform(0.3, 0.95, m_out.sum()),
                               "direction": "out", "amount": np.nan}))
transfers = pd.concat(transfers, ignore_index=True)
# 出金金额不超过首笔入金的 60%
out_m = transfers["direction"] == "out"
transfers.loc[out_m, "amount"] = np.round(dep_amt[transfers.loc[out_m, "u"]] * rng.uniform(0.1, 0.6, out_m.sum()), -2)
transfers = transfers[transfers["t"] < N_DAYS]
transfers["amount"] = transfers["amount"].clip(lower=100)
fund_transfer = pd.DataFrame({
    "user_id": uid[transfers["u"]],
    "transfer_time": pd.to_datetime(reg_time[transfers["u"]] + (transfers["t"].to_numpy() * 86400).astype("timedelta64[s]")).floor("s"),
    "direction": transfers["direction"].to_numpy(),
    "amount": transfers["amount"].to_numpy(),
    "bank": rng.choice(["工商银行", "建设银行", "招商银行", "农业银行", "中国银行", "其他"], len(transfers),
                       p=[0.22, 0.2, 0.18, 0.14, 0.12, 0.14]),
}).sort_values("transfer_time").reset_index(drop=True)
fund_transfer.insert(0, "transfer_id", [f"F{i:08d}" for i in range(1, len(fund_transfer) + 1)])

# 交易：首交 + 首交后活跃天上的交易
t_ok = ~np.isnan(t_trade)
tr = [pd.DataFrame({"u": np.where(t_ok)[0], "t": t_trade[t_ok]})]
after_tr = t_ok[au] & (ad > np.nan_to_num(t_trade, nan=1e9)[au])
p_tr = sigmoid(-2.0 + 0.55 * z[au] + adj[au, 5])
m_tr = after_tr & (rng.random(len(au)) < p_tr)
n_tr = 1 + rng.poisson(0.6, m_tr.sum())
tr.append(pd.DataFrame({"u": np.repeat(au[m_tr], n_tr),
                        "t": np.repeat(ad[m_tr], n_tr) + rng.uniform(0.38, 0.62, n_tr.sum())}))
tr = pd.concat(tr, ignore_index=True)
tr = tr[tr["t"] < N_DAYS]
amt = np.round(np.exp(rng.normal(np.log(6000) + 0.35 * z[tr["u"]] + 0.4 * age_adj[tr["u"], 1], 0.9)), -1)
trade = pd.DataFrame({
    "user_id": uid[tr["u"]],
    "trade_time": pd.to_datetime(reg_time[tr["u"]] + (tr["t"].to_numpy() * 86400).astype("timedelta64[s]")).floor("s"),
    "security_type": rng.choice(["A股", "ETF", "场外基金", "可转债"], len(tr), p=[0.58, 0.22, 0.14, 0.06]),
    "side": rng.choice(["buy", "sell"], len(tr), p=[0.56, 0.44]),
    "amount": amt,
})
trade["commission"] = np.round(trade["amount"] * np.where(trade["security_type"] == "场外基金", 0.0, 0.00025), 2)
trade = trade.sort_values("trade_time").reset_index(drop=True)
trade.insert(0, "trade_id", [f"T{i:09d}" for i in range(1, len(trade) + 1)])

# ---------------------------------------------------------------------------
# 8. 渠道费用（月度）
# ---------------------------------------------------------------------------
cnt = users.groupby(["reg_month", "channel_code"]).size().rename("n").reset_index()
cnt = cnt.merge(CHANNELS[["channel_code", "cac"]], on="channel_code")
cnt["spend"] = np.round(cnt["n"] * cnt["cac"] * rng.uniform(0.92, 1.08, len(cnt)), -2)
channel_cost = cnt[["reg_month", "channel_code", "spend"]].rename(columns={"reg_month": "month"})

# ---------------------------------------------------------------------------
# 9. 实验分组 & 触达记录
# ---------------------------------------------------------------------------
e = np.where(eligible)[0]
assign_time = (reg_day[e] + np.timedelta64(14, "D") + np.timedelta64(9, "h"))
exp_assignment = pd.DataFrame({
    "exp_id": "EXP_2605_HI_NUDGE",
    "user_id": uid[e],
    "group_name": group[e],
    "assign_time": assign_time,
    "entry_stage": stage14[e],
})
ti = np.where(treat)[0]
touch_rows = []
plan = [(0, "push", "开户断点续办提醒"), (2, "sms", "新客交易权益包"), (6, "in_app", "新手投教: 如何完成第一笔交易")]
for off, chn, content in plan:
    clicked = rng.random(len(ti)) < sigmoid(-1.6 + 0.5 * z[ti] + (0.4 if chn == "in_app" else 0))
    touch_rows.append(pd.DataFrame({
        "user_id": uid[ti],
        "touch_time": reg_day[ti] + np.timedelta64(14 + off, "D") + np.timedelta64(10, "h"),
        "touch_channel": chn, "content": content, "clicked": clicked.astype(int)}))
touch_log = pd.concat(touch_rows, ignore_index=True).sort_values("touch_time").reset_index(drop=True)

# ---------------------------------------------------------------------------
# 10. 用户反馈文本（脱敏）
# ---------------------------------------------------------------------------
THEMES = {
    "开户-身份/视频认证": [
        "视频认证一直失败，说光线不够", "视频见证排了半个小时队还没轮到", "人脸识别通不过，试了好几次",
        "开户到视频那一步就卡住了", "身份证上传老是提示不清晰", "视频认证要求念一大段话，太麻烦了",
        "晚上开户没有人工视频坐席", "视频认证页面一直转圈",
    ],
    "开户-资料与风险测评": [
        "风险测评的题目看不懂", "开户要填的资料太多了", "风险测评结果是保守型，很多东西买不了",
        "职业和收入那几项不知道怎么填", "开户流程太长了，填到一半放弃了", "适当性测评问了太多问题",
    ],
    "银证转账与入金": [
        "银行卡绑定不上", "不知道怎么把钱转进来", "银证转账显示不在转账时间",
        "转账提示银行密码错误，但密码是对的", "入金后资金没有到账", "不支持我这家银行的卡吗",
        "转入资金有没有限额",
    ],
    "产品与操作理解": [
        "新手不知道买什么", "不会下单，委托价格怎么填", "看不懂K线和那些指标",
        "股票和基金有什么区别", "ETF是什么，适合新手吗", "下单后为什么没有成交",
        "希望有新手教程", "不知道可转债怎么买",
    ],
    "费用与佣金": [
        "佣金是多少，有没有免五", "手续费比别家高", "新客佣金优惠什么时候生效",
        "为什么还收了过户费", "理财券怎么用不了",
    ],
    "系统性能与稳定性": [
        "开盘时行情很卡", "App经常闪退", "登录老是掉线", "行情刷新慢", "更新后打不开了",
    ],
    "营销触达打扰": [
        "推送太多了", "短信一天好几条，很烦", "一直提醒我开户，不想要了",
        "能不能关掉营销消息", "广告弹窗太多",
    ],
    "其他/表扬": [
        "界面挺好看的", "客服回复很快，谢谢", "资讯内容不错", "希望增加美股行情", "希望出夜间模式",
    ],
}
THEME_NAMES = list(THEMES)
STAGE_THEME_P = {   # 各流失阶段的反馈主题分布
    "kyc_drop":     [0.42, 0.24, 0.07, 0.07, 0.04, 0.09, 0.02, 0.05],
    "open_no_dep":  [0.02, 0.03, 0.42, 0.24, 0.10, 0.09, 0.03, 0.07],
    "dep_no_trade": [0.00, 0.03, 0.06, 0.52, 0.14, 0.12, 0.03, 0.10],
    "browse_only":  [0.04, 0.04, 0.03, 0.30, 0.17, 0.22, 0.06, 0.14],
    "traded":       [0.00, 0.01, 0.04, 0.12, 0.24, 0.34, 0.04, 0.21],
}
STAGE_P = {"kyc_drop": 0.14, "open_no_dep": 0.09, "dep_no_trade": 0.09, "browse_only": 0.02, "traded": 0.035}
stage_final = np.select(
    [~np.isnan(t_trade), ~np.isnan(t_dep), ~np.isnan(t_open), ~np.isnan(t_kyc_start)],
    ["traded", "dep_no_trade", "open_no_dep", "kyc_drop"], "browse_only")
PREFIX = ["", "", "", "你好，", "客服，", "请问", "反馈一下：", "吐槽："]
SUFFIX = ["", "", "。", "！", "，体验很差", "，希望改进", "，怎么办？", "，麻烦处理一下"]

fb = []
for st, p_fb in STAGE_P.items():
    idx = np.where((stage_final == st) & (rng.random(N) < p_fb))[0]
    th = rng.choice(len(THEME_NAMES), len(idx), p=STAGE_THEME_P[st])
    # 实验组更容易反馈"营销打扰"
    bump = treat[idx] & (rng.random(len(idx)) < 0.10)
    th[bump] = THEME_NAMES.index("营销触达打扰")
    for u_, t_ in zip(idx, th):
        name = THEME_NAMES[t_]
        txt = rng.choice(THEMES[name])
        if rng.random() < 0.18:   # 部分反馈同时提到第二个问题
            other = THEME_NAMES[rng.integers(len(THEME_NAMES))]
            txt = f"{txt}，另外{rng.choice(THEMES[other])}"
        fb.append((u_, rng.choice(PREFIX) + txt + rng.choice(SUFFIX), name))
fb = pd.DataFrame(fb, columns=["u", "text", "label"])
last_day = np.array([np.nanmax([t_kyc_start[u], t_open[u], t_dep[u], t_trade[u], 0]) for u in fb["u"]])
fb_t = np.minimum(last_day + rng.uniform(0.1, 6, len(fb)), N_DAYS - 0.1)
user_feedback = pd.DataFrame({
    "user_id": uid[fb["u"]],
    "created_time": pd.to_datetime(reg_time[fb["u"]] + (fb_t * 86400).astype("timedelta64[s]")).floor("s"),
    "source": rng.choice(["App内反馈", "在线客服", "应用商店评论"], len(fb), p=[0.5, 0.35, 0.15]),
    "text": fb["text"],
}).sort_values("created_time").reset_index(drop=True)
user_feedback.insert(0, "feedback_id", [f"FB{i:06d}" for i in range(1, len(user_feedback) + 1)])
# 人工标注抽样（用于检验 LLM 分类效果）
lab = pd.DataFrame({"user_id": uid[fb["u"]], "text": fb["text"], "label": fb["label"]})
lab = user_feedback.merge(lab.drop_duplicates(["user_id", "text"]), on=["user_id", "text"], how="left")
feedback_label_sample = lab.sample(600, random_state=SEED)[["feedback_id", "label"]].rename(
    columns={"label": "human_label"}).sort_values("feedback_id")

# ---------------------------------------------------------------------------
# 11. 输出
# ---------------------------------------------------------------------------
OUT.mkdir(parents=True, exist_ok=True)
dim_user = users[["user_id", "register_time", "channel_code", "age_band", "city_tier", "os"]]
tables = {
    "dim_user": dim_user,
    "dim_channel": CHANNELS[["channel_code", "channel_name", "channel_type"]],
    "fact_event": events,
    "fact_account_open": account_open,
    "fact_fund_transfer": fund_transfer,
    "fact_trade": trade,
    "fact_channel_cost": channel_cost,
    "exp_assignment": exp_assignment,
    "fact_touch": touch_log,
    "user_feedback": user_feedback,
    "feedback_label_sample": feedback_label_sample,
}
for name, df in tables.items():
    df.to_parquet(OUT / f"{name}.parquet", index=False, compression="zstd")
    if len(df) < 300_000:
        df.to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8-sig")
    print(f"{name:24s} {len(df):>12,d} rows")

"""导出 Power BI 看板用的数据表（星型模型）。

运行方式（在项目根目录）：
    python src/export_powerbi.py

输出到 dashboard/data/：
    维度表  dim_月份.csv、dim_渠道.csv
    事实表  fact_用户.csv、fact_渠道成本.csv、fact_留存.csv、fact_实验.csv

口径与 docs/metric_definitions.md 一致：
    有效户 = 注册 30 天内开户 + 累计入金 >= 1000 元 + 至少 1 笔交易
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from db import con  # noqa: E402
from views import build_views  # noqa: E402

OUT = ROOT / "dashboard" / "data"
OUT.mkdir(parents=True, exist_ok=True)

build_views(con)

# ---------- 维度表 ----------
DIM_MONTH = """
select distinct
    strftime(register_time, '%Y-%m')                          as 月份,
    cast(date_trunc('month', register_time) as date)          as 月份日期
from dim_user
order by 1
"""

DIM_CHANNEL = """
select
    channel_code  as 渠道代码,
    channel_name  as 渠道名称,
    channel_type  as 渠道类型
from dim_channel
"""

# ---------- 用户宽表：一行一个新注册用户 ----------
FACT_USER = """
with u as (
    select user_id, channel_code, register_time, age_band, city_tier, os from dim_user
),
kyc as (   -- 注册 30 天内到达的开户步骤
    select e.user_id,
        max(case when e.event_type = 'kyc_start'        then 1 else 0 end) as s_start,
        max(case when e.event_type = 'kyc_id_upload'    then 1 else 0 end) as s_upload,
        max(case when e.event_type = 'kyc_video_verify' then 1 else 0 end) as s_video
    from fact_event e join u on e.user_id = u.user_id
    where e.event_type in ('kyc_start', 'kyc_id_upload', 'kyc_video_verify')
      and e.event_time < u.register_time + interval 30 day
    group by e.user_id
),
comm as (  -- 注册 90 天内佣金
    select t.user_id, sum(t.commission) as comm_90d
    from fact_trade t join u on t.user_id = u.user_id
    where t.trade_time < u.register_time + interval 90 day
    group by t.user_id
),
act as (   -- 按 30 天为一个周期的活跃
    select user_id,
        max(case when period = 1 then 1 else 0 end) as m1,
        max(case when period = 2 then 1 else 0 end) as m2
    from user_activity group by user_id
)
select
    u.user_id                                   as 用户ID,
    u.channel_code                              as 渠道代码,
    cast(u.register_time as date)               as 注册日期,
    strftime(u.register_time, '%Y-%m')          as 注册月份,
    u.age_band                                  as 年龄段,
    u.city_tier                                 as 城市等级,
    u.os                                        as 系统,
    coalesce(k.s_start, 0)                      as 启动开户,
    coalesce(k.s_upload, 0)                     as 上传证件,
    coalesce(k.s_video, 0)                      as 完成视频认证,
    f.open_30d                                  as 开户完成,
    f.deposit_ok_30d                            as 入金达标,
    f.trade_30d                                 as 有交易,
    f.is_effective                              as 有效户,
    round(f.deposit_amt_30d, 2)                 as 入金金额_30日,
    round(coalesce(c.comm_90d, 0), 2)           as 佣金_90日,
    coalesce(a.m1, 0)                           as 次月活跃,
    coalesce(a.m2, 0)                           as 第三月活跃
from u
join user_funnel f on u.user_id = f.user_id
left join kyc  k on u.user_id = k.user_id
left join comm c on u.user_id = c.user_id
left join act  a on u.user_id = a.user_id
"""

FACT_COST = """
select
    month           as 月份,
    channel_code    as 渠道代码,
    spend           as 投放费用
from fact_channel_cost
"""

# ---------- Cohort 留存长表：注册月 × 渠道 × 周期 ----------
FACT_RETENTION = """
with base as (
    select strftime(u.register_time, '%Y-%m') as 注册月份, u.channel_code, count(*) as 新增用户数
    from dim_user u group by 1, 2
),
act as (
    select strftime(u.register_time, '%Y-%m') as 注册月份, u.channel_code, a.period,
           count(distinct a.user_id) as 活跃人数
    from user_activity a join dim_user u on a.user_id = u.user_id
    where a.period between 0 and 5
    group by 1, 2, 3
)
select
    a.注册月份,
    a.channel_code          as 渠道代码,
    'M' || a.period         as 周期,
    a.period                as 周期序号,
    a.活跃人数,
    b.新增用户数
from act a join base b on a.注册月份 = b.注册月份 and a.channel_code = b.channel_code
order by 1, 2, 4
"""

# ---------- 实验用户表 ----------
FACT_EXP = """
with a as (select * from exp_assignment),
ret as (
    select distinct a.user_id from fact_event e join a on e.user_id = a.user_id
    where e.event_type = 'app_launch'
      and e.event_time >= a.assign_time + interval 30 day
      and e.event_time <  a.assign_time + interval 60 day
),
pdis as (
    select distinct a.user_id from fact_event e join a on e.user_id = a.user_id
    where e.event_type = 'push_disable'
      and e.event_time >= a.assign_time
      and e.event_time <  a.assign_time + interval 30 day
),
tc as (    -- 触达与点击（仅实验组有记录）
    select user_id,
        max(case when touch_channel = 'push'   then 1 else 0 end) as push_sent,
        max(case when touch_channel = 'push'   then clicked else 0 end) as push_click,
        max(case when touch_channel = 'sms'    then 1 else 0 end) as sms_sent,
        max(case when touch_channel = 'sms'    then clicked else 0 end) as sms_click,
        max(case when touch_channel = 'in_app' then 1 else 0 end) as inapp_sent,
        max(case when touch_channel = 'in_app' then clicked else 0 end) as inapp_click
    from fact_touch group by user_id
)
select
    a.user_id                                               as 用户ID,
    a.exp_id                                                as 实验编号,
    case a.group_name when 'treatment' then '实验组' else '对照组' end as 分组,
    case a.entry_stage when 'kyc_stuck'   then '开户中卡住'
                       when 'opened'      then '已开户未转化'
                       when 'browse_only' then '仅浏览' end as 进组卡点,
    cast(a.assign_time as date)                             as 进组日期,
    u.channel_code                                          as 渠道代码,
    strftime(u.register_time, '%Y-%m')                      as 注册月份,
    r.eff_30d                                               as 有效转化_30日,
    case when ret.user_id  is not null then 1 else 0 end    as 活跃_31至60日,
    case when pdis.user_id is not null then 1 else 0 end    as 关闭推送_30日,
    coalesce(tc.push_sent, 0)                               as 推送_下发,
    coalesce(tc.push_click, 0)                              as 推送_点击,
    coalesce(tc.sms_sent, 0)                                as 短信_下发,
    coalesce(tc.sms_click, 0)                               as 短信_点击,
    coalesce(tc.inapp_sent, 0)                              as 站内信_下发,
    coalesce(tc.inapp_click, 0)                             as 站内信_点击
from a
join exp_result r on a.user_id = r.user_id
join dim_user  u on a.user_id = u.user_id
left join ret  on a.user_id = ret.user_id
left join pdis on a.user_id = pdis.user_id
left join tc   on a.user_id = tc.user_id
"""

TABLES = {
    "dim_月份": DIM_MONTH,
    "dim_渠道": DIM_CHANNEL,
    "fact_用户": FACT_USER,
    "fact_渠道成本": FACT_COST,
    "fact_留存": FACT_RETENTION,
    "fact_实验": FACT_EXP,
}

if __name__ == "__main__":
    for name, sql in TABLES.items():
        df = con.sql(sql).df()
        path = OUT / f"{name}.csv"
        df.to_csv(path, index=False, encoding="utf-8-sig")  # utf-8-sig：Excel / Power BI 打开中文不乱码
        print(f"{name}: {len(df):>7,} 行 -> {path.relative_to(ROOT)}")

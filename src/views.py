"""把项目里建过的所有视图一次性重建。

每次重启内核后运行：
    from src.views import build_views
    build_views(con)
"""
from pathlib import Path
import pandas as pd

USER_FUNNEL = """
with u as (
    select user_id, channel_code, register_time
    from dim_user
),
kyc as (
    select e.user_id, 1 as kyc_start_30d
    from fact_event e
    join u on e.user_id = u.user_id
    where e.event_type = 'kyc_start'
      and e.event_time < u.register_time + interval 30 day
    group by e.user_id
),
op as (
    select a.user_id, 1 as open_30d
    from fact_account_open a
    join u on a.user_id = u.user_id
    where a.open_time < u.register_time + interval 30 day
),
dep as (
    select f.user_id, sum(f.amount) as deposit_amt_30d
    from fact_fund_transfer f
    join u on f.user_id = u.user_id
    where f.direction = 'in'
      and f.transfer_time < u.register_time + interval 30 day
    group by f.user_id
),
tr as (
    select t.user_id, 1 as trade_30d
    from fact_trade t
    join u on t.user_id = u.user_id
    where t.trade_time < u.register_time + interval 30 day
    group by t.user_id
),
base as (
    select
        u.user_id,
        u.channel_code,
        u.register_time,
        coalesce(kyc.kyc_start_30d, 0)   as kyc_start_30d,
        coalesce(op.open_30d, 0)         as open_30d,
        coalesce(dep.deposit_amt_30d, 0) as deposit_amt_30d,
        coalesce(tr.trade_30d, 0)        as trade_30d
    from u
    left join kyc on u.user_id = kyc.user_id
    left join op  on u.user_id = op.user_id
    left join dep on u.user_id = dep.user_id
    left join tr  on u.user_id = tr.user_id
)
select
    user_id,
    channel_code,
    register_time,
    kyc_start_30d,
    open_30d,
    deposit_amt_30d,
    case when open_30d = 1 and deposit_amt_30d >= 1000 then 1 else 0 end as deposit_ok_30d,
    trade_30d,
    case when open_30d = 1 and deposit_amt_30d >= 1000 and trade_30d = 1 then 1 else 0 end as is_effective
from base
"""

USER_ACTIVITY = """
select distinct
    e.user_id,
    date_diff('day', u.register_time, e.event_time) // 30 as period
from fact_event e
join dim_user u on e.user_id = u.user_id
where e.event_type = 'app_launch'
"""

USER_STAGE_D14 = """
with u as (select user_id, channel_code, register_time from dim_user),
kyc as (select e.user_id from fact_event e join u using(user_id) where e.event_type='kyc_start' and e.event_time < u.register_time + interval 14 day group by 1),
op as (select a.user_id from fact_account_open a join u using(user_id) where a.open_time < u.register_time + interval 14 day),
dep as (select f.user_id, sum(f.amount) amt from fact_fund_transfer f join u using(user_id) where f.direction='in' and f.transfer_time < u.register_time + interval 14 day group by 1),
tr as (select t.user_id from fact_trade t join u using(user_id) where t.trade_time < u.register_time + interval 14 day group by 1)
select u.user_id, u.channel_code,
 case when op.user_id is not null and coalesce(dep.amt,0)>=1000 and tr.user_id is not null then '5 已是有效户'
      when op.user_id is not null and coalesce(dep.amt,0)>=1000 then '4 入金未交易'
      when op.user_id is not null then '3 开户未入金达标'
      when kyc.user_id is not null then '2 开户中卡住'
      else '1 未启动开户' end as stage_d14
from u left join kyc using(user_id) left join op using(user_id) left join dep using(user_id) left join tr using(user_id)"""

USER_FEAT_D14 = """
with ev as (
    select e.user_id, e.event_time, e.event_type
    from fact_event e
    join dim_user u on e.user_id = u.user_id
    where e.event_time < u.register_time + interval 14 day
),
agg as (
    select
        user_id,
        count(*) filter (where event_type = 'quote_view')    as quote_view_14d,
        count(*) filter (where event_type = 'stock_search')  as search_14d,
        count(*) filter (where event_type = 'watchlist_add') as watchlist_14d,
        count(*) filter (where event_type = 'news_read')     as news_14d,
        count(distinct case when event_type = 'app_launch'
                            then cast(event_time as date) end) as active_days_14d,
        max(case event_type
                when 'kyc_start'        then 1
                when 'kyc_id_upload'    then 2
                when 'kyc_video_verify' then 3
                when 'kyc_risk_assess'  then 4
                when 'kyc_bank_bind'    then 5
                when 'kyc_submit'       then 6
                else 0
            end) as kyc_max_step_14d
    from ev
    group by user_id
)
select
    u.user_id,
    coalesce(a.quote_view_14d, 0)   as quote_view_14d,
    coalesce(a.search_14d, 0)       as search_14d,
    coalesce(a.watchlist_14d, 0)    as watchlist_14d,
    coalesce(a.news_14d, 0)         as news_14d,
    coalesce(a.active_days_14d, 0)  as active_days_14d,
    coalesce(a.kyc_max_step_14d, 0) as kyc_max_step_14d
from dim_user u
left join agg a on u.user_id = a.user_id
"""

USER_SEGMENT_D14 = """
select s.user_id, s.channel_code, s.stage_d14, x.watchlist_14d, x.search_14d,
 case when s.stage_d14 = '5 已是有效户' then 'E 已转化'
      when s.stage_d14 in ('3 开户未入金达标','4 入金未交易') then 'B 已开户待入金/交易'
      when s.stage_d14 = '2 开户中卡住' then 'A 开户中卡住'
      when x.watchlist_14d >= 3 or x.search_14d >= 5 then 'C 未开户·高意向'
      else 'D 未开户·低意向' end as segment
from user_stage_d14 s join user_feat_d14 x on s.user_id = x.user_id"""

EXP_RESULT = """
with a as (
    select user_id, group_name, assign_time, entry_stage from exp_assignment
),
op as (
    select a.user_id
    from fact_account_open o join a on o.user_id = a.user_id
    where o.open_time < a.assign_time + interval 30 day
),
dep as (
    select a.user_id, sum(f.amount) as amt
    from fact_fund_transfer f join a on f.user_id = a.user_id
    where f.direction = 'in' and f.transfer_time < a.assign_time + interval 30 day
    group by a.user_id
),
tr as (
    select distinct a.user_id
    from fact_trade t join a on t.user_id = a.user_id
    where t.trade_time < a.assign_time + interval 30 day
)
select
    a.user_id, a.group_name, a.entry_stage,
    case when op.user_id is not null and coalesce(dep.amt, 0) >= 1000 and tr.user_id is not null
         then 1 else 0 end as eff_30d
from a
left join op  on a.user_id = op.user_id
left join dep on a.user_id = dep.user_id
left join tr  on a.user_id = tr.user_id
"""

VIEWS = [
    ("user_funnel", USER_FUNNEL),            # 2.2 用户级转化宽表（30 天）
    ("user_activity", USER_ACTIVITY),        # 3.1 用户 × 周期 活跃表
    ("user_stage_d14", USER_STAGE_D14),      # 4.1 第 14 天生命周期阶段
    ("user_feat_d14", USER_FEAT_D14),        # 4.2 前 14 天行为特征
    ("user_segment_d14", USER_SEGMENT_D14),  # 4.4 用户分组
    ("exp_result", EXP_RESULT),              # 6.2 实验用户结果表
]


def build_views(con):
    for name, sql in VIEWS:
        con.execute(f"create or replace view {name} as " + sql)
        print("已创建视图：", name)
    topic_file = Path(__file__).resolve().parents[1] / "data" / "feedback_topic.csv"
    if topic_file.exists():
        con.register("feedback_topic", pd.read_csv(topic_file))
        print("已载入大模型分类结果：feedback_topic")

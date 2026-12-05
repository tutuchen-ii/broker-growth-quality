"""A/B 实验常用统计函数（模块 6）

    from src.ab_test import two_prop_test, mde, sample_size
"""
import numpy as np
from scipy import stats

Z_ALPHA = stats.norm.ppf(1 - 0.05 / 2)   # 1.96，显著性水平 α = 0.05（双侧）
Z_BETA = stats.norm.ppf(0.8)             # 0.84，统计功效 80%


def two_prop_test(x1, n1, x0, n0, name=""):
    """两比例 z 检验。x1/n1 为实验组转化人数/人数，x0/n0 为对照组。

    返回一个字典（中文键），方便多个指标拼成一张表：
        pd.DataFrame([two_prop_test(...), two_prop_test(...)])
    """
    p1, p0 = x1 / n1, x0 / n0
    diff = p1 - p0
    # 假设检验：原假设"两组相等"，用合并比例估计标准误
    p_pool = (x1 + x0) / (n1 + n0)
    z = diff / np.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n0))
    p_value = 2 * stats.norm.sf(abs(z))          # sf = 1 - cdf，p 值很小时更精确
    # 置信区间：不假设两组相等，分别用各自比例估计标准误
    se = np.sqrt(p1 * (1 - p1) / n1 + p0 * (1 - p0) / n0)
    return {
        "指标": name,
        "对照组(%)": round(p0 * 100, 2),
        "实验组(%)": round(p1 * 100, 2),
        "绝对提升(pct)": round(diff * 100, 2),
        "95%置信区间下限(pct)": round((diff - Z_ALPHA * se) * 100, 2),
        "95%置信区间上限(pct)": round((diff + Z_ALPHA * se) * 100, 2),
        "相对提升(%)": round((p1 / p0 - 1) * 100, 1) if p0 > 0 else np.nan,
        "z值": round(z, 2),
        "p值": float(f"{p_value:.3g}"),
    }


def mde(p0, n):
    """每组 n 人、基线转化率 p0 时的最小可检测效应（绝对值，两组等量近似）"""
    return (Z_ALPHA + Z_BETA) * np.sqrt(2 * p0 * (1 - p0) / n)


def sample_size(p0, p1):
    """检测 p0 与 p1 之间差异时，每组需要的样本量"""
    return (Z_ALPHA + Z_BETA) ** 2 * (p0 * (1 - p0) + p1 * (1 - p1)) / (p1 - p0) ** 2

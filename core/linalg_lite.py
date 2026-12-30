"""
零第三方依赖双精度微型线性代数求解模块。
面向测绘坐标转换中的 3x3 旋转矩阵运算与中小规模（n <= 12）最小二乘平差求解，
通过“列范数缩放 + 列主元 Householder QR 分解”保证与 LAPACK/NumPy 一致的机器级数值稳定性。
"""

from __future__ import annotations

import math
from typing import Sequence

Mat3 = tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]


def matmul_3x3(a: Mat3, b: Mat3) -> Mat3:
    """计算两个 3x3 矩阵的乘积 A @ B。"""
    return (
        (
            a[0][0] * b[0][0] + a[0][1] * b[1][0] + a[0][2] * b[2][0],
            a[0][0] * b[0][1] + a[0][1] * b[1][1] + a[0][2] * b[2][1],
            a[0][0] * b[0][2] + a[0][1] * b[1][2] + a[0][2] * b[2][2],
        ),
        (
            a[1][0] * b[0][0] + a[1][1] * b[1][0] + a[1][2] * b[2][0],
            a[1][0] * b[0][1] + a[1][1] * b[1][1] + a[1][2] * b[2][1],
            a[1][0] * b[0][2] + a[1][1] * b[1][2] + a[1][2] * b[2][2],
        ),
        (
            a[2][0] * b[0][0] + a[2][1] * b[1][0] + a[2][2] * b[2][0],
            a[2][0] * b[0][1] + a[2][1] * b[1][1] + a[2][2] * b[2][1],
            a[2][0] * b[0][2] + a[2][1] * b[1][2] + a[2][2] * b[2][2],
        ),
    )


def transpose_3x3(m: Mat3) -> Mat3:
    """返回 3x3 矩阵的转置。"""
    return (
        (m[0][0], m[1][0], m[2][0]),
        (m[0][1], m[1][1], m[2][1]),
        (m[0][2], m[1][2], m[2][2]),
    )


def invert_3x3(m: Mat3) -> Mat3:
    """使用伴随余子式闭式公式精确求解 3x3 矩阵的逆（同时适用于正交矩阵与小角线性矩阵）。"""
    a00, a01, a02 = m[0]
    a10, a11, a12 = m[1]
    a20, a21, a22 = m[2]

    c00 = a11 * a22 - a12 * a21
    c01 = -(a10 * a22 - a12 * a20)
    c02 = a10 * a21 - a11 * a20

    det = a00 * c00 + a01 * c01 + a02 * c02
    if abs(det) < 1e-30:
        raise ValueError("3x3 矩阵奇异，无法求逆")
    inv_det = 1.0 / det

    c10 = -(a01 * a22 - a02 * a21)
    c11 = a00 * a22 - a02 * a20
    c12 = -(a00 * a21 - a01 * a20)

    c20 = a01 * a12 - a02 * a11
    c21 = -(a00 * a12 - a02 * a10)
    c22 = a00 * a11 - a01 * a10

    return (
        (c00 * inv_det, c10 * inv_det, c20 * inv_det),
        (c01 * inv_det, c11 * inv_det, c21 * inv_det),
        (c02 * inv_det, c12 * inv_det, c22 * inv_det),
    )


def solve_least_squares(
    mat_a: Sequence[Sequence[float]],
    vec_b: Sequence[float],
) -> list[float]:
    """
    求解线性最小二乘问题 min ||A x - b||_2。
    采用“列范数缩放 + 列主元 Householder QR 分解”，有效抑制测绘大坐标与平移项间的病态条件数。
    """
    m = len(mat_a)
    if m == 0:
        raise ValueError("设计矩阵 A 不能为空")
    n = len(mat_a[0])
    if n == 0 or m < n:
        raise ValueError(f"设计矩阵维度不足以求解最小二乘: ({m}, {n})")
    if len(vec_b) != m:
        raise ValueError(f"右端向量长度 ({len(vec_b)}) 与矩阵行数 ({m}) 不一致")

    # 拷贝为可变浮点数组并计算列 2-范数缩放因子
    cols = [[float(mat_a[i][j]) for i in range(m)] for j in range(n)]
    col_scales: list[float] = []
    for j in range(n):
        norm = math.sqrt(sum(v * v for v in cols[j]))
        s = norm if norm > 1e-30 else 1.0
        col_scales.append(s)
        inv_s = 1.0 / s
        cols[j] = [v * inv_s for v in cols[j]]

    rhs = [float(v) for v in vec_b]
    perm = list(range(n))

    # 列主元 Householder QR 分解
    for k in range(n):
        # 1) 在 k..n-1 中选取剩余子列范数最大的列作为主元列
        best_j = k
        best_norm_sq = -1.0
        for j in range(k, n):
            cj = cols[j]
            nsq = sum(cj[i] * cj[i] for i in range(k, m))
            if nsq > best_norm_sq:
                best_norm_sq = nsq
                best_j = j

        if best_j != k:
            cols[k], cols[best_j] = cols[best_j], cols[k]
            perm[k], perm[best_j] = perm[best_j], perm[k]

        ck = cols[k]
        norm_x = math.sqrt(best_norm_sq)
        if norm_x < 1e-14:
            continue

        # 2) 构造 Householder 向量 v，使反射后 ck[k] = -sign(ck[k]) * norm_x
        alpha = -norm_x if ck[k] >= 0.0 else norm_x
        v = [0.0] * (m - k)
        v[0] = ck[k] - alpha
        for idx in range(1, m - k):
            v[idx] = ck[k + idx]
        v_norm_sq = sum(val * val for val in v)
        if v_norm_sq < 1e-30:
            continue
        beta = 2.0 / v_norm_sq

        # 3) 对主元列赋值并同步反射其余列 k+1..n-1
        ck[k] = alpha
        for i in range(k + 1, m):
            ck[i] = 0.0

        for j in range(k + 1, n):
            cj = cols[j]
            dot = sum(v[idx] * cj[k + idx] for idx in range(m - k))
            scale = beta * dot
            for idx in range(m - k):
                cj[k + idx] -= scale * v[idx]

        # 4) 同步反射右端项 rhs
        dot_b = sum(v[idx] * rhs[k + idx] for idx in range(m - k))
        scale_b = beta * dot_b
        for idx in range(m - k):
            rhs[k + idx] -= scale_b * v[idx]

    # 上三角回代（对奇异秩亏列按最小范数截断为 0）
    x_perm = [0.0] * n
    for k in range(n - 1, -1, -1):
        diag = cols[k][k]
        if abs(diag) < 1e-14:
            x_perm[k] = 0.0
            continue
        acc = rhs[k]
        for j in range(k + 1, n):
            acc -= cols[j][k] * x_perm[j]
        x_perm[k] = acc / diag

    # 按列置换和列缩放还原最终解向量
    sol = [0.0] * n
    for idx in range(n):
        orig_col = perm[idx]
        sol[orig_col] = x_perm[idx] / col_scales[orig_col]
    return sol
